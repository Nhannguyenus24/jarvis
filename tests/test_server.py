"""End-to-end over a real WebSocket, with the models replaced by fakes."""

import asyncio

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from jarvis.config import Config
from jarvis.server import Services, create_app
from jarvis.tts import Speaker


class FakeLLM:
    def __init__(self):
        self.requests = []

    async def chat(self, messages, tools, think=False):
        self.requests.append(messages)
        last = messages[-1]
        if last["role"] == "tool":
            yield {"content": f"Tool said: {last['content'][:20]}. "}
        elif "forget" in last["content"]:
            yield {"tool_calls": [{"function": {"name": "forget", "arguments": {"fact": "x"}}}]}
        elif "open" in last["content"]:
            if think:
                yield {"tool_calls": [{"function": {"name": "open_website", "arguments": {"url": "ftp://x"}}}]}
            else:
                yield {"content": "It is open, sir."}
        elif "slow" in last["content"]:
            yield {"content": "Starting now"}
            await asyncio.sleep(30)
        else:
            yield {"content": "Good evening, sir. "}
            yield {"content": "All is well."}


class FakeSTT:
    text = ""

    def transcribe(self, pcm):
        return self.text, "en"


@pytest.fixture
def rig(tmp_path):
    config = Config(data_dir=str(tmp_path))
    services = Services(config, FakeLLM(), FakeSTT(), Speaker("browser", "", "", 0))
    with TestClient(create_app(config, services, warm_up=False), base_url="http://localhost") as client:
        with client.websocket_connect("ws://localhost/ws") as ws:
            yield ws, services, client


def until(ws, kind):
    events = []
    while True:
        e = ws.receive_json()
        if e["type"] != "stats":
            events.append(e)
        if e["type"] == kind:
            return events


def of(events, kind):
    return [e for e in events if e["type"] == kind]


def say(ws, services, text, **meta):
    services.stt.text = text
    ws.send_json({"type": "audio", **meta})
    ws.send_bytes(b"\0" * 32000)


def test_text_turn_streams_and_speaks_in_order(rig):
    ws, *_ = rig
    ws.send_json({"type": "text", "text": "hello"})
    events = until(ws, "done")
    assert "".join(e["text"] for e in of(events, "token")) == "Good evening, sir. All is well."
    assert [e["text"] for e in of(events, "speech")] == ["Good evening, sir.", "All is well."]


def test_tool_result_reaches_the_model(rig):
    ws, services, _ = rig
    ws.send_json({"type": "text", "text": "forget x"})
    events = until(ws, "done")
    assert [e["status"] for e in of(events, "tool")] == ["running", "error"]
    assert services.llm.requests[-1][-1]["role"] == "tool"


def test_message_carries_live_readings(rig, monkeypatch):
    ws, services, _ = rig
    monkeypatch.setattr("jarvis.agent.system_stats", lambda: {
        "cpu": 5, "memory": 71, "disk": 20, "battery": 63, "charging": False})
    ws.send_json({"type": "text", "text": "hello"})
    until(ws, "done")
    message = services.llm.requests[-1][-1]["content"]
    assert "battery (pin) 63% on battery power" in message and "memory (RAM) 29% free" in message


def test_wake_word_gates_speech_then_opens_a_follow_up_window(rig):
    ws, services, _ = rig
    say(ws, services, "just chatting")
    assert until(ws, "ignored")
    say(ws, services, "Jarvis, hello")
    assert of(until(ws, "done"), "user")[0]["text"] == "hello"
    say(ws, services, "and you?")
    assert of(until(ws, "done"), "user")[0]["text"] == "and you?"
    # Its own voice picked up by the microphone must not count as a follow-up.
    say(ws, services, "All is well.", speaking=True)
    assert until(ws, "ignored")


def test_push_to_talk_needs_no_wake_word(rig):
    ws, services, _ = rig
    say(ws, services, "hello there", ptt=True)
    assert of(until(ws, "done"), "user")[0]["text"] == "hello there"


def test_interrupting_keeps_partial_reply_in_history(rig):
    ws, services, _ = rig
    ws.send_json({"type": "text", "text": "slow"})
    until(ws, "token")
    ws.send_json({"type": "text", "text": "hello"})
    until(ws, "done")
    assert [m["content"].split("\n")[-1] for m in services.llm.requests[-1][1:]] == ["slow", "Starting now", "hello"]


def test_claimed_action_without_a_tool_call_is_never_spoken(rig):
    ws, services, _ = rig
    ws.send_json({"type": "text", "text": "open the site"})
    events = until(ws, "done")
    assert of(events, "tool")
    assert "It is open" not in str(events) + str(services.llm.requests[-1])


def test_conversation_only_ever_grows(rig):
    """Rewriting earlier messages would defeat Ollama's prompt cache."""
    ws, services, _ = rig
    for text in ("hello", "forget x", "hello again"):
        ws.send_json({"type": "text", "text": text})
        until(ws, "done")
    for before, after in zip(services.llm.requests, services.llm.requests[1:]):
        assert after[: len(before)] == before


def test_foreign_pages_are_rejected(rig):
    client = rig[2]
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("ws://localhost/ws", headers={"origin": "https://evil.example"}):
            pass
    assert client.get("/", headers={"host": "evil.example"}).status_code == 400
    page = client.get("/")
    assert "J.A.R.V.I.S." in page.text
    assert page.headers["cache-control"] == "no-cache"
