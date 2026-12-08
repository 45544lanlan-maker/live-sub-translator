param(
    [switch]$Demo,
    [string]$SubtitlePath = "",
    [ValidateRange(0.3, 1.0)][double]$Opacity = 0.88,
    [ValidateRange(0.3, 1.0)][double]$WidthRatio = 0.78,
    [ValidateRange(1.0, 30.0)][double]$FinalDisplaySeconds = 5.5,
    [ValidateRange(2.0, 60.0)][double]$InterimTimeoutSeconds = 8.0
)

$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
[System.Windows.Forms.Application]::EnableVisualStyles()

if (-not ("OverlayNative" -as [type])) {
    Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;

public static class OverlayNative {
    [DllImport("user32.dll", SetLastError = true)]
    public static extern int GetWindowLong(IntPtr hWnd, int nIndex);
    [DllImport("user32.dll", SetLastError = true)]
    public static extern int SetWindowLong(IntPtr hWnd, int nIndex, int dwNewLong);
    [DllImport("user32.dll", SetLastError = true)]
    public static extern bool RegisterHotKey(IntPtr hWnd, int id, uint modifiers, uint key);
    [DllImport("user32.dll", SetLastError = true)]
    public static extern bool UnregisterHotKey(IntPtr hWnd, int id);

    public const int GWL_EXSTYLE = -20;
    public const int WS_EX_LAYERED = 0x80000;
    public const int WS_EX_TRANSPARENT = 0x20;
    public const uint MOD_ALT = 0x0001;
    public const uint MOD_CONTROL = 0x0002;
}
"@
}

if (-not ("OverlayHotkeyMessageFilter" -as [type])) {
    Add-Type -TypeDefinition @"
using System;
using System.Windows.Forms;

public sealed class OverlayHotkeyMessageFilter : IMessageFilter {
    public Action OnHotkey;
    public bool PreFilterMessage(ref Message message) {
        if (message.Msg == 0x0312 && message.WParam.ToInt32() == 9001) {
            if (OnHotkey != null) OnHotkey();
            return true;
        }
        return false;
    }
}
"@ -ReferencedAssemblies System.Windows.Forms
}

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$liveSubPath = if ([string]::IsNullOrWhiteSpace($SubtitlePath)) {
    Join-Path $scriptDir "live-sub.json"
} elseif ([System.IO.Path]::IsPathRooted($SubtitlePath)) {
    $SubtitlePath
} else {
    Join-Path (Get-Location).Path $SubtitlePath
}
$liveSubPath = [System.IO.Path]::GetFullPath($liveSubPath)
$hotkeyId = 9001
$script:clickThrough = $false
$script:hotkeyRegistered = $false
$script:messageFilterAdded = $false

$screen = [System.Windows.Forms.Screen]::PrimaryScreen.WorkingArea
$windowWidth = [Math]::Min(1080, [Math]::Max(480, [int]($screen.Width * $WidthRatio)))
$windowOpacity = [float]$Opacity

$form = New-Object System.Windows.Forms.Form
$form.Text = "Live Sub Overlay"
$form.FormBorderStyle = [System.Windows.Forms.FormBorderStyle]::None
$form.TopMost = $true
$form.ShowInTaskbar = $false
$form.StartPosition = [System.Windows.Forms.FormStartPosition]::Manual
$form.BackColor = [System.Drawing.Color]::FromArgb(18, 22, 30)
$form.Opacity = $windowOpacity
$form.KeyPreview = $true
$form.Width = $windowWidth
$form.Height = 96
$form.Left = [int](($screen.Width - $windowWidth) / 2)
$form.Top = $screen.Bottom - $form.Height - 28

