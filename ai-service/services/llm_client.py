"""one llm client for the ai service: nvidia first, then ollama.

retry, rate limit, daily cap and cache live here and nowhere else.
"""
import asyncio
import hashlib
import json
import logging
import re
import time
from collections import OrderedDict, deque
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import httpx

from config import settings

logger = logging.getLogger(__name__)

# task -> default temperature. only temperature 0 answers are cached
TASKS = {
    "grading_a": 0.0,
    "grading_b": 0.0,
    "cv_parsing": 0.0,
    "question_generation": 0.7,
    "question_critic": 0.0,
    "github_analysis": 0.2,
    "interviewer": 0.6,
    "ranking": 0.0,
}
MAX_TOKENS = 8192
ATTEMPTS = 3
CACHE_SIZE = 256
SETTINGS_TTL = 60

organization_var: ContextVar[str | None] = ContextVar("organization_id", default=None)

# tests swap this for an httpx.MockTransport
_transport: httpx.AsyncBaseTransport | None = None
_cache: "OrderedDict[str, LLMResult]" = OrderedDict()
_settings_cache: dict[str, tuple[float, dict]] = {}
_calls: dict[tuple[str, date], int] = {}
_nvidia_times: deque = deque()
_semaphores: dict[Any, asyncio.Semaphore] = {}


@dataclass
class LLMResult:
    text: str
    data: Any
    provider: str
    model: str
    prompt_version: str
    usage: dict = field(default_factory=dict)


class LLMError(Exception):
    pass


class LLMUnavailable(LLMError):
    """no provider answered, or the daily limit is reached."""


class SameGrader(LLMError):
    """both graders resolve to one model, the second grade is refused."""


class LLMInvalidOutput(LLMError, ValueError):
    """a provider answered but not in the asked shape."""


def reset() -> None:
    _cache.clear()
    _settings_cache.clear()
    _calls.clear()
    _nvidia_times.clear()


def _http(timeout: float) -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=timeout, transport=_transport)


async def get_ai_settings(organization_id: str | None) -> dict:
    """per organization settings from the backend, {} means use env."""
    key = str(organization_id or "")
    cached = _settings_cache.get(key)
    if cached and time.monotonic() - cached[0] < SETTINGS_TTL:
        return cached[1]
    value: dict = {}
    if key and settings.BACKEND_API_URL:
        try:
            async with _http(5) as client:
                resp = await client.get(
                    f"{settings.BACKEND_API_URL.rstrip('/')}/api/v1/internal/ai-settings",
                    params={"organization_id": key},
                    headers={"X-Service-Key": settings.AI_SERVICE_KEY},
                )
            if resp.status_code == 200:
                value = resp.json() or {}
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning("ai settings unavailable, using env: %s", type(exc).__name__)
    _settings_cache[key] = (time.monotonic(), value)
    return value


def _env_model(provider: str, task: str) -> str:
    if provider == "nvidia":
        if task == "grading_a":
            return settings.NVIDIA_GRADING_A_MODEL
        if task == "grading_b":
            return settings.NVIDIA_GRADING_B_MODEL
        return settings.NVIDIA_MODEL
    if task == "grading_a":
        return settings.OLLAMA_GRADING_A_MODEL or settings.OLLAMA_MODEL
    if task == "grading_b":
        return settings.OLLAMA_GRADING_B_MODEL
    return settings.OLLAMA_MODEL


def _plan(task: str, chosen: dict, ollama_model: str | None) -> list[tuple[str, str]]:
    """providers to try, in order, with the model for each.

    the organization's model and fallback when set, env models otherwise.
    """
    env = {"nvidia": _env_model("nvidia", task), "ollama": ollama_model or _env_model("ollama", task)}
    plan = list(env.items())
    provider = chosen.get("provider")
    if provider in env:
        first = (provider, chosen.get("model") or env[provider])
        second = chosen.get("fallback") or {}
        if second.get("provider") in env and second.get("model"):
            plan = [first, (second["provider"], second["model"])]
        else:
            plan = [first] + [p for p in plan if p[0] != provider]
    return [(p, m) for p, m in dict.fromkeys(plan) if p != "nvidia" or settings.NVIDIA_API_KEY]


