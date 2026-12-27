import { Microphone, Voice } from "./audio.js";
import { startReactor } from "./reactor.js";
import { render } from "./render.js";

const $ = (id) => document.getElementById(id);
const LABELS = {
  offline: "Offline", approval: "Waiting for your approval", idle: "Microphone off", waiting: "Waiting for microphone", ready: "Ready, say “Jarvis”", listening: "Listening",
  transcribing: "Decoding speech", thinking: "Thinking", speaking: "Speaking",
};
// The private link carries the access key after the #. Keep it, and take it out of the address.
const linked = new URLSearchParams(location.hash.slice(1)).get("key");
if (linked) {
  localStorage.setItem("jarvis.key", linked);
  history.replaceState(null, "", location.pathname);
}
let ws, turn = 0, reply = null, busy = false, transcribing = false, hearing = false, capturing = false;
let bargeIn = false, over = false; // over: the user started while Jarvis was talking

const voice = new Voice(() => {
  send({ type: "spoken" });
  refresh();
});
const mic = new Microphone(
  (pcm, ptt) => {
    capturing = false;
    if (pcm && ws?.readyState === WebSocket.OPEN) {
      send({ type: "audio", ptt, speaking: over || voice.playing });
      ws.send(pcm);
      transcribing = true;
    } else {
      voice.release();
    }
    over = false;
    refresh();
  },
  () => {
    capturing = true;
    over = voice.playing;
    if (bargeIn) voice.hold(); // the server decides what it was: a request, or nothing
    refresh();
  },
  () => recover(),
);

mic.talkingOver = () => bargeIn && voice.playing;

// Nothing was asked, so Jarvis carries on, unless the user is already talking again.
function carryOn() {
  transcribing = false;
  if (!capturing) voice.release();
}

function state() {
  if (ws?.readyState !== WebSocket.OPEN) return "offline";
  if (capturing) return "listening";
  if (voice.playing && !voice.held) return "speaking";
  if ($("approvals").childElementCount) return "approval";
  if (busy) return "thinking";
  if (transcribing) return "transcribing";
  if (!hearing) return "idle";
  return mic.running ? "ready" : "waiting";
}

function readyHint() {
  if (hearing && mic.stream && !mic.running) return "Click anywhere to let the browser start listening.";
  if (hearing && !mic.stream) return "Allow microphone access in the browser to talk to Jarvis.";
  return "Say “Jarvis”, hold Space to talk, or type below.";
}

// Inside the menu bar application, whose window may be hidden.
function tellApp(message) {
  window.webkit?.messageHandlers?.jarvis?.postMessage(message);
}

function refresh(hint) {
  const s = state();
  document.body.dataset.state = s;
  $("status").textContent = LABELS[s];
  if (hint !== undefined) $("hint").textContent = hint;
  tellApp({ state: s, label: LABELS[s], hearing });
}

function send(event) {
  if (ws?.readyState === WebSocket.OPEN) ws.send(JSON.stringify(event));
}

function line(kind, text) {
  const log = $("log");
  const follow = log.scrollHeight - log.scrollTop - log.clientHeight < 60;
  const p = document.createElement("p");
  p.className = kind;
  p.textContent = text;
  log.append(p);
  if (follow) log.scrollTop = log.scrollHeight;
  return p;
}

function gauge(name, value, warnHigh = true) {
  $(name).textContent = `${Math.round(value)}%`;
  const bar = $(`${name}-bar`);
  bar.style.width = `${value}%`;
  bar.classList.toggle("high", warnHigh ? value > 85 : value < 20);
}

