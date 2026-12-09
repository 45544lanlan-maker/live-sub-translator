param(
    [string]$SubPath = "$PSScriptRoot\live-sub.json",
    [int]$MaxHistory = 2
)

Add-Type -AssemblyName PresentationFramework
Add-Type -AssemblyName PresentationCore
Add-Type -AssemblyName WindowsBase

[xml]$xaml = @"
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
        xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
        xmlns:shell="clr-namespace:System.Windows.Shell;assembly=PresentationFramework"
        Title="Live Bilingual Subtitles"
        Width="1120"
        Height="360"
        MinWidth="640"
        MinHeight="180"
        WindowStyle="None"
        AllowsTransparency="True"
        Background="Transparent"
        Topmost="True"
        ShowInTaskbar="True"
        ResizeMode="CanResize">
    <shell:WindowChrome.WindowChrome>
        <shell:WindowChrome CaptionHeight="0"
                            ResizeBorderThickness="10"
                            GlassFrameThickness="0"
                            CornerRadius="0"/>
    </shell:WindowChrome.WindowChrome>
    <Border x:Name="RootBorder"
            Background="#CC101827"
            BorderBrush="#38FFFFFF"
            BorderThickness="1"
            CornerRadius="16"
            Padding="24,16,24,18"
            Margin="8">
        <Grid>
            <Grid.RowDefinitions>
                <RowDefinition Height="Auto"/>
                <RowDefinition Height="Auto"/>
                <RowDefinition Height="Auto"/>
            </Grid.RowDefinitions>

            <!-- 頂部狀態與關閉列（可拖曳移動整個字幕視窗） -->
            <Grid x:Name="DragArea" Grid.Row="0" Margin="0,0,0,10">
                <StackPanel Orientation="Horizontal" VerticalAlignment="Center">
                    <Border x:Name="LiveIndicator"
                            Width="8" Height="8"
                            CornerRadius="4"
                            Background="#38BDF8"
                            Margin="0,0,8,0"
                            VerticalAlignment="Center"/>
                    <TextBlock x:Name="StatusLabel"
                               Text="即時雙語字幕  ·  可拖曳移動"
                               Foreground="#A9B7CB"
                               FontFamily="Microsoft JhengHei UI"
                               FontSize="11.5"
                               VerticalAlignment="Center"/>
                    <Border x:Name="LangBadge"
                            Background="Transparent"
                            BorderThickness="0"
                            CornerRadius="6"
                            Padding="7,2"
                            Margin="10,0,0,0">
                        <TextBlock x:Name="LangBadgeText"
                                   Text="AUTO"
                                   Foreground="#FBBF24"
                                   FontFamily="Consolas"
                                   FontSize="10"
                                   FontWeight="Bold"/>
                    </Border>
                </StackPanel>
                <Button x:Name="CloseBtn"
                        Content="✕"
                        Width="22" Height="22"
                        HorizontalAlignment="Right"
                        Background="Transparent"
                        BorderThickness="0"
                        Foreground="#94A3B8"
                        FontSize="12"
                        Cursor="Hand"/>
            </Grid>

            <!-- 前幾句歷史雙語紀錄區 -->
            <StackPanel x:Name="HistoryPanel" Grid.Row="1" Margin="0,0,0,4"/>

            <!-- 分隔線 -->
            <Border x:Name="DividerLine"
                    Grid.Row="1"
                    Height="1"
                    Background="Transparent"
                    VerticalAlignment="Bottom"
                    Margin="0,6,0,6"
                    Visibility="Collapsed"/>

            <!-- 目前最新一句（原文 + 繁中翻譯） -->
            <Border Grid.Row="2"
                    Background="Transparent"
                    BorderThickness="0"
                    CornerRadius="10"
                    Padding="14,10,14,12"
                    Margin="0,2,0,0">
                <StackPanel>
                    <TextBlock Text="原文"
                               Foreground="#7DD3FC"
                               FontFamily="Microsoft JhengHei UI"
                               FontSize="10"
                               FontWeight="Bold"
                               Margin="0,0,0,3"/>
                    <TextBlock x:Name="CurrentSrcText"
                               Text="正在啟動翻譯管線..."
                               Foreground="#B8C4D4"
                               FontFamily="Malgun Gothic, Yu Gothic UI, Microsoft JhengHei UI"
                               FontSize="15"
                               TextWrapping="Wrap"
                               Margin="0,0,0,8"/>
                    <Border Height="1" Background="Transparent" Margin="0,0,0,7"/>
                    <TextBlock Text="繁體中文譯文"
                               Foreground="#A7F3D0"
                               FontFamily="Microsoft JhengHei UI"
                               FontSize="10"
                               FontWeight="Bold"
                               Margin="0,0,0,3"/>
                    <TextBlock x:Name="CurrentTrnText"
                               Text="正在準備載入語音與翻譯模型..."
                               Foreground="#FFFFFF"
                               FontFamily="Microsoft JhengHei UI"
                               FontSize="26"
                               FontWeight="Bold"
                               TextWrapping="Wrap"/>
                </StackPanel>
            </Border>

            <!-- 右下角可見縮放把手；邊框其他位置也可直接縮放 -->
            <Thumb x:Name="ResizeGrip"
                   Grid.RowSpan="3"
                   HorizontalAlignment="Right"
                   VerticalAlignment="Bottom"
                   Width="22"
                   Height="22"
                   Margin="0,0,-10,-10"
                   Cursor="SizeNWSE"
                   Opacity="0.72">
                <Thumb.Template>
                    <ControlTemplate>
                        <TextBlock Text="◢"
                                   Foreground="#C4D3E8"
                                   FontSize="14"
                                   HorizontalAlignment="Right"
                                   VerticalAlignment="Bottom"/>
                    </ControlTemplate>
                </Thumb.Template>
            </Thumb>
        </Grid>
    </Border>
