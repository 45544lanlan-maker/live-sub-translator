param(
    [string]$SubPath = "$PSScriptRoot\live-sub.json",
    [int]$MaxHistory = 2
)

Add-Type -AssemblyName PresentationFramework
Add-Type -AssemblyName PresentationCore
Add-Type -AssemblyName WindowsBase

$projectRoot = Split-Path -Parent $PSScriptRoot
$layoutConfigPath = Join-Path $projectRoot "logs\overlay_layout.json"

[xml]$xaml = @"
<Window Icon="C:\live-sub-translator\app.ico" xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
        xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
        xmlns:shell="clr-namespace:System.Windows.Shell;assembly=PresentationFramework"
        Title="Live Bilingual Subtitles"
        Width="1120"
        Height="340"
        MinWidth="520"
        MinHeight="165"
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
    <Window.Resources>
        <Style x:Key="HudIconBtn" TargetType="Button">
            <Setter Property="Background" Value="#24FFFFFF"/>
            <Setter Property="Foreground" Value="#CBD5E1"/>
            <Setter Property="BorderBrush" Value="#2AFFFFFF"/>
            <Setter Property="BorderThickness" Value="1"/>
            <Setter Property="FontFamily" Value="Microsoft JhengHei UI"/>
            <Setter Property="FontSize" Value="11"/>
            <Setter Property="FontWeight" Value="Bold"/>
            <Setter Property="Height" Value="23"/>
            <Setter Property="Padding" Value="7,0"/>
            <Setter Property="Margin" Value="4,0,0,0"/>
            <Setter Property="Cursor" Value="Hand"/>
            <Setter Property="Template">
                <Setter.Value>
                    <ControlTemplate TargetType="Button">
                        <Border x:Name="Bd"
                                Background="{TemplateBinding Background}"
                                BorderBrush="{TemplateBinding BorderBrush}"
                                BorderThickness="{TemplateBinding BorderThickness}"
                                CornerRadius="6"
                                Padding="{TemplateBinding Padding}">
                            <ContentPresenter HorizontalAlignment="Center" VerticalAlignment="Center"/>
                        </Border>
                        <ControlTemplate.Triggers>
                            <Trigger Property="IsMouseOver" Value="True">
                                <Setter TargetName="Bd" Property="Background" Value="#4838BDF8"/>
                                <Setter TargetName="Bd" Property="BorderBrush" Value="#9938BDF8"/>
                                <Setter Property="Foreground" Value="#FFFFFF"/>
                            </Trigger>
                        </ControlTemplate.Triggers>
                    </ControlTemplate>
                </Setter.Value>
            </Setter>
        </Style>
    </Window.Resources>

    <Border x:Name="RootBorder"
            BorderThickness="1.2"
            CornerRadius="18"
            Margin="10"
            ClipToBounds="True">
        <Border.Effect>
            <DropShadowEffect Color="#000000" BlurRadius="24" ShadowDepth="5" Opacity="0.65"/>
        </Border.Effect>
        <Grid>
            <Grid.RowDefinitions>
                <RowDefinition Height="3.5"/>
                <RowDefinition Height="*"/>
            </Grid.RowDefinitions>

            <!-- 頂部極光動態漸層能量條 -->
            <Border x:Name="AuroraBar" Grid.Row="0" CornerRadius="18,18,0,0">
                <Border.Background>
                    <LinearGradientBrush StartPoint="0,0" EndPoint="1,0">
                        <GradientStop Color="#38BDF8" Offset="0.0"/>
                        <GradientStop Color="#818CF8" Offset="0.42"/>
                        <GradientStop Color="#F472B6" Offset="0.76"/>
                        <GradientStop Color="#34D399" Offset="1.0"/>
                    </LinearGradientBrush>
                </Border.Background>
            </Border>

            <Grid Grid.Row="1" Margin="20,11,20,14">
                <Grid.RowDefinitions>
                    <RowDefinition Height="Auto"/>
                    <RowDefinition Height="*"/>
                    <RowDefinition Height="Auto"/>
                </Grid.RowDefinitions>

                <!-- 頂部狀態列與快速操作鈕 -->
                <Grid x:Name="DragArea" Grid.Row="0" Margin="0,0,0,8">
                    <StackPanel Orientation="Horizontal" VerticalAlignment="Center">
                        <Border x:Name="LiveIndicator"
                                Width="9" Height="9"
                                CornerRadius="5"
                                Background="#38BDF8"
                                Margin="0,0,9,0"
                                VerticalAlignment="Center">
                            <Border.Effect>
                                <DropShadowEffect x:Name="LiveGlow" Color="#38BDF8" BlurRadius="10" ShadowDepth="0" Opacity="0.9"/>
                            </Border.Effect>
                        </Border>
                        <Border x:Name="LangBadge"
                                Background="#2638BDF8"
                                BorderBrush="#6638BDF8"
                                BorderThickness="1"
                                CornerRadius="6"
                                Padding="7,1.5"
                                Margin="0,0,8,0">
                            <TextBlock x:Name="LangBadgeText"
                                       Text="AUTO"
                                       Foreground="#7DD3FC"
                                       FontFamily="Consolas"
                                       FontSize="10.5"
                                       FontWeight="Bold"/>
                        </Border>
                        <Border x:Name="EngineBadge"
                                Background="#20A78BFA"
                                BorderBrush="#55A78BFA"
                                BorderThickness="1"
                                CornerRadius="6"
                                Padding="7,1.5"
                                Margin="0,0,9,0"
                                Visibility="Collapsed">
                            <TextBlock x:Name="EngineBadgeText"
                                       Text=""
                                       Foreground="#DDD6FE"
                                       FontFamily="Microsoft JhengHei UI"
                                       FontSize="10.5"
                                       FontWeight="SemiBold"/>
                        </Border>
                        <TextBlock x:Name="StatusLabel"
                                   Text="即時雙語字幕  ·  可拖曳移動／四邊縮放 · Ctrl+滾輪調字體"
                                   Foreground="#B6C4DA"
                                   FontFamily="Microsoft JhengHei UI"
                                   FontSize="11.5"
                                   VerticalAlignment="Center"/>
                    </StackPanel>

                    <StackPanel x:Name="QuickToolbar" Orientation="Horizontal" HorizontalAlignment="Right" VerticalAlignment="Center" Opacity="0.72">
                        <Button x:Name="FontDownBtn" Content="A-" Style="{StaticResource HudIconBtn}" ToolTip="縮小字幕字體（Ctrl + - / Ctrl + 滾輪）"/>
                        <Button x:Name="FontSizeBtn" Content="27pt" Style="{StaticResource HudIconBtn}" Foreground="#7DD3FC" ToolTip="目前字幕大小（點擊重設為預設 27pt）"/>
                        <Button x:Name="FontUpBtn" Content="A+" Style="{StaticResource HudIconBtn}" ToolTip="放大字幕字體（Ctrl + + / Ctrl + 滾輪）"/>
                        <Button x:Name="WinSizeBtn" Content="⛶ 標準" Style="{StaticResource HudIconBtn}" Foreground="#A7F3D0" ToolTip="快速切換視窗尺寸（精巧 / 標準 / 寬螢幕），亦可拖曳四邊或右下角自由縮放"/>
                        <Button x:Name="OpacityBtn" Content="◐" Style="{StaticResource HudIconBtn}" ToolTip="切換背景深淺透明度"/>
                        <Button x:Name="CloseBtn" Content="✕" Width="24" Padding="0" Style="{StaticResource HudIconBtn}" ToolTip="關閉字幕視窗 (Esc)"/>
                    </StackPanel>
                </Grid>

                <!-- 前幾句歷史雙語紀錄區（可彈性捲動，視窗縮小時不裁切目前最新一句） -->
                <ScrollViewer x:Name="HistoryScroller"
                              Grid.Row="1"
                              VerticalScrollBarVisibility="Hidden"
                              HorizontalScrollBarVisibility="Disabled"
                              VerticalAlignment="Bottom"
                              Margin="0,0,0,2">
                    <StackPanel>
                        <StackPanel x:Name="HistoryPanel"/>
                        <Border x:Name="DividerLine"
                                Height="1"
                                Margin="4,3,4,6"
                                Visibility="Collapsed">
                            <Border.Background>
                                <LinearGradientBrush StartPoint="0,0" EndPoint="1,0">
                                    <GradientStop Color="#0038BDF8" Offset="0.0"/>
                                    <GradientStop Color="#6638BDF8" Offset="0.35"/>
                                    <GradientStop Color="#66F472B6" Offset="0.7"/>
                                    <GradientStop Color="#00F472B6" Offset="1.0"/>
                                </LinearGradientBrush>
                            </Border.Background>
                        </Border>
                    </StackPanel>
                </ScrollViewer>

                <!-- 目前最新一句（原文 + 繁中翻譯，含絲滑滑入動畫與彈性捲動保護） -->
                <Border x:Name="CurrentCard"
                        Grid.Row="2"
                        Background="#1CFFFFFF"
                        BorderBrush="#24FFFFFF"
                        BorderThickness="1"
                        CornerRadius="12"
                        Padding="14,9,14,11"
                        Margin="0,2,0,0">
                    <Border.RenderTransform>
                        <TranslateTransform x:Name="CurrentSlide" Y="0"/>
                    </Border.RenderTransform>
                    <ScrollViewer VerticalScrollBarVisibility="Auto" HorizontalScrollBarVisibility="Disabled" MaxHeight="360">
                        <StackPanel>
                            <StackPanel Orientation="Horizontal" Margin="0,0,0,3">
                                <Border Width="3" Height="11" CornerRadius="1.5" Background="#38BDF8" Margin="0,0,6,0" VerticalAlignment="Center"/>
                                <TextBlock x:Name="SrcHeaderLabel"
                                           Text="原文"
                                           Foreground="#7DD3FC"
                                           FontFamily="Microsoft JhengHei UI"
                                           FontSize="10.5"
                                           FontWeight="Bold"/>
                            </StackPanel>
                            <TextBlock x:Name="CurrentSrcText"
                                       Text="正在啟動翻譯管線..."
                                       Foreground="#CBD5E1"
                                       FontFamily="Malgun Gothic, Yu Gothic UI, Microsoft JhengHei UI"
                                       FontSize="15.5"
                                       TextWrapping="Wrap"
                                       Margin="9,0,0,7"/>

                            <StackPanel Orientation="Horizontal" Margin="0,0,0,3">
                                <Border Width="3" Height="12" CornerRadius="1.5" Background="#34D399" Margin="0,0,6,0" VerticalAlignment="Center"/>
                                <TextBlock x:Name="TrnHeaderLabel"
                                           Text="繁體中文譯文"
                                           Foreground="#6EE7B7"
                                           FontFamily="Microsoft JhengHei UI"
                                           FontSize="10.5"
                                           FontWeight="Bold"/>
                            </StackPanel>
                            <TextBlock x:Name="CurrentTrnText"
                                       Text="正在準備載入語音與翻譯模型..."
                                       Foreground="#FFFFFF"
                                       FontFamily="Microsoft JhengHei UI"
                                       FontSize="27"
                                       FontWeight="Bold"
                                       TextWrapping="Wrap"
                                       Margin="9,0,0,0">
                                <TextBlock.Effect>
                                    <DropShadowEffect Color="#000000" BlurRadius="8" ShadowDepth="1.5" Opacity="0.82"/>
                                </TextBlock.Effect>
                            </TextBlock>
                        </StackPanel>
                    </ScrollViewer>
                </Border>

                <!-- 右下角可見縮放把手（增大點擊熱區，拖曳順暢不與位置錨點衝突） -->
                <Thumb x:Name="ResizeGrip"
                       Grid.RowSpan="3"
                       HorizontalAlignment="Right"
                       VerticalAlignment="Bottom"
                       Width="26"
                       Height="26"
                       Margin="0,0,-12,-10"
                       Cursor="SizeNWSE"
                       Opacity="0.72"
                       ToolTip="拖曳調整字幕視窗大小">
                    <Thumb.Template>
                        <ControlTemplate>
                            <Border Background="Transparent">
                                <TextBlock Text="◢"
                                           Foreground="#7DD3FC"
                                           FontSize="15"
                                           HorizontalAlignment="Right"
                                           VerticalAlignment="Bottom"/>
                            </Border>
                        </ControlTemplate>
                    </Thumb.Template>
                </Thumb>
            </Grid>
        </Grid>
    </Border>
