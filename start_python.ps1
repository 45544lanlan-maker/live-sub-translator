param(
    [string]$Lang = "",
    [string]$AsrModel = $(if (Test-Path -LiteralPath "$PSScriptRoot\models\whisper-large-v3-turbo-ko-ct2\model.bin") { "models\whisper-large-v3-turbo-ko-ct2" } else { "large-v3-turbo" }),
    [string]$LlmModel = "qwen2.5:7b",
    [string]$Prompt = "",
    [string]$Subject = "",
    [string]$OllamaUrl = $(if ($env:OLLAMA_API_URL) { $env:OLLAMA_API_URL } else { "http://127.0.0.1:11434" }),
    [int]$AsrBeam = 2,
    [double]$InterimInterval = 0.5,
    [double]$VadThreshold = 0.008,
    [switch]$NoRefine,
    [switch]$RefreshGlossary,
    [switch]$NoSaveTranscript,
    [switch]$AllowRemoteOllama
)

$ErrorActionPreference = "Stop"
$ProjectRoot = $PSScriptRoot
Set-Location $ProjectRoot
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$env:PYTHONIOENCODING = "utf-8"

# 驗證 Ollama 位址（預設僅允許本機 Loopback，防止 SSRF 或音訊文字外流）
$ollamaUri = [System.Uri]$OllamaUrl
$isLoopback = $ollamaUri.IsLoopback -or $ollamaUri.Host -in @("localhost", "127.0.0.1", "::1")
if (-not $isLoopback -and (-not $AllowRemoteOllama -or $ollamaUri.Scheme -ne "https")) {
    throw "資安阻擋：非本機 Ollama 僅接受 HTTPS 且須明確指定 -AllowRemoteOllama。"
}

$pyExe = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $pyExe)) {
    throw "找不到 $pyExe，請先建立虛擬環境。"
}

Write-Host "[1/3] 檢查本機 Ollama 翻譯服務 ($OllamaUrl)..." -ForegroundColor Cyan
try {
    $tags = Invoke-RestMethod -Uri "$($OllamaUrl.TrimEnd('/'))/api/tags" -TimeoutSec 3
    $names = @($tags.models | ForEach-Object { $_.name })
    Write-Host "  -> Ollama 已就緒（模型: $($names -join ', ')）" -ForegroundColor Green
    $hasModel = $names | Where-Object { $_ -eq $LlmModel -or $_ -eq "$LlmModel`:latest" }
    if (-not $hasModel) {
        Write-Warning "Ollama 尚未下載 $LlmModel，請先執行: ollama pull $LlmModel"
    }
} catch {
    Write-Warning "無法連線至 Ollama ($OllamaUrl)，請確認桌面版 Ollama 已開啟。"
}

Write-Host "[2/3] 啟動桌面置頂雙語字幕視窗 (overlay.ps1)..." -ForegroundColor Cyan
$liveSubPath = Join-Path $ProjectRoot "windows-client\live-sub.json"
Remove-Item -Path $liveSubPath, "$liveSubPath.tmp" -Force -ErrorAction SilentlyContinue
$overlayScript = Join-Path $ProjectRoot "windows-client\overlay.ps1"
$overlayProc = Start-Process powershell.exe -ArgumentList @("-STA", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "`"$overlayScript`"") -WindowStyle Hidden -PassThru

Write-Host "[3/3] 啟動 Python Faster-Whisper + Ollama 即時翻譯管線..." -ForegroundColor Cyan
try {
    $pyArgs = @(
        "-u", ".\python-pipeline\live_translator.py",
        "--asr-model", $AsrModel,
        "--llm", $LlmModel,
        "--ollama-url", $OllamaUrl,
        "--asr-beam", $AsrBeam,
        "--interim-interval", $InterimInterval,
        "--vad-threshold", $VadThreshold
    )
    if (-not [string]::IsNullOrWhiteSpace($Lang)) { $pyArgs += @("--lang", $Lang) }
    if (-not [string]::IsNullOrWhiteSpace($Subject)) { $pyArgs += @("--subject", $Subject) }
    if (-not [string]::IsNullOrWhiteSpace($Prompt)) { $pyArgs += @("--prompt", $Prompt) }
    if ($NoRefine) { $pyArgs += "--no-refine" }
    if ($RefreshGlossary) { $pyArgs += "--refresh-glossary" }
    if ($NoSaveTranscript) { $pyArgs += "--no-save-transcript" }
    if ($AllowRemoteOllama) { $pyArgs += "--allow-remote-ollama" }
    & $pyExe @pyArgs
} finally {
    if ($null -ne $overlayProc -and -not $overlayProc.HasExited) {
        Stop-Process -Id $overlayProc.Id -Force -ErrorAction SilentlyContinue
    }
    Remove-Item -Path $liveSubPath, "$liveSubPath.tmp" -Force -ErrorAction SilentlyContinue
    Write-Host "已關閉置頂視窗並清理暫存檔。" -ForegroundColor Green
}