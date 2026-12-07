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
- **關閉視窗**：按 `Esc` 鍵，或於終端機按 `Ctrl + C`。
- **即時連動模式**：當 `windows-client/live-sub.json` 存在時，視窗會讀取原文與譯文；若檔案不存在，則播放內建測試字幕循環。`interim` 草稿以淺藍色顯示，`final` 定稿以白色顯示。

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
- [ ] 加入全域快捷鍵切換滑鼠點擊穿透（Click-through）
- [ ] 建置 Android 懸浮字幕視窗用戶端（`android-client/`）
