# Live Sub Translator

全功能 Windows 即時雙語翻譯軟體，整合 **🔴 直播即時翻譯**、**🎵 聽音樂跟隨歌詞** 與 **🎬 看影片官方字幕** 三大模式，搭配**電影級透明無框 WPF 懸浮字幕視窗**，專為韓／日／英直播、音樂與影片打造。

## 核心特色

- **🧭 雙頁精靈式 3 大翻譯模式**：
  - **🔴 直播即時翻譯**：結合 **Gemini 原生聽音訊直譯**（`gemini-3.5-flash-lite` / `gemini-4-hydrogen`，`store=False`）與 **本機微調 Faster-Whisper + Ollama 熱備援**，遇 503／429 或斷網自動無縫切換本機引擎；內建近 4 句滑動對話記憶、低音量正規化與 Whisper 防鬼打牆過濾。
  - **🎵 聽音樂跟隨歌詞**：自動透過 Windows 原生 SMTC（支援 Spotify、YouTube Music、Chrome/Edge、Apple Music）即時偵測曲目與播放進度，優先抓取 YouTube 官方字幕，若無字幕自動聯網搜尋 LRCLIB 毫秒級動態歌詞並批次翻譯成自然台灣繁體中文同步跟唱。
  - **🎬 看影片官方字幕**：貼上 YouTube 網址即可抓官方字幕批次翻成台灣繁體中文，支援 SMTC／內建計時同步、播放暫停、`±0.5s / ±2s` 時間軸微調與一鍵匯出 `.srt` 雙語字幕檔。
- **🎬 電影級透明無框懸浮字幕（不擋視線）**：
  - 預設 **透明無框** 風格：滑鼠移開自動隱藏大黑框與工具列、僅留緊貼文字寬度的柔光字幕條，且空白處**自動穿透點擊**不擋底下影片操作；滑鼠移上立即浮現完整控制列。
  - 支援 **4 種底色風格**（`透明` / `純字` / `輕霧` / `深底`）、一鍵隱藏外語 **`原文`**（純繁中單行）、一鍵開關 **`📜 歷史紀錄`**、四邊／右下角自由縮放、三段式防裁切響應排版、`Ctrl + 滾輪` 調字體（`16~56pt`），以及多螢幕／解析度縮放自動拉回與全螢幕退出防遮擋置頂保護。
- **🧠 Gemini → 本機 Ollama 知識蒸餾飛輪**：觀看直播時自動將 Gemini 高品質雙語句對收集至 `logs/gemini_distill_pairs.jsonl`（隱私模式下關閉）；點主控台 **「🧠 蒸餾訓練」** 即可用純 PyTorch QLoRA 微調本機 `qwen2.5-sub-tw:3b`、自動轉 `Q4_K_M` GGUF 註冊進 Ollama 並自動清理訓練暫存。
- **🌐 直播主／團體專屬詞庫自動抓取**：輸入名稱後點 `🌐 抓取關鍵字` 自動聯網整理成員名、綽號與常用梗至 `logs/glossaries/`，支援 `📋 詞庫` 即時編修。
- **🔐 資安與隱私保護**：API Key 以 Windows **DPAPI** 綁定本機帳戶加密儲存於 `logs/app_config.json`，僅透過子程序環境變數傳遞；強制 SSRF／Loopback／YouTube 網域白名單驗證；支援 `🔒 隱私無痕模式` 與 Windows ACL 權限鎖定。

## 目錄結構

