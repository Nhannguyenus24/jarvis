"""Cloud models, with the services replaced by stand-ins. No request leaves the computer."""

import asyncio
import json
import os
from types import SimpleNamespace

import httpx
import httpx2
import pytest

from jarvis import __main__ as main
from jarvis import providers
from jarvis.agent import Agent
from jarvis.config import Config, keys_exposed, load
from jarvis.llm import LLMError, Ollama
from jarvis.providers import Claude, OpenAIStyle, find_key, without_keys
from jarvis.server import Services
from jarvis.tools import Memory, Toolbox
from jarvis.tts import Speaker

TOOLS = [{"type": "function", "function": {
    "name": "roll", "description": "Roll dice.",
    "parameters": {"type": "object", "properties": {"n": {"type": "integer"}}, "required": ["n"]}}}]
TALK = [
    {"role": "system", "content": "Be Jarvis."}, {"role": "user", "content": "roll two"},
    {"role": "assistant", "content": "", "tool_calls": [
        {"id": "a", "function": {"name": "roll", "arguments": {"n": 1}}, "extra_content": {"google": {"s": 1}}},
        {"id": "b", "function": {"name": "roll", "arguments": {"n": 2}}}]},
    {"role": "tool", "tool_name": "roll", "tool_call_id": "a", "content": "4"},
    {"role": "tool", "tool_name": "roll", "tool_call_id": "b", "content": "Error: no dice"},
]


def collect(llm, messages=TALK, tools=TOOLS):
    async def go():
        return [c async for c in llm.chat(messages, tools)]
    return asyncio.run(go())


def sse(*chunks):
    return "".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n"


def delta(finish=None, **content):
    return {"choices": [{"delta": content, "finish_reason": finish}]}


def openai(reply, name="openai", url="https://api.example/v1", model="m"):
    seen = []

    def handle(request):
        seen.append(request)
        return reply(request) if callable(reply) else reply

    llm = OpenAIStyle(name, url, "k3y", model)
    llm.http = httpx.AsyncClient(transport=httpx.MockTransport(handle), headers=llm.http.headers)
    return llm, seen


def test_text_and_split_tool_calls_are_put_together():
    llm, seen = openai(httpx.Response(200, text=": ping\n\n" + sse(
        delta(content="On "), delta(content="it."),
        delta(tool_calls=[{"index": 0, "id": "x", "function": {"name": "roll", "arguments": ""}}]),
        delta(tool_calls=[{"index": 0, "function": {"arguments": '{"n":'}}]),
        delta(tool_calls=[{"index": 0, "function": {"arguments": " 3}"}}]),
        # Gemini: a whole call at once, numbered 0 again, with a signature to send back.
        delta(tool_calls=[{"index": 0, "id": "y", "function": {"name": "roll", "arguments": '{"n": 4}'},
                           "extra_content": {"google": {"thought_signature": "s"}}}]),
        delta("tool_calls"), {"choices": [], "usage": {}})))
    *text, last = collect(llm)
    assert "".join(c["content"] for c in text) == "On it."
    assert last["tool_calls"] == [
        {"id": "x", "function": {"name": "roll", "arguments": {"n": 3}}},
        {"id": "y", "function": {"name": "roll", "arguments": {"n": 4}},
         "extra_content": {"google": {"thought_signature": "s"}}}]
    assert seen[0].headers["authorization"] == "Bearer k3y" and seen[0].url.path == "/v1/chat/completions"
    sent = json.loads(seen[0].content)["messages"]
    assert sent[2]["tool_calls"][0] == {
        "id": "a", "type": "function", "function": {"name": "roll", "arguments": '{"n": 1}'},
        "extra_content": {"google": {"s": 1}}}
    assert sent[3] == {"role": "tool", "tool_call_id": "a", "content": "4"}


@pytest.mark.parametrize("finish, arguments", [("length", '{"n": 1}'), (None, '{"n": 1}'), ("tool_calls", '{"n": ')])
def test_a_tool_call_cut_short_never_runs(finish, arguments):
    call = {"index": 0, "id": "x", "function": {"name": "roll", "arguments": arguments}}
    with pytest.raises(LLMError, match="incomplete"):
        collect(openai(httpx.Response(200, text=sse(delta(finish, tool_calls=[call]))))[0])


@pytest.mark.parametrize("status, words", [(401, "API key"), (402, "credit"), (404, "'m'"), (429, "rate limit"), (400, "odd")])
def test_errors_say_what_to_do_and_hide_the_key(status, words):
    llm, _ = openai(httpx.Response(status, json=[{"error": {"message": "odd"}}]))
    with pytest.raises(LLMError, match=words) as e:
        collect(llm)
    assert "k3y" not in str(e.value)


