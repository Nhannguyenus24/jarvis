// Forwards microphone samples to the page in 32 ms frames (512 samples at 16 kHz).
class MicProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.frame = new Float32Array(512);
    this.used = 0;
  }
  process([input]) {
    const samples = input[0];
    if (!samples) return true;
    for (const s of samples) {
      this.frame[this.used++] = s;
      if (this.used === this.frame.length) {
        this.port.postMessage(this.frame.slice());
        this.used = 0;
      }
    }
    return true;
  }
}
registerProcessor("mic", MicProcessor);
