# Live Sub Translator

本機即時語音辨識與雙語字幕翻譯工具，使用 **Python（Faster-Whisper + sounddevice）** 擷取音訊與辨識，透過 **Ollama** 翻譯，並以 Windows 置頂透明字幕視窗（WPF）顯示結果。

## 目錄結構

```text
live-sub-translator/
├── start_python.ps1                # 啟動字幕視窗與 Python 翻譯管線
├── python-pipeline/
│   └── live_translator.py          # 音訊擷取、Whisper 辨識與 Ollama 串流翻譯
├── windows-client/
│   └── overlay.ps1                 # WPF 置頂透明字幕視窗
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
ollama pull qwen2.5:7b      # 想更快可改用 qwen2.5:3b，並以 -LlmModel qwen2.5:3b 啟動
# 選用：詞組級簡轉繁（含台灣慣用詞），未安裝時自動使用內建對照表
& .\.venv\Scripts\python.exe -m pip install opencc-python-reimplemented
```

## 啟動

```powershell
powershell -ExecutionPolicy Bypass -File .\start_python.ps1
```

啟動器會檢查 Ollama、開啟字幕視窗，然後啟動 Python 管線。預設使用 Faster-Whisper `large-v3-turbo` 模型及 Ollama `qwen2.5:7b`；Whisper 會依序嘗試 CUDA FP16、CUDA INT8-FP16，最後使用 CPU INT8。按 `Ctrl+C` 停止管線，啟動器會關閉字幕視窗並清理執行期字幕檔。

可指定來源語言、辨識模型與 Ollama 模型：

```powershell
powershell -ExecutionPolicy Bypass -File .\start_python.ps1 -Lang ja -AsrModel large-v3-turbo -LlmModel qwen2.5:3b -Prompt "Python, Ollama, Whisper, WebGPU"
```

啟動器另提供調校參數：`-AsrBeam`（定稿辨識 beam，預設 3，越小越快）、`-InterimInterval`（預覽翻譯最短間隔秒數，預設 0.6，`0` 為關閉）、`-NoRefine`（停用回頭校準）、`-RefreshGlossary`（強制重抓 `-Subject` 詞庫）、`-OllamaUrl`。
GPU 吃緊時的最快組合：`-LlmModel qwen2.5:3b -AsrBeam 1 -InterimInterval 0 -NoRefine`。

省略 `-Lang` 時會自動偵測來源語言。`-Prompt` 會將專有名詞提示傳給 Whisper，協助辨識專有名詞；翻譯提示也會要求保留常見英文縮寫、品牌、軟體工具及遊戲術語。也可以設定 `OLLAMA_API_URL`（預設 `http://127.0.0.1:11434`）。管線支援 `large-v3-turbo`、`large-v3`、`medium` 與 `small` Whisper 模型。

啟動後每 5 秒會輸出音訊 RMS 平均值、峰值及 `0.003` 語音門檻。若峰值持續低於門檻，表示目前輸入裝置沒有收到足夠音量；請確認播放音訊已路由至 CABLE Input，並查看啟動時列出的輸入裝置。Whisper 載入失敗與音訊串流錯誤也會直接顯示。

## 字幕視窗

- 視窗使用深色半透明底板，滑鼠移入時會提高亮度與邊框反應。
- 拖曳頂部狀態列可調整位置；拖曳視窗邊框或右下角 `◢` 可調整大小。
- `Esc` 或右上角 ✕ 關閉視窗。

Python 管線將字幕以 UTF-8 JSON 原子更新至 `windows-client/live-sub.json`；字幕視窗輪詢該檔案，呈現原文及繁體中文譯文。此檔案是執行期資料，不應提交至版本控制。

## 速度與準確度設計

- **翻譯只帶本句用到的詞庫**：系統提示固定不變（Ollama 可重用前綴快取），命中的詞條才放進使用者訊息；短詞須為詞首才算命中，避免誤注入。`--subject` 取得的詞庫優先於預設詞庫，結果快取 7 天（`--refresh-glossary` 強制更新）。
- **即時翻譯節流**：講話中的預覽翻譯至少間隔 `--interim-interval`（預設 0.6 秒）；定稿文字若與已翻完的預覽相同，直接沿用，不再呼叫 LLM。設為 `0` 可完全關閉預覽翻譯。
- **分句不丟音訊**：連續講話時依 Whisper 時間戳切開，已完成的句子先送翻譯，未講完的尾巴音訊保留到下一輪辨識。
- **辨識**：定稿使用 beam search（`--asr-beam`，預設 3）加 VAD，品質不佳時升溫重試；預覽使用 greedy，自動偵測語言時沿用上一次偵測結果；啟動時先暖機 CUDA。
- **回頭校準**：`--no-refine` 可停用；校準只在沒有待翻句子時執行，並會被新句子中斷。
- **效能警告**：若辨識跟不上音訊，會顯示積壓秒數並暫停預覽；可改用較小的 `--asr-model` 或降低 `--asr-beam`。
- **線上 AI（選用）**：設定 `ONLINE_AI_API_KEY` 後，定稿改用線上翻譯，失敗時自動切回本機並於 30 秒後重試；金鑰放在請求標頭，不會出現在錯誤訊息中。
