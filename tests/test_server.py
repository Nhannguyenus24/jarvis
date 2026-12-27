"""End-to-end over a real WebSocket, with the models replaced by fakes."""

import asyncio
import contextlib
import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from jarvis.access import access_key, open_page
from jarvis.config import Config
from jarvis.guard import Ask
from jarvis.schedule import Schedule
from jarvis.server import Services, Session, create_app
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
        elif "command" in last["content"]:
            yield {"tool_calls": [{"function": {"name": "run_command", "arguments": {"command": "echo a\u202eb"}}}]}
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
    config = Config(data_dir=str(tmp_path), alerts=False)
    services = Services(config, FakeLLM(), FakeSTT(), Speaker("browser", "", "", 0))
    with TestClient(create_app(config, services, warm_up=False), base_url="http://localhost") as client:
        with client.websocket_connect("ws://localhost/ws") as ws:
            ws.send_json({"type": "auth", "key": services.key})
            until(ws, "hello")
            yield ws, services, client


def services_loop_call(rig, fn):
    """Start a coroutine function on the server's event loop."""
    rig[2].portal.start_task_soon(fn)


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


def talk(ws):
    ws.send_json({"type": "text", "text": "hello"})
    until(ws, "done")


@pytest.mark.parametrize("text,kind", [
    ("what about tomorrow", "user"), ("Jarvis, what about tomorrow", "user"),  # a request
    ("stop", "stopped"), ("Okay, stop please.", "stopped"), ("Jarvis, be quiet", "stopped"), ("Thôi đi", "stopped"),
    ("uh huh, okay", "ignored"), ("Good evening sir", "ignored"), ("evening sir. all is", "ignored"), ("", "ignored"),
])
def test_talking_over_jarvis(rig, text, kind):
    ws, services, _ = rig
    talk(ws)
    say(ws, services, text, speaking=True)
    event = ws.receive_json()
    while event["type"] not in ("user", "stopped", "ignored"):
        event = ws.receive_json()
    assert event["type"] == kind
    assert bool(event.get("echo")) == ("sir" in text)
    if kind == "user":
        until(ws, "done")  # the test client cannot hang up cleanly in the middle of a reply


def test_stop_ends_a_running_request_but_is_a_request_when_idle(rig):
    ws, services, _ = rig
    ws.send_json({"type": "text", "text": "slow"})
    until(ws, "token")
    say(ws, services, "Jarvis, stop.")
    assert of(until(ws, "stopped"), "stopped")[0]["turn"] == 2 and len(services.llm.requests) == 1
    say(ws, services, "Jarvis, stop.")
    until(ws, "done")
    assert len(services.llm.requests) == 2


def test_a_remark_does_not_cancel_what_waits_for_approval(rig):
    ws, services, _ = rig
    ws.send_json({"type": "text", "text": "command"})
    ask = of(until(ws, "approval"), "approval")[0]
    say(ws, services, "is dinner ready", speaking=True)
    assert not of(until(ws, "ignored"), "approval_closed")
    ws.send_json({"type": "approval", "id": ask["id"], "approved": True})
    assert of(until(ws, "done"), "show")


def test_barge_in_can_be_turned_off(rig):
    ws, services, _ = rig
    services.config.barge_in = False
    talk(ws)
    say(ws, services, "what about tomorrow", speaking=True)
    assert until(ws, "ignored")
    say(ws, services, "Jarvis, stop", speaking=True)
    assert until(ws, "stopped")


def test_a_pause_is_judged_and_a_failure_is_not_answered(rig):
    ws, services, _ = rig
    judged = []

    def finished(pcm):
        judged.append(len(pcm))
        if len(judged) == 1:
            raise RuntimeError("broken")
        return False

    services.turns = SimpleNamespace(installed=True, finished=finished)
    for n in (1, 2):
        ws.send_json({"type": "pause", "id": n})
        ws.send_bytes(b"\0" * 3200)
    assert of(until(ws, "pause"), "pause") == [{"type": "pause", "id": 2, "finished": False}]
    assert judged == [3200, 3200]
    talk(ws)  # the audio of a pause is never taken for a request
    assert len(services.llm.requests) == 1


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


