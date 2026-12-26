"""Minimal streaming client for Ollama's chat API."""

import json
from collections.abc import AsyncIterator

import httpx


class LLMError(RuntimeError):
    pass


class Ollama:
    def __init__(self, url: str, model: str, think: bool, num_ctx: int):
        self.url, self.model, self.think, self.num_ctx = url.rstrip("/"), model, think, num_ctx
        # A local model may need a while to load before the first token.
        self.http = httpx.AsyncClient(timeout=httpx.Timeout(300, connect=5), trust_env=False)

    async def models(self) -> list[str]:
        r = await self.http.get(f"{self.url}/api/tags")
        r.raise_for_status()
        return [m["name"] for m in r.json()["models"]]

    async def warm_up(self) -> None:
        # Same num_ctx as chat(): a different value would make Ollama reload.
        r = await self.http.post(f"{self.url}/api/generate", json={
            "model": self.model, "keep_alive": "30m", "options": {"num_ctx": self.num_ctx}})
        r.raise_for_status()

    async def chat(self, messages: list[dict], tools: list[dict], think: bool = False) -> AsyncIterator[dict]:
        """Yield message chunks: {"content": str, "tool_calls": [...]}"""
        body = {
            "model": self.model, "messages": messages, "tools": tools, "stream": True,
            "think": think or self.think, "keep_alive": "30m",
            # Some Qwen builds default to a presence penalty, which discourages
            # repeating the tokens of an earlier tool call.
            # num_predict stops the occasional endless repetition loop.
            "options": {
                "num_ctx": self.num_ctx, "temperature": 0.6, "presence_penalty": 0, "repeat_penalty": 1.05,
                "num_predict": 1500 if think or self.think else 1000,
            },
        }
        try:
            async with self.http.stream("POST", f"{self.url}/api/chat", json=body) as r:
                if r.status_code == 404:
                    raise LLMError(f"Model '{self.model}' is not installed. Run: jarvis setup")
                if r.status_code != 200:
                    raise LLMError(f"Ollama: {(await r.aread()).decode(errors='replace')[:300]}")
                async for line in r.aiter_lines():
                    if not line:
                        continue
                    chunk = json.loads(line)
                    if "error" in chunk:
                        raise LLMError(f"Ollama: {chunk['error']}")
                    yield chunk.get("message", {})
        except httpx.ConnectError as e:
            raise LLMError(f"Cannot reach Ollama at {self.url}. Start it with: ollama serve") from e
        except httpx.HTTPError as e:
            raise LLMError(f"Ollama connection failed: {type(e).__name__}") from e