$statusBadge = New-Object System.Windows.Forms.Label
$statusBadge.Text = "置頂字幕就緒（拖曳移動 | Ctrl+Alt+T 切換穿透 | Esc 關閉）"
$statusBadge.ForeColor = [System.Drawing.Color]::FromArgb(148, 163, 184)
$statusBadge.Font = [System.Drawing.Font]::new("Microsoft JhengHei", [single]8.5)
$statusBadge.AutoSize = $true
$statusBadge.Location = [System.Drawing.Point]::new(14, 6)

$sourceLabel = New-Object System.Windows.Forms.Label
$sourceLabel.ForeColor = [System.Drawing.Color]::FromArgb(147, 197, 253)
$sourceLabel.Font = [System.Drawing.Font]::new("Microsoft JhengHei", [single]11)
$sourceLabel.AutoSize = $false
$sourceLabel.AutoEllipsis = $true
$sourceLabel.Location = [System.Drawing.Point]::new(14, 24)
$sourceLabel.Width = $windowWidth - 28
$sourceLabel.Height = 24
$sourceLabel.TextAlign = [System.Drawing.ContentAlignment]::MiddleCenter

$translationLabel = New-Object System.Windows.Forms.Label
$translationLabel.Text = "等待即時翻譯字幕..."
$translationLabel.ForeColor = [System.Drawing.Color]::White
$translationLabel.Font = [System.Drawing.Font]::new("Microsoft JhengHei", [single]17, [System.Drawing.FontStyle]::Bold)
$translationLabel.AutoSize = $false
$translationLabel.AutoEllipsis = $true
$translationLabel.Location = [System.Drawing.Point]::new(14, 50)
$translationLabel.Width = $windowWidth - 28
$translationLabel.Height = 40
$translationLabel.TextAlign = [System.Drawing.ContentAlignment]::MiddleCenter

$form.Controls.Add($statusBadge)
$form.Controls.Add($sourceLabel)
$form.Controls.Add($translationLabel)

$script:dragging = $false
$script:dragScreenStart = [System.Drawing.Point]::Empty
$script:dragFormStart = [System.Drawing.Point]::Empty
$onMouseDown = {
    param($sender, $eventArgs)
    if (-not $script:clickThrough -and $eventArgs.Button -eq [System.Windows.Forms.MouseButtons]::Left) {
        $script:dragging = $true
        $script:dragScreenStart = [System.Windows.Forms.Cursor]::Position
        $script:dragFormStart = [System.Drawing.Point]::new($form.Left, $form.Top)
        $form.Capture = $true
    }
}
$onMouseMove = {
    param($sender, $eventArgs)
    if ($script:dragging) {
        $cursor = [System.Windows.Forms.Cursor]::Position
        $left = $script:dragFormStart.X + $cursor.X - $script:dragScreenStart.X
        $top = $script:dragFormStart.Y + $cursor.Y - $script:dragScreenStart.Y
        $vs = [System.Windows.Forms.SystemInformation]::VirtualScreen
        $left = [Math]::Max($vs.Left, [Math]::Min($vs.Right - $form.Width, $left))
        $top = [Math]::Max($vs.Top, [Math]::Min($vs.Bottom - $form.Height, $top))
        $form.Location = [System.Drawing.Point]::new([int]$left, [int]$top)
    }
}
$onMouseUp = {
    $script:dragging = $false
    $form.Capture = $false
}

foreach ($control in @($form, $statusBadge, $sourceLabel, $translationLabel)) {
    $control.Add_MouseDown($onMouseDown)
    $control.Add_MouseMove($onMouseMove)
    $control.Add_MouseUp($onMouseUp)
}

$form.Add_KeyDown({
    param($sender, $eventArgs)
    if ($eventArgs.KeyCode -eq [System.Windows.Forms.Keys]::Escape) {
        $form.Close()
    }
})

