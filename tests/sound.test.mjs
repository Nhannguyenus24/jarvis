import assert from "node:assert/strict";
import { test } from "node:test";
import { Microphone } from "../jarvis/web/audio.js";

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
