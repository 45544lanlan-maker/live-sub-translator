$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $ProjectRoot
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

function Test-LocalPort {
    param([int]$Port)
    $client = New-Object System.Net.Sockets.TcpClient
    try {
        $async = $client.BeginConnect("127.0.0.1", $Port, $null, $null)
        $connected = $async.AsyncWaitHandle.WaitOne(200, $false)
        if ($connected -and $client.Connected) {
            $client.EndConnect($async)
            return $true
        }
        return $false
    } catch {
        return $false
    } finally {
        $client.Close()
    }
}

# 檢查 Ollama 本地翻譯服務 (11434 埠)
Write-Host "[1/3] 檢查 Ollama 本地翻譯服務 (127.0.0.1:11434)..." -ForegroundColor Cyan
if (-not (Test-LocalPort -Port 11434)) {
    $ollamaCmd = Get-Command "ollama" -ErrorAction SilentlyContinue
    if ($null -ne $ollamaCmd) {
        Write-Host "  -> 正在背景啟動 Ollama 服務..." -ForegroundColor Yellow
        Start-Process -FilePath $ollamaCmd.Source -ArgumentList "serve" -WindowStyle Hidden
        Start-Sleep -Seconds 2
    }
}

try {
    $tags = Invoke-RestMethod -Uri "http://127.0.0.1:11434/api/tags" -TimeoutSec 3
    $hasModel = $tags.models | Where-Object { $_.name -like "qwen2.5:3b*" }
    if ($hasModel) {
        Write-Host "  -> Ollama 已就緒（模型: qwen2.5:3b）" -ForegroundColor Green
    } else {
        Write-Warning "Ollama 已啟動，但尚未下載 qwen2.5:3b，請先執行: ollama pull qwen2.5:3b"
    }
} catch {
    Write-Warning "無法連線至 Ollama (127.0.0.1:11434)，請確認桌面版 Ollama 已開啟。"
}

# 檢查並編譯 WebClientServer.java
Write-Host "[2/3] 檢查 WebClientServer 編譯狀態..." -ForegroundColor Cyan
$srcFile   = Join-Path $ProjectRoot "web-client\src\WebClientServer.java"
$outDir    = Join-Path $ProjectRoot "web-client\out"
$classFile = Join-Path $outDir "WebClientServer.class"

if (-not (Test-Path $srcFile)) {
    Write-Error "找不到 $srcFile，請確認 web-client 目錄檔案是否完整。"
    exit 1
}

$needCompile = -not (Test-Path $classFile)
if (-not $needCompile) {
    if ((Get-Item $srcFile).LastWriteTime -gt (Get-Item $classFile).LastWriteTime) {
        $needCompile = $true
    }
}

if ($needCompile) {
    Write-Host "  -> 正在編譯 WebClientServer.java..." -ForegroundColor Yellow
    New-Item -ItemType Directory -Path $outDir -Force | Out-Null
    javac -encoding UTF-8 -d $outDir $srcFile
}
Write-Host "  -> Java 代理伺服器就緒。" -ForegroundColor Green

# 啟動 WebClientServer (8000 埠) 並開啟瀏覽器
Write-Host "[3/3] 啟動本機網頁與翻譯代理伺服器 (127.0.0.1:8000)..." -ForegroundColor Cyan
Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue | ForEach-Object {
    Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue
}

$srvProc = $null
try {
    $srvProc = Start-Process java -ArgumentList "-cp `"$outDir`" WebClientServer" -PassThru -NoNewWindow

    $ready = $false
    for ($i = 0; $i -lt 30; $i++) {
        if ($srvProc.HasExited) {
            Write-Error "WebClientServer 啟動失敗並提前結束。"
            exit 1
        }
        if (Test-LocalPort -Port 8000) {
            $ready = $true
            break
        }
        Start-Sleep -Milliseconds 200
    }

    if (-not $ready) {
        Write-Error "等待 127.0.0.1:8000 埠口開啟逾時。"
        exit 1
    }

    Write-Host "  -> 伺服器已就緒！正在自動開啟瀏覽器 (http://127.0.0.1:8000)..." -ForegroundColor Green
    Write-Host "  -> 使用完畢請在此視窗按 Ctrl + C 即可關閉伺服器並清理資源。" -ForegroundColor Gray
    Start-Process "http://127.0.0.1:8000"

    Wait-Process -Id $srvProc.Id
}
finally {
    Write-Host "`n正在關閉 WebClientServer 並釋放 8000 埠..." -ForegroundColor Yellow
    if ($null -ne $srvProc -and -not $srvProc.HasExited) {
        Stop-Process -Id $srvProc.Id -Force -ErrorAction SilentlyContinue
    }
    Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue | ForEach-Object {
        Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue
    }
    Write-Host "清理完成，系統已安全結束。" -ForegroundColor Green
}