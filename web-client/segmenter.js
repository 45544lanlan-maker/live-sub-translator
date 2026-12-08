// 語音切句器：自適應底噪 VAD + 預錄緩衝 + 停頓/超長定稿 + 草稿排程。
// 不依賴 DOM，瀏覽器（index.html）與 Node（測試）都能直接使用。
//
// 用法：每收到一個 64ms 音訊區塊就呼叫 push(block, rms)，
//   - 有定稿時用 hasFinal()/takeFinal() 取出（優先處理）
//   - 空檔時用 takeInterim() 取得「目前累積的整句音訊」做草稿辨識

export function createSegmenter(options = {}) {
  const c = {
    blockMs: 64,            // 每個區塊長度（audio-worklet 以 1024 samples @16kHz 為一塊）
    minRms: 0.0025,         // 絕對音量下限
    noiseMult: 2.5,         // 音量需高於「底噪 × 此倍數」才算說話（背景音樂下自動抬高門檻）
    floorWindow: 40,        // 底噪以最近約 2.5 秒的音量估計
    floorPercentile: 0.2,   // 取第 20 百分位：說話有起伏、音樂/環境音穩定，低百分位會落在穩定的背景上
    floorMax: 0.03,         // 底噪估計上限，避免被持續大聲的音樂把門檻推到無法說話
    prerollBlocks: 6,       // 說話前保留約 380ms，避免句首被吃掉
    onsetBlocks: 2,         // 連續 2 塊超過門檻才算開始說話（過濾單一爆音）
    pauseMs: 700,           // 停頓這麼久就定稿
    maxBlocks: 109,         // 約 7 秒：超長句強制定稿
    minFirstBlocks: 9,      // 約 0.58 秒後才開始做草稿辨識
    interimStepBlocks: 6,   // 每新增約 0.38 秒音訊才再做一次草稿
    overlapBlocks: 5,       // 強制切段時，下一句帶入前一句尾巴約 0.32 秒，避免詞被切斷
    trimKeepSilence: 2,     // 定稿時尾端最多保留 2 塊靜音
    onSegmentStart: null,   // (segId) => void
    ...options
  };

  let segId = 0;
  let active = false;
  let blocks = [];
  let preroll = [];
  let silence = 0;
  let onset = 0;
  let lastInterimLen = 0;
  let floor = 0.002;
  const history = [];
  const finals = [];

  function concat(list) {
    let total = 0;
    for (const b of list) total += b.length;
    const out = new Float32Array(total);
    let off = 0;
    for (const b of list) { out.set(b, off); off += b.length; }
    return out;
  }

  function startSegment(initial) {
    active = true;
    segId++;
    blocks = initial;
    silence = 0;
    onset = 0;
    lastInterimLen = 0;
    if (c.onSegmentStart) c.onSegmentStart(segId);
  }

  function commit(forced) {
    // 尾端靜音只留一點點，縮短送進 Whisper 的音訊並減少幻聽
    const trim = Math.max(0, silence - c.trimKeepSilence);
    const keep = Math.max(1, blocks.length - trim);
    finals.push({ segId, audio: concat(blocks.slice(0, keep)), forced });

    if (forced) {
      const tail = blocks.slice(-c.overlapBlocks);
      startSegment(tail);
      lastInterimLen = tail.length;
    } else {
      active = false;
      blocks = [];
      silence = 0;
      onset = 0;
      preroll = [];
    }
  }

  return {
    push(block, rms) {
      // 最小統計法估計底噪：持續的背景音樂會讓底噪上升，門檻跟著抬高，只有明顯高過背景的聲音才算說話
      history.push(rms);
      if (history.length > c.floorWindow) history.shift();
      if (history.length >= 10) {
        const sorted = history.slice().sort((a, b) => a - b);
        const est = sorted[Math.floor((sorted.length - 1) * c.floorPercentile)];
        floor = Math.min(c.floorMax, Math.max(0.0005, est));
      }
      const threshold = Math.max(c.minRms, floor * c.noiseMult);
      const speech = rms >= threshold;

      if (!active) {
        preroll.push(block);
        if (preroll.length > c.prerollBlocks + c.onsetBlocks) preroll.shift();
        onset = speech ? onset + 1 : 0;
        if (onset >= c.onsetBlocks) {
          const initial = preroll;
          preroll = [];
          startSegment(initial);
        }
        return { speech, threshold };
      }

      blocks.push(block);
      silence = speech ? 0 : silence + 1;
      if (silence * c.blockMs >= c.pauseMs) commit(false);
      else if (blocks.length >= c.maxBlocks) commit(true);
      return { speech, threshold };
    },

    hasFinal() { return finals.length > 0; },
    takeFinal() { return finals.shift(); },

    /** 需要草稿辨識時回傳 { segId, audio }，否則 null。呼叫後會記錄已處理長度。 */
    takeInterim() {
      if (!active) return null;
      if (blocks.length < c.minFirstBlocks) return null;
      if (blocks.length - lastInterimLen < c.interimStepBlocks) return null;
      if (silence >= 3) return null; // 已在停頓中，文字不會再變，等定稿即可
      lastInterimLen = blocks.length;
      return { segId, audio: concat(blocks) };
    },

    /** 清空音訊狀態但保留句子編號（編號必須單調遞增）。 */
    reset() {
      active = false;
      blocks = [];
      preroll = [];
      silence = 0;
      onset = 0;
      lastInterimLen = 0;
      history.length = 0;
      finals.length = 0;
    },

    get segId() { return segId; },
    get active() { return active; },
    get noiseFloor() { return floor; }
  };
}