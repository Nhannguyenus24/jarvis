import assert from "node:assert/strict";
import { test } from "node:test";
import { Microphone, Voice } from "../jarvis/web/audio.js";

const frame = (level) => Float32Array.from({ length: 512 }, () => (Math.random() * 2 - 1) * level * Math.sqrt(3));
const seconds = (s) => Math.round((s * 1000) / 32);

function rig() {
  const heard = [];
  const mic = new Microphone((pcm) => pcm && heard.push(pcm.byteLength / 2 / 16000), () => {});
  mic.handsFree = true;
  const play = (s, level) => { for (let i = 0; i < seconds(s); i++) mic.feed(frame(typeof level === "function" ? level(i) : level)); };
  // Syllables with short dips, as in real speech.
  const speech = (loud, room) => (i) => (i % 8 < 6 ? loud : room);
  return { mic, heard, play, speech };
}

test("a quiet room sends nothing", () => {
  const { heard, play } = rig();
  play(20, 0.002);
  assert.deepEqual(heard, []);
});

test("speech is captured whole, with its onset, then listening resumes", () => {
  const { heard, play, speech } = rig();
  for (let i = 0; i < 2; i++) {
    play(3, 0.002);
    play(2, speech(0.08, 0.002));
  }
  play(2, 0.002);
  assert.equal(heard.length, 2);
  for (const s of heard) assert.ok(s > 2.2 && s < 3.6, `${s}s`);
});

test("a steady fan becomes background, and speech over it is still heard", () => {
  const { heard, play, speech } = rig();
  play(3, 0.002);
  play(15, 0.03);
  const before = heard.length;
  assert.ok(before <= 1);
  play(10, 0.03);
  assert.equal(heard.length, before);
  play(2, speech(0.2, 0.03));
  play(2, 0.03);
  assert.equal(heard.length, before + 1);
});

test("a click or knock is ignored", () => {
  const { heard, play } = rig();
  play(3, 0.002);
  play(0.13, 0.3);
  play(3, 0.002);
  assert.deepEqual(heard, []);
});

// Smart Turn's answer arrives a frame later, as it does over the network.
function judged(finished) {
  const r = rig();
  r.asked = 0;
  r.mic.onPause = (id, pcm) => {
    r.asked++;
    assert.ok(pcm.byteLength <= 8 * 16000 * 2);
    queueMicrotask(() => r.mic.judge(id, finished));
  };
  r.wait = async (s) => { // returns how long it stayed silent before the sentence was sent
    for (let i = 0; i < seconds(s); i++) {
      r.mic.feed(frame(0.002));
      await null;
      if (r.heard.length) return (i * 32) / 1000;
    }
    return null;
  };
  return r;
}

test("a finished sentence is sent sooner, an unfinished one gets time to think", async () => {
  const times = [];
  for (const finished of [true, undefined, false]) {
    const r = judged(finished ?? null);
    r.play(3, 0.002);
    r.play(2, r.speech(0.08, 0.002));
    times.push(await r.wait(4));
    assert.equal(r.asked, 1);
  }
  assert.ok(times[0] < 0.6 && times[1] > 0.7 && times[1] < 0.95 && times[2] > 1.4 && times[2] < 1.8, `${times}`);
});

test("going on after a pause keeps one sentence, and an old answer is ignored", async () => {
  const r = judged(false);
  r.play(3, 0.002);
  r.play(1, r.speech(0.08, 0.002));
  assert.equal(await r.wait(1.2), null);
  const old = r.mic.pauses;
  r.play(1, r.speech(0.08, 0.002));
  r.mic.judge(old, true);
  assert.equal(r.mic.finished, null);
  await r.wait(4);
  assert.equal(r.heard.length, 1);
  assert.ok(r.heard[0] > 3);
});

test("talking over Jarvis takes more than an echo", () => {
  const { mic, play, speech } = rig();
  let starts = 0;
  mic.onSpeechStart = () => starts++;
  mic.talkingOver = () => true;
  play(3, 0.002);
  play(4, speech(0.014, 0.002)); // what echo cancellation leaves
  play(0.13, 0.3); // a cough
  play(1, 0.002);
  assert.equal(starts, 0);
  play(0.6, speech(0.08, 0.002));
  assert.equal(starts, 1);
});

class FakeContext {
  state = "running";
  destination = {};
  sources = [];
  createAnalyser() { return { connect() {}, getFloatTimeDomainData() {} }; }
  createBufferSource() {
    const source = { connect() {}, start() {}, stop() { this.onended?.(); } };
    this.sources.push(source);
    return source;
  }
  async decodeAudioData() { return {}; }
  async resume() { this.state = "running"; }
  async suspend() { this.state = "suspended"; }
}
const later = (ms) => new Promise((r) => setTimeout(r, ms));

test("Jarvis pauses for the user and goes on without losing a sentence", async () => {
  globalThis.AudioContext = FakeContext;
  globalThis.window = {};
  let idle = 0;
  const voice = new Voice(() => idle++);
  voice.enqueue({ wav: "AA==" });
  await later(5);
  voice.enqueue({ wav: "AA==" });
  voice.hold();
  assert.equal(voice.ctx.state, "suspended");
  voice.unlock(); // a click elsewhere on the page does not end the pause
  assert.equal(voice.ctx.state, "suspended");
  voice.ctx.sources[0].onended();
  await later(300);
  assert.equal(voice.ctx.sources.length, 1); // the next sentence waits
  voice.release();
  await later(80);
  assert.equal(voice.ctx.sources.length, 2);
  voice.ctx.sources[1].onended();
  await later(5);
  assert.equal(idle, 1);
});

test("a pause ends by itself, and stopping while paused does not mute the next reply", async () => {
  globalThis.AudioContext = FakeContext;
  globalThis.window = {};
  const voice = new Voice(() => {});
  voice.enqueue({ wav: "AA==" });
  await later(5);
  voice.hold(20);
  await later(40);
  assert.equal(voice.held, false);
  voice.hold();
  assert.equal(voice.held, false); // the same noise cannot pause it again
  voice.release();
  voice.hold();
  assert.equal(voice.held, true);
  voice.stop();
  assert.equal(voice.held, false);
  assert.equal(voice.ctx.state, "running");
});