const handlers = {
  hello(e) {
    $("engine").textContent = [e.model, e.stt, e.tts].filter(Boolean).join(" / ");
    bargeIn = e.barge_in;
    mic.onPause = e.smart_turn ? (id, pcm) => {
      send({ type: "pause", id });
      ws.send(pcm);
    } : null;
    refresh(readyHint());
  },
  pause(e) { mic.judge(e.id, e.finished); },
  stopped(e) {
    voice.stop();
    turn = e.turn;
    busy = transcribing = false;
    line("user", e.text);
    refresh("");
  },
  stats(e) {
    gauge("cpu", e.cpu);
    gauge("memory", e.memory);
    gauge("disk", e.disk);
    $("battery-row").hidden = e.battery === null;
    if (e.battery !== null) {
      gauge("battery", e.battery, false);
      if (e.charging) $("battery").textContent += " +";
    }
  },
  user(e) {
    voice.stop();
    turn = e.turn;
    reply = null;
    busy = true;
    transcribing = false;
    line("user", e.text);
    refresh("");
  },
  token(e) {
    reply ??= line("jarvis", "");
    const log = $("log");
    const follow = log.scrollHeight - log.scrollTop - log.clientHeight < 60;
    reply.textContent += e.text;
    if (follow) log.scrollTop = log.scrollHeight;
  },
  reply(e) { line("jarvis", e.text); },
  notice(e) { line("notice", e.text); },
  tool(e) {
    if (e.status === "running") {
      const li = document.createElement("li");
      li.className = "running";
      li.append(e.name, document.createElement("small"));
      li.lastChild.textContent = Object.values(e.args).join(", ");
      $("actions").prepend(li);
      while ($("actions").children.length > 20) $("actions").lastChild.remove();
      reply = null;
    } else {
      const li = $("actions").firstChild;
      li.className = e.status;
      li.lastChild.textContent = e.result.slice(0, 160);
    }
  },
  show(e) {
    const body = $("stage-body");
    $("stage-title").textContent = e.title;
    if (e.image?.startsWith("data:image/")) {
      const img = document.createElement("img");
      img.src = e.image;
      img.alt = e.title;
      body.replaceChildren(img);
    } else if (e.plain) {
      const pre = document.createElement("pre");
      pre.textContent = e.text;
      body.replaceChildren(pre);
    } else {
      body.replaceChildren(...render(e.text ?? ""));
    }
    body.scrollTop = 0;
    $("stage").hidden = false;
    tellApp({ attention: true });
  },
  approval(e) {
    const card = document.createElement("div");
    card.className = "approval";
    card.id = `approval-${e.id}`;
    const title = document.createElement("b");
    title.textContent = "Jarvis asks for approval";
    const action = document.createElement("pre");
    action.textContent = e.action;
    const buttons = [["Deny", false], ["Approve", true]].map(([label, approved]) => {
      const b = document.createElement("button");
      b.type = "button";
      b.textContent = label;
      b.className = approved ? "yes" : "no";
      // Only a real click counts, so scripts cannot approve.
      b.onclick = (event) => event.isTrusted && send({ type: "approval", id: e.id, approved });
      return b;
    });
    const warnings = document.createElement("ul");
    warnings.append(...e.warnings.map((w) => Object.assign(document.createElement("li"), { textContent: w })));
    if (e.warnings.length) {
      card.classList.add("danger");
      title.textContent = "Careful: Jarvis asks for approval";
      buttons[1].disabled = true;
      setTimeout(() => { buttons[1].disabled = false; }, e.delay * 1000 + 100);
    }
    card.append(title, action, warnings, ...buttons);
    $("approvals").append(card);
    buttons[0].focus();
    tellApp({ attention: true });
    refresh();
  },
  approval_closed(e) {
    document.getElementById(`approval-${e.id}`)?.remove();
    refresh();
  },
  speech(e) {
    voice.enqueue(e);
    if (capturing && bargeIn) voice.hold(); // do not start talking over the user
    refresh();
  },
  done() { busy = false; refresh(); },
  ignored(e) {
    if (e.echo) mic.heardItself();
    const talking = voice.playing;
    carryOn();
    refresh(talking ? undefined : e.text ? `Heard “${e.text}”. Start with “Jarvis” to address me.` : "");
  },
  error(e) {
    carryOn();
    line("error", e.text);
    refresh();
  },
};