</Window>
"@

$reader = New-Object System.Xml.XmlNodeReader $xaml
$window = [Windows.Markup.XamlReader]::Load($reader)

$statusLabel     = $window.FindName("StatusLabel")
$liveIndicator   = $window.FindName("LiveIndicator")
$liveGlow        = $window.FindName("LiveGlow")
$langBadge       = $window.FindName("LangBadge")
$langBadgeText   = $window.FindName("LangBadgeText")
$engineBadge     = $window.FindName("EngineBadge")
$engineBadgeText = $window.FindName("EngineBadgeText")
$quickToolbar    = $window.FindName("QuickToolbar")
$fontDownBtn     = $window.FindName("FontDownBtn")
$fontSizeBtn     = $window.FindName("FontSizeBtn")
$fontUpBtn       = $window.FindName("FontUpBtn")
$winSizeBtn      = $window.FindName("WinSizeBtn")
$opacityBtn      = $window.FindName("OpacityBtn")
$closeBtn        = $window.FindName("CloseBtn")
$rootBorder      = $window.FindName("RootBorder")
$resizeGrip      = $window.FindName("ResizeGrip")
$historyScroller = $window.FindName("HistoryScroller")
$historyPanel    = $window.FindName("HistoryPanel")
$dividerLine     = $window.FindName("DividerLine")
$currentCard     = $window.FindName("CurrentCard")
$currentSlide    = $window.FindName("CurrentSlide")
$srcHeaderLabel  = $window.FindName("SrcHeaderLabel")
$trnHeaderLabel  = $window.FindName("TrnHeaderLabel")
$currentSrcText  = $window.FindName("CurrentSrcText")
$currentTrnText  = $window.FindName("CurrentTrnText")

