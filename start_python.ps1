param(
    [string]$Lang = "",
    [string]$AsrModel = "large-v3-turbo",
    [string]$LlmModel = "qwen2.5:7b",
    [string]$Prompt = "",
    [string]$Subject = ""
)

$ErrorActionPreference = "Stop"
$ProjectRoot = $PSScriptRoot
Set-Location $ProjectRoot
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$pyExe = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $pyExe)) {
    throw "找不到 $pyExe，請先建立虛擬環境。"
}

Write-Host "[1/3] 檢查本機 Ollama 翻譯服務 (127.0.0.1:11434)..." -ForegroundColor Cyan
try {
    $tags = Invoke-RestMethod -Uri "http://127.0.0.1:11434/api/tags" -TimeoutSec 3
    Write-Host "  -> Ollama 已就緒（模型: $($tags.models.name -join ', ')）" -ForegroundColor Green
} catch {
    Write-Warning "無法連線至 Ollama (127.0.0.1:11434)，請確認桌面版 Ollama 已開啟。"
}

Write-Host "[2/3] 啟動桌面置頂雙語字幕視窗 (overlay.ps1)..." -ForegroundColor Cyan
$liveSubPath = Join-Path $ProjectRoot "windows-client\live-sub.json"
Remove-Item -Path $liveSubPath, "$liveSubPath.tmp" -Force -ErrorAction SilentlyContinue
$overlayScript = Join-Path $ProjectRoot "windows-client\overlay.ps1"
$overlayProc = Start-Process powershell.exe -ArgumentList @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "`"$overlayScript`"") -WindowStyle Hidden -PassThru

Write-Host "[3/3] 啟動 Python Faster-Whisper + Ollama 即時翻譯管線..." -ForegroundColor Cyan
try {
    $pyArgs = @("-u", ".\python-pipeline\live_translator.py", "--asr-model", $AsrModel, "--llm", $LlmModel)
    if (-not [string]::IsNullOrWhiteSpace($Lang)) {
        $pyArgs += @("--lang", $Lang)
    }
    if (-not [string]::IsNullOrWhiteSpace($Subject)) { $pyArgs += @("--subject", $Subject) }
if (-not [string]::IsNullOrWhiteSpace($Prompt)) {
        $pyArgs += @("--prompt", $Prompt)
    }
    & $pyExe @pyArgs
} finally {
    if ($null -ne $overlayProc -and -not $overlayProc.HasExited) {
        Stop-Process -Id $overlayProc.Id -Force -ErrorAction SilentlyContinue
    }
    Remove-Item -Path $liveSubPath, "$liveSubPath.tmp" -Force -ErrorAction SilentlyContinue
    Write-Host "已關閉置頂視窗並清理暫存檔。" -ForegroundColor Green
}