function Toggle-ClickThrough {
    $style = [OverlayNative]::GetWindowLong($form.Handle, [OverlayNative]::GWL_EXSTYLE)
    if (-not $script:clickThrough) {
        $newStyle = $style -bor [OverlayNative]::WS_EX_LAYERED -bor [OverlayNative]::WS_EX_TRANSPARENT
        [void][OverlayNative]::SetWindowLong($form.Handle, [OverlayNative]::GWL_EXSTYLE, $newStyle)
        $script:clickThrough = $true
        $statusBadge.Text = "[滑鼠穿透已開啟] 按 Ctrl+Alt+T 恢復可拖曳狀態"
        $form.Opacity = [Math]::Max([double]0.3, [double]$windowOpacity - 0.10)
    } else {
        $newStyle = $style -band (-bnot [OverlayNative]::WS_EX_TRANSPARENT)
        [void][OverlayNative]::SetWindowLong($form.Handle, [OverlayNative]::GWL_EXSTYLE, $newStyle)
        $script:clickThrough = $false
        $statusBadge.Text = "置頂字幕就緒（拖曳移動 | Ctrl+Alt+T 切換穿透 | Esc 關閉）"
        $form.Opacity = $windowOpacity
    }
}

$hotkeyFilter = New-Object OverlayHotkeyMessageFilter
$hotkeyFilter.OnHotkey = [Action]{ Toggle-ClickThrough }
[System.Windows.Forms.Application]::AddMessageFilter($hotkeyFilter)
$script:messageFilterAdded = $true

$form.Add_HandleCreated({
    $modifiers = [OverlayNative]::MOD_CONTROL -bor [OverlayNative]::MOD_ALT
    $script:hotkeyRegistered = [OverlayNative]::RegisterHotKey(
        $form.Handle,
        $hotkeyId,
        $modifiers,
        [uint32][System.Windows.Forms.Keys]::T
    )
    if (-not $script:hotkeyRegistered) {
        $errorCode = [Runtime.InteropServices.Marshal]::GetLastWin32Error()
        $statusBadge.Text = "Ctrl+Alt+T 無法註冊（錯誤 $errorCode）"
        [Console]::Error.WriteLine("[Overlay] RegisterHotKey failed: $errorCode")
    }
})

$form.Add_FormClosing({
    if ($script:hotkeyRegistered) {
        [void][OverlayNative]::UnregisterHotKey($form.Handle, $hotkeyId)
        $script:hotkeyRegistered = $false
    }
})