def test_replies_stay_english_unless_a_vietnamese_voice_is_set(rig):
    ws, services, _ = rig
    ws.send_json({"type": "text", "text": "Thời tiết Đà Nẵng?"})
    until(ws, "done")
    assert "Reply in English" in services.llm.requests[-1][-1]["content"]
    say(ws, services, "Jarvis ơi!")
    assert of(until(ws, "done"), "speech")[0]["language"] == "en"
    services.config.voice_vi = "Linh"
    ws.send_json({"type": "text", "text": "Thời tiết Đà Nẵng?"})
    until(ws, "done")
    assert "Reply in Vietnamese" in services.llm.requests[-1][-1]["content"]


@pytest.mark.parametrize("approved", [True, False])
def test_commands_wait_for_a_click(rig, approved):
    ws, services, _ = rig
    ws.send_json({"type": "text", "text": "command"})
    ask = of(until(ws, "approval"), "approval")[0]
    assert "echo a\\u202eb" in ask["action"]  # hidden characters are made visible
    ws.send_json({"type": "approval", "id": "wrong", "approved": True})
    ws.send_json({"type": "approval", "id": ask["id"], "approved": approved})
    events = until(ws, "done")
    assert bool(of(events, "show")) == approved
    assert ("did not approve" in str(events)) != approved


def test_a_warning_cannot_be_approved_instantly(rig, monkeypatch):
    ws, services, _ = rig
    monkeypatch.setattr("jarvis.server.WARNING_DELAY", 0.3)
    session = next(iter(services.sessions))
    pending = []

    async def ask():
        pending.append(await session.approve(Ask("rm x", ("Deletes files",))))

    services_loop_call(rig, ask)
    e = of(until(ws, "approval"), "approval")[0]
    assert e["warnings"] == ["Deletes files"]
    ws.send_json({"type": "approval", "id": e["id"], "approved": True})
    time.sleep(0.4)
    assert pending == []
    ws.send_json({"type": "approval", "id": e["id"], "approved": True})
    until(ws, "approval_closed")


def test_a_new_request_withdraws_a_pending_approval(rig):
    ws, *_ = rig
    ws.send_json({"type": "text", "text": "command"})
    until(ws, "approval")
    ws.send_json({"type": "text", "text": "hello"})
    assert not of(until(ws, "done"), "show")


def test_no_risky_tools_when_reachable_from_the_network(tmp_path):
    services = Services(Config(data_dir=str(tmp_path), host="0.0.0.0"), FakeLLM(), FakeSTT(), Speaker("browser", "", "", 0))
    assert "run_command" not in {s["function"]["name"] for s in Session(None, services).tools.schemas}


def test_timers_wait_for_a_page_and_are_announced_once(tmp_path):
    config = Config(data_dir=str(tmp_path), alerts=False)
    Schedule(tmp_path / "schedule.json").add("tea", time.time() - 3600)  # it came due while Jarvis was off
    services = Services(config, FakeLLM(), FakeSTT(), Speaker("browser", "", "", 0))
    with TestClient(create_app(config, services, warm_up=False), base_url="http://localhost") as client:
        time.sleep(0.2)
        assert len(services.schedule.items) == 1  # nobody to tell yet
        with client.websocket_connect("ws://localhost/ws") as ws:
            ws.send_json({"type": "auth", "key": services.key})
            late = of(until(ws, "speech"), "notice")[0]["text"]
            assert late.startswith("This was due at") and late.endswith("tea")
            services_loop_call((ws, services, client), lambda: services.tools.call("set_timer", {"amount": 0.2, "unit": "seconds", "message": "eggs"}))
            assert of(until(ws, "speech"), "notice")[0]["text"] == "eggs"
    assert services.schedule.items == []


