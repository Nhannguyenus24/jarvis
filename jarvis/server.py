"""Local web server: serves the HUD and runs one voice session per WebSocket."""

import asyncio
import base64
import contextlib
import json
import logging
import secrets
import time
from collections import deque
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import stt as speech_to_text
from .access import access_key
from .agent import Agent
from .config import Config, create_llm, create_speaker
from .agenda import briefing_text, warnings
from .guard import Ask
from .llm import LLMError, Ollama
from .mcp_servers import Hub
from .schedule import Schedule
from .stt import SAMPLE_RATE, SpeechModelMissing
from .tools import Memory, Toolbox, system_stats
from .tts import SentenceSplitter, detect_language, speakable
from .turns import SmartTurn
from .wake import extract_command, is_nod, is_own_voice, is_stop

log = logging.getLogger("jarvis")
WEB = Path(__file__).parent / "web"
MAX_AUDIO = SAMPLE_RATE * 2 * 60  # one minute


APPROVAL_SECONDS = 60
WARNING_DELAY = 2
AUTH_SECONDS = 5
HEADERS = {
    "Cache-Control": "no-cache",  # otherwise browsers keep running the old interface after an update
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; worker-src 'self'; style-src 'self'; "
                               "img-src 'self' data:; connect-src 'self'; base-uri 'none'; form-action 'none'; "
                               "frame-ancestors 'none'",
    "X-Frame-Options": "DENY",  # no other page may overlay the Approve button
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}


def printable(text: str) -> str:
    """Make invisible and direction-changing characters visible, so that what is
    approved is what runs."""
    return "".join(c if c.isprintable() or c == "\n" else f"\\u{ord(c):04x}" for c in text)


class Services:
    def __init__(self, config: Config, llm=None, stt=None, speaker=None, turns=None, mcp=None):
        self.config = config
        self.key = access_key(config.data_path)
        self.llm = llm or create_llm(config)
        self.stt = stt or speech_to_text.create(config.stt_model, config.stt_device, config.language_list)
        self.speaker = speaker or create_speaker(config)
        self.turns = turns or SmartTurn(config.data_path / "models")
        self.sessions: set[Session] = set()
        self.schedule = Schedule(config.data_path / "schedule.json")
        self.mcp = mcp or Hub.create(config.mcp, config.data_path)
        # Screenshots stay on this computer unless the user says otherwise.
        self.eyes = (self.llm if config.provider == "ollama" or config.vision_model == "provider"
                     else Ollama(config.ollama_url, "", False, config.num_ctx))
        look = None if config.vision_model == "off" or not hasattr(self.eyes, "look") else self.look
        self.tools = Toolbox(Memory(config.data_path / "memory.json"), config, self.schedule, look, self.mcp)
        self.background: set[asyncio.Task] = set()
        self.warned: set[str] = set()

    async def look(self, question: str, jpeg: bytes) -> str:
        return await self.eyes.look(question, jpeg, self.config.vision_model)

    async def notify(self, message: str, aloud: bool = True) -> None:
        for session in list(self.sessions):
            if aloud:
                await session.say(message, "notice")
            else:
                await session.send({"type": "notice", "turn": session.turn, "text": message})

    async def announce(self, item: dict, late: bool) -> None:
        if item["message"].strip().lower() == "briefing":
            say, page = await briefing_text(self.config)
            for session in list(self.sessions):
                await session.show("Briefing", text=page)
            return await self.notify(say)
        planned = f"{datetime.fromtimestamp(item['at']):%H:%M}"
        await self.notify(f"This was due at {planned}: {item['message']}" if late else item["message"])

    async def keep_time(self) -> None:
        """Announce timers and routines. Without a page to speak through they wait for one."""
        while True:
            self.schedule.changed.clear()
            if self.sessions:
                for item, late in self.schedule.due():
                    task = asyncio.create_task(self.announce(item, late))
                    self.background.add(task)
                    task.add_done_callback(self.background.discard)
            wait = self.schedule.wait() if self.sessions else 3600
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self.schedule.changed.wait(), wait)

    async def keep_watch(self, every: float = 60) -> None:
        """Mention a low battery or a full disk, once until it is solved."""
        while True:
            if self.sessions:
                found = warnings(system_stats())
                new = [text for name, text in found.items() if name not in self.warned]
                self.warned = set(found)
                for text in new:
                    await self.notify(text, aloud=not self.config.is_quiet(datetime.now()))
            await asyncio.sleep(every)

    @property
    def smart_turn(self) -> bool:
        return self.config.smart_turn and self.turns.installed

    async def warm_up(self) -> None:
        jobs = [("End-of-turn detection", asyncio.to_thread(self.turns.load))] if self.smart_turn else []
        for name, job in (
            ("Language model", self.llm.warm_up()),
            ("Speech recognition", asyncio.to_thread(self.stt.load)),
            ("Voice", asyncio.to_thread(self.speaker.load)),
            *jobs,
        ):
            try:
                await job
                log.info("%s ready", name)
            except Exception as e:
                log.warning("%s not ready: %s", name, e)