$workArea = [System.Windows.SystemParameters]::WorkArea
$script:IsDragging = $false
$script:IsResizing = $false
$script:TrnFontSize = 27.0
$script:SrcFontSize = 15.5
$script:HistTrnFontSize = 17.5
$script:HistSrcFontSize = 13.0
$script:BgMode = 0
$script:WinPresetIdx = 1
$script:LastLayoutStamp = ""
$script:SuppressLayoutSave = $false
$script:LayoutDirtyAt = [DateTime]::MinValue

$window.Add_SizeChanged({
    if (-not $script:SuppressLayoutSave) {
        $script:LayoutDirtyAt = [DateTime]::UtcNow
    }
})

$winPresets = @(
    @{ Name = "精巧"; Width = 800.0;  Height = 250.0 },
    @{ Name = "標準"; Width = 1120.0; Height = 340.0 },
    @{ Name = "寬螢幕"; Width = 1440.0; Height = 420.0 }
)

# 預設位置置中於螢幕下方
$window.Left = [Math]::Max($workArea.Left + 10, ($workArea.Width - $window.Width) / 2 + $workArea.Left)
$window.Top  = [Math]::Max($workArea.Top + 10, $workArea.Bottom - $window.Height - 26)

# 預先建立並 Freeze 所有 Brush 與 FontFamily（避免每次更新字幕產生 GC 壓力）
function New-FrozenBrush([string]$hex) {
    $b = [System.Windows.Media.BrushConverter]::new().ConvertFromString($hex)
    if ($b.CanFreeze) { $b.Freeze() }
    return $b
}