</Window>
"@

$reader = New-Object System.Xml.XmlNodeReader $xaml
$window = [Windows.Markup.XamlReader]::Load($reader)

$statusLabel    = $window.FindName("StatusLabel")
$liveIndicator  = $window.FindName("LiveIndicator")
$langBadgeText  = $window.FindName("LangBadgeText")
$closeBtn       = $window.FindName("CloseBtn")
$dragArea       = $window.FindName("DragArea")
$rootBorder     = $window.FindName("RootBorder")
$resizeGrip     = $window.FindName("ResizeGrip")
$historyPanel   = $window.FindName("HistoryPanel")
$dividerLine    = $window.FindName("DividerLine")
$currentSrcText = $window.FindName("CurrentSrcText")
$currentTrnText = $window.FindName("CurrentTrnText")

$workArea = [System.Windows.SystemParameters]::WorkArea
$window.Left = [Math]::Max($workArea.Left + 10, ($workArea.Width - $window.Width) / 2 + $workArea.Left)
$script:BottomAnchor = $workArea.Bottom - 26
$script:IsDragging = $false

$normalBackground = [System.Windows.Media.SolidColorBrush]::new([System.Windows.Media.Color]::FromArgb(204, 16, 24, 39))
$hoverBackground = [System.Windows.Media.SolidColorBrush]::new([System.Windows.Media.Color]::FromArgb(224, 23, 32, 51))
$normalBorder = [System.Windows.Media.SolidColorBrush]::new([System.Windows.Media.Color]::FromArgb(56, 255, 255, 255))
$hoverBorder = [System.Windows.Media.SolidColorBrush]::new([System.Windows.Media.Color]::FromArgb(112, 125, 211, 252))
$normalBackground.Freeze()
$hoverBackground.Freeze()
$normalBorder.Freeze()
$hoverBorder.Freeze()

$rootBorder.Background = $normalBackground
$rootBorder.BorderBrush = $normalBorder

$rootBorder.Add_MouseEnter({
    $rootBorder.Background = $hoverBackground
    $rootBorder.BorderBrush = $hoverBorder
    $closeBtn.Opacity = 1
    $resizeGrip.Opacity = 1
})

$rootBorder.Add_MouseLeave({
    $rootBorder.Background = $normalBackground
    $rootBorder.BorderBrush = $normalBorder
    $closeBtn.Opacity = 0.72
    $resizeGrip.Opacity = 0.72
})