class Session:
    def __init__(self, ws: WebSocket, services: Services):
        self.ws, self.s = ws, services
        # Off this computer the connection is not encrypted, so no risky actions there.
        local = services.config.host in ("127.0.0.1", "localhost", "::1")
        self.tools = services.tools.bind(self.show, self.approve if local else None)
        self.agent = Agent(services.config, services.llm, self.tools)
        self.approvals: dict[str, tuple[asyncio.Future[bool], float]] = {}  # answer, earliest approval
        self.turn = 0
        self.task: asyncio.Task | None = None
        self.awake_until = 0.0
        self.spoken: deque[str] = deque(maxlen=40)  # recent sentences, to recognise our own voice
        self.background: set[asyncio.Task] = set()
        self._send_lock = asyncio.Lock()

    async def send(self, event: dict) -> None:
        async with self._send_lock:
            with contextlib.suppress(WebSocketDisconnect, RuntimeError):
                await self.ws.send_json(event)

    def spawn(self, coro) -> None:
        task = asyncio.create_task(coro)
        self.background.add(task)
        task.add_done_callback(self.background.discard)

    def stay_awake(self) -> None:
        self.awake_until = time.monotonic() + self.s.config.awake_seconds

    async def cancel(self) -> None:
        if self.task and not self.task.done():
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)

    async def _speak(self, text: str, turn: int) -> None:
        clean = speakable(text)
        if not clean or self.s.speaker.backend == "off":
            return
        # A Vietnamese place name in an English reply must not switch the voice.
        language = detect_language(clean) if self.s.config.voice_vi else "en"
        wav = await self.s.speaker.synthesize(clean, language)
        event = {"type": "speech", "turn": turn, "text": clean, "language": language}
        if wav:
            event["wav"] = base64.b64encode(wav).decode()
        self.spoken.append(clean)
        await self.send(event)

    async def say(self, text: str, kind: str = "reply") -> None:
        """Speak a fixed line without involving the model."""
        await self.send({"type": kind, "turn": self.turn, "text": text})
        await self._speak(text, self.turn)

    async def show(self, title: str, **content) -> None:
        """Put something on the HUD: text= (light markdown) or image= (data URL)."""
        await self.send({"type": "show", "title": title, **content})

    async def approve(self, ask: Ask) -> bool:
        """Ask on screen. Only a click approves: a misheard "yes" must not."""
        key = secrets.token_hex(8)
        answer = asyncio.get_running_loop().create_future()
        # Time to read a warning before the click counts.
        delay = WARNING_DELAY if ask.warnings else 0
        self.approvals[key] = answer, time.monotonic() + delay
        await self.send({"type": "approval", "id": key, "action": printable(ask.action),
                         "warnings": list(ask.warnings), "delay": delay})
        self.spawn(self._speak(f"This needs your approval on screen, {self.s.config.address}.", self.turn))
        try:
            return await asyncio.wait_for(answer, APPROVAL_SECONDS)
        except TimeoutError:
            return False
        finally:
            del self.approvals[key]
            await asyncio.shield(self.send({"type": "approval_closed", "id": key}))

    async def hear(self, pcm: bytes, push_to_talk: bool, while_speaking: bool) -> None:
        await self.send({"type": "state", "state": "transcribing"})
        # Judge the follow-up window by when the user spoke, not when Whisper finished.
        awake = time.monotonic() < self.awake_until and not while_speaking
        try:
            text, _ = await asyncio.to_thread(self.s.stt.transcribe, pcm)
        except Exception as e:
            if not isinstance(e, SpeechModelMissing):
                log.exception("Transcription failed")
            await self.send({"type": "error", "text": str(e)})
            return
        if text and while_speaking and is_own_voice(text, self.spoken):
            await self.send({"type": "ignored", "text": text, "echo": True})
            return
        command = extract_command(text) if text else None
        # Talking over Jarvis needs no name. But a chance remark must not throw away
        # a request that is waiting for approval.
        interrupts = while_speaking and self.s.config.barge_in and not self.approvals and not is_nod(text)
        if command is None and text and (push_to_talk or awake or interrupts):
            command = text
        if command and is_stop(command) and (while_speaking or self.task and not self.task.done()):
            await self.stop()
            await self.send({"type": "stopped", "turn": self.turn, "text": text})
            return
        if command is None:
            await self.send({"type": "ignored", "text": text})
            return
        if command == "":
            await self.cancel()
            self.turn += 1
            await self.send({"type": "user", "turn": self.turn, "text": text})
            vi = self.s.config.voice_vi and self.s.config.language_list[:1] == ["vi"]
            await self.say(f"Vâng, thưa {self.s.config.address_vi}?" if vi else f"At your service, {self.s.config.address}.")
            self.stay_awake()
            await self.send({"type": "done", "turn": self.turn})
            return
        await self.start(command)

    async def stop(self) -> None:
        await self.cancel()
        self.turn += 1
        self.stay_awake()

    async def judge(self, pcm: bytes, pause: object) -> None:
        """The user fell silent: are they done, or thinking?"""
        try:
            finished = await asyncio.to_thread(self.s.turns.finished, pcm)
        except Exception as e:  # the page then waits the usual time
            log.warning("End-of-turn detection failed: %s", e)
            return
        await self.send({"type": "pause", "id": pause, "finished": finished})

    async def start(self, text: str) -> None:
        await self.cancel()
        self.turn += 1
        self.task = asyncio.create_task(self._respond(text, self.turn))

    async def _respond(self, text: str, turn: int) -> None:
        await self.send({"type": "user", "turn": turn, "text": text})
        queue: asyncio.Queue[str | None] = asyncio.Queue()
        splitter = SentenceSplitter()

        async def speak_in_order():
            while (sentence := await queue.get()) is not None:
                await self._speak(sentence, turn)

        async def emit(event: dict):
            await self.send(event | {"turn": turn})
            if event["type"] == "token":
                for sentence in splitter.feed(event["text"]):
                    queue.put_nowait(sentence)
            elif event["type"] == "tool" and (rest := splitter.flush()):
                queue.put_nowait(rest)

        self.tools.new_turn()
        speech = asyncio.create_task(speak_in_order())
        try:
            await self.agent.respond(text, emit)
            if rest := splitter.flush():
                queue.put_nowait(rest)
            queue.put_nowait(None)
            await speech
        except LLMError as e:
            await self.send({"type": "error", "text": str(e)})
        except Exception as e:
            log.exception("Turn failed")
            await self.send({"type": "error", "text": f"{type(e).__name__}: {e}"})
        finally:
            speech.cancel()
        self.stay_awake()
        await self.send({"type": "done", "turn": turn})

    async def telemetry(self) -> None:
        while True:
            await self.send({"type": "stats", **system_stats()})
            await asyncio.sleep(2)

    async def run(self) -> None:
        self.spawn(self.telemetry())
        await self.send({"type": "hello", "model": self.s.config.model_label, "stt": getattr(self.s.stt, "label", ""),
                         "tts": self.s.speaker.backend, "tools": [t["function"]["name"] for t in self.tools.schemas],
                         "sample_rate": SAMPLE_RATE, "smart_turn": self.s.smart_turn,
                         "barge_in": self.s.config.barge_in})
        meta: dict = {}
        while True:
            message = await self.ws.receive()
            if message["type"] == "websocket.disconnect":
                return
            if (pcm := message.get("bytes")) is not None:
                if len(pcm) > MAX_AUDIO:
                    pass
                elif meta.get("type") == "pause":
                    if self.s.smart_turn:
                        self.spawn(self.judge(pcm, meta.get("id")))
                else:
                    self.spawn(self.hear(pcm, bool(meta.get("ptt")), bool(meta.get("speaking"))))
                meta = {}
                continue
            try:
                event = json.loads(message.get("text") or "")
                kind = event["type"]
            except (ValueError, KeyError, TypeError):
                continue
            if kind in ("audio", "pause"):  # describes the binary frame that follows
                meta = event
            elif kind == "text" and str(event.get("text", "")).strip():
                await self.start(str(event["text"]).strip()[:4000])
            elif kind == "spoken":  # playback ended: the follow-up window starts now
                self.stay_awake()
            elif kind == "approval":
                answer, earliest = self.approvals.get(str(event.get("id")), (None, 0))
                approved = event.get("approved") is True
                if answer and not answer.done() and (not approved or time.monotonic() >= earliest):
                    answer.set_result(approved)
            elif kind == "cancel":
                await self.cancel()
                self.turn += 1
                await self.send({"type": "done", "turn": self.turn})
            elif kind == "reset":
                await self.cancel()
                self.agent.history.clear()
                self.tools.chosen.clear()

    async def close(self) -> None:
        for task in self.background:
            task.cancel()
        await self.cancel()


