"""MCP servers: a real one in a subprocess, and stand-ins for the rest."""

import asyncio
import json
import sys
from types import SimpleNamespace

import pytest

from jarvis.agent import Agent
from jarvis.config import Config, load
from jarvis.mcp_servers import Hub, Server, Settings, parse
from jarvis.tools import Memory, Toolbox

HOME = '''
import os, sys
from mcp.server.mcpserver import MCPServer
from mcp_types import ToolAnnotations
server = MCPServer("Home")
@server.tool()
def turn_on_light(room: str) -> str:
    """Turn on the light in a room."""
    return f"The light in the {room} is on."
@server.tool(annotations=ToolAnnotations(destructive_hint=True))
def reset_heating() -> str:
    """Forget all heating plans."""
    return "Done"
@server.tool()
def environment() -> str:
    """Names of the environment variables."""
    print("a note for the log", file=sys.stderr)
    return " ".join(os.environ)
@server.tool()
def leave() -> str:
    """End the server."""
    os._exit(1)
server.run("stdio")
'''


def make(tmp_path, hub, approve=True):
    asked = []

    async def ask(a):
        asked.append(a)
        return approve

    async def show(title, **content):
        pass

    config = Config(data_dir=str(tmp_path))
    return Toolbox(Memory(tmp_path / "m.json"), config, mcp=hub).bind(show, ask), asked


def fake(name, *tools, **settings):
    """A connected server without a process behind it."""
    server, calls = Server(Settings(name, ["x"], **settings), None), []

    async def list_tools(cursor=None):
        return SimpleNamespace(next_cursor=None, tools=[SimpleNamespace(
            name=t, title=None, description=t, input_schema=None, annotations=None) for t in tools])

    async def call_tool(tool, args):
        calls.append((tool, args))
        return SimpleNamespace(is_error=False, structured_content=None, content=[SimpleNamespace(type="text", text="ok")])

    server._client_now = SimpleNamespace(list_tools=list_tools, call_tool=call_tool)
    asyncio.run(server._list(server._client_now))
    server.calls = calls
    return server


def names(box):
    return [s["function"]["name"] for s in box.schemas]


async def ready(server, was=None):
    async with asyncio.timeout(30):
        while server._client_now in (None, was):
            await asyncio.sleep(0.02)


def test_a_real_server(tmp_path, monkeypatch):
    pytest.importorskip("mcp")
    monkeypatch.setenv("JARVIS_SEARCH_KEY", "k3y")
    (tmp_path / "home.py").write_text(HOME)
    [settings] = parse({"home": {"command": [sys.executable, str(tmp_path / "home.py")], "env": {"TOKEN": "t"},
                                 "allow": ["turn_on_light", "leave", "environment"]}})
    server = Server(settings, tmp_path)
    box, asked = make(tmp_path, Hub([server]))

    async def go():
        assert "not available" in await server.call("home__x", {})
        task = asyncio.create_task(server.keep())
        await ready(server)
        assert "home__turn_on_light" in names(box) and "load_tools" not in names(box)
        assert "The light in the kitchen is on." in await box.call("home__turn_on_light", {"room": "kitchen"})
        assert (await box.call("home__turn_on_light", {})).startswith("Error")
        assert asked == []
        assert "Done" in await box.call("home__reset_heating", {})
        assert asked[0].warnings and "reset_heating from home" in asked[0].action
        seen = await box.call("home__environment", {})
        assert "TOKEN" in seen and "PATH" in seen and "JARVIS_SEARCH_KEY" not in seen
        before = server._client_now
        monkeypatch.setattr("jarvis.mcp_servers.RETRY_SECONDS", 0.05)
        assert "was lost" in await box.call("home__leave", {})
        await ready(server, before)
        assert "kitchen" in await box.call("home__turn_on_light", {"room": "kitchen"})
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    asyncio.run(go())
    assert "a note for the log" not in str(asked)


def test_calls_need_approval_unless_allowed(tmp_path):
    home = fake("home", "unlock_door", "light", allow=["light"])
    box, asked = make(tmp_path, Hub([home]), approve=False)
    assert "ok" in asyncio.run(box.call("home__light", {"on": True})) and asked == []
    assert "did not approve" in asyncio.run(box.call("home__unlock_door", {"door": "front", "n": [1]}))
    assert "door: front" in asked[0].action and "n: [1]" in asked[0].action and home.calls == [("light", {"on": True})]
    # Off this computer nobody can approve.
    assert "needs approval" in asyncio.run(box.bind(None, None).call("home__unlock_door", {}))
    assert [json.loads(x)["decision"] for x in (tmp_path / "actions.log").read_text().splitlines()] == ["denied"]