$closeBtn.Opacity = 0.72
$closeBtn.Add_MouseEnter({
    $closeBtn.Foreground = [System.Windows.Media.BrushConverter]::new().ConvertFromString("#FFFFFF")
})
$closeBtn.Add_MouseLeave({
    $closeBtn.Foreground = [System.Windows.Media.BrushConverter]::new().ConvertFromString("#94A3B8")
})

$resizeGrip.Add_DragDelta({
    param($sender, $e)
    $window.Width = [Math]::Max($window.MinWidth, [Math]::Min($workArea.Width, $window.Width + $e.HorizontalChange))
    $window.Height = [Math]::Max($window.MinHeight, [Math]::Min($workArea.Height, $window.Height + $e.VerticalChange))
    $script:BottomAnchor = $window.Top + $window.ActualHeight
})

$window.Add_SizeChanged({
    if (-not $script:IsDragging -and $window.ActualHeight -gt 0) {
        $window.Top = [Math]::Max($workArea.Top + 10, $script:BottomAnchor - $window.ActualHeight)
    }
})

$rootBorder.Add_MouseLeftButtonDown({
    param($sender, $e)
    if ($e.ButtonState -eq [System.Windows.Input.MouseButtonState]::Pressed) {
        $source = $e.OriginalSource
        while ($null -ne $source) {
            if ($source -is [System.Windows.Controls.Button] -or
                $source -is [System.Windows.Controls.Primitives.Thumb]) {
                return
            }
            if ($source -eq $rootBorder) { break }
            $source = [System.Windows.Media.VisualTreeHelper]::GetParent($source)
        }

        $script:IsDragging = $true
        try {
            $window.DragMove()
            $script:BottomAnchor = $window.Top + $window.ActualHeight
        } finally {
            $script:IsDragging = $false
        }
    }
})

$window.Add_KeyDown({
    param($sender, $e)
    if ($e.Key -eq [System.Windows.Input.Key]::Escape) {
        $window.Close()
    }
})

$closeBtn.Add_Click({
    $window.Close()
})

$script:LastSig = ""

