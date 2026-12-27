const RATE = 16000;
const FRAME_MS = 32;
const frames = (ms) => Math.round(ms / FRAME_MS);
// How much silence ends an utterance.
const PAUSE = frames(320); // ask Smart Turn whether that was the end
const SURE = frames(480); // it was
const UNKNOWN = frames(800); // nobody can tell
const UNFINISHED = frames(1600); // it was not: leave time to think
const rms = (frame) => Math.sqrt(frame.reduce((sum, s) => sum + s * s, 0) / frame.length);

/**
 * Decides whether a frame is louder than the room. The floor is the quietest moment
 * of the last few seconds, so a fan or air conditioner that starts up is soon treated
 * as background, while speech, which always has short gaps, is not.
 */
export class SoundDetector {
  constructor() {
    this.smooth = 0;
    this.blocks = []; // quietest level of each ~0.5 s block
    this.min = Infinity;
    this.count = 0;
  }

  get floor() {
    return Math.min(this.min, ...this.blocks);
  }

  isLoud(energy) {
    this.smooth = this.count || this.blocks.length ? this.smooth * 0.6 + energy * 0.4 : energy;
    this.min = Math.min(this.min, this.smooth);
    if (++this.count >= 16) {
      this.blocks.push(this.min);
      if (this.blocks.length > 6) this.blocks.shift();
      this.min = this.smooth;
      this.count = 0;
    }
    return energy > Math.max(0.008, this.floor * 2.5);
  }
}

function toPcm(chunks) {
  const pcm = new Int16Array(chunks.length * 512);
  chunks.forEach((f, i) => f.forEach((s, j) => {
    pcm[i * 512 + j] = Math.max(-1, Math.min(1, s)) * 32767;
  }));
  return pcm.buffer;
}

/** Microphone with an adaptive energy gate that cuts speech into utterances. */
export class Microphone {
  constructor(onUtterance, onSpeechStart, onLost = () => {}) {
    this.onPause = null; // (id, pcm) => a call to judge(id, finished) later on
    this.pauses = 0;
    this.talkingOver = () => false; // whether Jarvis itself is audible right now
    this.guard = 1.5; // how much louder than usual one must be to interrupt
    this.onUtterance = onUtterance;
    this.onLost = onLost;
    this.onSpeechStart = onSpeechStart;
    this.level = 0;
    this.detector = new SoundDetector();
    this.handsFree = false;
    this.held = false;
    this.clear();
  }

  clear() {
    this.frames = [];
    this.preroll = [];
    this.voiced = 0;
    this.silent = 0;
    this.finished = null;
  }

  /** Smart Turn's answer. Ignored when the user has gone on talking since. */
  judge(id, finished) {
    if (id === this.pauses && this.frames.length && this.silent >= PAUSE) this.finished = finished;
  }

  /** What was taken for an interruption was Jarvis's own voice: be less sensitive. */
  heardItself() {
    this.guard = Math.min(6, this.guard * 1.5);
  }

  async open() {
    this.opening ??= this.#open().catch((e) => {
      this.opening = null;
      throw e;
    });
    return this.opening;
  }

  async #open() {
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    });
    const ctx = new AudioContext({ sampleRate: RATE });
    await ctx.audioWorklet.addModule("mic-worklet.js");
    const node = new AudioWorkletNode(ctx, "mic");
    node.port.onmessage = ({ data }) => this.feed(data);
    ctx.createMediaStreamSource(stream).connect(node);
    stream.getAudioTracks()[0].onended = () => this.onLost(); // unplugged or revoked
    this.stream = stream;
    this.ctx = ctx;
  }

  /** Release the microphone, so the browser's recording indicator goes away. */
  async close() {
    const opening = this.opening;
    this.opening = null;
    this.level = 0;
    this.clear();
    await opening?.catch(() => {});
    this.stream?.getTracks().forEach((t) => t.stop());
    await this.ctx?.close();
    this.stream = this.ctx = null;
  }

  /** False while the browser waits for a click before it lets audio run. */
  get running() {
    return this.ctx?.state === "running";
  }

  resume() {
    return this.ctx?.resume();
  }

  hold() {
    this.clear();
    this.held = true;
  }

  release() {
    if (!this.held) return;
    this.held = false;
    this.finish(true);
  }

  feed(frame) {
    const energy = rms(frame);
    this.level = Math.max(energy * 6, this.level * 0.85);
    if (this.held) {
      this.frames.push(frame);
      if (this.frames.length * FRAME_MS > 55000) this.release();
      return;
    }
    if (!this.handsFree) return;

    const loud = this.detector.isLoud(energy);
    if (!this.frames.length) {
      this.preroll.push(frame);
      // Over Jarvis's own voice, what echo cancellation leaves behind is short and
      // faint. So ask for more there, and allow for the dips between syllables.
      const over = this.talkingOver();
      while (this.preroll.length > (over ? 22 : 12)) this.preroll.shift(); // keep ~0.4 s before onset
      if (over) this.voiced = Math.max(0, this.voiced + (loud && energy > 0.012 * this.guard ? 1 : -0.5));
      else this.voiced = loud ? this.voiced + 1 : 0;
      if (this.voiced >= (over ? 8 : 3)) {
        this.frames = this.preroll;
        this.preroll = [];
        this.silent = 0;
        this.onSpeechStart();
      }
      return;
    }
    this.frames.push(frame);
    this.silent = loud ? 0 : this.silent + 1;
    if (loud) {
      this.voiced++;
      this.finished = null;
    }
    if (this.silent === PAUSE && this.onPause) this.onPause(++this.pauses, toPcm(this.frames.slice(-frames(8000))));
    const enough = this.finished === null ? UNKNOWN : this.finished ? SURE : UNFINISHED;
    if (this.silent > enough || this.frames.length * FRAME_MS > 30000) this.finish(false);
  }

  finish(pushToTalk) {
    const { frames, voiced } = this;
    this.clear();
    if (!pushToTalk && voiced * FRAME_MS < 200) return this.onUtterance(null, false);
    this.onUtterance(frames.length ? toPcm(frames) : null, pushToTalk);
  }
}

