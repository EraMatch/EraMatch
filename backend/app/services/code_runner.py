"""
Runs candidate code in an isolated sandbox and grades it.

Expected values never enter the sandbox: it only gets the source and the test
inputs, and outputs are compared here. Code never runs on the host.
"""
import ast
import json
import logging
import re
import secrets
import time
from contextlib import contextmanager
from dataclasses import dataclass, field

from app.core.config import settings
from app.schemas.candidate_questions import is_hidden_case

logger = logging.getLogger(__name__)

LANGUAGES = {
    "python": "python",
    "python3": "python",
    "javascript": "javascript",
    "js": "javascript",
    "node": "javascript",
}
MAX_OUTPUT = 64 * 1024


@dataclass(frozen=True)
class Limits:
    timeout_s: int = 10
    memory_mb: int = 256
    cpus: float = 1.0


@dataclass
class CaseOutput:
    status: str  # ok | timeout | runtime_error
    output: str = ""
    error: str = ""
    time_s: float = 0.0


@dataclass
class ProcessResult:
    returncode: int
    stdout: str = ""
    stderr: str = ""
    timed_out: bool = False
    time_s: float = 0.0


@dataclass
class RunResult:
    status: str  # ok | timeout | runtime_error | sandbox_error
    outputs: list[CaseOutput] = field(default_factory=list)
    error: str = ""


class SandboxError(Exception):
    """The sandbox itself failed, so nothing can be said about the code."""


class ModalSandboxBackend:
    """One throwaway Modal sandbox per run, without network, secrets or volumes."""

    APP_NAME = "eramatch-code-runner"

    @contextmanager
    def session(self, limits: Limits, total_cases: int):
        import modal

        client = None
        if settings.MODAL_TOKEN_ID and settings.MODAL_TOKEN_SECRET:
            client = modal.Client.from_credentials(settings.MODAL_TOKEN_ID, settings.MODAL_TOKEN_SECRET)
        app = modal.App.lookup(self.APP_NAME, create_if_missing=True, client=client)
        sandbox = modal.Sandbox.create(
            app=app,
            image=modal.Image.debian_slim(python_version="3.11").apt_install("nodejs"),
            block_network=True,
            cpu=(limits.cpus, limits.cpus),
            # headroom above the per process limit so one greedy test does not stop the sandbox
            memory=(limits.memory_mb, limits.memory_mb * 2),
            timeout=total_cases * (limits.timeout_s + 5) + 60,
            client=client,
        )
        try:
            yield _ModalSession(sandbox, limits)
        finally:
            try:
                sandbox.terminate()
            except Exception as exc:
                logger.warning("[code-runner] could not terminate sandbox: %s", exc)


class _ModalSession:
    def __init__(self, sandbox, limits: Limits):
        self.sandbox = sandbox
        self.limits = limits

    def execute(self, language: str, program: str, stdin: str) -> ProcessResult:
        import modal

        timeout = self.limits.timeout_s
        if language == "python":
            path = "/tmp/main.py"
            run = f"ulimit -v {self.limits.memory_mb * 1024}; exec timeout -k 1 {timeout} python3 {path}"
        else:
            path = "/tmp/main.js"
            run = f"exec timeout -k 1 {timeout} node --max-old-space-size={self.limits.memory_mb} {path}"
        # cap output inside the sandbox so a print loop cannot fill our memory
        script = f"({run}) > >(head -c {MAX_OUTPUT}) 2> >(head -c 4096 >&2)"

        writer = self.sandbox.exec("sh", "-c", f"cat > {path}", timeout=30)
        writer.stdin.write(program.encode())
        writer.stdin.write_eof()
        writer.stdin.drain()
        if writer.wait() != 0:
            raise SandboxError("could not write the program into the sandbox")

        start = time.perf_counter()
        try:
            proc = self.sandbox.exec("bash", "-c", script, timeout=timeout + 5, text=False)
            proc.stdin.write(stdin.encode())
            proc.stdin.write_eof()
            proc.stdin.drain()
            stdout = proc.stdout.read()
            stderr = proc.stderr.read()
            returncode = proc.wait()
        except modal.exception.ExecTimeoutError:
            return ProcessResult(returncode=-1, timed_out=True, time_s=float(timeout))
        elapsed = time.perf_counter() - start
        return ProcessResult(
            returncode=returncode,
            stdout=stdout.decode(errors="replace"),
            stderr=stderr.decode(errors="replace"),
            timed_out=returncode != 0 and (returncode == 124 or elapsed >= timeout),
            time_s=round(elapsed, 3),
        )