$script:srcFontSize = 11
$script:trnFontSize = 17
function Update-SubtitleLayout([string]$source, [string]$translation, [string]$state) {
    if ($null -eq $source) { $source = "" }
    if ($null -eq $translation) { $translation = "" }

    $sourceLabel.Text = $source
    $translationLabel.Text = $translation
    $translationLabel.ForeColor = if ($state -eq "interim") {
        [System.Drawing.Color]::FromArgb(186, 230, 253)
    } else {
        [System.Drawing.Color]::White
    }

    $sourceSize = if ($source.Length -gt 90) { 9 } elseif ($source.Length -gt 55) { 10 } else { 11 }
    if ($sourceSize -ne $script:srcFontSize) {
        $oldFont = $sourceLabel.Font
        $sourceLabel.Font = [System.Drawing.Font]::new("Microsoft JhengHei", [single]$sourceSize)
        $script:srcFontSize = $sourceSize
        $oldFont.Dispose()
    }

    $translationSize = if ($translation.Length -gt 48) { 13 } elseif ($translation.Length -gt 32) { 15 } else { 17 }
    if ($translationSize -ne $script:trnFontSize) {
        $oldFont = $translationLabel.Font
        $translationLabel.Font = [System.Drawing.Font]::new("Microsoft JhengHei", [single]$translationSize, [System.Drawing.FontStyle]::Bold)
        $script:trnFontSize = $translationSize
        $oldFont.Dispose()
    }

    $availableWidth = [Math]::Max(240, $form.Width - 28)
    $sourceSizeInfo = [System.Windows.Forms.TextRenderer]::MeasureText(
        $(if ([string]::IsNullOrWhiteSpace($source)) { " " } else { $source }),
        $sourceLabel.Font,
        [System.Drawing.Size]::new([int]$availableWidth, 1000),
        [System.Windows.Forms.TextFormatFlags]::WordBreak
    )
    $translationSizeInfo = [System.Windows.Forms.TextRenderer]::MeasureText(
        $(if ([string]::IsNullOrWhiteSpace($translation)) { " " } else { $translation }),
        $translationLabel.Font,
        [System.Drawing.Size]::new([int]$availableWidth, 1000),
        [System.Windows.Forms.TextFormatFlags]::WordBreak
    )

    $sourceHeight = [Math]::Max(24, [int]$sourceSizeInfo.Height)
    $translationHeight = [Math]::Max(40, [int]$translationSizeInfo.Height)
    $hasText = -not [string]::IsNullOrWhiteSpace($source) -or -not [string]::IsNullOrWhiteSpace($translation)
    $neededHeight = if ($hasText) {
        [Math]::Max(96, [Math]::Min(180, 66 + $sourceHeight + $translationHeight))
    } else {
        96
    }
    $translationTop = 28 + $sourceHeight
    $sourceLabel.Height = $sourceHeight
    $translationLabel.Location = [System.Drawing.Point]::new(14, [int]$translationTop)
    $translationLabel.Height = [Math]::Max(40, $neededHeight - $translationTop - 8)

    if ($form.Height -ne $neededHeight) {
        $vs = [System.Windows.Forms.SystemInformation]::VirtualScreen
        $newTop = [Math]::Max($vs.Top, [Math]::Min($vs.Bottom - $neededHeight, $form.Bottom - $neededHeight))
        $form.SetBounds($form.Left, [int]$newTop, $form.Width, [int]$neededHeight)
    }
}

$demoSamples = @(
    @{ state = "interim"; src = "ちょっと待って…"; trn = "等一下……" },
    @{ state = "final"; src = "ちょっと待って、さっきのプレイもう一回見たい！"; trn = "等一下，剛剛那波操作想再看一次！" },
    @{ state = "final"; src = "If we push mid right now, they won't have time to reset."; trn = "如果我們現在直接推中路，他們會來不及重整陣型。" }
)

$script:lastWriteUtc = [DateTime]::MinValue
$script:lastRawJson = ""
$script:lastFinalAt = [DateTime]::MaxValue
$script:lastInterimAt = [DateTime]::MaxValue
$script:demoIndex = 0
$script:nextDemoAt = [DateTime]::UtcNow
$script:lastErrorMessage = ""

if ($Demo -and -not (Test-Path -LiteralPath $liveSubPath)) {
    $sample = $demoSamples[0]
    Update-SubtitleLayout $sample.src $sample.trn $sample.state
    $script:demoIndex = 1
    $script:nextDemoAt = [DateTime]::UtcNow.AddSeconds(2.5)
}