```text
live-sub-translator/
├── LiveSubTranslator.exe            # 桌面 GUI 快速啟動程式
├── launch_translator.ps1            # 雙頁 3 模式 WPF 主控台（首頁模式選擇 → 模式細項設定）
├── start_python.ps1                 # 命令列快速啟動直播翻譯管線
├── python-pipeline/
│   ├── live_translator.py           # 直播音訊擷取、雙軌翻譯排程、Whisper 防幻覺與蒸餾收集
│   ├── media_sync_translator.py     # 聽音樂／看影片官方字幕與 LRCLIB 動態歌詞同步翻譯引擎
│   ├── gemini_audio.py              # Gemini 原生音訊直譯模組（google-genai Interactions API）
│   ├── subject_glossary.py          # 直播主／團體聯網關鍵字抓取與詞庫萃取
│   └── security.py                  # SSRF / URL 白名單 / 路徑穿越防護、金鑰遮罩與 Windows ACL
├── windows-client/
│   ├── overlay.ps1                  # WPF 置頂透明無框雙語懸浮字幕視窗
│   └── smtc_bridge.ps1              # Windows 原生 WinRT SMTC 媒體曲目／播放進度監聽橋接
├── training/
│   ├── train_whisper_youtube.py     # YouTube 語音＋官方字幕微調 Whisper 並匯出 CT2
│   ├── train_qwen_sub.py            # Qwen2.5 純 PyTorch QLoRA 微調、GGUF 量化、蒸餾與自動清理
│   └── raw_pairs.jsonl              # 翻譯微調範例語料
├── models/                          # 本機微調後的 Whisper CT2 / LoRA 模型權重（不入版控）
└── docs/
    └── protocol.md                  # 字幕 JSON 通訊協定
```

## 環境需求

- Windows 10 / 11 與 Windows PowerShell 5.1+
- Python 3.10+（建議 NVIDIA CUDA GPU）
- [Ollama](https://ollama.com/) 與本機模型（建議 `qwen2.5:7b` 或微調版 `qwen2.5-sub-tw:3b`）
- 直播模式建議安裝 VB-CABLE（將系統或瀏覽器輸出設為 **CABLE Input**，管線自動從 **CABLE Output** 擷取）
- *(選用，推薦)* [Google AI Studio](https://aistudio.google.com/apikey) Gemini API Key（具免費層級 Free Tier）

## 安裝

```powershell
py -m venv .venv
& .\.venv\Scripts\python.exe -m pip install --upgrade pip
& .\.venv\Scripts\python.exe -m pip install faster-whisper sounddevice numpy requests google-genai opencc-python-reimplemented yt-dlp
ollama pull qwen2.5:7b
```

## 啟動與使用

### 1. 桌面主控台（推薦）

雙擊 `LiveSubTranslator.exe` 或執行：

```powershell
powershell -ExecutionPolicy Bypass -File .\launch_translator.ps1
```

1. **第 1 頁（模式選擇）**：選擇 `🔴 直播即時翻譯`、`🎵 聽音樂跟隨歌詞` 或 `🎬 看影片官方字幕`。
2. **第 2 頁（細項設定與控制）**：依所選模式設定引擎／網址／歌名、字幕字體與底色風格，按啟動即可顯示懸浮字幕；左上角 **`← 切換模式`** 可隨時回到首頁切換。

### 2. 命令列快速啟動與進階訓練（選用）

```powershell
# 命令列啟動直播翻譯
powershell -ExecutionPolicy Bypass -File .\start_python.ps1 -Lang ko -Subject "NMIXX"

# 從線上 Gemini 累積翻譯紀錄蒸餾微調本機 Ollama 模型（自動清理暫存）
& .\.venv\Scripts\python.exe -u training\train_qwen_sub.py --from-gemini-logs --mix-hf 600 --epochs 1.5 --auto-clean

# 從 YouTube 官方手動字幕微調 Whisper
& .\.venv\Scripts\python.exe -u training\train_whisper_youtube.py --url "https://www.youtube.com/watch?v=VIDEO_ID"
```

## 字幕視窗快捷操作

- **移動／縮放**：滑鼠移到字幕上即顯示柔光框與工具列；可拖曳移動、四邊或右下角 `◢` 自由縮放（最小可至 `380 × 90`）。
- **快速按鈕**：`A-` / `27pt` / `A+`（字體大小）、`原文`（一鍵隱藏外語原文）、`📜`（開關歷史紀錄）、`⛶`（迷你／精巧／標準／寬螢幕）、`◐`（透明／純字／輕霧／深底）、`✕`（關閉）。
- **鍵盤／滾輪**：`Ctrl + 滑鼠滾輪` 或 `Ctrl + + / - / 0` 調整字體；`Esc` 關閉視窗。
