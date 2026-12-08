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
  "timestamp": 1733581200450
}
```

| 欄位 | 型別 | 說明 |
| --- | --- | --- |
| `type` | string | 固定為 `"subtitle"`。 |
| `segmentId` | string | 語句識別碼；同一句的辨識及翻譯更新共用此 ID。 |
| `state` | string | `"interim"` 表示辨識或翻譯中的內容；`"final"` 表示翻譯完成。 |
| `sourceLang` | string | 來源語言代碼；未指定時使用 Whisper 偵測結果。 |
| `targetLang` | string | 翻譯目標語言，固定為 `"zh-TW"`。 |
| `sourceText` | string | 語音辨識出的原文。 |
| `translatedText` | string | Ollama 產生的繁體中文譯文。 |
| `timestamp` | number | Unix 毫秒時間戳。 |

辨識完成後，管線先寫入 `state: "interim"` 的封包；Ollama 串流翻譯期間會持續更新同一語句的譯文，完成後以 `state: "final"` 寫入定稿。
