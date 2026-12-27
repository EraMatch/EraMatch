import asyncio
import shutil
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from types import ModuleType, SimpleNamespace
from uuid import uuid4

import pytest

from app.api.v1 import candidate_assessment
from app.core.config import settings
from app.services import code_runner
from app.services.code_runner import Limits, ProcessResult, grade_code, run

NODE = pytest.mark.skipif(not shutil.which("node"), reason="node not installed")


class LocalBackend:
    """Test double only: runs our own trusted test programs as local processes."""

    def __init__(self):
        self.programs = []
        self.inputs = []

    @contextmanager
    def session(self, limits, total_cases):
        with tempfile.TemporaryDirectory() as folder:
            yield SimpleNamespace(execute=lambda *args: self._execute(folder, limits, *args))

    def _execute(self, folder, limits, language, program, stdin):
        self.programs.append(program)
        self.inputs.append(stdin)
        path = Path(folder) / ("main.py" if language == "python" else "main.js")
        path.write_text(program)
        command = [sys.executable if language == "python" else "node", str(path)]
        start = time.perf_counter()
        try:
            done = subprocess.run(command, input=stdin, capture_output=True, text=True, timeout=limits.timeout_s)
        except subprocess.TimeoutExpired:
            return ProcessResult(returncode=-1, timed_out=True)
        return ProcessResult(done.returncode, done.stdout, done.stderr, time_s=time.perf_counter() - start)


def cases(*pairs, hidden=True):
    return [{"input": i, "expected": e, "is_hidden": hidden} for i, e in pairs]


def grade(source, tests, language="python", **kwargs):
    return grade_code(language, source, tests, backend=LocalBackend(), **kwargs)


ADD = "def add(a, b):\n    print('debug')\n    return a + b\n"


def test_function_results_are_compared_outside_the_sandbox():
    backend = LocalBackend()
    result = grade_code("python", ADD, cases(("2\n3", "5"), ("[1200000, 34567]", "1234567"), ("1\n1", "3")), backend=backend)
    assert [c.passed for c in result.cases] == [True, True, False]
    assert result.score_ratio == pytest.approx(2 / 3)
    assert all("1234567" not in text for text in backend.programs + backend.inputs)


def test_hidden_tests_decide_the_score():
    tests = cases(("1\n1", "9"), hidden=False) + cases(("1\n1", "2"))
    assert grade(ADD, tests).score_ratio == 1.0


@NODE
def test_javascript_function():
    source = "function pair(xs, n) { console.log('x'); return xs.map((v) => v + n); }"
    result = grade(source, cases(("[1,2]\n1", "[2, 3]")), language="javascript")
    assert result.score_ratio == 1.0


def test_stdin_program():
    result = grade("print(int(input()) * 2)", cases(("4", "8"), ("5", "11")))
    assert result.score_ratio == 0.5


@pytest.mark.parametrize("source", [
    "import sys\ndef add(a, b):\n    return a + b\nsys.exit(0)\n",
    "import os\ndef add(a, b):\n    os._exit(0)\n",
])
def test_early_clean_exit_is_not_a_pass(source):
    result = grade(source, cases(("1\n1", "2")))
    assert result.score_ratio == 0
    assert run("python", source, ["1\n1"], function_name="add", backend=LocalBackend()).status == "runtime_error"


def test_right_output_with_a_failing_exit_is_not_a_pass():
    assert grade("print(2)\nraise SystemExit(1)", cases(("", "2"))).score_ratio == 0


def test_timeout():
    result = run("python", "while True: pass", [""], Limits(timeout_s=1), backend=LocalBackend())
    assert result.status == "timeout"


def test_no_expected_value_means_no_score():
    result = grade(ADD, [{"input": "1\n1"}])
    assert (result.status, result.score_ratio) == ("needs_review", None)
    assert grade(ADD, []).status == "needs_review"


def test_zero_is_a_real_expected_value():
    assert grade(ADD, [{"input": "1\n-1", "expected": 0}]).score_ratio == 1.0


def test_unsupported_language_means_no_score():
    assert grade("x", cases(("", "1")), language="ruby").status == "needs_review"