function connect() {
  ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws`);
  ws.onopen = () => send({ type: "auth", key: localStorage.getItem("jarvis.key") ?? "" });
  ws.onmessage = ({ data }) => {
    const e = JSON.parse(data);
    if (e.turn !== undefined && e.turn < turn) return; // left over from an interrupted turn
    handlers[e.type]?.(e);
  };
  ws.onclose = ({ code }) => {
    busy = false;
    carryOn();
    mic.onPause = null;
    $("approvals").replaceChildren();
    turn = 0;
    if (code === 4401) {
      $("engine").textContent = "locked";
      return refresh("This page has no access. In a terminal, run: jarvis open");
    }
    refresh("Connection lost. Retrying.");
    setTimeout(connect, 2000);
  };
}

function micError(e) {
  line("error", e.name === "NotAllowedError"
    ? "Microphone access was denied. Allow it in the browser's site settings."
    : `Microphone unavailable: ${e.message}`);
}

async function setListening(on) {
  hearing = on;
  $("mic").setAttribute("aria-pressed", on);
  $("mic").textContent = on ? "Stop listening" : "Start listening";
  try {
    if (on) await mic.open();
    else await mic.close();
  } catch (e) {
    micError(e);
    return on && setListening(false);
  }
  mic.handsFree = hearing;
  if (!hearing) {
    capturing = over = false;
    voice.release();
  }
  refresh(readyHint());
}

$("mic").onclick = () => {
  voice.unlock();
  localStorage.setItem("jarvis.listen", hearing ? "off" : "on");
  setListening(!hearing);
};

// Browsers may hold audio back until the first interaction with the page.
for (const type of ["pointerdown", "keydown"]) {
  addEventListener(type, () => {
    voice.unlock();
    if (hearing && !mic.running) mic.resume()?.then(() => refresh(readyHint()));
  }, { capture: true });
}

// Pick the microphone up again after it was unplugged or the computer slept.
let recovering = false;
async function recover() {
  if (!hearing || recovering) return;
  recovering = true;
  await mic.close();
  capturing = over = false;
  voice.release();
  refresh("Microphone lost. Reconnecting.");
  while (hearing) {
    try {
      await mic.open();
      refresh("");
      break;
    } catch {
      await new Promise((r) => setTimeout(r, 3000));
    }
  }
  recovering = false;
}

$("form").onsubmit = (e) => {
  e.preventDefault();
  const text = $("input").value.trim();
  if (!text || ws?.readyState !== WebSocket.OPEN) return;
  voice.unlock();
  send({ type: "text", text });
  $("input").value = "";
};

function interrupt() {
  voice.stop();
  send({ type: "cancel" });
  refresh();
}
$("stop").onclick = interrupt;
$("reset").onclick = () => {
  interrupt();
  send({ type: "reset" });
  $("log").replaceChildren();
  $("actions").replaceChildren();
  $("stage").hidden = true;
};
$("stage-close").onclick = () => { $("stage").hidden = true; };

let spaceDown = false;
const typing = (el) => el.closest("input, button");
async function releaseSpace() {
  if (!spaceDown) return;
  spaceDown = false;
  mic.release();
  capturing = false;
  if (!hearing) await mic.close();
  refresh();
}
addEventListener("keydown", async (e) => {
  if (e.code === "Escape") return interrupt();
  if (e.code !== "Space" || typing(e.target)) return;
  e.preventDefault();
  if (e.repeat || spaceDown) return;
  spaceDown = true;
  voice.unlock();
  voice.stop();
  try {
    await mic.open();
  } catch (err) {
    spaceDown = false;
    return micError(err);
  }
  if (!spaceDown) return; // released while the permission prompt was open
  mic.hold();
  capturing = true;
  refresh();
});
addEventListener("keyup", (e) => { if (e.code === "Space") releaseSpace(); });
addEventListener("blur", releaseSpace);

const tick = () => { $("clock").textContent = new Date().toLocaleTimeString([], { hour12: false }); };
tick();
setInterval(tick, 1000);
startReactor($("reactor"), state, () => Math.max(mic.level, voice.level));
refresh();
connect();
if (localStorage.getItem("jarvis.listen") !== "off") setListening(true);
