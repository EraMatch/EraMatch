"""local stand-in for the model providers: openai and ollama routes, no network.

point NVIDIA_BASE_URL at <url>/v1 and OLLAMA_BASE_URL at <url>.
the task is read from the X-Task header, else from a "[task:name]" tag or the model name.
failure modes: timeout, rate_limit, invalid_json, cut_off, wrong_quote. choose one with
set_mode() / POST /_mode, or per request with the X-Fake-Mode header.
run: python tests/fakes/llm.py --port 9011 [--book grading_book.json]
"""

import argparse
import hashlib
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from server import Fake  # noqa: E402

REPLIES = json.loads((Path(__file__).parent / "replies.json").read_text())
MODES = ("ok", "timeout", "rate_limit", "invalid_json", "cut_off", "wrong_quote")


def _task(headers, body, prompt):
    tag = re.search(r"\[task:(\w+)\]", prompt)
    for name in (headers.get("X-Task"), tag and tag.group(1), str(body.get("model", "")).split(":")[-1]):
        if name in REPLIES:
            return name
    return None


class FakeLLM(Fake):
    def __init__(self, book=(), hang_seconds: float = 30):
        self.book = list(book)
        self.hang_seconds = hang_seconds
        self.calls = []
        self.modes = []  # [mode, task or None, remaining or None]
        self.custom = []  # (task, substring, content)

    def set_mode(self, mode: str, task: str | None = None, times: int | None = None):
        if mode not in MODES:
            raise ValueError(mode)
        self.modes = [m for m in self.modes if m[1] != task]
        if mode != "ok":
            self.modes.append([mode, task, times])

    def set_reply(self, task: str, content, match: str = ""):
        self.custom.insert(0, (task, match, content))

    def _mode(self, task, headers):
        if headers.get("X-Fake-Mode"):
            return headers["X-Fake-Mode"]
        for entry in self.modes:
            if entry[1] in (None, task) and entry[2] != 0:
                if entry[2]:
                    entry[2] -= 1
                return entry[0]
        return "ok"

    def _content(self, task, prompt, mode):
        content = next((c for t, m, c in self.custom if t == task and m in prompt), None)
        if content is None and task in ("grading_a", "grading_b"):
            # longest match first so a short answer inside a longer one does not win
            for entry in sorted(self.book, key=lambda e: -len(e["text"])):
                if entry["text"] in prompt or json.dumps(entry["text"])[1:-1] in prompt:
                    content = {"checks": entry["checks"]}
                    break
        if content is None:
            content = REPLIES.get(task, REPLIES["default"])
        if mode == "wrong_quote" and isinstance(content, dict) and "checks" in content:
            content = {**content, "checks": [{**c, "verdict": "met", "quote": "words the candidate never wrote"}
                                             for c in content["checks"]]}
        text = content if isinstance(content, str) else json.dumps(content, ensure_ascii=False)
        if mode == "invalid_json":
            text = "Sure! Here is my assessment: the answer is pretty good {"
        if mode == "cut_off":
            text = text[: max(1, len(text) // 2)]
        return text

    def handle(self, method, path, query, body, headers):
        if path == "/_mode" and method == "POST":
            self.set_mode(body.get("mode", "ok"), body.get("task"), body.get("times"))
            return 200, {"ok": True}, {}
        if path == "/v1/models":
            return 200, {"object": "list", "data": [{"id": "fake-model", "object": "model"}]}, {}
        if path == "/api/tags":
            return 200, {"models": [{"name": "fake-model"}]}, {}
        if method != "POST":
            return 404, {"error": "unknown route"}, {}
        if path in ("/v1/embeddings", "/api/embed", "/api/embeddings"):
            return self._embed(path, body)
        if path not in ("/v1/chat/completions", "/api/chat", "/api/generate"):
            return 404, {"error": "unknown route"}, {}

        messages = body.get("messages") or [{"content": body.get("prompt", "")}]
        prompt = "\n".join(m["content"] if isinstance(m.get("content"), str) else json.dumps(m.get("content"))
                           for m in messages)
        task = _task(headers, body, prompt)
        mode = self._mode(task, headers)
        self.calls.append({"path": path, "task": task, "model": body.get("model"), "mode": mode, "prompt": prompt})
        if mode == "timeout":
            time.sleep(self.hang_seconds)
            return None, None, None
        if mode == "rate_limit":
            return 429, {"error": {"message": "rate limit exceeded", "type": "rate_limit_error"}}, {"Retry-After": "1"}

        text = self._content(task, prompt, mode)
        cut = mode == "cut_off"
        model = body.get("model", "fake-model")
        used = {"prompt_tokens": len(prompt) // 4, "completion_tokens": len(text) // 4}
        used["total_tokens"] = sum(used.values())
        stream = body.get("stream", path != "/v1/chat/completions")  # ollama streams unless told not to
        if path == "/v1/chat/completions":
            finish = "length" if cut else "stop"
            base = {"id": "chatcmpl-fake", "created": 0, "model": model}
            if stream:
                chunk = {**base, "object": "chat.completion.chunk",
                         "choices": [{"index": 0, "delta": {"role": "assistant", "content": text}, "finish_reason": finish}]}
                return 200, f"data: {json.dumps(chunk)}\n\ndata: [DONE]\n\n".encode(), {}
            return 200, {**base, "object": "chat.completion", "usage": used,
                         "choices": [{"index": 0, "finish_reason": finish,
                                      "message": {"role": "assistant", "content": text}}]}, {}
        reply = {"model": model, "created_at": "2026-01-01T00:00:00Z", "done": True,
                 "done_reason": "length" if cut else "stop",
                 "prompt_eval_count": used["prompt_tokens"], "eval_count": used["completion_tokens"]}
        if path == "/api/chat":
            reply["message"] = {"role": "assistant", "content": text}
        else:
            reply["response"] = text
        # one json line is a valid stream too
        return 200, (json.dumps(reply) + "\n").encode(), {}

    def _embed(self, path, body):
        inputs = body.get("input", body.get("prompt", ""))
        inputs = inputs if isinstance(inputs, list) else [inputs]
        vectors = [[b / 255 for b in hashlib.sha256(str(t).encode()).digest()] for t in inputs]
        if path == "/v1/embeddings":
            return 200, {"object": "list", "data": [{"index": i, "embedding": v} for i, v in enumerate(vectors)]}, {}
        if path == "/api/embed":
            return 200, {"embeddings": vectors}, {}
        return 200, {"embedding": vectors[0]}, {}


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    args.add_argument("--port", type=int, default=9011)
    args.add_argument("--book", type=Path)
    opts = args.parse_args()
    fake = FakeLLM(json.loads(opts.book.read_text()) if opts.book else ()).start(opts.port)
    print(fake.url, flush=True)
    while True:
        time.sleep(3600)