def get_backend():
    """The configured sandbox, or None. There is no local fallback on purpose."""
    if settings.CODE_RUNNER_BACKEND.strip().lower() == "modal":
        return ModalSandboxBackend()
    return None


_PY_HARNESS = '''
import ast, inspect, io, json, sys

raw = sys.stdin.read()
sys.stdin = io.StringIO("")
namespace = {{"__name__": "__main__"}}
try:
    exec(compile({source!r}, "solution.py", "exec"), namespace)
except (EOFError, StopIteration):
    pass  # starter driver code asked for input

func = namespace.get({func!r})
if not callable(func):
    print("ERROR:FUNCTION_NOT_FOUND", file=sys.stderr)
    sys.exit(1)

def parse(value):
    for load in (json.loads, ast.literal_eval):
        try:
            return True, load(value)
        except Exception:
            pass
    return False, value

required = [
    p for p in inspect.signature(func).parameters.values()
    if p.default is p.empty and p.kind not in (p.VAR_POSITIONAL, p.VAR_KEYWORD)
]
whole, value = parse(raw.strip())
if whole and len(required) > 1 and isinstance(value, dict):
    result = func(**value)
elif whole and len(required) > 1 and isinstance(value, (list, tuple)):
    result = func(*value)
elif whole:
    result = func(value)
else:
    result = func(*[parse(line)[1] for line in raw.splitlines() if line.strip()])

if isinstance(result, (list, dict, tuple)):
    try:
        result = json.dumps(result, sort_keys=True)
    except (TypeError, ValueError):
        pass
print("\\n" + {marker!r})
print(result)
'''

_JS_HARNESS = '''
const __em_raw = require("fs").readFileSync(0, "utf8");
{source}
;(() => {{
    const func = eval({func});
    if (typeof func !== "function") {{
        console.error("ERROR:FUNCTION_NOT_FOUND");
        process.exit(1);
    }}
    const parse = (value) => {{
        try {{ return [true, JSON.parse(value)]; }} catch (e) {{}}
        try {{ return [true, eval("(" + value + ")")]; }} catch (e) {{}}
        return [false, value];
    }};
    const lines = __em_raw.split("\\n").filter((line) => line.trim());
    const [whole, value] = parse(__em_raw.trim());
    let args = [value];
    if (whole && func.length > 1 && Array.isArray(value)) args = value;
    if (!whole && lines.length > 1) args = lines.map((line) => parse(line)[1]);
    const result = func(...args);
    process.stdout.write("\\n" + {marker} + "\\n" + String(JSON.stringify(result)) + "\\n");
}})();
'''


def _build_program(language: str, source: str, function_name: str, marker: str) -> str:
    if language == "python":
        return _PY_HARNESS.format(source=source, func=function_name, marker=marker)
    return _JS_HARNESS.format(source=source, func=json.dumps(function_name), marker=json.dumps(marker))


def _case_output(proc: ProcessResult, marker: str | None) -> CaseOutput:
    error = proc.stderr.strip()[-2000:]
    if proc.timed_out:
        return CaseOutput("timeout", error="Time limit exceeded", time_s=proc.time_s)
    stdout = proc.stdout
    if marker:
        # no marker means the program ended before returning a result
        _, found, stdout = stdout.rpartition(marker)
        if not found:
            return CaseOutput("runtime_error", error=error or "No result returned", time_s=proc.time_s)
    status = "ok" if proc.returncode == 0 else "runtime_error"
    return CaseOutput(status, output=stdout.strip(), error=error, time_s=proc.time_s)