def _second_grader(plan: list, models: dict) -> list:
    """never grade twice with the first grader's model."""
    first = _plan("grading_a", models.get("grading_a") or {}, None)[:1]
    if plan[:1] == first:
        logger.error("grading_a and grading_b resolve to %s, refusing the second grade", first)
        raise SameGrader("both graders resolve to the same model")
    return [p for p in plan if p not in first]


def default_models() -> dict[str, str]:
    """what each task uses when the organization chose nothing."""
    out = {}
    for task in TASKS:
        plan = _plan(task, {}, None)
        if task == "grading_b":
            try:
                plan = _second_grader(plan, {})
            except SameGrader:
                plan = []
        if plan:
            out[task] = " ".join(plan[0])
    return out


async def _throttle_nvidia() -> None:
    limit = settings.LLM_NVIDIA_RPM
    while limit > 0:
        now = time.monotonic()
        while _nvidia_times and now - _nvidia_times[0] > 60:
            _nvidia_times.popleft()
        if len(_nvidia_times) < limit:
            _nvidia_times.append(now)
            return
        await asyncio.sleep(60 - (now - _nvidia_times[0]))


def _count_call(organization_id: str | None, limit: int) -> None:
    today = date.today()
    for key in [k for k in _calls if k[1] != today]:
        del _calls[key]
    key = (str(organization_id or ""), today)
    if limit and _calls.get(key, 0) >= limit:
        raise LLMUnavailable("daily call limit reached")
    _calls[key] = _calls.get(key, 0) + 1


async def _send(task, provider, model, messages, temperature, max_tokens, json_mode, host, timeout):
    """one http call, returns (text, usage)."""
    if provider == "nvidia":
        await _throttle_nvidia()
        url = f"{settings.NVIDIA_BASE_URL.rstrip('/')}/chat/completions"
        headers = {"Authorization": f"Bearer {settings.NVIDIA_API_KEY}"}
        body = {"model": model, "messages": messages, "temperature": temperature, "max_tokens": max_tokens}
        if json_mode:
            body["response_format"] = {"type": "json_object"}
    else:
        host = host or settings.OLLAMA_HOST
        url = f"{host.rstrip('/')}/api/chat"
        headers = {}
        if settings.OLLAMA_API_KEY and host == settings.OLLAMA_HOST:
            headers = {"Authorization": f"Bearer {settings.OLLAMA_API_KEY}"}
        body = {
            "model": model,
            "messages": messages,
            "stream": False,
            "options": {"num_ctx": 8192, "num_predict": max_tokens, "temperature": temperature},
        }
        if json_mode:
            body["format"] = "json"

    async with _http(timeout) as client:
        resp = await client.post(url, json=body, headers={**headers, "X-Task": task})
    resp.raise_for_status()
    payload = resp.json()
    if provider == "nvidia":
        choice = payload["choices"][0]
        if choice.get("finish_reason") == "length":
            raise ValueError("reply was cut off")
        return choice["message"]["content"] or "", payload.get("usage") or {}
    if payload.get("done_reason") == "length":
        raise ValueError("reply was cut off")
    usage = {k: payload[k] for k in ("prompt_eval_count", "eval_count") if k in payload}
    return payload["message"]["content"] or "", usage


_TYPES = {"object": dict, "array": list, "string": str, "integer": int, "number": (int, float), "boolean": bool}


def _check_schema(value: Any, schema: dict, path: str = "$") -> None:
    """the small part of json schema we use: type, required, properties, items, enum."""
    kind = schema.get("type")
    if kind and (not isinstance(value, _TYPES[kind]) or (kind != "boolean" and isinstance(value, bool))):
        raise ValueError(f"{path} is not {kind}")
    if "enum" in schema and value not in schema["enum"]:
        raise ValueError(f"{path} is not one of {schema['enum']}")
    if isinstance(value, dict):
        for name in schema.get("required", []):
            if name not in value:
                raise ValueError(f"{path}.{name} is missing")
        for name, sub in schema.get("properties", {}).items():
            if name in value:
                _check_schema(value[name], sub, f"{path}.{name}")
    if isinstance(value, list) and "items" in schema:
        for i, item in enumerate(value):
            _check_schema(item, schema["items"], f"{path}[{i}]")