/** Plays speech clips in order; falls back to the browser's own voices. */
export class Voice {
  constructor(onIdle) {
    this.onIdle = onIdle;
    this.queue = [];
    this.playing = false;
    this.held = false; // waiting while the user talks
    this.epoch = 0;
  }

  unlock() {
    if (!this.ctx) {
      this.ctx = new AudioContext();
      this.analyser = this.ctx.createAnalyser();
      this.analyser.fftSize = 512;
      this.samples = new Float32Array(512);
      this.analyser.connect(this.ctx.destination);
    }
    return this.held ? Promise.resolve() : this.ctx.resume();
  }

  /** Pause mid-word, so the user can talk. Noise must not silence Jarvis for good. */
  hold(limit = 15000) {
    if (!this.playing || this.held || this.gaveUp) return;
    this.held = true;
    this.ctx?.suspend();
    window.speechSynthesis?.pause();
    this.timer = setTimeout(() => {
      this.release();
      this.gaveUp = true;
    }, limit);
  }

  /** Go on where it stopped. */
  release() {
    clearTimeout(this.timer);
    this.gaveUp = false;
    if (!this.held) return;
    this.held = false;
    this.ctx?.resume();
    window.speechSynthesis?.resume();
  }

  get level() {
    if (!this.playing || this.held) return 0;
    if (!this.source) return 0.3 + 0.2 * Math.sin(performance.now() / 90);
    this.analyser.getFloatTimeDomainData(this.samples);
    return rms(this.samples) * 4;
  }

  enqueue(clip) {
    this.queue.push(clip);
    if (!this.playing) this.#drain();
  }

  stop() {
    this.epoch++;
    this.queue = [];
    this.playing = false;
    this.source?.stop();
    this.source = null;
    window.speechSynthesis?.cancel();
    this.release();
  }

  async #drain() {
    const epoch = this.epoch;
    this.playing = true;
    while (this.queue.length && epoch === this.epoch) {
      const clip = this.queue.shift();
      try {
        await (clip.wav ? this.#play(clip.wav, epoch) : this.#browserSpeak(clip));
      } catch (e) {
        console.warn("Playback failed", e);
      }
    }
    if (epoch !== this.epoch) return;
    this.playing = false;
    this.onIdle();
  }

  async #play(base64, epoch) {
    this.unlock().catch(() => {});
    // Without a user gesture the browser keeps audio suspended; do not hang on it.
    for (let waited = 0; this.ctx.state !== "running" && (this.held || waited < 200);) {
      if (!this.held) waited += 50;
      await new Promise((r) => setTimeout(r, 50));
    }
    if (this.ctx.state !== "running") return;
    const bytes = Uint8Array.from(atob(base64), (c) => c.charCodeAt(0));
    const buffer = await this.ctx.decodeAudioData(bytes.buffer);
    if (epoch !== this.epoch) return;
    await new Promise((resolve) => {
      const source = this.ctx.createBufferSource();
      source.buffer = buffer;
      source.connect(this.analyser);
      source.onended = resolve;
      this.source = source;
      source.start();
    });
    if (epoch === this.epoch) this.source = null;
  }

  #browserSpeak({ text, language }) {
    if (!window.speechSynthesis) return;
    return new Promise((resolve) => {
      const u = new SpeechSynthesisUtterance(text);
      u.lang = language === "vi" ? "vi-VN" : "en-GB";
      const voices = speechSynthesis.getVoices().filter((v) => v.lang.replace("_", "-") === u.lang);
      const voice = voices.find((v) => /\bmale\b|daniel|george|ryan|thomas/i.test(v.name)) ?? voices[0];
      if (voice) u.voice = voice;
      u.onend = u.onerror = resolve;
      speechSynthesis.speak(u);
    });
  }
}