$timer = New-Object System.Windows.Forms.Timer
$timer.Interval = 80
$timer.Add_Tick({
    try {
        if (-not (Test-Path -LiteralPath $liveSubPath)) {
            if ($Demo) {
                if ([DateTime]::UtcNow -ge $script:nextDemoAt) {
                    $sample = $demoSamples[$script:demoIndex % $demoSamples.Count]
                    Update-SubtitleLayout $sample.src $sample.trn $sample.state
                    $script:demoIndex++
                    $script:nextDemoAt = [DateTime]::UtcNow.AddSeconds(2.5)
                }
            } elseif ($script:lastWriteUtc -ne [DateTime]::MinValue) {
                Update-SubtitleLayout "" "" "final"
                $script:lastWriteUtc = [DateTime]::MinValue
                $script:lastRawJson = ""
                $script:lastFinalAt = [DateTime]::MaxValue
                $script:lastInterimAt = [DateTime]::MaxValue
            }
            return
        }

        $item = Get-Item -LiteralPath $liveSubPath
        if ($item.LastWriteTimeUtc -ne $script:lastWriteUtc) {
            $stream = [System.IO.File]::Open(
                $liveSubPath,
                [System.IO.FileMode]::Open,
                [System.IO.FileAccess]::Read,
                ([System.IO.FileShare]::ReadWrite -bor [System.IO.FileShare]::Delete)
            )
            $reader = [System.IO.StreamReader]::new($stream, [System.Text.Encoding]::UTF8, $true)
            try {
                $raw = $reader.ReadToEnd()
            } finally {
                $reader.Dispose()
            }

            if ([string]::IsNullOrWhiteSpace($raw)) {
                Update-SubtitleLayout "" "" "final"
                $script:lastRawJson = ""
                $script:lastFinalAt = [DateTime]::MaxValue
                $script:lastInterimAt = [DateTime]::MaxValue
            } else {
                $data = $raw | ConvertFrom-Json
                if ($raw -ne $script:lastRawJson) {
                    $sourceText = if ($null -eq $data.sourceText) { "" } else { [string]$data.sourceText }
                    $translatedText = if ($null -eq $data.translatedText) { "" } else { [string]$data.translatedText }
                    $subtitleState = if ([string]$data.state -eq "interim") { "interim" } else { "final" }
                    $hasText = -not [string]::IsNullOrWhiteSpace($sourceText) -or -not [string]::IsNullOrWhiteSpace($translatedText)
                    Update-SubtitleLayout $sourceText $translatedText $subtitleState
                    $script:lastRawJson = $raw

                    if ($subtitleState -eq "final" -and -not [string]::IsNullOrWhiteSpace($translatedText)) {
                        $script:lastFinalAt = [DateTime]::UtcNow
                        $script:lastInterimAt = [DateTime]::MaxValue
                    } elseif ($subtitleState -eq "interim" -and $hasText) {
                        $script:lastInterimAt = [DateTime]::UtcNow
                        $script:lastFinalAt = [DateTime]::MaxValue
                    } else {
                        $script:lastFinalAt = [DateTime]::MaxValue
                        $script:lastInterimAt = [DateTime]::MaxValue
                    }
                }
            }
            $script:lastWriteUtc = $item.LastWriteTimeUtc
        }

        if ($script:lastFinalAt -ne [DateTime]::MaxValue -and
            ([DateTime]::UtcNow - $script:lastFinalAt).TotalSeconds -ge $FinalDisplaySeconds) {
            Update-SubtitleLayout "" "" "final"
            $script:lastFinalAt = [DateTime]::MaxValue
        }
        if ($script:lastInterimAt -ne [DateTime]::MaxValue -and
            ([DateTime]::UtcNow - $script:lastInterimAt).TotalSeconds -ge $InterimTimeoutSeconds) {
            Update-SubtitleLayout "" "" "final"
            $script:lastInterimAt = [DateTime]::MaxValue
        }
        $script:lastErrorMessage = ""
    } catch {
        $message = $_.Exception.Message
        if ($message -ne $script:lastErrorMessage) {
            [Console]::Error.WriteLine("[Overlay Error] " + $message)
            $script:lastErrorMessage = $message
        }
    }
})

$timer.Start()
try {
    [void]$form.ShowDialog()
} finally {
    $timer.Stop()
    if ($script:hotkeyRegistered) {
        [void][OverlayNative]::UnregisterHotKey($form.Handle, $hotkeyId)
        $script:hotkeyRegistered = $false
    }
    if ($script:messageFilterAdded) {
        [System.Windows.Forms.Application]::RemoveMessageFilter($hotkeyFilter)
        $script:messageFilterAdded = $false
    }
    $statusBadge.Font.Dispose()
    $sourceLabel.Font.Dispose()
    $translationLabel.Font.Dispose()
    $form.Dispose()
}