function New-FrozenGradient([string]$c1, [string]$c2) {
    $g = New-Object System.Windows.Media.LinearGradientBrush(
        [System.Windows.Media.ColorConverter]::ConvertFromString($c1),
        [System.Windows.Media.ColorConverter]::ConvertFromString($c2),
        [System.Windows.Point]::new(0, 0),
        [System.Windows.Point]::new(1, 1)
    )
    $g.Freeze()
    return $g
}

$bgThemes = @(
    @{ Normal = (New-FrozenGradient "#D80C1326" "#D0161D38"); Hover = (New-FrozenGradient "#EA101933" "#E41D264A") },
    @{ Normal = (New-FrozenGradient "#F00A1020" "#EC12182E"); Hover = (New-FrozenGradient "#F70E162B" "#F418203D") },
    @{ Normal = (New-FrozenGradient "#990C1326" "#94161D38"); Hover = (New-FrozenGradient "#CC101933" "#C61D264A") }
)

$normalBorder   = New-FrozenBrush "#44FFFFFF"
$hoverBorder    = New-FrozenBrush "#AA38BDF8"
$histCardBg     = New-FrozenBrush "#12FFFFFF"
$histCardBorder = New-FrozenBrush "#1AFFFFFF"
$histSrcFg      = New-FrozenBrush "#9FB0C8"
$histTrnFg      = New-FrozenBrush "#E2EBF8"

$srcFontFamily  = New-Object System.Windows.Media.FontFamily("Malgun Gothic, Yu Gothic UI, Microsoft JhengHei UI")
$trnFontFamily  = New-Object System.Windows.Media.FontFamily("Microsoft JhengHei UI")

$stateBrushes = @{
    loading = @{ Dot = (New-FrozenBrush "#FBBF24"); Glow = [System.Windows.Media.ColorConverter]::ConvertFromString("#FBBF24"); Text = (New-FrozenBrush "#FDE68A"); CardBorder = (New-FrozenBrush "#44FBBF24") }
    ready   = @{ Dot = (New-FrozenBrush "#34D399"); Glow = [System.Windows.Media.ColorConverter]::ConvertFromString("#34D399"); Text = (New-FrozenBrush "#6EE7B7"); CardBorder = (New-FrozenBrush "#4434D399") }
    interim = @{ Dot = (New-FrozenBrush "#38BDF8"); Glow = [System.Windows.Media.ColorConverter]::ConvertFromString("#38BDF8"); Text = (New-FrozenBrush "#7DD3FC"); CardBorder = (New-FrozenBrush "#4838BDF8") }
    final   = @{ Dot = (New-FrozenBrush "#34D399"); Glow = [System.Windows.Media.ColorConverter]::ConvertFromString("#34D399"); Text = (New-FrozenBrush "#FFFFFF"); CardBorder = (New-FrozenBrush "#36FFFFFF") }
}

$langStyles = @{
    KO   = @{ Bg = (New-FrozenBrush "#2838BDF8"); Bd = (New-FrozenBrush "#6638BDF8"); Fg = (New-FrozenBrush "#7DD3FC") }
    JA   = @{ Bg = (New-FrozenBrush "#28F472B6"); Bd = (New-FrozenBrush "#66F472B6"); Fg = (New-FrozenBrush "#F9A8D4") }
    EN   = @{ Bg = (New-FrozenBrush "#2834D399"); Bd = (New-FrozenBrush "#6634D399"); Fg = (New-FrozenBrush "#6EE7B7") }
    AUTO = @{ Bg = (New-FrozenBrush "#28FBBF24"); Bd = (New-FrozenBrush "#66FBBF24"); Fg = (New-FrozenBrush "#FDE68A") }
}

$script:IsHovered = $false
function Apply-BgTheme {
    $theme = $bgThemes[$script:BgMode]
    $rootBorder.Background = if ($script:IsHovered) { $theme.Hover } else { $theme.Normal }
    $rootBorder.BorderBrush = if ($script:IsHovered) { $hoverBorder } else { $normalBorder }
}