def test_check_finds_a_wrong_model_and_a_wrong_openrouter_key():
    models = httpx.Response(200, json={"data": [{"id": "models/m"}]})
    asyncio.run(openai(models)[0].check())
    asyncio.run(openai(models, model="m:free")[0].check())
    with pytest.raises(LLMError, match="other"):
        asyncio.run(openai(models, model="other")[0].check())
    llm, _ = openai(lambda r: httpx.Response(401) if r.url.path.endswith("/key") else models,
                    url="https://openrouter.ai/api/v1")
    with pytest.raises(LLMError, match="key"):
        asyncio.run(llm.check())


def test_looking_through_the_service():
    llm, seen = openai(httpx.Response(200, json={"choices": [{"message": {"content": " A cat. "}}]}))
    assert asyncio.run(llm.look("What?", b"jpeg")) == "A cat."
    assert b"data:image/jpeg;base64,anBlZw==" in seen[0].content


def claude(blocks, stop="end_turn", model="claude-opus-5-6", status=200):
    """The real SDK, talking to a stand-in for the API."""
    seen = []

    def handle(request):
        seen.append(request)
        if status != 200:
            return httpx2.Response(status, json={"type": "error", "error": {"type": "x", "message": "odd"}})
        events = [{"type": "message_start", "message": {
            "id": "m", "type": "message", "role": "assistant", "model": model, "content": [],
            "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}}}]
        for i, (start, *deltas) in enumerate(blocks):
            events += [{"type": "content_block_start", "index": i, "content_block": start},
                       *({"type": "content_block_delta", "index": i, "delta": d} for d in deltas),
                       {"type": "content_block_stop", "index": i}]
        events += [{"type": "message_delta", "delta": {"stop_reason": stop, "stop_sequence": None},
                    "usage": {"output_tokens": 5}}, {"type": "message_stop"}]
        return httpx2.Response(200, headers={"content-type": "text/event-stream"},
                               text="".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events))

    llm = Claude(model, "k3y", False, max_retries=0, base_url="https://api.example",
                 http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(handle)))
    return llm, seen


TEXT = ({"type": "text", "text": ""}, {"type": "text_delta", "text": "On it."})
USE = ({"type": "tool_use", "id": "t", "name": "roll", "input": {}},
       {"type": "input_json_delta", "partial_json": '{"n": 3}'})


def test_claude_streams_text_and_tool_calls():
    llm, seen = claude([({"type": "thinking", "thinking": "", "signature": ""},), TEXT, USE], "tool_use")
    assert collect(llm) == [{"content": "On it."},
                            {"tool_calls": [{"id": "t", "function": {"name": "roll", "arguments": {"n": 3}}}]}]
    body = json.loads(seen[0].content)
    assert body["system"] == "Be Jarvis." and body["output_config"] == {"effort": "low"}
    assert body["tools"][0]["input_schema"] == TOOLS[0]["function"]["parameters"]
    assert [m["role"] for m in body["messages"]] == ["user", "assistant", "user"]
    assert [b["type"] for b in body["messages"][1]["content"]] == ["tool_use", "tool_use"]
    assert [(b["tool_use_id"], b["is_error"]) for b in body["messages"][2]["content"]] == [("a", False), ("b", True)]
    assert body["fallbacks"] == "default"


def test_claude_models_get_only_settings_they_know():
    for model, effort, fallback in [("claude-haiku-4-5", False, False), ("claude-haiku-5-5", True, False),
                                    ("claude-sonnet-5", True, False), ("claude-sonnet-5-6", True, True)]:
        llm, seen = claude([TEXT], model=model)
        collect(llm)
        body = json.loads(seen[0].content)
        assert ("output_config" in body, "fallbacks" in body) == (effort, fallback), model


@pytest.mark.parametrize("stop, words", [("refusal", "declined"), ("max_tokens", "incomplete")])
def test_claude_never_runs_a_tool_from_a_broken_reply(stop, words):
    with pytest.raises(LLMError, match=words):
        collect(claude([USE], stop)[0])


def test_claude_errors():
    with pytest.raises(LLMError, match="did not accept the API key"):
        collect(claude([], status=401)[0])
    with pytest.raises(LLMError, match="claude-opus-5-6"):
        asyncio.run(claude([], status=404)[0].check())


@pytest.mark.parametrize("make", [
    lambda: openai(httpx.Response(200, text=sse(delta("stop", content="It is open."))))[0],
    lambda: claude([({"type": "text", "text": ""}, {"type": "text_delta", "text": "It is open."})])[0]])
def test_agent_asks_a_cloud_model_once_and_names_the_service(tmp_path, make):
    config = Config(provider="groq", model="m", data_dir=str(tmp_path))
    agent = Agent(config, make(), Toolbox(Memory(tmp_path / "m.json"), config))
    events = []

    async def emit(e):
        events.append(e)
    assert asyncio.run(agent.respond("open the door", emit)) == "It is open."
    assert [e["type"] for e in events] == ["token"]
    assert "groq" in agent._system()["content"] and "entirely" not in agent._system()["content"]


def test_settings(tmp_path, monkeypatch):
    for v in providers.KEY_VARIABLES:
        monkeypatch.delenv(v, raising=False)
    none = tmp_path / "none.toml"
    base = {"JARVIS_PROVIDER": "openai", "JARVIS_MODEL": "m"}
    for env, words in [
        ({"JARVIS_PROVIDER": "skynet"}, "provider"),
        ({"JARVIS_PROVIDER": "groq", "JARVIS_API_KEY": "k3y"}, "needs a model"),
        (base, "OPENAI_API_KEY"),
        (base | {"JARVIS_API_URL": "http://example.com/v1", "JARVIS_API_KEY": "k3y"}, "https"),
        ({"JARVIS_API_URL": "https://example.com"}, "api_url"),
        ({"JARVIS_VISION_MODEL": "provider"}, "vision_model"),
    ]:
        with pytest.raises(ValueError, match=words) as e:
            load(none, env)
        assert "k3y" not in str(e.value)
    config = load(none, base | {"JARVIS_API_KEY": "k3y"})
    assert "k3y" not in repr(config) and config.cloud == "openai"
    local = load(none, base | {"JARVIS_API_URL": "http://localhost:1234/v1"})
    assert local.cloud == "" and local.model_label == "m"
    assert load(none, base | {"JARVIS_API_URL": "https://api.other.example/v1"}).cloud == "api.other.example"


def test_the_usual_key_never_goes_to_another_address():
    env = {"OPENAI_API_KEY": "k3y"}
    assert find_key(Config(provider="openai"), env) == "k3y"
    assert find_key(Config(provider="openai", api_url="https://other.example/v1"), env) == ""
    assert find_key(Config(provider="groq"), env) == ""
    assert without_keys(env | {"PATH": "/bin", "JARVIS_API_KEY": "k"}) == {"PATH": "/bin"}


def test_screenshots_stay_on_this_computer_unless_allowed(tmp_path):
    def eyes(**settings):
        config = Config(provider="openai", model="m", api_key="k", data_dir=str(tmp_path), **settings)
        return Services(config, stt=object(), speaker=Speaker("off", "", "", 0)).eyes
    assert isinstance(eyes(), Ollama)
    assert isinstance(eyes(vision_model="provider"), OpenAIStyle)


@pytest.mark.skipif(os.name == "nt", reason="file permissions work differently there")
@pytest.mark.parametrize("text, mode, exposed", [
    ('api_key = "k3y"', 0o644, True),
    ('search_key = "k3y"', 0o640, True),
    ('[mcp.home]\nurl = "http://x"\nheaders = {Authorization = "k3y"}', 0o604, True),
    ('api_key = "k3y"', 0o600, False),
    ('api_key = ""\ncity = "Hanoi"', 0o644, False),
    ('[mcp.home]\nurl = "http://x"', 0o644, False),
])
def test_doctor_notices_keys_that_others_can_read(tmp_path, text, mode, exposed):
    path = tmp_path / "jarvis.toml"
    path.write_text(text)
    path.chmod(mode)
    assert keys_exposed(path) is exposed


def test_the_advice_is_no_failure_and_hides_the_key(tmp_path, monkeypatch, capsys):
    async def fine(*_):
        return []
    monkeypatch.setattr(OpenAIStyle, "check", fine)
    monkeypatch.setattr(main, "probe", fine)
    monkeypatch.setattr(main.stt, "create", lambda *_: SimpleNamespace(load=lambda: None, label="ears"))
    monkeypatch.setattr(main, "create_speaker", lambda _: SimpleNamespace(load=lambda: None, backend="off"))
    path = tmp_path / "my settings.toml"
    path.write_text('provider = "groq"\nmodel = "m"\napi_key = "k3y"')
    path.chmod(0o644)
    assert main.doctor(load(path, {}), str(path)) == 0
    out = capsys.readouterr().out
    assert f"chmod 600 '{path}'" in out and "k3y" not in out
    path.chmod(0o600)
    assert main.doctor(load(path, {}), str(path)) == 0 and "chmod" not in capsys.readouterr().out
    # A key from the environment is not in the file.
    path.write_text('provider = "groq"\nmodel = "m"')
    path.chmod(0o644)
    assert main.doctor(load(path, {"JARVIS_API_KEY": "k3y"}), str(path)) == 0 and "chmod" not in capsys.readouterr().out
