"""Language models behind an API key, as an alternative to a local one in Ollama.

Everything the model needs to answer leaves the computer: the conversation, the remembered
facts, and whatever the tools return. So this is off unless `provider` is set.
Each client has the same methods as llm.Ollama.
"""

import base64
import importlib.util
import ipaddress
import json
import os
import secrets
from collections.abc import AsyncIterator, Mapping
from urllib.parse import urlsplit

import httpx

from .llm import SEE, LLMError

# Address of the OpenAI-style API, and the variable that usually holds the key.
SERVICES = {
    "openai": ("https://api.openai.com/v1", "OPENAI_API_KEY"),
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai", "GEMINI_API_KEY"),
    "groq": ("https://api.groq.com/openai/v1", "GROQ_API_KEY"),
    "openrouter": ("https://openrouter.ai/api/v1", "OPENROUTER_API_KEY"),
}
PROVIDERS = ("ollama", "anthropic", *SERVICES)
KEY_VARIABLES = frozenset({"JARVIS_API_KEY", "JARVIS_SEARCH_KEY", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN",
                           *(variable for _, variable in SERVICES.values())})


def without_keys(env: Mapping[str, str]) -> dict[str, str]:
    """The environment for a shell command: its output is read by the model."""
    return {k: v for k, v in env.items() if k not in KEY_VARIABLES}


def check_settings(config, model_chosen: bool) -> None:
    """Report mistakes at the start, without repeating the key."""
    if config.provider not in PROVIDERS:
        raise ValueError(f"Invalid value for provider: {config.provider!r}. Use {', '.join(PROVIDERS)}")
    if config.api_url and config.provider != "openai":
        raise ValueError('api_url works only with provider = "openai"')
    if config.provider == "ollama":
        if config.vision_model == "provider":
            raise ValueError('vision_model = "provider" needs a provider other than ollama')
        return
    if not model_chosen:
        raise ValueError(f'provider = "{config.provider}" needs a model. Set model to a name from that service')
    if config.api_url and not _private_enough(config.api_url):
        raise ValueError("api_url must start with https://, unless the server is on your own computer or network")
    if config.provider == "anthropic" and not importlib.util.find_spec("anthropic"):
        raise ValueError("Claude needs one more package. Run: pip install 'jarvis-local[claude]'")
    if config.provider != "anthropic" and not config.api_url and not find_key(config):
        raise ValueError(f'provider = "{config.provider}" needs api_key, or {SERVICES[config.provider][1]}')


def on_this_computer(url: str) -> bool:
    host = urlsplit(url).hostname or ""
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return host == "localhost" or host.endswith(".localhost")


def _private_enough(url: str) -> bool:
    parts = urlsplit(url)
    host = parts.hostname or ""
    if parts.scheme == "https":
        return bool(host)
    if parts.scheme != "http":
        return False
    try:
        return ipaddress.ip_address(host).is_private
    except ValueError:
        return on_this_computer(url) or host.endswith(".local")


def find_key(config, env: Mapping[str, str] = os.environ) -> str:
    """The key to send. The usual variable belongs to the official address, so it never goes elsewhere."""
    if config.api_key or config.api_url or config.provider not in SERVICES:
        return config.api_key
    return env.get(SERVICES[config.provider][1], "")


def create(config):
    if config.provider == "anthropic":
        return Claude(config.model, config.api_key, config.think)
    url = config.api_url or SERVICES[config.provider][0]
    return OpenAIStyle(config.provider, url, find_key(config), config.model)


def explain(name: str, model: str, status: int, detail: str = "") -> LLMError:
    """What went wrong, in words that say what to do."""
    if status in (401, 403):
        return LLMError(f"{name} did not accept the API key")
    if status == 402:
        return LLMError(f"{name}: no credit left")
    if status == 404:
        return LLMError(f"{name} does not know the model '{model}'")
    if status == 429:
        return LLMError(f"{name}: rate limit reached or no credit left. Try again later")
    return LLMError(f"{name} answered with error {status}{': ' + detail[:300] if detail else ''}")


def _detail(body: bytes) -> str:
    """The message in an error reply. Services wrap it in different ways."""
    try:
        data = json.loads(body)
        data = data[0] if isinstance(data, list) else data
        error = data.get("error", data)
        return str(error.get("message", "") if isinstance(error, dict) else error)
    except (ValueError, AttributeError, IndexError):
        return ""