function Clamp-WindowToWorkArea {
    $wa = [System.Windows.SystemParameters]::WorkArea
    $window.Width  = [Math]::Max($window.MinWidth,  [Math]::Min($wa.Width - 16,  $window.Width))
    $window.Height = [Math]::Max($window.MinHeight, [Math]::Min($wa.Height - 16, $window.Height))
    $maxLeft = $wa.Right - $window.Width
    $maxTop  = $wa.Bottom - $window.Height
    $window.Left = [Math]::Max($wa.Left, [Math]::Min($maxLeft, $window.Left))
    $window.Top  = [Math]::Max($wa.Top,  [Math]::Min($maxTop,  $window.Top))
}

function Save-OverlayLayout {
    if ($script:SuppressLayoutSave) { return }
    if ($window.WindowState -ne [System.Windows.WindowState]::Normal) { return }
    if ($window.Left -lt -10000 -or $window.Top -lt -10000) { return }
    try {
        $dir = Split-Path -Parent $layoutConfigPath
        if (-not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Path $dir | Out-Null }
        $payload = @{
            width       = [Math]::Round($window.Width)
            height      = [Math]::Round($window.Height)
            left        = [Math]::Round($window.Left)
            top         = [Math]::Round($window.Top)
            trnFontSize = [Math]::Round($script:TrnFontSize)
            bgMode      = $script:BgMode
            updatedBy   = "overlay"
        }
        $json = ConvertTo-Json -InputObject $payload -Depth 2
        [System.IO.File]::WriteAllText($layoutConfigPath, $json, (New-Object System.Text.UTF8Encoding $false))
        $fi = [System.IO.FileInfo]::new($layoutConfigPath)
        $script:LastLayoutStamp = "$($fi.LastWriteTimeUtc.Ticks):$($fi.Length)"
    } catch {}
}

function Apply-SubtitleFontSize([double]$newTrnSize, [switch]$SkipSave) {
    $clamped = [Math]::Max(16.0, [Math]::Min(56.0, [Math]::Round($newTrnSize)))
    $script:TrnFontSize     = $clamped
    $script:SrcFontSize     = [Math]::Max(11.0, [Math]::Round($clamped * 0.58, 1))
    $script:HistTrnFontSize = [Math]::Max(12.0, [Math]::Round($clamped * 0.65, 1))
    $script:HistSrcFontSize = [Math]::Max(10.0, [Math]::Round($clamped * 0.48, 1))
    $hdrSize                = [Math]::Max(9.5,  [Math]::Min(14.0, [Math]::Round($clamped * 0.38, 1)))

    # 1. 立即套用至目前最新一句與標籤
    $currentTrnText.FontSize = $script:TrnFontSize
    $currentSrcText.FontSize = $script:SrcFontSize
    $srcHeaderLabel.FontSize = $hdrSize
    $trnHeaderLabel.FontSize = $hdrSize
    $fontSizeBtn.Content     = "$([int]$clamped)pt"

    # 2. 立即同步更新所有已渲染的歷史字幕卡片字體大小
    foreach ($card in $historyPanel.Children) {
        if ($card -is [System.Windows.Controls.Border] -and $card.Child -is [System.Windows.Controls.StackPanel]) {
            $kids = $card.Child.Children
            if ($kids.Count -ge 1 -and $kids[0] -is [System.Windows.Controls.TextBlock]) {
                $kids[0].FontSize = $script:HistSrcFontSize
            }
            if ($kids.Count -ge 2 -and $kids[1] -is [System.Windows.Controls.TextBlock]) {
                $kids[1].FontSize = $script:HistTrnFontSize
            }
        }
    }

    # 3. 確保放大字體後視窗不會過矮導致目前最新句顯示不足
    $minNeededHeight = [Math]::Min($workArea.Height - 40, $clamped * 4.4 + 135)
    if ($window.Height -lt $minNeededHeight -and -not $script:IsResizing) {
        $delta = $minNeededHeight - $window.Height
        $window.Height = $minNeededHeight
        $window.Top = [Math]::Max($workArea.Top + 10, $window.Top - $delta)
    }

    if (-not $SkipSave) { Save-OverlayLayout }
}

function Load-OverlayLayout([switch]$LiveReload) {
    if (-not [System.IO.File]::Exists($layoutConfigPath)) { return }
    try {
        $fi = [System.IO.FileInfo]::new($layoutConfigPath)
        $stamp = "$($fi.LastWriteTimeUtc.Ticks):$($fi.Length)"
        if ($LiveReload -and $stamp -eq $script:LastLayoutStamp) { return }
        $raw = [System.IO.File]::ReadAllText($layoutConfigPath, [System.Text.Encoding]::UTF8)
        if ([string]::IsNullOrWhiteSpace($raw)) { return }
        $cfg = $raw | ConvertFrom-Json
        $script:LastLayoutStamp = $stamp

        $script:SuppressLayoutSave = $true
        try {
            if ($null -ne $cfg.width -and [double]$cfg.width -ge $window.MinWidth) {
                $window.Width = [double]$cfg.width
            }
            if ($null -ne $cfg.height -and [double]$cfg.height -ge $window.MinHeight) {
                $window.Height = [double]$cfg.height
            }
            if (-not $LiveReload) {
                if ($null -ne $cfg.left) { $window.Left = [double]$cfg.left }
                if ($null -ne $cfg.top)  { $window.Top  = [double]$cfg.top }
            }
            if ($null -ne $cfg.bgMode) {
                $script:BgMode = ([int]$cfg.bgMode) % $bgThemes.Count
                Apply-BgTheme
            }
            if ($null -ne $cfg.trnFontSize) {
                Apply-SubtitleFontSize ([double]$cfg.trnFontSize) -SkipSave
            }
            Clamp-WindowToWorkArea
        } finally {
            $script:SuppressLayoutSave = $false
        }
    } catch {}
}

