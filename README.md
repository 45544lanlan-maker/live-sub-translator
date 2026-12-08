# Live Sub Translator

本機即時語音辨識與雙語字幕翻譯工具，使用 **Python（Faster-Whisper + sounddevice）** 擷取音訊與辨識，透過 **Ollama** 翻譯，並以 Windows 置頂透明字幕視窗顯示結果。

## 目錄結構

```text
live-sub-translator/
├── start_python.ps1                # 啟動字幕視窗與 Python 翻譯管線
├── python-pipeline/
│   └── live_translator.py          # 音訊擷取、Whisper 辨識與 Ollama 串流翻譯
├── windows-client/
│   └── overlay.ps1                 # WinForms 置頂透明字幕視窗
└── docs/
    └── protocol.md                 # 字幕 JSON 通訊協定
```

## 需求

- Windows PowerShell
- Python 3.10 或更新版本
- [Ollama](https://ollama.com/) 與已下載的翻譯模型
- 虛擬音訊裝置（建議 VB-CABLE）；若未找到 `CABLE Output`，程式會使用系統預設輸入裝置

使用 VB-CABLE 時，請將 Windows 或播放程式的輸出裝置設為 **CABLE Input**；字幕管線則從 **CABLE Output** 擷取音訊。

## 安裝

在專案根目錄執行：

```powershell
py -m venv .venv
& .\.venv\Scripts\python.exe -m pip install --upgrade pip
& .\.venv\Scripts\python.exe -m pip install faster-whisper sounddevice numpy requests
ollama pull qwen2.5:3b
```

## 啟動

```powershell
powershell -ExecutionPolicy Bypass -File .\start_python.ps1
```

啟動器會檢查 Ollama、開啟字幕視窗，然後啟動 Python 管線。預設使用 Faster-Whisper `large-v3-turbo` 模型及 Ollama `qwen2.5:3b`；Whisper 會依序嘗試 CUDA FP16、CUDA INT8-FP16，最後使用 CPU INT8。按 `Ctrl+C` 停止管線，啟動器會關閉字幕視窗並清理執行期字幕檔。

可指定來源語言、辨識模型與 Ollama 模型：

```powershell
powershell -ExecutionPolicy Bypass -File .\start_python.ps1 -Lang ja -AsrModel large-v3-turbo -LlmModel qwen2.5:3b -Prompt "Python, Ollama, Whisper, WebGPU"
```

省略 `-Lang` 時會自動偵測來源語言。`-Prompt` 會將專有名詞提示傳給 Whisper，協助辨識專有名詞；翻譯提示也會要求保留常見英文縮寫、品牌、軟體工具及遊戲術語。也可以設定 `OLLAMA_API_URL`（預設 `http://127.0.0.1:11434`）。管線支援 `large-v3-turbo`、`large-v3`、`medium` 與 `small` Whisper 模型。

啟動後每 5 秒會輸出音訊 RMS 平均值、峰值及 `0.003` 語音門檻。若峰值持續低於門檻，表示目前輸入裝置沒有收到足夠音量；請確認播放音訊已路由至 CABLE Input，並查看啟動時列出的輸入裝置。Whisper 載入失敗與音訊串流錯誤也會直接顯示。

## 字幕視窗

- 拖曳視窗可調整位置。
- `Ctrl+Alt+T` 切換滑鼠穿透。
- `Esc` 關閉視窗。
- 可單獨啟動視窗並顯示示範字幕：

  ```powershell
  powershell -ExecutionPolicy Bypass -File .\windows-client\overlay.ps1 -Demo
  ```

Python 管線將字幕以 UTF-8 JSON 原子更新至 `windows-client/live-sub.json`；字幕視窗輪詢該檔案，呈現原文及繁體中文譯文。此檔案是執行期資料，不應提交至版本控制。