$timer = New-Object System.Windows.Threading.DispatcherTimer
$timer.Interval = [TimeSpan]::FromMilliseconds(85)
$tickHandler = {
    if (-not (Test-Path -LiteralPath $SubPath)) { return }

    $rawJson = $null
    for ($i = 0; $i -lt 5; $i++) {
        try {
            $fs = [System.IO.File]::Open($SubPath, [System.IO.FileMode]::Open, [System.IO.FileAccess]::Read, [System.IO.FileShare]::ReadWrite)
            $sr = New-Object System.IO.StreamReader($fs, [System.Text.Encoding]::UTF8)
            $rawJson = $sr.ReadToEnd()
            $sr.Close()
            $fs.Close()
            break
        } catch {
            Start-Sleep -Milliseconds 10
        }
    }

    if ([string]::IsNullOrWhiteSpace($rawJson)) { return }

    try {
        $data = $rawJson | ConvertFrom-Json
    } catch {
        return
    }

    $histCount = if ($data.history) { @($data.history).Count } else { 0 }
    $histSig = ""
    if ($histCount -gt 0) {
        $histSig = (@($data.history) | ForEach-Object { "$($_.segmentId):$($_.translatedText)" }) -join "|"
    }
    $sig = "$($data.segmentId)|$($data.state)|$($data.sourceText)|$($data.translatedText)|$histSig"
    if ($sig -eq $script:LastSig) { return }
    $script:LastSig = $sig

    # 1. 渲染前幾句歷史字幕（由舊到新排列在上方）
    $historyPanel.Children.Clear()
    $histList = @()
    if ($data.history) {
        $histList = @($data.history)
        if ($histList.Count -gt $MaxHistory) {
            $histList = $histList[($histList.Count - $MaxHistory)..($histList.Count - 1)]
        }
    }

    if ($histList.Count -gt 0) {
        $dividerLine.Visibility = [System.Windows.Visibility]::Visible
        foreach ($item in $histList) {
            $itemCard = New-Object System.Windows.Controls.Border
            $itemCard.Background = [System.Windows.Media.BrushConverter]::new().ConvertFromString("#00000000")
            $itemCard.BorderThickness = New-Object System.Windows.Thickness(0)
            $itemCard.CornerRadius = New-Object System.Windows.CornerRadius(8)
            $itemCard.Padding = New-Object System.Windows.Thickness(12, 8, 12, 8)
            $itemCard.Margin = New-Object System.Windows.Thickness(0, 0, 0, 6)

            $itemStack = New-Object System.Windows.Controls.StackPanel

            $hSrc = New-Object System.Windows.Controls.TextBlock
            $hSrc.Text = [string]$item.sourceText
            $hSrc.Foreground = [System.Windows.Media.BrushConverter]::new().ConvertFromString("#9DAAC0")
            $hSrc.FontFamily = New-Object System.Windows.Media.FontFamily("Malgun Gothic, Yu Gothic UI, Microsoft JhengHei UI")
            $hSrc.FontSize = 13
            $hSrc.TextWrapping = [System.Windows.TextWrapping]::Wrap

            $hTrn = New-Object System.Windows.Controls.TextBlock
            $hTrn.Text = [string]$item.translatedText
            $hTrn.Foreground = [System.Windows.Media.BrushConverter]::new().ConvertFromString("#DCE5F2")
            $hTrn.FontFamily = New-Object System.Windows.Media.FontFamily("Microsoft JhengHei UI")
            $hTrn.FontSize = 16.5
            $hTrn.TextWrapping = [System.Windows.TextWrapping]::Wrap

            $itemStack.Children.Add($hSrc) | Out-Null
            $itemStack.Children.Add($hTrn) | Out-Null
            $itemCard.Child = $itemStack
            $historyPanel.Children.Add($itemCard) | Out-Null
        }
    } else {
        $dividerLine.Visibility = [System.Windows.Visibility]::Collapsed
    }

    # 2. 更新目前最新一句
    $currentSrcText.Text = [string]$data.sourceText
    $currentTrnText.Text = [string]$data.translatedText
    $langCode = ([string]$data.sourceLang).ToUpper()
    if ([string]::IsNullOrWhiteSpace($langCode)) { $langCode = "AUTO" }
    $langBadgeText.Text = $langCode

    if ($data.state -eq "loading") {
        $liveIndicator.Background = [System.Windows.Media.BrushConverter]::new().ConvertFromString("#FBBF24")
        $currentTrnText.Foreground = [System.Windows.Media.BrushConverter]::new().ConvertFromString("#FBBF24")
        $statusLabel.Text = "⏳ 模型載入與暖機中 ($($data.sourceLang)) · 請稍候..."
    } elseif ($data.state -eq "ready") {
        $liveIndicator.Background = [System.Windows.Media.BrushConverter]::new().ConvertFromString("#34D399")
        $currentTrnText.Foreground = [System.Windows.Media.BrushConverter]::new().ConvertFromString("#34D399")
        $statusLabel.Text = "✓ 系統準備好了 ($($data.sourceLang)) · 偵測到語音將自動翻譯"
    } elseif ($data.state -eq "interim") {
        $liveIndicator.Background = [System.Windows.Media.BrushConverter]::new().ConvertFromString("#38BDF8")
        $currentTrnText.Foreground = [System.Windows.Media.BrushConverter]::new().ConvertFromString("#7DD3FC")
        $statusLabel.Text = "● 累積完整句中 ($($data.sourceLang)) · 可拖曳移動"
    } else {
        $liveIndicator.Background = [System.Windows.Media.BrushConverter]::new().ConvertFromString("#A7F3D0")
        $currentTrnText.Foreground = [System.Windows.Media.BrushConverter]::new().ConvertFromString("#FFFFFF")
        $engine = [string]$data.engine
        $engineLabel = [string]$data.engineLabel
        if (-not [string]::IsNullOrWhiteSpace($engineLabel)) {
            $engTag = "☁ $engineLabel"
            if ($engine -ne "cloud") {
                $engTag = "💻 $engineLabel"
            }
        } elseif ($engine -eq "cloud") {
            $engTag = "☁ 線上 AI"
        } else {
            $engTag = "💻 本機 Ollama"
        }
        $statusLabel.Text = "✓ 已定稿 · $engTag ($($data.sourceLang)) · 顯示最近 $($histList.Count + 1) 句"
    }
}
$timer.Add_Tick($tickHandler)

$window.Add_Closed({
    $timer.Stop()
})

$timer.Start()
$null = $window.ShowDialog()