def test_without_a_sandbox_nothing_runs(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "CODE_RUNNER_BACKEND", "")
    marker = tmp_path / "ran"
    source = f"open({str(marker)!r}, 'w').close()"
    result = grade_code("python", source, cases(("", "1")))
    assert (result.status, result.score_ratio) == ("grading_failed", None)
    assert not marker.exists()


def test_broken_sandbox_means_no_score():
    class Broken:
        def session(self, limits, total_cases):
            raise ConnectionError("down")

    result = grade_code("python", ADD, cases(("1\n1", "2")), backend=Broken())
    assert (result.status, result.score_ratio) == ("grading_failed", None)


def test_modal_sandbox_is_locked_down(monkeypatch):
    seen = {}

    class Stream:
        def __init__(self, data=b""):
            self.data = data

        def read(self):
            return self.data

        def write(self, data):
            pass

        write_eof = drain = lambda self: None

    class Sandbox:
        @staticmethod
        def create(**kwargs):
            seen.update(kwargs)
            return Sandbox()

        def exec(self, *args, **kwargs):
            seen.setdefault("commands", []).append(args[-1])
            # 137 is what a process killed for memory returns
            code = 137 if args[0] == "bash" else 0
            return SimpleNamespace(stdin=Stream(), stdout=Stream(), stderr=Stream(), wait=lambda: code)

        def terminate(self):
            seen["terminated"] = True

    modal = ModuleType("modal")
    modal.Sandbox = Sandbox
    modal.App = SimpleNamespace(lookup=lambda *a, **k: "app")
    modal.Image = SimpleNamespace(debian_slim=lambda **k: SimpleNamespace(apt_install=lambda *p: "image"))
    modal.exception = SimpleNamespace(ExecTimeoutError=TimeoutError)
    monkeypatch.setitem(sys.modules, "modal", modal)
    monkeypatch.setattr(settings, "CODE_RUNNER_BACKEND", "modal")
    monkeypatch.setattr(settings, "MODAL_TOKEN_ID", "")

    result = run("python", "x = 1", [""], Limits(timeout_s=3, memory_mb=128))

    assert result.status == "runtime_error"
    assert seen["block_network"] is True
    assert seen["cpu"] == (1.0, 1.0) and seen["memory"] == (128, 256)
    assert seen["timeout"] > 3 and seen["terminated"]
    # no way for the program to reach our files or credentials
    assert not {"secrets", "volumes", "env"} & set(seen)
    assert "timeout -k 1 3" in seen["commands"][1] and "ulimit -v 131072" in seen["commands"][1]


class FakeDb:
    def __init__(self, rows):
        self.rows = rows
        self.updates = []

    async def execute(self, statement, params):
        if "UPDATE candidate_answers" in str(statement):
            self.updates.append(params)
        return SimpleNamespace(mappings=lambda: SimpleNamespace(all=lambda: self.rows))

    async def commit(self):
        pass


@pytest.mark.parametrize("tests, status", [
    (cases(("1\n1", "2")), "grading_failed"),
    ([], "needs_review"),
])
def test_auto_grade_gives_no_score_when_it_cannot_grade(monkeypatch, tests, status):
    monkeypatch.setattr(settings, "CODE_RUNNER_BACKEND", "")
    db = FakeDb([{
        "answer_id": uuid4(),
        "question_id": uuid4(),
        "answer_data": {"code": ADD, "language": "python"},
        "points_max": 10,
        "question_snapshot": {"question_type": "coding", "question_config": {"test_cases": tests}},
    }])

    async def no_checks(*args):
        return None, {}

    monkeypatch.setattr(candidate_assessment.essay_grading, "load_checks", no_checks)
    asyncio.run(candidate_assessment.auto_grade_answers(uuid4(), db))
    assert db.updates[0]["points_earned"] is None
    assert db.updates[0]["answer_data"]["grading_status"] == status


def test_no_subprocess_left_in_the_api():
    source = Path(candidate_assessment.__file__).read_text()
    assert "subprocess" not in source
    assert code_runner.__file__ and "subprocess" not in Path(code_runner.__file__).read_text()