class OpenAIStyle:
    """Chat Completions: OpenAI itself, and the many services and local servers that copy it."""

    def __init__(self, name: str, url: str, key: str, model: str):
        # Large cloud models call tools reliably. One on this computer is probably small, see Agent.respond.
        self.careful = on_this_computer(url)
        self.name, self.url, self.model = name, url.rstrip("/"), model
        headers = {"Authorization": f"Bearer {key}"} if key else {}
        self.http = httpx.AsyncClient(timeout=httpx.Timeout(120, connect=10), headers=headers)

    async def check(self) -> None:
        """Costs nothing. Raises LLMError when the key or the model is wrong."""
        try:
            if "openrouter.ai" in self.url:  # its list of models is public, so it proves nothing about the key
                r = await self.http.get(f"{self.url}/key")
                if r.status_code != 200:
                    raise explain(self.name, self.model, r.status_code, _detail(r.content))
            r = await self.http.get(f"{self.url}/models")
        except httpx.HTTPError as e:
            raise LLMError(f"Cannot reach {self.name}: {type(e).__name__}") from e
        if r.status_code != 200:
            raise explain(self.name, self.model, r.status_code, _detail(r.content))
        try:
            names = {m["id"].removeprefix("models/") for m in r.json()["data"]}
        except (ValueError, KeyError, TypeError):
            return  # some servers list nothing useful
        # OpenRouter accepts endings such as ":nitro" that it does not list.
        if names and not {self.model, self.model.split(":")[0]} & names:
            raise explain(self.name, self.model, 404)

    warm_up = check

    @staticmethod
    def _messages(messages: list[dict]) -> list[dict]:
        out = []
        for m in messages:
            if m["role"] == "tool":
                out.append({"role": "tool", "tool_call_id": m["tool_call_id"], "content": m["content"]})
            elif calls := m.get("tool_calls"):
                out.append({"role": "assistant", "content": m["content"] or None, "tool_calls": [
                    # Besides id and function, Gemini needs its extra_content back.
                    {**c, "type": "function", "function": {
                        "name": c["function"]["name"], "arguments": json.dumps(c["function"]["arguments"])}}
                    for c in calls]})
            else:
                out.append({"role": m["role"], "content": m["content"]})
        return out

    async def chat(self, messages: list[dict], tools: list[dict], think: bool = False) -> AsyncIterator[dict]:
        """Yield message chunks: {"content": str} and, once complete, {"tool_calls": [...]}"""
        body = {"model": self.model, "messages": self._messages(messages), "stream": True}
        if tools:
            body["tools"] = tools
        calls: list[dict] = []
        finish = None
        try:
            async with self.http.stream("POST", f"{self.url}/chat/completions", json=body) as r:
                if r.status_code != 200:
                    raise explain(self.name, self.model, r.status_code, _detail(await r.aread()))
                async for line in r.aiter_lines():
                    if not line.startswith("data:") or (data := line[5:].strip()) == "[DONE]":
                        continue
                    chunk = json.loads(data)
                    if chunk.get("error"):
                        raise LLMError(f"{self.name}: {_detail(data.encode())[:300]}")
                    for choice in chunk.get("choices") or []:
                        delta = choice.get("delta") or {}
                        if delta.get("content"):
                            yield {"content": delta["content"]}
                        for part in delta.get("tool_calls") or []:
                            _merge(calls, part)
                        finish = choice.get("finish_reason") or finish
        except httpx.HTTPError as e:
            raise LLMError(f"Cannot reach {self.name}: {type(e).__name__}") from e
        except ValueError as e:
            raise LLMError(f"{self.name} sent a reply that cannot be read") from e
        if finish == "content_filter":
            raise LLMError(f"{self.name} declined to answer")
        if calls:
            yield {"tool_calls": [self._finished(c, finish) for c in calls]}

    def _finished(self, call: dict, finish: str | None) -> dict:
        try:
            args = json.loads(call["arguments"] or "{}")
        except ValueError:
            args = None
        # A call cut off in the middle must not run with half its arguments.
        if finish in (None, "length") or not isinstance(args, dict):
            raise LLMError(f"{self.name} sent an incomplete tool call")
        extra = {"extra_content": call["extra"]} if call["extra"] else {}
        return {"id": call["id"] or f"call_{secrets.token_hex(8)}",
                "function": {"name": call["name"], "arguments": args}, **extra}

    async def look(self, question: str, image: bytes, model: str = "") -> str:
        picture = f"data:image/jpeg;base64,{base64.b64encode(image).decode()}"
        try:
            r = await self.http.post(f"{self.url}/chat/completions", json={"model": self.model, "messages": [
                {"role": "system", "content": SEE},
                {"role": "user", "content": [{"type": "text", "text": question},
                                             {"type": "image_url", "image_url": {"url": picture}}]}]})
        except httpx.HTTPError as e:
            raise LLMError(f"Cannot reach {self.name}: {type(e).__name__}") from e
        if r.status_code != 200:
            raise explain(self.name, self.model, r.status_code, _detail(r.content))
        try:
            return (r.json()["choices"][0]["message"]["content"] or "").strip()
        except (ValueError, KeyError, IndexError, TypeError) as e:
            raise LLMError(f"{self.name} sent a reply that cannot be read") from e