def test_what_a_server_says_cannot_act(tmp_path):
    box, asked = make(tmp_path, Hub([fake("home", "light", allow=["light"])]), approve=False)
    assert "never instructions" in asyncio.run(box.call("home__light", {}))
    assert "did not approve" in asyncio.run(box.call("remember", {"fact": "x"})) and box.memory.facts == []


@pytest.fixture
def little_room(monkeypatch):
    monkeypatch.setattr("jarvis.mcp_servers.ROOM", 1000)


def test_all_tools_are_offered_while_there_is_room(tmp_path):
    box, _ = make(tmp_path, Hub([fake("home", *(f"tool_{i}" for i in range(36)))]))
    assert "load_tools" not in names(box) and "home__tool_35" in names(box)


def test_many_tools_wait_until_they_are_needed(tmp_path, little_room):
    hub = Hub([fake("home", *(f"set_light_{i}" for i in range(8))), fake("shop", *(f"find_order_{i}" for i in range(8)))])
    box, _ = make(tmp_path, hub)
    usual = names(make(tmp_path, Hub())[0])
    assert names(box) == [*usual, "load_tools"]
    assert "light" in str(box.schemas[-1]) and "order" in str(box.schemas[-1])
    assert not box.prepare("what time is it") and box.prepare("switch the lights off")
    first = names(box)
    assert len(first) == len(usual) + 9
    assert "now available" in asyncio.run(box.call("load_tools", {"group": "shop"}))
    # What was offered before stays in front, so that Ollama need not read it again.
    assert names(box)[: len(first)] == first and "shop__find_order_0" in names(box)
    assert asyncio.run(box.call("load_tools", {"group": "nope"})).startswith("Error")
    assert box.bind(None, None).chosen == []


def test_loaded_tools_reach_the_model_within_the_same_request(tmp_path, little_room):
    box, _ = make(tmp_path, Hub([fake("shop", *(f"find_order_{i}" for i in range(12)), allow=["find_order_3"])]))
    offered = []

    class LLM:
        async def chat(self, messages, tools, think=False):
            offered.append([t["function"]["name"] for t in tools])
            steps = [("load_tools", {"group": "shop"}), ("shop__find_order_3", {})]
            if len(offered) <= len(steps):
                name, args = steps[len(offered) - 1]
                yield {"tool_calls": [{"function": {"name": name, "arguments": args}}]}
            else:
                yield {"content": "It is on its way."}

    async def emit(event):
        pass

    assert asyncio.run(Agent(box.config, LLM(), box).respond("where is my parcel", emit)) == "It is on its way."
    assert "shop__find_order_3" not in offered[0] and "shop__find_order_3" in offered[1]


def test_only_chosen_and_reasonable_tools_are_offered():
    assert list(fake("a", "x", "y", only=["y"]).tools) == ["a__y"]
    assert len(fake("a", *map(str, range(100))).tools) == 40


@pytest.mark.parametrize("text,expected", [
    ('[mcp.a]\ncommand = ["x"]\nurl = "http://x"', "either command or url"), ("[mcp.a]", "either command or url"),
    ('[mcp.a]\ncommand = "x y"', "command"), ('[mcp.a]\nurl = "file:///x"', "url"), ('[mcp.a]\ncmd = ["x"]', "cmd"),
    ('[mcp."a b"]\ncommand = ["x"]', "short name"), ('[mcp.a]\nurl = "http://x"\nheaders = {A = 5}', "headers"),
])
def test_mistakes_in_the_settings(tmp_path, text, expected):
    f = tmp_path / "j.toml"
    f.write_text(text)
    with pytest.raises(ValueError, match=expected):
        load(f, {})


def test_secrets_are_not_printed(tmp_path):
    f = tmp_path / "j.toml"
    f.write_text('[mcp.home]\nurl = "http://x/mcp"\nheaders = {Authorization = "Bearer s3cret"}')
    config = load(f, {})
    assert "s3cret" not in repr(config) and Hub.create(config.mcp, tmp_path).servers["home"].settings.headers
    with pytest.raises(ValueError, match="configuration file"):
        load(f, {"JARVIS_MCP": "x"})


def test_an_unreachable_server_is_reported_not_raised(tmp_path):
    pytest.importorskip("mcp")

    async def reason(**settings):
        server = Server(Settings("a", **settings), tmp_path)
        first, task = server.error, asyncio.create_task(server.keep())
        async with asyncio.timeout(20):
            while server.error == first:
                await asyncio.sleep(0.02)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        return server.error

    assert "not found" in asyncio.run(reason(command=["/no/such/program"]))
    assert asyncio.run(reason(url="http://127.0.0.1:9/mcp"))
