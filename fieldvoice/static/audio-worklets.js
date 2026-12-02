// Two small audio processors that run off the main thread.

// 1) Capture: takes the mic (plus optional test noise) at the browser's rate,
//    downsamples to 16 kHz, converts to 16-bit PCM, posts ~40 ms chunks.
class CaptureProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.ratio = sampleRate / 16000;
    this.pos = 0;
    this.out = new Int16Array(640); // 40 ms at 16 kHz
    this.n = 0;
  }
  process(inputs) {
    const ch = inputs[0] && inputs[0][0];
    if (!ch) return true;
    // simple decimation with averaging (good enough for speech)
    while (this.pos < ch.length) {
      const start = Math.floor(this.pos);
      const end = Math.min(ch.length, Math.floor(this.pos + this.ratio));
      let sum = 0, cnt = 0;
      for (let i = start; i < Math.max(end, start + 1); i++) { sum += ch[i]; cnt++; }
      const s = Math.max(-1, Math.min(1, sum / cnt));
      this.out[this.n++] = s < 0 ? s * 0x8000 : s * 0x7fff;
      if (this.n === this.out.length) {
        this.port.postMessage(this.out.buffer.slice(0));
        this.n = 0;
      }
      this.pos += this.ratio;
    }
    this.pos -= ch.length;
    return true;
  }
}
registerProcessor("capture-processor", CaptureProcessor);

// 2) Playback: a queue of 24 kHz float samples. "clear" empties it instantly,
//    which is what makes barge-in feel immediate.
class PlaybackProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.queue = [];
    this.cur = null;
    this.idx = 0;
    this.playing = false;
    this.port.onmessage = (e) => {
      if (e.data === "clear") { this.queue = []; this.cur = null; this.idx = 0; }
      else this.queue.push(e.data);
    };
  }
  process(_, outputs) {
    const out = outputs[0][0];
    let i = 0;
    while (i < out.length) {
      if (!this.cur || this.idx >= this.cur.length) {
        this.cur = this.queue.shift() || null;
        this.idx = 0;
        if (!this.cur) break;
      }
      out[i++] = this.cur[this.idx++];
    }
    for (; i < out.length; i++) out[i] = 0;
    const nowPlaying = !!this.cur || this.queue.length > 0;
    if (nowPlaying !== this.playing) { this.playing = nowPlaying; this.port.postMessage({ playing: nowPlaying }); }
    return true;
  }
}
registerProcessor("playback-processor", PlaybackProcessor);
