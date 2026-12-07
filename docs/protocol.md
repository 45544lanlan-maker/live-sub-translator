# Live Sub Translator 通訊協定（v0.1）

本文件定義音訊擷取端、Java 核心辨識翻譯管線（`core-pipeline`）與各平台字幕疊加層（`shared-ui`、`windows-client`、`android-client`）之間的資料格式與傳輸方式。

## 1. 音訊串流規格（Audio Input）

音訊擷取端傳送給 `core-pipeline` 的原始音訊統一採用無壓縮 PCM 格式，以降低編解碼延遲：

| 參數 | 規格 | 說明 |
| --- | --- | --- |
| 編碼格式 | Linear PCM（Signed 16-bit） | 無檔頭（Raw PCM） |
| 取樣率（Sample Rate） | `16000 Hz`（16 kHz） | 符合主流語音辨識（ASR）模型輸入標準 |
| 聲道數（Channels） | `1`（Mono 單聲道） | 若來源為立體聲需先混音為單聲道 |
| 位元組序（Endianness） | Little-Endian（`PCM_S16LE`） | 每個樣本佔 2 Bytes |
| 建議封包間隔 | `20 ms` ~ `100 ms` | 例如 40 ms 對應 640 個樣本（1,280 Bytes） |

## 2. 控制指令（Control Messages）

用戶端或控制器透過 JSON 文字訊息控制管線狀態與語言設定：

### 啟動／更新設定（`config`）

```json
{
  "type": "config",
  "sourceLang": "ja",
  "targetLang": "zh-TW",
  "enableInterim": true
}
```

### 停止串流（`stop`）

```json
{
  "type": "stop",
  "reason": "user_requested"
}
```

## 3. 字幕輸出封包（Subtitle Output）

`core-pipeline` 產出辨識與翻譯結果後，統一封裝為以下 JSON 結構：

```json
{
  "type": "subtitle",
  "segmentId": "seg-0014",
  "state": "interim",
  "sourceLang": "ja",
  "targetLang": "zh-TW",
  "sourceText": "ちょっと待って、さっきのプレイ",
  "translatedText": "等一下，剛剛那波操作",
  "timestamp": 1733581200450
}
```

### 欄位定義

| 欄位名稱 | 型別 | 必填 | 說明 |
| --- | --- | --- | --- |
| `type` | `string` | 是 | 固定為 `"subtitle"` |
| `segmentId` | `string` | 是 | 同一句話的識別碼；草稿更新至定稿時維持相同 ID |
| `state` | `string` | 是 | `"interim"`（辨識中草稿，前端以淺藍色顯示）或 `"final"`（句尾定稿，前端以純白色顯示） |
| `sourceLang` | `string` | 否 | 辨識出的原文語言代碼（如 `"ja"`、`"en"`） |
| `targetLang` | `string` | 否 | 翻譯目標語言代碼（預設 `"zh-TW"`） |
| `sourceText` | `string` | 是 | 語音辨識原文（若無內容則傳空字串 `""`） |
| `translatedText` | `string` | 是 | 翻譯後字幕（若清空畫面則傳空字串 `""`） |
| `timestamp` | `number` | 否 | 產生該封包的 Unix 毫秒時間戳 |

## 4. 傳輸通道對應

不同平台用戶端依環境支援度採用對應的接收方式：

1. **WebSocket 雙向傳輸（`shared-ui` / `android-client`）**
   - 預設端點：`ws://127.0.0.1:8765/ws`
   - Binary Frame：傳送第 1 節定義的 16 kHz PCM 音訊區塊。
   - Text Frame：傳送第 2 節控制指令與第 3 節字幕 JSON 封包。
2. **本機檔案輪詢（`windows-client/overlay.ps1`）**
   - 檔案路徑：`windows-client/live-sub.json`（UTF-8 無 BOM 編碼）。
   - 寫入方式：`core-pipeline` 應先寫入暫存檔（如 `live-sub.json.tmp`），再以原子重新命名（Atomic Move）覆蓋 `live-sub.json`，避免 PowerShell 讀取到寫入一半的殘缺 JSON。
