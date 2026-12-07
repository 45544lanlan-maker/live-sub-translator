Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
[System.Windows.Forms.Application]::EnableVisualStyles()

$scr = [System.Windows.Forms.Screen]::PrimaryScreen.WorkingArea
$w = [Math]::Min(920, $scr.Width - 60)
$h = 135

$form = New-Object System.Windows.Forms.Form
$form.FormBorderStyle = "None"
$form.StartPosition = "Manual"
$form.Size = New-Object System.Drawing.Size($w, $h)
$form.Location = New-Object System.Drawing.Point([int](($scr.Width - $w) / 2), [int]($scr.Bottom - $h - 28))
$form.TopMost = $true
$form.ShowInTaskbar = $false
$form.BackColor = [System.Drawing.Color]::FromArgb(14, 17, 23)
$form.Opacity = 0.88
$form.KeyPreview = $true
$form.Add_KeyDown({ param($s, $e) if ($e.KeyCode -eq "Escape") { $form.Close() } })

$lblSrc = New-Object System.Windows.Forms.Label
$lblSrc.Location = New-Object System.Drawing.Point(20, 14)
$lblSrc.Size = New-Object System.Drawing.Size(($w - 40), 30)
$lblSrc.TextAlign = "MiddleCenter"
$lblSrc.ForeColor = [System.Drawing.Color]::FromArgb(186, 230, 253)
$lblSrc.Font = New-Object System.Drawing.Font("Microsoft JhengHei UI", 12)

$lblTrn = New-Object System.Windows.Forms.Label
$lblTrn.Location = New-Object System.Drawing.Point(20, 48)
$lblTrn.Size = New-Object System.Drawing.Size(($w - 40), 68)
$lblTrn.TextAlign = "MiddleCenter"
$lblTrn.ForeColor = [System.Drawing.Color]::White
$lblTrn.Font = New-Object System.Drawing.Font("Microsoft JhengHei UI", 20, [System.Drawing.FontStyle]::Bold)

$script:drag = $false
$script:offset = [System.Drawing.Point]::Empty
$onDown = { param($s, $e) if ($e.Button -eq "Left") { $script:drag = $true; $script:offset = New-Object System.Drawing.Point($e.X, $e.Y) } }
$onMove = { param($s, $e) if ($script:drag) { $form.Location = New-Object System.Drawing.Point(($form.Left + $e.X - $script:offset.X), ($form.Top + $e.Y - $script:offset.Y)) } }
$onUp   = { $script:drag = $false }

foreach ($c in @($form, $lblSrc, $lblTrn)) {
  $c.Add_MouseDown($onDown); $c.Add_MouseMove($onMove); $c.Add_MouseUp($onUp)
}

$form.Controls.Add($lblSrc)
$form.Controls.Add($lblTrn)

$liveFile = Join-Path $PSScriptRoot "live-sub.json"
$demoItems = @(
  @{ interim = $true;  src = "ちょっと待って…"; trn = "等一下……" },
  @{ interim = $true;  src = "ちょっと待って、さっきのプレイ"; trn = "等一下，剛剛那波操作" },
  @{ interim = $false; src = "ちょっと待って、さっきのプレイもう一回見たい！"; trn = "等一下，剛剛那波操作想再看一次！" },
  @{ interim = $true;  src = "If we push mid right now..."; trn = "如果我們現在直接推中路……" },
  @{ interim = $false; src = "If we push mid right now, they won't have time to reset."; trn = "如果我們現在直接推中路，他們會來不及重整陣型。" }
)

$script:i = 0
$script:lastTick = 0
$tick = {
  if (Test-Path $liveFile) {
    try {
      $raw = Get-Content -Path $liveFile -Raw -Encoding UTF8
      if ($raw) {
        $data = $raw | ConvertFrom-Json
        $lblSrc.Text = [string]$data.sourceText
        $lblTrn.Text = [string]$data.translatedText
        $isInterim = ($data.state -eq "interim")
        $lblTrn.ForeColor = if ($isInterim) { [System.Drawing.Color]::FromArgb(125, 211, 252) } else { [System.Drawing.Color]::White }
      }
    } catch {}
  } else {
    $script:lastTick += 1
    if ($script:lastTick -ge 8) {
      $script:lastTick = 0
      $cur = $demoItems[$script:i % $demoItems.Count]
      $lblSrc.Text = $cur.src
      $lblTrn.Text = $cur.trn
      $lblTrn.ForeColor = if ($cur.interim) { [System.Drawing.Color]::FromArgb(125, 211, 252) } else { [System.Drawing.Color]::White }
      $script:i += 1
    }
  }
}

$cur = $demoItems[0]
$lblSrc.Text = $cur.src
$lblTrn.Text = $cur.trn
$lblTrn.ForeColor = [System.Drawing.Color]::FromArgb(125, 211, 252)
$script:i = 1

$tmr = New-Object System.Windows.Forms.Timer
$tmr.Interval = 150
$tmr.Add_Tick($tick)
$tmr.Start()

[void]$form.ShowDialog()
$tmr.Stop()