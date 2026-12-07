# Live Sub Translator 通訊協定規格（v0.1）

本文件定義「音訊擷取端」、「Java 核心辨識與 AI 翻譯服務」與「JS 字幕疊加介面」之間的資料交換標準。

---

## 1. 音訊傳輸規格（Audio Format）

端側擷取到直播、串流或本機影片音訊後，統一轉為以下 PCM 格式送出：

- **取樣率（Sample Rate）**：`16000 Hz`
- **聲道數（Channels）**：`1`（單聲道 Mono）
- **位元深度（Bit Depth）**：`16-bit signed`（Little-Endian）
- **傳輸方式**：透過 WebSocket（預設 `ws://127.0.0.1:8765/ws`）以二進位封包（Binary Frame）持續送出切片。

---

## 2. 控制指令規格（Control Commands）

前端介面或客戶端透過 WebSocket 傳送 UTF-8 JSON 文字給核心服務：

```json
{
  "type": "command",
  "command": "start_session",
  "sourceLang": "ja",
  "targetLang": "zh-TW",
  "aiOptions": {
    "useContextWindow": true,
    "style": "natural_colloquial",
    "glossary": {
      "gg": "GG"
    }
  }
}
```

- `command` 可用值：
  - `start_session`：開始翻譯工作階段
  - `update_config`：翻譯進行中切換語言、風格或術語表
  - `stop_session`：停止翻譯工作階段
  - `reset_context`：切換直播台或影片片段時，清空舊的 AI 上下文記憶
- `sourceLang` 可用值：`en`（英文）、`ja`（日文）、`ko`（韓文）
- `targetLang` 預設值：`zh-TW`（繁體中文）

---

## 3. 字幕推送格式（Subtitle JSON）

核心服務完成語音辨識與 AI 翻譯後，透過 WebSocket 推送此結構給字幕疊加層：

```json
{
  "type": "subtitle",
  "utteranceId": "utt-001",
  "state": "interim",
  "sourceLang": "ja",
  "targetLang": "zh-TW",
  "sourceText": "ちょっと待って",
  "translatedText": "等一下",
  "timestampMs": 12500
}
```

- `utteranceId`：同一句話的唯一編號（同一句從草稿更新到定稿時編號不變，方便前端原地覆蓋更新）。
- `state`：
  - `interim`：辨識與翻譯進行中的草稿（字還會變動）。
  - `final`：該句講完並確認定稿（鎖定顯示，並納入後續句子的 AI 上下文）。
- `timestampMs`：時間戳記（毫秒），用於直播即時顯示與本機影片時間軸對齊。