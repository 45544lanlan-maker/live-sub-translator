# Live Sub Translator

結合 **Gemini 原生音訊直譯** 與 **本機微調 Faster-Whisper + Ollama 熱備援** 的即時雙語字幕翻譯工具，搭配 Windows 置頂透明 WPF 字幕視窗，專為韓／日／英直播、綜藝與實況打造。

## 核心特色

- **🎙 Gemini 原生聽音訊直譯（路線 A · 最高精準）**：透過官方 `google-genai` SDK（Interactions API）直接將 16 kHz 語音片段送入 **`gemini-3.5-flash-lite`** 或 **`gemini-4-hydrogen`**，單次呼叫同步輸出原文聽寫與自然台灣繁體中文字幕（`store=False` 不留存雲端），徹底消除「ASR 聽錯 → 文字翻譯錯上加錯」誤差；遇高峰 503 自動切至 `gemini-3.5-flash-lite`，斷網或達免費額度上限（429）時**零遺漏切換本機 Whisper + Ollama 熱備援**。
- **🧠 Gemini → 本機 Ollama 知識蒸餾飛輪**：開啟 Gemini 原生聽譯時自動將高品質雙語句對與前文脈絡累積至 `logs/gemini_distill_pairs.jsonl`（未勾選隱私無痕模式時）；點主控台 **「🧠 蒸餾訓練」** 即可一鍵以純 PyTorch QLoRA 微調本機 `qwen2.5-sub-tw:3b`、自動轉出 `Q4_K_M` GGUF 註冊進 Ollama，並在完成後自動清理所有訓練暫存與快取。
- **⚡ 本機離線雙引擎極速管線**：支援本機微調 `whisper-large-v3-turbo-ko-ct2`（`CUDA int8_float16` 低顯存高速推論）＋ 低音量自動正規化 ＋ 防重複鬼打牆過濾（`repetition_penalty`、`no_repeat_ngram_size` 與循環幻覺攔截）＋ 本機 Ollama（`qwen2.5-sub-tw:3b` / `qwen2.5:7b`）**近 4 句對話脈絡記憶**。
- **🌐 直播主／團體專屬詞庫自動抓取**：輸入直播主或團體名稱後點 `🌐 抓取關鍵字`，並行搜尋 Wikipedia / Wikidata / 網頁並萃取成員名、綽號與常用梗至 `logs/glossaries/`，支援 `📋 詞庫` 介面即時編修，同步強化 Gemini、Whisper 與 Ollama。
- **🎨 活力可縮放 WPF 介面**：主控台與懸浮字幕視窗皆支援四邊／四角自由拖曳縮放、字幕字體 `16~56pt` 即時等比例調整（含目前句與歷史句）、`Ctrl + 滾輪` / `Ctrl + + / - / 0` 與自動記憶版面。
- **🔐 資安與隱私保護**：雲端 API Key 以 Windows **DPAPI** 綁定本機帳戶加密儲存於 `logs/app_config.json`，僅透過子程序環境變數傳遞；強制驗證本機 Loopback 與雲端 HTTPS 防護 SSRF；支援 `🔒 隱私無痕模式`（`--no-save-transcript`）與 Windows ACL 權限鎖定。

## 目錄結構

```text
live-sub-translator/
├── LiveSubTranslator.exe           # 桌面 GUI 快速啟動程式
├── launch_translator.ps1           # WPF 主控台介面（語言、模型、詞庫、蒸餾訓練、金鑰測試）
├── start_python.ps1                # 命令列啟動字幕視窗與 Python 翻譯管線
├── python-pipeline/
│   ├── live_translator.py          # 音訊擷取、雙軌翻譯排程、Whisper 防幻覺與蒸餾語料收集
│   ├── gemini_audio.py             # Gemini 原生音訊直譯模組（google-genai Interactions API）
│   ├── subject_glossary.py         # 直播主／團體聯網關鍵字抓取與詞庫萃取
│   └── security.py                 # SSRF / 路徑穿越防護、金鑰遮罩、Windows ACL 與稽核紀錄
├── windows-client/
│   └── overlay.ps1                 # WPF 置頂透明雙語字幕視窗
├── training/
│   ├── train_whisper_youtube.py    # YouTube 語音+官方字幕微調 Whisper 並匯出 CT2
│   ├── train_qwen_sub.py           # Qwen2.5 純 PyTorch QLoRA 微調、GGUF 量化、蒸餾與自動清理
│   └── raw_pairs.jsonl             # 翻譯微調範例語料
├── models/                         # 本機微調後的 Whisper / LoRA 模型權重（不入版控）
└── docs/
    └── protocol.md                 # 字幕 JSON 通訊協定
```

