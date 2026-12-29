"""Local inference adapters and the shared streaming protocol."""

import asyncio
import json
import os
import time
from contextlib import aclosing
from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

import httpx
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator

CATALOG = [
    {"name": "qwen2.5:0.5b", "size": "398 MB", "about": "سبک برای آزمایش روی پردازنده"},
    {"name": "qwen3:1.7b", "size": "1.4 GB", "about": "چت چندزبانه و استدلال"},
    {"name": "qwen2.5-coder:1.5b", "size": "986 MB", "about": "توضیح و تکمیل کد"},
    {"name": "mistral:7b", "size": "4.4 GB", "about": "نگارش و تحلیل متن"},
]


@dataclass(frozen=True)
class Settings:
    data: Path
    engine: str = "ollama"
    url: str = "http://127.0.0.1:11434"
    daily: int = 0
    parallel: int = 1
    allow_download: bool = True

    @classmethod
    def load(cls):
        engine = os.getenv("MAMAD_ENGINE", "ollama")
        default = "http://127.0.0.1:11434" if engine == "ollama" else "http://127.0.0.1:8090"
        return cls(
            Path(os.environ.get("MAMAD_DATA", "data")),
            engine,
            os.environ.get("MAMAD_URL", default).rstrip("/"),
            int(os.getenv("MAMAD_DAILY", "0")),
            int(os.getenv("MAMAD_PARALLEL", "1")),
            os.getenv("MAMAD_DOWNLOAD", "1") == "1",
        )

    def __post_init__(self):
        if self.engine not in ("ollama", "llama.cpp"):
            raise ValueError("MAMAD_ENGINE must be ollama or llama.cpp")
        url = urlparse(self.url)
        if (
            url.scheme != "http"
            or url.hostname not in {"127.0.0.1", "localhost", "::1", "ollama", "llama"}
            or url.username
            or url.path
            or url.query
            or url.fragment
        ):
            raise ValueError("Use a local engine origin, e.g. http://127.0.0.1:11434")
        if self.daily < 0 or not 1 <= self.parallel <= 8:
            raise ValueError("Invalid daily limit or parallelism")


class Message(BaseModel):
    role: Literal["user", "system", "assistant"]
    content: str = Field(min_length=1, max_length=16000)


class Completion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model: str = Field(min_length=1, max_length=200)
    messages: list[Message] = Field(min_length=1, max_length=64)
    temperature: float = Field(default=0.65, ge=0, le=2)
    max_tokens: int = Field(default=768, ge=1, le=4096)
    stream: bool = False

    @model_validator(mode="after")
    def bound(self):
        if sum(len(m.content) for m in self.messages) > 32000:
            raise ValueError("Request exceeds 32,000 characters")
        return self


def sse(obj):
    return (
        "data: " + (obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False)) + "\n\n"
    )


class EngineError(Exception):
    pass


class Runtime:
    def __init__(self, config, transport=None):
        self.config = config
        self.client = httpx.AsyncClient(
            base_url=config.url,
            trust_env=False,
            transport=transport,
            timeout=httpx.Timeout(180, connect=4),
        )
        self.pool = asyncio.Semaphore(config.parallel)
        self.downloading = False

    async def inventory(self):
        ollama = self.config.engine == "ollama"
        try:
            r = await self.client.get("/api/tags" if ollama else "/v1/models", timeout=5)
            r.raise_for_status()
            body = r.json()
            items = []
            for item in body["models" if ollama else "data"]:
                name = item["name" if ollama else "id"]
                if not isinstance(name, str) or not name or len(name) > 200:
                    continue
                if ollama and (
                    item.get("remote_host")
                    or item.get("remote_model")
                    or name.endswith(("-cloud", ":cloud"))
                ):
                    continue
                items.append({"id": name, "size": item.get("size", 0)})
            return items
        except (httpx.HTTPError, TypeError, AttributeError, KeyError, ValueError) as e:
            raise EngineError("اتصال به موتور مدل برقرار نشد.") from e

    async def verify(self, model):
        if self.pool.locked():
            raise HTTPException(429, "مدل مشغول است. کمی بعد دوباره تلاش کن.")
        if model not in {m["id"] for m in await self.inventory()}:
            raise HTTPException(404, "مدل انتخاب‌شده در این دستگاه پیدا نشد.")

    async def pull(self, model):
        try:
            async with self.client.stream(
                "POST", "/api/pull", json={"model": model, "stream": True}, timeout=600
            ) as r:
                r.raise_for_status()
                async for line in r.aiter_lines():
                    if not line:
                        continue
                    item = json.loads(line)
                    if "error" in item:
                        break
                    if item.get("status") == "success":
                        yield sse({"done": True})
                        return
                    yield sse(
                        {"total": item.get("total", 0), "completed": item.get("completed", 0)}
                    )
        except (httpx.HTTPError, ValueError, TypeError, AttributeError):
            pass
        yield sse({"error": "دریافت مدل انجام نشد. اینترنت و فضای ذخیره‌سازی را بررسی کن."})

    async def completion(self, request):
        params = request.model_dump()
        params.update(stream=True, stream_options={"include_usage": True})
        try:
            async with self.client.stream("POST", "/v1/chat/completions", json=params) as r:
                if r.status_code >= 400:
                    if r.status_code in {400, 413}:
                        raise EngineError(
                            "ورودی برای مدل مناسب نیست. پیام یا متن فایل را کوتاه‌تر کن."
                        )
                    raise EngineError(
                        "موتور محلی نتوانست مدل را اجرا کند. حافظه و وضعیت مدل را بررسی کن."
                    )
                async for line in r.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    payload = line[5:].strip()
                    if payload == "[DONE]":
                        return
                    obj = json.loads(payload)
                    if "error" in obj:
                        raise EngineError("مدل هنگام تولید پاسخ خطا داد.")
                    if isinstance(obj.get("usage"), dict):
                        yield obj["usage"]
                    for choice in obj.get("choices", []):
                        content = choice.get("delta", {}).get("content")
                        if isinstance(content, str) and content:
                            yield content
                        if choice.get("finish_reason"):
                            yield {"finish": choice["finish_reason"]}
        except (httpx.HTTPError, AttributeError, ValueError, TypeError, KeyError) as e:
            raise EngineError("پاسخ موتور محلی قطع شد یا در قالب مورد انتظار نبود.") from e
        raise EngineError("جریان پاسخ پیش از تکمیل قطع شد.")


