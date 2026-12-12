# -*- coding: utf-8 -*-
# Windows SMTC (System Media Transport Controls) 輕量即時橋接腳本
# 以 4Hz 輸出目前系統正在播放的音樂／瀏覽器影片資訊（單行 UTF-8 JSON），供 Python 歌詞與影片字幕同步器讀取。

[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName System.Runtime.WindowsRuntime

$asTaskGeneric = (
    [System.WindowsRuntimeSystemExtensions].GetMethods() |
    Where-Object {
        $_.Name -eq 'AsTask' -and
        $_.GetParameters().Count -eq 1 -and
        $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
    }
)[0]

function Await-WinRT($WinRtTask, $ResultType) {
    $asTask = $asTaskGeneric.MakeGenericMethod($ResultType)
    $netTask = $asTask.Invoke($null, @($WinRtTask))
    if (-not $netTask.Wait(2500)) { return $null }
    return $netTask.Result
}

[Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager, Windows.Media.Control, ContentType = WindowsRuntime] | Out-Null
[Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties, Windows.Media.Control, ContentType = WindowsRuntime] | Out-Null

$mgr = $null
try {
    $mgr = Await-WinRT ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager]::RequestAsync()) ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager])
} catch {
    [Console]::Out.WriteLine('{"available":false,"error":"smtc_init_failed"}')
    [Console]::Out.Flush()
    exit 0
}

$lastKey = ""
$cachedTitle = ""
$cachedArtist = ""
$cachedAlbum = ""

while ($true) {
    try {
        $sess = if ($null -ne $mgr) { $mgr.GetCurrentSession() } else { $null }
        if ($null -eq $sess) {
            $payload = @{
                available = $true
                active    = $false
                tsMs      = [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds()
            }
        } else {
            $pb = $sess.GetPlaybackInfo()
            $tl = $sess.GetTimelineProperties()
            $statusStr = [string]$pb.PlaybackStatus
            $appId = [string]$sess.SourceAppUserModelId

            # 每次讀取媒體屬性（若失敗則沿用快取，避免閃爍）
            try {
                $props = Await-WinRT ($sess.TryGetMediaPropertiesAsync()) ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties])
                if ($null -ne $props) {
                    $cachedTitle  = [string]$props.Title
                    $cachedArtist = [string]$props.Artist
                    $cachedAlbum  = [string]$props.AlbumTitle
                }
            } catch {}

            $posSec = [math]::Round($tl.Position.TotalSeconds, 3)
            $durSec = [math]::Round($tl.EndTime.TotalSeconds, 3)
            $updMs  = try { $tl.LastUpdatedTime.ToUnixTimeMilliseconds() } catch { [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds() }

            $payload = @{
                available     = $true
                active        = $true
                app           = $appId
                title         = $cachedTitle
                artist        = $cachedArtist
                album         = $cachedAlbum
                status        = $statusStr
                positionSec   = $posSec
                durationSec   = $durSec
                lastUpdatedMs = $updMs
                tsMs          = [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds()
            }
        }
        $line = ConvertTo-Json -InputObject $payload -Compress
        [Console]::Out.WriteLine($line)
        [Console]::Out.Flush()
    } catch {
        [Console]::Out.WriteLine('{"available":true,"active":false}')
        [Console]::Out.Flush()
    }
    Start-Sleep -Milliseconds 250
}
