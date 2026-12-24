import asyncio

import pytest

from jarvis import tools
from jarvis.config import load
from jarvis.stt import EXAMPLES, is_echo
from jarvis.tools import Memory, Toolbox
from jarvis.tts import SentenceSplitter, detect_language, speakable
from jarvis.wake import extract_command


@pytest.mark.parametrize("text,expected", [
    ("Jarvis, what time is it?", "what time is it?"),
    ("Hey Jarvis open Safari", "open Safari"),
    ("Jarvis ơi, mấy giờ rồi?", "mấy giờ rồi?"),
    ("Này Javis, bật nhạc", "bật nhạc"),
    ("Gia Vít ơi thời tiết Hà Nội", "thời tiết Hà Nội"),
    ("What's the weather, Jarvis?", "What's the weather"),
    ("Jarvis.", ""),
    ("I watched a film about Jarvis yesterday", None),
    ("Gia đình tôi đi vắng", None),
    ("Hôm nay trời đẹp", None),
])
def test_wake_word(text, expected):
    assert extract_command(text) == expected


def test_sentences_are_split_across_tokens_without_breaking_decimals():
    s = SentenceSplitter()
    out = [x for t in ["It is 3", ".5 degrees outside", ". Rather", " brisk, sir. Bye"] for x in s.feed(t)]
    assert out == ["It is 3.5 degrees outside.", "Rather brisk, sir."]
    assert s.flush() == "Bye"


def test_speakable_strips_markup_and_say_commands():
    assert speakable("**Hi** [[volm 0]] see [docs](https://x.y) 🚀") == "Hi volm 0 see docs"


def test_language():
    assert detect_language("Vâng, thưa ngài") == "vi"
    assert detect_language("Certainly, sir") == "en"


def test_config_precedence(tmp_path):
    f = tmp_path / "j.toml"
    f.write_text('model = "a"\nport = 1\n')
    c = load(f, {"JARVIS_PORT": "2", "JARVIS_THINK": "false"})
    assert (c.model, c.port, c.think) == ("a", 2, False)
    f.write_text("modle = 1")
    with pytest.raises(ValueError, match="modle"):
        load(f, {})


def box(tmp_path, notify=None):
    return Toolbox(Memory(tmp_path / "m.json"), notify)


def test_memory_persists(tmp_path):
    asyncio.run(box(tmp_path).call("remember", {"fact": "Thích cà phê"}))
    b = box(tmp_path)
    assert b.memory.facts == ["Thích cà phê"]
    asyncio.run(b.call("forget", {"fact": "Thích cà phê"}))
    assert box(tmp_path).memory.facts == []


def test_bad_calls_become_errors_and_unsafe_urls_never_open(tmp_path, monkeypatch):
    opened = []
    monkeypatch.setattr(tools.webbrowser, "open", lambda u: opened.append(u) or True)
    b = box(tmp_path)
    for name, args in [("nope", {}), ("remember", {}), ("open_website", {"url": "file:///etc/passwd"}),
                       ("set_timer", {"minutes": -1, "message": "x"})]:
        assert asyncio.run(b.call(name, args)).startswith("Error")
    assert opened == []
    asyncio.run(b.call("open_website", {"url": "example.com"}))
    assert opened == ["https://example.com"]


def test_timer_notifies(tmp_path):
    async def go():
        rung = []

        async def notify(m):
            rung.append(m)

        await box(tmp_path, notify).call("set_timer", {"minutes": 0.001, "message": "tea"})
        await asyncio.sleep(0.2)
        return rung

    assert asyncio.run(go()) == ["tea"]


def test_whisper_echoing_its_prompt_is_not_a_command():
    assert all(is_echo(x.upper()) for x in EXAMPLES)
    assert not is_echo("Jarvis, mở Safari") and not is_echo("")
