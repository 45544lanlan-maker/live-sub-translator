# 字幕 JSON 通訊協定

Python 翻譯管線將辨識與翻譯結果寫入本機 JSON 檔案，Windows 字幕視窗輪詢該檔案並顯示內容。

## 傳輸方式

- 預設檔案路徑：`windows-client/live-sub.json`。
- 檔案使用 UTF-8 編碼。
- 寫入端先建立同目錄的暫存檔，再以原子替換更新目標檔案，避免讀取到不完整的 JSON。
- `--sub-path` 可指定其他字幕檔路徑。

## 字幕封包

```json
{
  "type": "subtitle",
  "segmentId": "seg-0014",
  "state": "interim",
  "sourceLang": "ja",
  "targetLang": "zh-TW",
  "sourceText": "ちょっと待って",
  "translatedText": "等一下",
  "history": [
    { "segmentId": "seg-0013", "sourceText": "待って", "translatedText": "等等" }
  ],
  "engine": "local",
  "engineLabel": "本機 Ollama (qwen2.5:7b)",
  "timestamp": 1733581200450
}
```

| 欄位 | 型別 | 說明 |
| --- | --- | --- |
| `type` | string | `"subtitle"`；啟動階段會先寫入 `"status"` 封包（載入、暖機、就緒），欄位相同。 |
| `segmentId` | string | 語句識別碼；同一句的辨識及翻譯更新共用此 ID。 |
| `state` | string | `"interim"` 表示辨識或翻譯中的內容；`"final"` 表示翻譯完成；`"loading"` / `"ready"` 僅用於 `type: "status"`。 |
| `sourceLang` | string | 來源語言代碼；未指定時使用 Whisper 偵測結果。 |
| `targetLang` | string | 翻譯目標語言，固定為 `"zh-TW"`。 |
| `sourceText` | string | 語音辨識、官方字幕或動態歌詞原文。 |
| `translatedText` | string | Gemini 或 Ollama 產生的台灣繁體中文譯文。 |
| `history` | array | 最近幾句已定稿的 `segmentId`、`sourceText`、`translatedText`，供視窗顯示上文。 |
| `engine` | string | 僅 `final` 封包：`"local"` 或 `"cloud"`，表示譯文來源。 |
| `engineLabel` | string | 僅 `final` 封包：引擎與模式說明（如 `⚡ Gemini 3.5 Flash-Lite`、`💻 本機 Ollama`、`🎵 歌詞跟隨`、`🎬 官方字幕`）。 |
| `latencyMs` | number | 僅 `final` 封包（選用）：本句翻譯耗時（毫秒）。 |
| `timestamp` | number | Unix 毫秒時間戳。 |

辨識完成後，管線先寫入 `state: "interim"` 的封包；Ollama 串流翻譯期間會持續更新同一語句的譯文，完成後以 `state: "final"` 寫入定稿。

語意校準可能在下一句定稿後回頭修改前一句譯文，此時會重寫目前這一句的 `final` 封包，並在 `history` 中帶入更新後的前一句譯文。