def run(
    language: str,
    source: str,
    cases: list[str],
    limits: Limits = Limits(),
    function_name: str | None = None,
    backend=None,
) -> RunResult:
    """Run source once per input. With function_name the function is called, else stdin is piped in."""
    lang = LANGUAGES.get(language.lower())
    if not lang:
        raise ValueError(f"Unsupported language: {language}")
    backend = backend or get_backend()
    if backend is None:
        return RunResult("sandbox_error", error="No code sandbox is configured")
    if function_name and not re.fullmatch(r"[A-Za-z_$][\w$]*", function_name):
        function_name = None

    marker = None
    program = source
    if function_name:
        marker = f"__result_{secrets.token_hex(8)}__"
        program = _build_program(lang, source, function_name, marker)

    try:
        with backend.session(limits, len(cases)) as session:
            outputs = [_case_output(session.execute(lang, program, case), marker) for case in cases]
    except Exception as exc:
        logger.error("[code-runner] sandbox failed: %s", exc)
        return RunResult("sandbox_error", error="The code sandbox failed")

    statuses = {o.status for o in outputs}
    status = next((s for s in ("timeout", "runtime_error") if s in statuses), "ok")
    return RunResult(status, outputs)


# grading

@dataclass
class CaseGrade:
    passed: bool
    hidden: bool
    expected: str
    actual: str
    error: str | None
    time_s: float


@dataclass
class CodeGrade:
    status: str  # graded | needs_review | grading_failed
    cases: list[CaseGrade] = field(default_factory=list)
    error: str | None = None

    @property
    def score_ratio(self) -> float | None:
        if self.status != "graded":
            return None
        # hidden tests decide the score, visible ones only when there are none
        counted = [c for c in self.cases if c.hidden] or self.cases
        return sum(c.passed for c in counted) / len(counted)


def _expected_of(test_case: dict) -> str | None:
    for key in ("expected", "expected_output", "output"):
        value = test_case.get(key)
        if value is not None and str(value).strip():
            return str(value).strip()
    return None


def _canonical(value: str) -> str:
    for load in (json.loads, ast.literal_eval):
        try:
            parsed = load(value)
            return parsed if isinstance(parsed, str) else json.dumps(parsed, sort_keys=True)
        except Exception:
            pass
    return value.strip()


def _find_function(language: str, source: str) -> str | None:
    if language == "python":
        patterns = [r"def\s+(\w+)\s*\("]
    else:
        patterns = [r"function\s+(\w+)\s*\(", r"(?:const|let|var)\s+(\w+)\s*=\s*(?:\([^)]*\)|[^=])\s*=>"]
    for pattern in patterns:
        match = re.search(pattern, source)
        if match:
            return match.group(1)
    return None


def grade_code(
    language: str,
    source: str,
    test_cases: list[dict],
    function_name: str | None = None,
    limits: Limits = Limits(),
    backend=None,
) -> CodeGrade:
    """Compare sandbox outputs with expected values. Anything we cannot judge gets no score."""
    lang = LANGUAGES.get(language.lower())
    if not lang:
        return CodeGrade("needs_review", error=f"Unsupported language: {language}")
    tests = [(tc, expected) for tc in test_cases or [] if (expected := _expected_of(tc)) is not None]
    if not tests:
        return CodeGrade("needs_review", error="No tests with expected output")

    function_name = function_name or _find_function(lang, source)
    result = run(
        lang,
        source,
        [str(tc.get("input", "")) for tc, _ in tests],
        limits,
        function_name=function_name,
        backend=backend,
    )
    if result.status == "sandbox_error":
        return CodeGrade("grading_failed", error=result.error)

    cases = []
    for (tc, expected), out in zip(tests, result.outputs):
        if function_name:
            matches = _canonical(out.output) == _canonical(expected)
        else:
            matches = out.output == expected
        cases.append(CaseGrade(
            passed=out.status == "ok" and matches,
            hidden=is_hidden_case(tc),
            expected=expected,
            actual=out.output,
            error=out.error or None,
            time_s=out.time_s,
        ))
    return CodeGrade("graded", cases=cases)
