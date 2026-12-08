// Whisper 辨識 Worker：模型載入與推論都在這裡，不會卡住主頁面。
// 主執行緒保證一次只送一個 asr 工作，所以這裡不需要自己排隊。
import { pipeline, env } from "https://cdn.jsdelivr.net/npm/@huggingface/transformers@3.1.2";
env.allowLocalModels = false;

let transcriber = null;

self.onmessage = async (e) => {
  const m = e.data;

  if (m.type === "load") {
    try {
      if (transcriber && typeof transcriber.dispose === "function") {
        await transcriber.dispose().catch(() => {});
      }
      transcriber = null;
      // WebGPU 編碼器必須使用 fp32，避免部分 Windows 顯卡驅動在 fp16 模式下輸出空結果
      const dtype = m.device === "webgpu"
        ? { encoder_model: "fp32", decoder_model_merged: "q8" }
        : { encoder_model: "q8", decoder_model_merged: "q8" };
      transcriber = await pipeline("automatic-speech-recognition", m.modelId, {
        dtype,
        device: m.device,
        progress_callback: (p) => {
          if (p.status === "progress" && p.file) {
            self.postMessage({ type: "progress", file: p.file, progress: p.progress || 0 });
          }
        }
      });
      self.postMessage({ type: "ready" });
    } catch (err) {
      self.postMessage({ type: "load-error", message: err?.message || String(err) });
    }
    return;
  }

  if (m.type === "asr") {
    if (!transcriber) {
      self.postMessage({ type: "asr-error", id: m.id, message: "模型尚未載入" });
      return;
    }
    try {
      const opts = {
        task: "transcribe",
        return_timestamps: false,
        condition_on_prev_tokens: false,
        no_repeat_ngram_size: 3
      };
      if (m.lang) opts.language = m.lang;
      const result = await transcriber(m.audio, opts);
      self.postMessage({ type: "result", id: m.id, text: (result.text || "").trim() });
    } catch (err) {
      self.postMessage({ type: "asr-error", id: m.id, message: err?.message || String(err) });
    }
  }
};