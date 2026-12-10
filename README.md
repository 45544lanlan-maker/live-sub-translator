# Live Sub Translator

本機即時語音辨識與雙語字幕翻譯工具，使用 **Python（Faster-Whisper + sounddevice）** 擷取音訊與辨識，透過 **Ollama** 翻譯，並以 Windows 置頂透明字幕視窗（WPF）顯示結果。

## 目錄結構

```text
live-sub-translator/
├── LiveSubTranslator.exe           # 桌面 GUI 快速啟動程式
├── launch_translator.ps1           # WPF 主控台介面（語言、模型、效能模式設定）
├── start_python.ps1                # 命令列啟動字幕視窗與 Python 翻譯管線
├── python-pipeline/
│   └── live_translator.py          # 音訊擷取、Whisper 辨識與 Ollama/雲端翻譯
├── windows-client/
│   └── overlay.ps1                 # WPF 置頂透明雙語字幕視窗
├── training/
│   ├── train_whisper_youtube.py    # YouTube 語音+字幕微調 Whisper 並匯出 CT2
│   ├── train_qwen_sub.py           # Qwen 翻譯模型 QLoRA 微調腳本
│   └── raw_pairs.jsonl             # 翻譯微調範例語料
├── models/                         # 本機微調後的 Whisper / LoRA 模型權重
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

直接雙擊 `LiveSubTranslator.exe` 或在終端機執行：

```powershell
powershell -ExecutionPolicy Bypass -File .\launch_translator.ps1
```

命令列快速啟動（預設自動載入本機微調模型 `models\whisper-large-v3-turbo-ko-ct2` 與 Ollama `qwen2.5:7b`）：

```powershell
powershell -ExecutionPolicy Bypass -File .\start_python.ps1 -Lang ko -Subject "NMIXX"
```

啟動器會開啟主控台或懸浮雙語字幕視窗，並並行暖機 Faster-Whisper（預設優先使用 `CUDA int8_float16` 以在 8GB 顯卡上兼顧高速與低顯存佔用，失敗時自動降級 `CUDA float16` / `CPU int8`）與 Ollama。若指定的 Ollama 模型尚未安裝，會自動切換至本機已安裝的最佳可用模型。

主要參數與功能：
- **效能模式**：主控台提供「平衡高速（`beam=2`）」、「極速省資源（`beam=1`、關閉預覽與校準）」與「高精準精修（`beam=3`）」。
- **直播主／團體專屬詞庫**：於主控台輸入名稱並點選 `🌐 抓取關鍵字`（或命令列 `-Subject`），系統會並行抓取 Wikipedia / Wikidata / 網頁並由 Ollama 萃取關鍵字與背景簡介，同時強化 Whisper 辨識與 Ollama 翻譯；支援 `📋 詞庫` 介面手動編修。
- **視窗與字幕縮放**：主控台與懸浮字幕視窗皆可自由拖曳四邊／四角縮放；字幕字體支援 `16~56pt` 即時等比例調整（含目前句與歷史句），支援 `Ctrl + 滾輪`、`Ctrl + + / - / 0` 與自動記憶位置尺寸。
- **資安與隱私保護**：線上 AI API Key 透過 Windows DPAPI 綁定本機帳戶加密儲存，僅以子程序環境變數傳遞；強制驗證 Ollama 本機 Loopback 與雲端 HTTPS 防護 SSRF；支援 `🔒 隱私無痕模式`（`--no-save-transcript`）不留存逐字稿至硬碟，並自動以 Windows ACL 鎖定敏感設定與日誌。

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
