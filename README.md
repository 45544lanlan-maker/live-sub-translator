# Live Sub Translator

即時語音辨識與雙語字幕翻譯工具，提供**永遠置頂、半透明、可自由拖曳**的桌面與行動端懸浮字幕疊加層。

## 目前架構與目錄結構

```text
live-sub-translator/
├── docs/
│   └── protocol.md          # 音訊格式（16 kHz 單聲道 PCM）與字幕 JSON 通訊協定
├── shared-ui/               # 網頁版字幕疊加層介面（HTML/CSS/JS，支援 WebSocket 與 ?demo=1）
│   ├── index.html
│   ├── overlay.css
│   └── overlay.js
├── windows-client/          # Windows 桌面端置頂透明字幕視窗
│   └── overlay.ps1          # PowerShell + .NET WinForms 視窗，支援即時讀檔與測試循環
├── core-pipeline/           # [開發中] Java 核心音訊處理、語音轉文字與翻譯推送服務
└── android-client/          # [規劃中] Android 懸浮視窗用戶端（Java）
```

## 快速啟動（Windows 置頂字幕視窗）

Windows 端採用系統內建 PowerShell 與 .NET WinForms 實作，不需安裝額外套件即可執行：

```powershell
powershell -ExecutionPolicy Bypass -File .\windows-client\overlay.ps1
```

### 操作與顯示說明

- **自動置頂**：啟動後顯示於螢幕下方，並保持在一般視窗上方。
- **自由拖曳**：按住字幕視窗並拖曳即可調整顯示位置。
- **滑鼠穿透**：按 `Ctrl + Alt + T` 切換穿透，按一次恢復拖曳操作。
- **關閉視窗**：按 `Esc` 鍵，或於終端機按 `Ctrl + C`。
- **即時連動模式**：當 `windows-client/live-sub.json` 存在時，視窗會讀取原文與譯文；`interim` 草稿以淺藍色顯示，`final` 定稿以白色顯示，定稿約 5.5 秒後自動清除。
- **Demo 預覽**：執行 `powershell -ExecutionPolicy Bypass -File .\windows-client\overlay.ps1 -Demo` 可在沒有字幕檔時播放測試字幕。
- **進階參數**：可指定字幕檔、視窗寬度、透明度與定稿停留時間，例如：

  ```powershell
  powershell -ExecutionPolicy Bypass -File .\windows-client\overlay.ps1 -WidthRatio 0.60 -Opacity 0.92 -FinalDisplaySeconds 8
  ```

  支援的參數：`-SubtitlePath`（預設為 `windows-client/live-sub.json`）、`-WidthRatio`（螢幕寬度比例，`0.3` 至 `1.0`）、`-Opacity`（透明度，`0.3` 至 `1.0`）及 `-FinalDisplaySeconds`（定稿停留秒數）。

## 本機語音辨識與翻譯

Java 管線透過本機 sherpa-onnx Whisper-small INT8 模型辨識語音，再使用 Ollama 的 `qwen2.5:3b` 翻譯；執行期間不需要 `GEMINI_API_KEY`，音訊只傳到本機 `127.0.0.1`。

1. 安裝 Ollama，並下載模型：

   ```powershell
   ollama pull qwen2.5:3b
   ollama list
   ```

2. 安裝 Python 3.13，建立本機虛擬環境並安裝 sherpa-onnx：

   ```powershell
   winget install --id Python.Python.3.13 --exact
   py -3.13 -m venv C:\onnx-asr\.venv
   & C:\onnx-asr\.venv\Scripts\python.exe -m pip install --upgrade pip
   & C:\onnx-asr\.venv\Scripts\python.exe -m pip install -r C:\onnx-asr\requirements.txt
   ```

   若電腦受 Windows Application Control 管理，請先取得管理員對 Python、sherpa-onnx 及其原生 `.pyd`/`.dll` 元件的核准。若載入時出現 Application Control 封鎖訊息，請停止執行並將被封鎖檔案路徑交給管理員；不要停用或繞過裝置政策。

3. 確認 Whisper-small 模型目錄 `C:\onnx-asr\models\sherpa-onnx-whisper-small` 含有 `small-encoder.int8.onnx`、`small-decoder.int8.onnx` 與 `small-tokens.txt`。模型可從 [sherpa-onnx 官方 ASR 模型發行頁](https://github.com/k2-fsa/sherpa-onnx/releases/tag/asr-models)取得。

4. 確認 Ollama API `http://127.0.0.1:11434` 可用，再從專案根目錄執行：

   ```powershell
   powershell -ExecutionPolicy Bypass -File .\start.ps1
   ```

   啟動器會檢查 Ollama 模型，啟動 ONNX ASR server（`127.0.0.1:8080`）、字幕視窗及 Java 管線；結束時只會關閉它自己啟動的 ASR server。ASR 採離線分段辨識，字幕定稿時呼叫本機翻譯模型。

服務位址可用 `WHISPER_SERVER_URL`、`OLLAMA_API_URL` 覆寫，翻譯模型可用 `OLLAMA_MODEL` 覆寫。ONNX ASR 啟動輸出會保存在 `C:\onnx-asr\server.stdout.log` 與 `server.stderr.log`。

## 通訊與資料格式

詳細協定見 [`docs/protocol.md`](docs/protocol.md)。Windows 原生視窗讀取的 `live-sub.json` 結構如下：

```json
{
  "state": "final",
  "sourceText": "If we push mid right now, they won't have time to reset.",
  "translatedText": "如果我們現在直接推中路，他們會來不及重整陣型。"
}
```

## 開發進度

- [x] 定義音訊與即時字幕 JSON 通訊協定（`docs/protocol.md`）
- [x] 建立網頁版字幕疊加層與預覽模式（`shared-ui/`）
- [x] 建立 Windows 原生置頂可拖曳字幕視窗（`windows-client/overlay.ps1`）
- [ ] 建置 Java 即時字幕推送管線（`core-pipeline/`）
- [x] 加入全域快捷鍵切換滑鼠點擊穿透（Click-through）
- [ ] 建置 Android 懸浮字幕視窗用戶端（`android-client/`）
