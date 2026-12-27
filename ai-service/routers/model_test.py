"""
One small call to check that a chosen model answers, before it is used.

Server addresses and keys come from the environment only.
"""
import re
import time
from typing import Literal

import httpx
from fastapi import APIRouter
from pydantic import BaseModel, Field

from config import settings
from services import llm_client

router = APIRouter()

PROMPT = [{"role": "user", "content": "Reply with the word ok."}]


class ModelTest(BaseModel):
    provider: Literal["nvidia", "ollama"]
    model: str = Field(pattern=r"^[A-Za-z0-9](?:/?[A-Za-z0-9._:-]){0,99}$")


def _request(data: ModelTest) -> tuple[str, str, dict]:
    if data.provider == "nvidia":
        url = f"{settings.NVIDIA_BASE_URL.rstrip('/')}/chat/completions"
        return url, settings.NVIDIA_API_KEY, {"model": data.model, "messages": PROMPT, "max_tokens": 16}
    url = f"{settings.OLLAMA_HOST.rstrip('/')}/api/chat"
    return url, settings.OLLAMA_API_KEY, {"model": data.model, "messages": PROMPT, "stream": False}


@router.get("/keys")
async def keys_set():
    return {"nvidia": bool(settings.NVIDIA_API_KEY), "ollama": bool(settings.OLLAMA_API_KEY)}


@router.get("/defaults")
async def defaults():
    return llm_client.default_models()


SERVED_TTL = 10 * 60
_served: dict = {}


@router.get("/served")
async def served_models():
    """Model names NVIDIA serves right now. None when the list cannot be read."""
    url = f"{settings.NVIDIA_BASE_URL.rstrip('/')}/models"
    cached = _served.get(url)
    if cached and time.monotonic() - cached[0] < SERVED_TTL:
        return {"nvidia": cached[1]}
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.get(url)  # public list, no key
        response.raise_for_status()
        names = sorted(str(item["id"]) for item in response.json()["data"])
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        return {"nvidia": None}
    if not names:
        return {"nvidia": None}
    _served[url] = (time.monotonic(), names)
    return {"nvidia": names}


@router.post("")
async def test_model(data: ModelTest):
    url, key, body = _request(data)
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    try:
        async with httpx.AsyncClient(timeout=45.0) as client:
            response = await client.post(url, json=body, headers=headers)
        if response.status_code != 200:
            return {"ok": False, "message": f"provider answered {response.status_code}"}
        reply = response.json()
        message = reply["choices"][0]["message"] if data.provider == "nvidia" else reply["message"]
        # reasoning models may spend the whole budget before the answer
        text = message.get("content") or message.get("reasoning_content") or message.get("thinking")
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
        return {"ok": False, "message": "no usable reply from the provider"}
    if not re.search(r"\S", text or ""):
        return {"ok": False, "message": "the model returned an empty reply"}
    return {"ok": True, "message": "the model answered"}