def parse_json(text: str, schema: dict) -> Any:
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    try:
        data = json.loads(cleaned)
    except ValueError:
        start, end = cleaned.find("{"), cleaned.rfind("}")
        if start == -1 or end <= start:
            raise
        data = json.loads(cleaned[start : end + 1])
    _check_schema(data, schema)
    return data


async def complete(
    task: str,
    messages: list[dict],
    schema: dict | None = None,
    organization_id: str | None = None,
    *,
    model: str | None = None,
    ollama_host: str | None = None,
    timeout: float | None = None,
    prompt_version: str | None = None,
    temperature: float | None = None,
) -> LLMResult:
    """run one task. with a schema the reply must be json matching it.

    model and ollama_host only apply to the ollama fallback.
    """
    if task not in TASKS:
        raise ValueError(f"unknown llm task: {task}")
    organization_id = organization_id or organization_var.get()
    org_settings = await get_ai_settings(organization_id)
    chosen = (org_settings.get("models") or {}).get(task) or {}
    limit = (org_settings.get("limits") or {}).get("daily_calls")
    limit = settings.LLM_DAILY_CALL_LIMIT if limit is None else int(limit)
    if temperature is None:
        temperature = chosen.get("temperature")
    temperature = TASKS[task] if temperature is None else float(temperature)
    max_tokens = int(chosen.get("max_tokens") or MAX_TOKENS)
    prompt_version = prompt_version or hashlib.sha256(
        json.dumps(messages, sort_keys=True).encode()
    ).hexdigest()[:12]
    plan = _plan(task, chosen, model)
    if task == "grading_b":
        plan = _second_grader(plan, org_settings.get("models") or {})

    cache_key = hashlib.sha256(
        json.dumps([organization_id, task, plan, messages, schema, max_tokens], sort_keys=True).encode()
    ).hexdigest()
    if temperature == 0 and cache_key in _cache:
        _cache.move_to_end(cache_key)
        return _cache[cache_key]

    loop = asyncio.get_running_loop()
    semaphore = _semaphores.setdefault(loop, asyncio.Semaphore(settings.OLLAMA_MAX_CONCURRENT_CALLS))
    errors: list[str] = []
    invalid: str | None = None
    for provider, provider_model in plan:
        bad_replies = 0
        for attempt in range(ATTEMPTS):
            _count_call(organization_id, limit)
            try:
                async with semaphore:
                    text, usage = await _send(
                        task, provider, provider_model, messages, temperature, max_tokens,
                        schema is not None, ollama_host, timeout or settings.LLM_TIMEOUT_SECONDS,
                    )
                if not text.strip():
                    raise ValueError("empty reply")
                data = parse_json(text, schema) if schema is not None else None
            except httpx.HTTPStatusError as exc:
                code = exc.response.status_code
                errors.append(f"{provider} {provider_model} status code: {code}")
                if code != 429 and code < 500:
                    break
            except httpx.HTTPError as exc:
                errors.append(f"{provider} {provider_model} {type(exc).__name__}")
            except (ValueError, KeyError, IndexError, TypeError) as exc:
                invalid = f"{provider} {provider_model}: {exc}"
                bad_replies += 1
                if bad_replies == 2:
                    break
                continue
            else:
                result = LLMResult(text, data, provider, provider_model, prompt_version, usage)
                if temperature == 0:
                    _cache[cache_key] = result
                    while len(_cache) > CACHE_SIZE:
                        _cache.popitem(last=False)
                return result
            if attempt < ATTEMPTS - 1:
                await asyncio.sleep(settings.LLM_RETRY_BASE_SECONDS * 2**attempt)
        logger.warning("llm %s failed on %s %s", task, provider, provider_model)

    if invalid:
        raise LLMInvalidOutput(invalid)
    raise LLMUnavailable("; ".join(errors[-3:]) or "no llm provider configured")


async def chat_completion(
    messages: list[dict],
    task: str,
    model: str | None = None,
    response_format: str | dict | None = None,
    timeout_seconds: float | None = None,
    host: str | None = None,
) -> dict:
    """text reply in the {content, model} shape the routers use."""
    result = await complete(
        task,
        messages,
        schema={} if response_format else None,
        model=model,
        ollama_host=host,
        timeout=timeout_seconds,
    )
    return {"content": result.text, "model": result.model}