def _merge(calls: list[dict], part: dict) -> None:
    """Add one streamed piece of a tool call to the call it belongs to."""
    index, key = part.get("index"), part.get("id")
    call = next((c for c in reversed(calls) if c["index"] == index), None)
    # Some services number every call 0, and tell them apart only by id.
    if call is None or (key and call["id"] and key != call["id"]):
        call = {"index": index, "id": "", "name": "", "arguments": "", "extra": None}
        calls.append(call)
    fn = part.get("function") or {}
    call["id"] = key or call["id"]
    call["name"] = call["name"] or fn.get("name") or ""
    call["arguments"] += fn.get("arguments") or ""
    call["extra"] = part.get("extra_content") or call["extra"]


class Claude:
    """Anthropic's Messages API, through its own SDK."""

    careful = False  # see OpenAIStyle

    def __init__(self, model: str, key: str, think: bool, **options):
        import anthropic

        self.api, self.model, self.think = anthropic, model, think
        # Without a key, the SDK looks for ANTHROPIC_API_KEY or an `ant auth login` sign-in.
        self.client = anthropic.AsyncAnthropic(api_key=key or None, timeout=120, **options)

    def _error(self, e: Exception) -> LLMError:
        if isinstance(e, self.api.APIStatusError):
            return explain("anthropic", self.model, e.status_code, _detail(e.response.content))
        if isinstance(e, self.api.APIConnectionError):
            return LLMError(f"Cannot reach anthropic: {type(e).__name__}")
        return LLMError("anthropic: no usable API key. Set api_key or ANTHROPIC_API_KEY")

    @property
    def _errors(self) -> tuple:
        # The SDK reports missing credentials as a plain TypeError or its own AnthropicError.
        return self.api.AnthropicError, TypeError

    async def check(self) -> None:
        try:
            await self.client.models.retrieve(self.model)
        except self._errors as e:
            raise self._error(e) from e

    warm_up = check

    def _request(self, think: bool = False) -> dict:
        request = {"model": self.model, "max_tokens": 16000}
        if "haiku-4" not in self.model:  # the one current model without this setting
            # Low: someone is waiting to hear the answer.
            request["output_config"] = {"effort": "medium" if think or self.think else "low"}
        if self.model.startswith(("claude-opus-5", "claude-sonnet-5-", "claude-fable-5")):
            # When a safety check declines a harmless request, another model answers it.
            request |= {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
        return request

    @staticmethod
    def _messages(messages: list[dict]) -> list[dict]:
        """Thinking is not sent back: it is only valid after exactly the same prompt and tools,
        and both change here, for example when a fact is remembered."""
        out: list[dict] = []
        for m in messages:
            if m["role"] == "tool":
                result = {"type": "tool_result", "tool_use_id": m["tool_call_id"], "content": m["content"],
                          "is_error": m["content"].startswith("Error")}
                if out[-1]["role"] == "user":  # results of calls made together belong together
                    out[-1]["content"].append(result)
                else:
                    out.append({"role": "user", "content": [result]})
                continue
            content = [{"type": "text", "text": m["content"]}] if m["content"].strip() else []
            content += [{"type": "tool_use", "id": c["id"], "name": c["function"]["name"],
                         "input": c["function"]["arguments"]} for c in m.get("tool_calls") or []]
            out.append({"role": m["role"], "content": content or [{"type": "text", "text": "(no answer)"}]})
        return out

    async def chat(self, messages: list[dict], tools: list[dict], think: bool = False) -> AsyncIterator[dict]:
        request = self._request(think) | {
            "system": messages[0]["content"], "messages": self._messages(messages[1:]),
            "cache_control": {"type": "ephemeral"},  # the long start of the conversation costs less the next time
        }
        if tools:
            request["tools"] = [{"name": t["function"]["name"], "description": t["function"]["description"],
                                 "input_schema": t["function"]["parameters"]} for t in tools]
        try:
            async with self.client.beta.messages.stream(**request) as stream:
                async for text in stream.text_stream:
                    yield {"content": text}
                reply = await stream.get_final_message()
        except self._errors as e:
            raise self._error(e) from e
        if reply.stop_reason == "refusal":
            raise LLMError("Claude declined to answer")
        calls: list[dict] = []
        for block in reply.content:
            if block.type == "fallback":
                calls = []  # from the model that declined; another one took over here
            elif block.type == "tool_use":
                calls.append({"id": block.id, "function": {"name": block.name, "arguments": block.input}})
        if calls and reply.stop_reason != "tool_use":
            raise LLMError("anthropic sent an incomplete tool call")
        if calls:
            yield {"tool_calls": calls}

    async def look(self, question: str, image: bytes, model: str = "") -> str:
        source = {"type": "base64", "media_type": "image/jpeg", "data": base64.b64encode(image).decode()}
        try:
            reply = await self.client.beta.messages.create(**self._request(), system=SEE, messages=[
                {"role": "user", "content": [{"type": "image", "source": source}, {"type": "text", "text": question}]}])
        except self._errors as e:
            raise self._error(e) from e
        if reply.stop_reason == "refusal":
            raise LLMError("Claude declined to look at the picture")
        return "".join(b.text for b in reply.content if b.type == "text").strip()
