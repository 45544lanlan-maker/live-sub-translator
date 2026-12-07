# Live Sub Translator

跨 Windows 與 Android 的即時字幕翻譯專案，支援網頁直播、串流影音與本機影片檔，將英／日／韓語音辨識並以 AI 輔助翻譯為繁體中文即時字幕疊加。

## 目錄結構
- `docs/`：通訊協定與系統規格
- `shared-ui/`：JS/HTML/CSS 字幕疊加層與控制面板
- `core-pipeline/`：Java 音訊處理、語音辨識與 AI 翻譯核心服務
- `windows-client/`：Windows 端音訊擷取與置頂字幕視窗
- `android-client/`：Android (Java) 前景服務、音訊擷取與懸浮窗