Apply-BgTheme
Apply-SubtitleFontSize $script:TrnFontSize -SkipSave
Load-OverlayLayout

# 啟動呼吸燈脈衝動畫（純 GPU 合成，幾乎零 CPU）
$pulseAnim = New-Object System.Windows.Media.Animation.DoubleAnimation
$pulseAnim.From = 1.0
$pulseAnim.To = 0.35
$pulseAnim.Duration = [System.Windows.Duration]::new([TimeSpan]::FromMilliseconds(1100))
$pulseAnim.AutoReverse = $true
$pulseAnim.RepeatBehavior = [System.Windows.Media.Animation.RepeatBehavior]::Forever
$liveIndicator.BeginAnimation([System.Windows.UIElement]::OpacityProperty, $pulseAnim)

# 新句滑入微動畫物件
$slideEase = New-Object System.Windows.Media.Animation.CubicEase
$slideEase.EasingMode = [System.Windows.Media.Animation.EasingMode]::EaseOut
$slideEase.Freeze()

function Invoke-SubtitleEntrance {
    $slideAnim = New-Object System.Windows.Media.Animation.DoubleAnimation(7.0, 0.0, [System.Windows.Duration]::new([TimeSpan]::FromMilliseconds(150)))
    $slideAnim.EasingFunction = $slideEase
    $fadeAnim = New-Object System.Windows.Media.Animation.DoubleAnimation(0.72, 1.0, [System.Windows.Duration]::new([TimeSpan]::FromMilliseconds(150)))
    $currentSlide.BeginAnimation([System.Windows.Media.TranslateTransform]::YProperty, $slideAnim)
    $currentCard.BeginAnimation([System.Windows.UIElement]::OpacityProperty, $fadeAnim)
}

$rootBorder.Add_MouseEnter({
    $script:IsHovered = $true
    Apply-BgTheme
    $quickToolbar.Opacity = 1.0
    $resizeGrip.Opacity = 1.0
})

$rootBorder.Add_MouseLeave({
    $script:IsHovered = $false
    Apply-BgTheme
    $quickToolbar.Opacity = 0.72
    $resizeGrip.Opacity = 0.72
})

$fontDownBtn.Add_Click({ Apply-SubtitleFontSize ($script:TrnFontSize - 2.0) })
$fontUpBtn.Add_Click({   Apply-SubtitleFontSize ($script:TrnFontSize + 2.0) })
$fontSizeBtn.Add_Click({ Apply-SubtitleFontSize 27.0 })

$winSizeBtn.Add_Click({
    $script:WinPresetIdx = ($script:WinPresetIdx + 1) % $winPresets.Count
    $preset = $winPresets[$script:WinPresetIdx]
    $oldBottom = $window.Top + $window.Height
    $oldCenterX = $window.Left + ($window.Width / 2.0)
    $window.Width  = [Math]::Min($workArea.Width - 24,  $preset.Width)
    $window.Height = [Math]::Min($workArea.Height - 24, $preset.Height)
    $window.Left   = $oldCenterX - ($window.Width / 2.0)
    $window.Top    = $oldBottom - $window.Height
    Clamp-WindowToWorkArea
    $winSizeBtn.Content = "⛶ $($preset.Name)"
    Save-OverlayLayout
})

$opacityBtn.Add_Click({
    $script:BgMode = ($script:BgMode + 1) % $bgThemes.Count
    Apply-BgTheme
    Save-OverlayLayout
})

$resizeGrip.Add_DragStarted({
    $script:IsResizing = $true
})

$resizeGrip.Add_DragDelta({
    param($sender, $e)
    $window.Width  = [Math]::Max($window.MinWidth,  [Math]::Min($workArea.Width - 16,  $window.Width  + $e.HorizontalChange))
    $window.Height = [Math]::Max($window.MinHeight, [Math]::Min($workArea.Height - 16, $window.Height + $e.VerticalChange))
})

$resizeGrip.Add_DragCompleted({
    $script:IsResizing = $false
    Clamp-WindowToWorkArea
    Save-OverlayLayout
})