def test_a_scheduled_briefing_is_shown_and_spoken(rig, monkeypatch):
    ws, services, _ = rig

    async def text(config):
        return "Good morning, sir.", "## Events"

    monkeypatch.setattr("jarvis.server.briefing_text", text)
    services_loop_call(rig, lambda: services.announce({"message": "Briefing", "at": 0}, True))
    events = until(ws, "speech")
    assert of(events, "show")[0]["title"] == "Briefing" and events[-1]["text"] == "Good morning, sir."


@pytest.mark.parametrize("quiet", [False, True])
def test_a_low_battery_is_mentioned_once(rig, monkeypatch, quiet):
    ws, services, _ = rig
    stats = {"cpu": 1, "memory": 1, "disk": 1, "battery": 15, "charging": False}
    monkeypatch.setattr("jarvis.server.system_stats", lambda: stats)
    monkeypatch.setattr(Config, "is_quiet", lambda *_: quiet)
    services.warned.clear()

    async def watch():
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(services.keep_watch(0.01), 0.3)
        await services.notify("end", aloud=False)

    services_loop_call(rig, watch)
    events = until(ws, "notice")
    while events[-1]["text"] != "end":
        events += until(ws, "notice")
    assert [e["text"] for e in of(events, "notice")] == ["The battery is at 15% and not charging.", "end"]
    assert bool(of(events, "speech")) != quiet


def test_foreign_pages_are_rejected(rig):
    client = rig[2]
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("ws://localhost/ws", headers={"origin": "https://evil.example"}):
            pass
    assert client.get("/", headers={"host": "evil.example"}).status_code == 400
    page = client.get("/")
    assert "J.A.R.V.I.S." in page.text
    assert page.headers["cache-control"] == "no-cache"
    assert page.headers["x-frame-options"] == "DENY" and "frame-ancestors 'none'" in page.headers["content-security-policy"]


@pytest.mark.parametrize("first", [
    {"type": "text", "text": "command"}, {"type": "auth", "key": "wrong"}, {"type": "auth", "key": ""},
    {"type": "auth"}, {"type": "auth", "key": None}, ["auth"], "é",
])
def test_nothing_happens_without_the_access_key(rig, first):
    _, services, client = rig
    with client.websocket_connect("ws://localhost/ws") as ws:
        ws.send_json(first)
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()
    assert closed.value.code == 4401
    assert services.llm.requests == [] and len(services.sessions) == 1


def test_silent_connections_are_closed(rig, monkeypatch):
    monkeypatch.setattr("jarvis.server.AUTH_SECONDS", 0.1)
    with rig[2].websocket_connect("ws://localhost/ws") as ws, pytest.raises(WebSocketDisconnect) as closed:
        ws.receive_json()
    assert closed.value.code == 4401


def test_the_key_is_private_and_kept(tmp_path, monkeypatch):
    opened, ran = [], []
    monkeypatch.setattr("jarvis.access.webbrowser.open", lambda url: opened.append(url) or True)
    monkeypatch.setattr("jarvis.access.subprocess.run",
                        lambda args, **k: ran.append((args, k["input"])) or SimpleNamespace(returncode=0))
    config = Config(data_dir=str(tmp_path / "new"))
    key = access_key(config.data_path)
    assert len(key) > 40 and access_key(config.data_path) == key
    monkeypatch.setattr("jarvis.access.sys.platform", "darwin")
    assert open_page(config) and ran[0][0] == ["osascript"] and f"#key={key}" in ran[0][1]
    monkeypatch.setattr("jarvis.access.sys.platform", "linux")
    assert open_page(config) and key not in opened[0]
    assert key in (config.data_path / "open.html").read_text()
    for name in ("key", "open.html"):
        assert (config.data_path / name).stat().st_mode & 0o077 == 0
