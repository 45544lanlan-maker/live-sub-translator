// 在音訊執行緒收音：每累積 1024 samples（16kHz 下 = 64ms）就把一塊音訊與 RMS 丟回主執行緒。
// 主執行緒即使忙碌也不會造成漏音，因為這裡獨立於主執行緒運作。
class CaptureProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.size = 1024;
    this.buf = new Float32Array(this.size);
    this.n = 0;
  }

  process(inputs) {
    const ch = inputs[0] && inputs[0][0];
    if (!ch) return true;
    for (let i = 0; i < ch.length; i++) {
      // 防削波：把超出範圍的放大訊號限幅，避免爆音變成雜訊
      let s = ch[i];
      if (s > 0.98) s = 0.98; else if (s < -0.98) s = -0.98;
      this.buf[this.n++] = s;
      if (this.n === this.size) {
        let sum = 0;
        for (let k = 0; k < this.size; k++) sum += this.buf[k] * this.buf[k];
        const block = this.buf;
        this.port.postMessage({ block, rms: Math.sqrt(sum / this.size) }, [block.buffer]);
        this.buf = new Float32Array(this.size);
        this.n = 0;
      }
    }
    return true;
  }
}
registerProcessor("capture-processor", CaptureProcessor);