# Ctrl + 滾輪即時微調字幕大小
$window.Add_PreviewMouseWheel({
    param($sender, $e)
    if (([System.Windows.Input.Keyboard]::Modifiers -band [System.Windows.Input.ModifierKeys]::Control) -ne 0) {
        $step = if ($e.Delta -gt 0) { 2.0 } else { -2.0 }
        Apply-SubtitleFontSize ($script:TrnFontSize + $step)
        $e.Handled = $true
    }
})

$rootBorder.Add_MouseLeftButtonDown({
    param($sender, $e)
    if ($e.ButtonState -eq [System.Windows.Input.MouseButtonState]::Pressed) {
        $source = $e.OriginalSource
        while ($null -ne $source) {
            if ($source -is [System.Windows.Controls.Button] -or
                $source -is [System.Windows.Controls.Primitives.Thumb] -or
                $source -is [System.Windows.Controls.Primitives.ScrollBar]) {
                return
            }
            if ($source -eq $rootBorder) { break }
            $source = [System.Windows.Media.VisualTreeHelper]::GetParent($source)
        }

        $script:IsDragging = $true
        try {
            $window.DragMove()
            Save-OverlayLayout
        } finally {
            $script:IsDragging = $false
        }
    }
})

$window.Add_KeyDown({
    param($sender, $e)
    $ctrl = ([System.Windows.Input.Keyboard]::Modifiers -band [System.Windows.Input.ModifierKeys]::Control) -ne 0
    if ($e.Key -eq [System.Windows.Input.Key]::Escape) {
        $window.Close()
    } elseif ($ctrl -and ($e.Key -eq [System.Windows.Input.Key]::OemPlus -or $e.Key -eq [System.Windows.Input.Key]::Add)) {
        Apply-SubtitleFontSize ($script:TrnFontSize + 2.0)
        $e.Handled = $true
    } elseif ($ctrl -and ($e.Key -eq [System.Windows.Input.Key]::OemMinus -or $e.Key -eq [System.Windows.Input.Key]::Subtract)) {
        Apply-SubtitleFontSize ($script:TrnFontSize - 2.0)
        $e.Handled = $true
    } elseif ($ctrl -and ($e.Key -eq [System.Windows.Input.Key]::D0 -or $e.Key -eq [System.Windows.Input.Key]::NumPad0)) {
        Apply-SubtitleFontSize 27.0
        $e.Handled = $true
    }
})

$closeBtn.Add_Click({
    $window.Close()
})

$script:LastFileStamp = ""
$script:LastSig = ""
$script:LastHistSig = ""
$script:LastSegId = ""