## 環境需求

- Windows 10 / 11 與 Windows PowerShell 5.1+
- Python 3.10 或更新版本（建議 NVIDIA CUDA GPU）
- [Ollama](https://ollama.com/) 與已下載的本機翻譯模型（建議 `qwen2.5:7b` 或微調版 `qwen2.5-sub-tw:3b`）
- 虛擬音訊裝置（建議 VB-CABLE）；若未找到 `CABLE Output`，程式會自動使用系統預設輸入裝置
- *(選用，強烈推薦)* [Google AI Studio](https://aistudio.google.com/apikey) Gemini API Key（具免費層級 Free Tier，啟用原生聽音訊直譯）

使用 VB-CABLE 時，請將 Windows 或播放程式的輸出裝置設為 **CABLE Input**；字幕管線則從 **CABLE Output** 擷取音訊。

## 安裝

在專案根目錄執行：

```powershell
py -m venv .venv
& .\.venv\Scripts\python.exe -m pip install --upgrade pip
& .\.venv\Scripts\python.exe -m pip install faster-whisper sounddevice numpy requests google-genai opencc-python-reimplemented
ollama pull qwen2.5:7b
```

## 啟動與使用

### 1. 桌面主控台（推薦）

直接雙擊 `LiveSubTranslator.exe` 或在終端機執行：

```powershell
powershell -ExecutionPolicy Bypass -File .\launch_translator.ps1
```

- **啟用 Gemini 原生聽譯**：選擇 `⚡ Gemini 3.5 Flash-Lite (原生聽譯·極速推薦)` 或 `🎙 Gemini 4 Hydrogen`，貼上 Google AI Studio API Key 後點 **`🔑 測試`** 確認連線成功，再按 **「▶ 啟動即時翻譯」**。
- **純本機離線模式**：清空 API Key 欄位即可 100% 離線使用本機 Whisper + Ollama。
- **一鍵蒸餾訓練**：使用 Gemini 觀看直播累積 100～300 句以上後，點擊底部 **「🧠 蒸餾訓練」** 即可自動將 Gemini 的口語翻譯反哺訓練到本機 Ollama 模型並自動清理暫存空間。

### 2. 命令列快速啟動

```powershell
powershell -ExecutionPolicy Bypass -File .\start_python.ps1 -Lang ko -Subject "NMIXX"
```

### 3. 命令列進階訓練（選用）

```powershell
# 從線上 Gemini 累積的翻譯紀錄蒸餾微調本機 Ollama 模型（完成後自動清理暫存）
& .\.venv\Scripts\python.exe -u training\train_qwen_sub.py --from-gemini-logs --mix-hf 600 --epochs 1.5 --auto-clean

# 從 YouTube 影片官方手動韓文字幕微調 Whisper
& .\.venv\Scripts\python.exe -u training\train_whisper_youtube.py --url "https://www.youtube.com/watch?v=VIDEO_ID"
```

## 字幕視窗操作

- 拖曳頂部狀態列移動位置；拖曳四邊邊框或右下角 `◢` 自由調整大小。
- `Ctrl + 滑鼠滾輪` 或 `Ctrl + + / - / 0` 即時縮放字幕字體大小（`16~56pt`），亦與主控台滑桿即時連動。
- `Esc` 或右上角 `✕` 關閉視窗。

Python 管線將字幕以 UTF-8 JSON 原子更新至 `windows-client/live-sub.json`；字幕視窗輪詢該檔案呈現原文及繁體中文譯文。所有逐字稿留存於 `logs/transcript_*.txt`（啟用隱私無痕模式時不寫入磁碟）。

## 速度與準確度設計

- **雙軌架構（`--audio-engine auto|gemini|local`）**：`auto` 模式下，有可用 Gemini API Key 時自動走原生音訊直譯（略過本機預覽零積壓），API 異常或斷網時立即將同一段音訊交由本機 Whisper + Ollama 接手。
- **近 4 句滑動對話記憶**：Gemini 原生聽譯與本機 Ollama 皆帶入前 4 句雙語脈絡，顯著改善韓／日語省略主語與多義詞誤譯。
- **低音量正規化與防幻覺**：自動溫和提升過小聲的虛擬音源峰值，並以 `repetition_penalty=1.12`、`no_repeat_ngram_size=3` 及重複片語攔截過濾 Whisper 鬼打牆幻覺。
- **音訊監測**：啟動後每 5 秒輸出音訊 RMS 平均值、峰值與預設 `0.008` 語音門檻，方便快速排查 VB-Cable 路由與音量。
