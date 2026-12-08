param(
    [switch]$NoOverlay
)

$ErrorActionPreference = "Stop"
$ProjectRoot = $PSScriptRoot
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

Write-Host "[1/4] Checking Ollama translation service (127.0.0.1:11434)... " -ForegroundColor Cyan
if (-not (Test-LocalPort -Port 11434)) {
    $ollamaCmd = Get-Command "ollama" -ErrorAction SilentlyContinue
    if ($null -ne $ollamaCmd) {
        Write-Host "  Starting Ollama service..." -ForegroundColor Yellow
        Start-Process -FilePath $ollamaCmd.Source -ArgumentList "serve" -WindowStyle Hidden
        Start-Sleep -Seconds 2
    }
}

try {
    $tags = Invoke-RestMethod -Uri "http://127.0.0.1:11434/api/tags" -TimeoutSec 3
    $hasModel = $tags.models | Where-Object { $_.name -like "qwen2.5:3b*" }
    if ($hasModel) {
        Write-Host "  Ollama ready (qwen2.5:3b)." -ForegroundColor Green
    } else {
        Write-Warning "Ollama is running, but qwen2.5:3b was not found. Run: ollama pull qwen2.5:3b"
    }
} catch {
    Write-Warning "Cannot connect to Ollama at 127.0.0.1:11434."
}

Write-Host "[2/4] Checking WebClientServer compilation..." -ForegroundColor Cyan
foreach ($tool in @("java", "javac")) {
    if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) {
        throw "Cannot find $tool. Install JDK 11+ and add javac/java to PATH."
    }
}

$srcFile = Join-Path $ProjectRoot "web-client\src\WebClientServer.java"
$outDir = Join-Path $ProjectRoot "web-client\out"
$classFile = Join-Path $outDir "WebClientServer.class"

if (-not (Test-Path $srcFile)) {
    throw "Cannot find $srcFile."
}

$needCompile = -not (Test-Path $classFile)
if (-not $needCompile) {
    $needCompile = (Get-Item $srcFile).LastWriteTime -gt (Get-Item $classFile).LastWriteTime
}

if ($needCompile) {
    Write-Host "  Compiling WebClientServer.java..." -ForegroundColor Yellow
    New-Item -ItemType Directory -Path $outDir -Force | Out-Null
    & javac -encoding UTF-8 -d $outDir $srcFile
    if ($LASTEXITCODE -ne 0) {
        throw "javac failed with exit code $LASTEXITCODE."
    }
}
Write-Host "  Java server ready." -ForegroundColor Green

Write-Host "[3/4] Starting WebClientServer (127.0.0.1:8000)... " -ForegroundColor Cyan
if (Test-LocalPort -Port 8000) {
    throw "127.0.0.1:8000 is already in use. This launcher will not stop another process."
}

$srvProc = $null
$overlayProc = $null
try {
    $srvProc = Start-Process java `
        -ArgumentList @("-cp", "`"$outDir`"", "WebClientServer") `
        -WorkingDirectory $ProjectRoot -PassThru -NoNewWindow

    $ready = $false
    for ($i = 0; $i -lt 30; $i++) {
        if ($srvProc.HasExited) {
            throw "WebClientServer exited during startup."
        }
        if (Test-LocalPort -Port 8000) {
            $ready = $true
            break
        }
        Start-Sleep -Milliseconds 200
    }
    if (-not $ready) {
        throw "Timed out waiting for 127.0.0.1:8000."
    }
    Write-Host "  Server ready." -ForegroundColor Green

    Write-Host "[4/4] Starting overlay window..." -ForegroundColor Cyan
    $overlayScript = Join-Path $ProjectRoot "windows-client\overlay.ps1"
    if ($NoOverlay) {
        Write-Host "  Overlay skipped (-NoOverlay)." -ForegroundColor Gray
    } elseif (-not (Test-Path $overlayScript)) {
        Write-Warning "Cannot find $overlayScript."
    } else {
        $overlayProc = Start-Process powershell.exe `
            -ArgumentList @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "`"$overlayScript`"") `
            -PassThru
        Write-Host "  Overlay started." -ForegroundColor Green
    }

    Write-Host "Opening http://127.0.0.1:8000 ..." -ForegroundColor Green
    Write-Host "Press Ctrl+C here to stop the server and overlay." -ForegroundColor Gray
    Start-Process "http://127.0.0.1:8000"
    Wait-Process -Id $srvProc.Id
} finally {
    if ($null -ne $overlayProc -and -not $overlayProc.HasExited) {
        Stop-Process -Id $overlayProc.Id -Force -ErrorAction SilentlyContinue
    }
    if ($null -ne $srvProc -and -not $srvProc.HasExited) {
        Stop-Process -Id $srvProc.Id -Force -ErrorAction SilentlyContinue
    }
    Write-Host "Cleanup complete." -ForegroundColor Green
}