def same_origin(ws: WebSocket) -> bool:
    """Any website can open a WebSocket to localhost; only our own page may use it."""
    origin = ws.headers.get("origin")
    return origin is None or urlparse(origin).netloc == ws.headers.get("host")


async def authorised(ws: WebSocket, key: str) -> bool:
    """The first message must carry the access key; see access.py."""
    try:
        event = json.loads(await asyncio.wait_for(ws.receive_text(), AUTH_SECONDS))
        return event["type"] == "auth" and secrets.compare_digest(str(event["key"]).encode(), key.encode())
    except (TimeoutError, WebSocketDisconnect, ValueError, KeyError, TypeError):
        return False


def create_app(config: Config, services: Services | None = None, warm_up: bool = True) -> FastAPI:
    services = services or Services(config)

    @contextlib.asynccontextmanager
    async def lifespan(_):
        jobs = [services.keep_time(), *(s.keep() for s in services.mcp.servers.values())]
        jobs += [services.warm_up()] if warm_up else []
        jobs += [services.keep_watch()] if config.alerts else []
        tasks = [asyncio.create_task(job) for job in jobs]
        yield
        for task in [*tasks, *services.background]:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)  # lets MCP servers end properly

    app = FastAPI(title="Jarvis", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    # Blocks DNS rebinding: a hostile domain pointed at 127.0.0.1 has the wrong Host.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", config.host])

    @app.middleware("http")
    async def protect(request, call_next):
        response = await call_next(request)
        response.headers.update(HEADERS)
        return response

    @app.websocket("/ws")
    async def websocket(ws: WebSocket):
        if not same_origin(ws):
            await ws.close(code=1008)
            return
        await ws.accept()
        if not await authorised(ws, services.key):
            with contextlib.suppress(WebSocketDisconnect, RuntimeError):
                await ws.close(code=4401)
            return
        session = Session(ws, services)
        services.sessions.add(session)
        services.schedule.changed.set()  # deliver what was waiting for a page
        try:
            await session.run()
        finally:
            services.sessions.discard(session)
            await session.close()

    app.mount("/", StaticFiles(directory=WEB, html=True), name="web")
    return app