class Generation:
    """One metered invocation. Persist only complete chat turns."""

    def __init__(self, store, engine, uid, request, chat=None):
        self.store = store
        self.engine = engine
        self.uid = uid
        self.request = request
        self.chat = chat
        self.created = int(time.time())
        self.text = ""
        self.finish = "stop"
        self.usage = {}
        self.active = False

    async def start(self):
        await self.engine.verify(self.request.model)
        if self.engine.pool.locked():
            raise HTTPException(429, "مدل مشغول است. دوباره تلاش کن.")
        self.event = self.store.reserve(
            self.uid, self.request.model, "chat" if self.chat else "api", self.engine.config.daily
        )
        await self.engine.pool.acquire()
        self.active = True
        self.started = time.monotonic()
        self.cid = "chatcmpl-" + self.event

    def packet(self, stream=True):
        return {
            "id": self.cid,
            "created": self.created,
            "model": self.request.model,
            "object": "chat.completion.chunk" if stream else "chat.completion",
        }

    def complete(self, status="stopped"):
        if not self.active:
            return
        self.active = False
        self.engine.pool.release()
        estimated = not all(
            type(self.usage.get(k)) is int for k in ["prompt_tokens", "completion_tokens"]
        )
        if estimated:
            inp = sum(len(m.content) for m in self.request.messages)
            self.usage = {
                "prompt_tokens": (inp + 2) // 3,
                "completion_tokens": (len(self.text) + 2) // 3,
            }
        prompt = self.usage["prompt_tokens"]
        generated = self.usage["completion_tokens"]
        self.usage = {
            "prompt_tokens": prompt,
            "completion_tokens": generated,
            "total_tokens": prompt + generated,
        }
        elapsed = round((time.monotonic() - self.started) * 1000)
        with self.store.db() as c:
            c.execute(
                """UPDATE usage SET status=?,prompt=?,generated=?,estimated=?,elapsed=?
                       WHERE id=?""",
                (status, prompt, generated, int(estimated), elapsed, self.event),
            )
            if self.chat and status == "ok":
                meta = self.chat
                if meta["new"]:
                    c.execute(
                        "INSERT INTO chats VALUES(?,?,?,?,?)",
                        (
                            meta["id"],
                            self.uid,
                            meta["question"][:60],
                            self.request.model,
                            int(time.time()),
                        ),
                    )
                elif not c.execute(
                    "UPDATE chats SET updated=?,model=? WHERE id=? AND owner=?",
                    (int(time.time()), self.request.model, meta["id"], self.uid),
                ).rowcount:
                    return
                c.executemany(
                    "INSERT INTO messages(chat,role,content,sources,model) VALUES (?,?,?,?,?)",
                    [
                        (meta["id"], "user", meta["question"], "[]", self.request.model),
                        (
                            meta["id"],
                            "assistant",
                            self.text,
                            json.dumps(meta["sources"]),
                            self.request.model,
                        ),
                    ],
                )

    async def events(self):
        status = "stopped"
        try:
            async for delta in self.engine.completion(self.request):
                if isinstance(delta, dict):
                    if "finish" in delta:
                        self.finish = delta["finish"]
                    else:
                        self.usage = delta
                    continue
                self.text += delta
                yield delta
            if not self.text.strip():
                raise EngineError(
                    "پاسخ متنی دریافت نشد. سقف توکن را افزایش بده یا مدل دیگری انتخاب کن."
                )
            status = "ok"
        except EngineError:
            status = "failed"
            raise
        finally:
            self.complete(status)

    async def stream(self):
        try:
            async with aclosing(self.events()) as events:
                async for token in events:
                    if self.chat:
                        yield sse({"text": token})
                    else:
                        yield sse(
                            {
                                **self.packet(),
                                "choices": [
                                    {"index": 0, "delta": {"content": token}, "finish_reason": None}
                                ],
                            }
                        )
            if self.chat:
                yield sse(
                    {
                        "id": self.chat["id"],
                        "sources": self.chat["sources"],
                        "usage": self.usage,
                        "finish": self.finish,
                    }
                )
            else:
                yield sse(
                    {
                        **self.packet(),
                        "choices": [{"index": 0, "delta": {}, "finish_reason": self.finish}],
                        "usage": self.usage,
                    }
                )
        except EngineError as e:
            yield sse({"error": str(e)})
        yield sse("[DONE]")