$timer = New-Object System.Windows.Threading.DispatcherTimer
$timer.Interval = [TimeSpan]::FromMilliseconds(80)
$tickHandler = {
    # 若透過四邊邊框調整過視窗大小，待拖曳停止 400ms 後自動寫入記憶檔
    if ($script:LayoutDirtyAt -ne [DateTime]::MinValue -and ([DateTime]::UtcNow - $script:LayoutDirtyAt).TotalMilliseconds -ge 400) {
        $script:LayoutDirtyAt = [DateTime]::MinValue
        Save-OverlayLayout
    }
    # 檢查主控台是否即時變更了字幕字體或視窗大小設定
    Load-OverlayLayout -LiveReload

    if (-not [System.IO.File]::Exists($SubPath)) { return }

    # 先檢查檔案修改時間與大小：沒變動直接跳過（零檔案讀取、零 JSON 解析）
    try {
        $fi = [System.IO.FileInfo]::new($SubPath)
        $stamp = "$($fi.LastWriteTimeUtc.Ticks):$($fi.Length)"
        if ($stamp -eq $script:LastFileStamp) { return }
    } catch {
        return
    }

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
            Start-Sleep -Milliseconds 8
        }
    }

    if ([string]::IsNullOrWhiteSpace($rawJson)) { return }

    try {
        $data = $rawJson | ConvertFrom-Json
    } catch {
        return
    }

    $script:LastFileStamp = $stamp

    $histList = @()
    if ($data.history) {
        $histList = @($data.history)
        if ($histList.Count -gt $MaxHistory) {
            $histList = $histList[($histList.Count - $MaxHistory)..($histList.Count - 1)]
        }
    }
    $histSig = if ($histList.Count -gt 0) {
        ($histList | ForEach-Object { "$($_.segmentId):$($_.sourceText):$($_.translatedText)" }) -join "|"
    } else { "" }

    $sig = "$($data.segmentId)|$($data.state)|$($data.sourceText)|$($data.translatedText)|$histSig"
    if ($sig -eq $script:LastSig) { return }
    $script:LastSig = $sig

    # 1. 只在歷史清單真正改變時重建歷史卡片（並套用目前動態字體大小）
    if ($histSig -ne $script:LastHistSig) {
        $script:LastHistSig = $histSig
        $historyPanel.Children.Clear()
        if ($histList.Count -gt 0) {
            $dividerLine.Visibility = [System.Windows.Visibility]::Visible
            foreach ($item in $histList) {
                $itemCard = New-Object System.Windows.Controls.Border
                $itemCard.Background = $histCardBg
                $itemCard.BorderBrush = $histCardBorder
                $itemCard.BorderThickness = [System.Windows.Thickness]::new(1)
                $itemCard.CornerRadius = [System.Windows.CornerRadius]::new(9)
                $itemCard.Padding = [System.Windows.Thickness]::new(12, 6, 12, 6)
                $itemCard.Margin = [System.Windows.Thickness]::new(0, 0, 0, 5)

                $itemStack = New-Object System.Windows.Controls.StackPanel

                $hSrc = New-Object System.Windows.Controls.TextBlock
                $hSrc.Text = [string]$item.sourceText
                $hSrc.Foreground = $histSrcFg
                $hSrc.FontFamily = $srcFontFamily
                $hSrc.FontSize = $script:HistSrcFontSize
                $hSrc.TextWrapping = [System.Windows.TextWrapping]::Wrap

                $hTrn = New-Object System.Windows.Controls.TextBlock
                $hTrn.Text = [string]$item.translatedText
                $hTrn.Foreground = $histTrnFg
                $hTrn.FontFamily = $trnFontFamily
                $hTrn.FontSize = $script:HistTrnFontSize
                $hTrn.FontWeight = [System.Windows.FontWeights]::SemiBold
                $hTrn.TextWrapping = [System.Windows.TextWrapping]::Wrap
                $hTrn.Margin = [System.Windows.Thickness]::new(0, 2, 0, 0)

                $itemStack.Children.Add($hSrc) | Out-Null
                $itemStack.Children.Add($hTrn) | Out-Null
                $itemCard.Child = $itemStack
                $historyPanel.Children.Add($itemCard) | Out-Null
            }
            $historyScroller.ScrollToEnd()
        } else {
            $dividerLine.Visibility = [System.Windows.Visibility]::Collapsed
        }
    }

    # 2. 更新目前最新一句與進場微動畫
    $segId = [string]$data.segmentId
    $currentSrcText.Text = [string]$data.sourceText
    $currentTrnText.Text = [string]$data.translatedText
    if ($segId -ne $script:LastSegId) {
        $script:LastSegId = $segId
        Invoke-SubtitleEntrance
    }

    # 3. 語言徽章配色
    $langCode = ([string]$data.sourceLang).ToUpper()
    if ([string]::IsNullOrWhiteSpace($langCode)) { $langCode = "AUTO" }
    $langBadgeText.Text = $langCode
    $ls = if ($langStyles.ContainsKey($langCode)) { $langStyles[$langCode] } else { $langStyles["AUTO"] }
    $langBadge.Background = $ls.Bg
    $langBadge.BorderBrush = $ls.Bd
    $langBadgeText.Foreground = $ls.Fg

    # 4. 狀態指示燈與引擎延遲徽章
    $stateKey = [string]$data.state
    if (-not $stateBrushes.ContainsKey($stateKey)) { $stateKey = "final" }
    $sb = $stateBrushes[$stateKey]
    $liveIndicator.Background = $sb.Dot
    $liveGlow.Color = $sb.Glow
    $currentTrnText.Foreground = $sb.Text
    $currentCard.BorderBrush = $sb.CardBorder

    if ($stateKey -eq "loading") {
        $engineBadge.Visibility = [System.Windows.Visibility]::Collapsed
        $statusLabel.Text = "正在暖機語音與翻譯引擎 · 請稍候..."
    } elseif ($stateKey -eq "ready") {
        $engineBadge.Visibility = [System.Windows.Visibility]::Collapsed
        $statusLabel.Text = "就緒 · 偵測到語音立即翻譯"
    } elseif ($stateKey -eq "interim") {
        $engineBadge.Visibility = [System.Windows.Visibility]::Collapsed
        $statusLabel.Text = "即時聆聽中 · 可拖曳縮放／Ctrl+滾輪調字體"
    } else {
        $engine = [string]$data.engine
        $engineLabel = [string]$data.engineLabel
        $latText = ""
        if ($null -ne $data.latencyMs -and [int]$data.latencyMs -ge 0) {
            $latText = " · $([int]$data.latencyMs)ms"
        }
        if (-not [string]::IsNullOrWhiteSpace($engineLabel)) {
            $prefix = if ($engineLabel.StartsWith("⚡")) { "" } elseif ($engine -eq "cloud") { "☁ " } else { "💻 " }
            $engTag = "$prefix$engineLabel$latText"
        } elseif ($engine -eq "cloud") {
            $engTag = "☁ 線上 AI$latText"
        } else {
            $engTag = "💻 本機 Ollama$latText"
        }
        $engineBadgeText.Text = $engTag
        $engineBadge.Visibility = [System.Windows.Visibility]::Visible
        $statusLabel.Text = "最近 $($histList.Count + 1) 句 · $([Math]::Round($window.Width))×$([Math]::Round($window.Height)) · Esc 關閉"
    }
}
$timer.Add_Tick($tickHandler)

$window.Add_Closed({
    $timer.Stop()
    Save-OverlayLayout
})

$timer.Start()
$null = $window.ShowDialog()
