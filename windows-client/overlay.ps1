param(
    [string]$SubPath = "$PSScriptRoot\live-sub.json",
    [int]$MaxHistory = 2
)

Add-Type -AssemblyName PresentationFramework
Add-Type -AssemblyName PresentationCore
Add-Type -AssemblyName WindowsBase

if (-not ("LiveSubWin32Topmost" -as [type])) {
    Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
public static class LiveSubWin32Topmost {
    private static readonly IntPtr HWND_TOPMOST = new IntPtr(-1);
    private const uint SWP_NOSIZE     = 0x0001;
    private const uint SWP_NOMOVE     = 0x0002;
    private const uint SWP_NOACTIVATE = 0x0010;
    [DllImport("user32.dll", SetLastError = true)]
    private static extern bool SetWindowPos(IntPtr hWnd, IntPtr hWndInsertAfter, int X, int Y, int cx, int cy, uint uFlags);
    public static void AssertTopmost(IntPtr hWnd) {
        if (hWnd != IntPtr.Zero) {
            SetWindowPos(hWnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE);
        }
    }
}
"@
}

$projectRoot = Split-Path -Parent $PSScriptRoot
$layoutConfigPath = Join-Path $projectRoot "logs\overlay_layout.json"

[xml]$xaml = @"
<Window Icon="C:\live-sub-translator\app.ico" xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
        xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
        xmlns:shell="clr-namespace:System.Windows.Shell;assembly=PresentationFramework"
        Title="Live Bilingual Subtitles"
        Width="860"
        Height="175"
        MinWidth="380"
        MinHeight="90"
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
            <DropShadowEffect x:Name="RootShadow" Color="#000000" BlurRadius="24" ShadowDepth="5" Opacity="0.65"/>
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

            <Grid x:Name="MainContentGrid" Grid.Row="1" Margin="20,11,20,14">
                <Grid.RowDefinitions>
                    <RowDefinition Height="Auto"/>
                    <RowDefinition Height="*"/>
                </Grid.RowDefinitions>

                <!-- 頂部狀態列與快速操作鈕（雙欄防窄螢幕重疊） -->
                <Grid x:Name="DragArea" Grid.Row="0" Margin="0,0,0,8">
                    <Grid.ColumnDefinitions>
                        <ColumnDefinition Width="*"/>
                        <ColumnDefinition Width="Auto"/>
                    </Grid.ColumnDefinitions>
                    <Grid Grid.Column="0" VerticalAlignment="Center" Margin="0,0,8,0">
                        <Grid.ColumnDefinitions>
                            <ColumnDefinition Width="Auto"/>
                            <ColumnDefinition Width="Auto"/>
                            <ColumnDefinition Width="Auto"/>
                            <ColumnDefinition Width="*"/>
                        </Grid.ColumnDefinitions>
                        <Border x:Name="LiveIndicator"
                                Grid.Column="0"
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
                                Grid.Column="1"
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
                                Grid.Column="2"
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
                                   Grid.Column="3"
                                   Text="即時雙語字幕  ·  可拖曳移動／四邊縮放 · Ctrl+滾輪調字體"
                                   Foreground="#B6C4DA"
                                   FontFamily="Microsoft JhengHei UI"
                                   FontSize="11.5"
                                   TextTrimming="CharacterEllipsis"
                                   TextWrapping="NoWrap"
                                   VerticalAlignment="Center"/>
                    </Grid>

                    <StackPanel x:Name="QuickToolbar" Grid.Column="1" Orientation="Horizontal" HorizontalAlignment="Right" VerticalAlignment="Center" Opacity="0.72">
                        <Button x:Name="FontDownBtn" Content="A-" Style="{StaticResource HudIconBtn}" ToolTip="縮小字幕字體（Ctrl + - / Ctrl + 滾輪）"/>
                        <Button x:Name="FontSizeBtn" Content="27pt" Style="{StaticResource HudIconBtn}" Foreground="#7DD3FC" ToolTip="目前字幕大小（點擊重設為預設 27pt）"/>
                        <Button x:Name="FontUpBtn" Content="A+" Style="{StaticResource HudIconBtn}" ToolTip="放大字幕字體（Ctrl + + / Ctrl + 滾輪）"/>
                        <Button x:Name="ToggleSrcBtn" Content="原文" Style="{StaticResource HudIconBtn}" Foreground="#7DD3FC" ToolTip="切換顯示／隱藏外語原文（隱藏後只留繁體中文，最省視線）"/>
                        <Button x:Name="ToggleHistBtn" Content="📜" Style="{StaticResource HudIconBtn}" Foreground="#94A3B8" ToolTip="切換顯示／隱藏歷史字幕紀錄（預設關閉以減少遮擋）"/>
                        <Button x:Name="WinSizeBtn" Content="⛶ 迷你" Style="{StaticResource HudIconBtn}" Foreground="#A7F3D0" ToolTip="快速切換視窗尺寸（迷你 / 精巧 / 標準 / 寬螢幕）"/>
                        <Button x:Name="OpacityBtn" Content="◐ 透明" Style="{StaticResource HudIconBtn}" Foreground="#FDE68A" ToolTip="切換背景風格：透明無框（電影字幕）／純字無底／輕霧玻璃／深色卡片"/>
                        <Button x:Name="CloseBtn" Content="✕" Width="24" Padding="0" Style="{StaticResource HudIconBtn}" ToolTip="關閉字幕視窗 (Esc)"/>
                    </StackPanel>
                </Grid>

                <!-- 字幕主顯示區（永遠受限於視窗剩餘高度，縮小視窗或螢幕時絕不裁切最新繁中譯文） -->
                <Grid x:Name="SubtitleAreaGrid" Grid.Row="1">
                    <Grid.RowDefinitions>
                        <RowDefinition x:Name="HistoryRow" Height="*"/>
                        <RowDefinition x:Name="CurrentRow" Height="Auto"/>
                    </Grid.RowDefinitions>

                    <!-- 前幾句歷史雙語紀錄區（寬裕高度顯示，精巧/縮小模式自動收合讓位給最新譯文） -->
                    <ScrollViewer x:Name="HistoryScroller"
                                  Grid.Row="0"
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

                    <!-- 目前最新一句（原文 + 繁中翻譯，含絲滑滑入動畫與響應式捲動保護） -->
                    <Border x:Name="CurrentCard"
                            Grid.Row="1"
                            Background="#1CFFFFFF"
                            BorderBrush="#24FFFFFF"
                            BorderThickness="1"
                            CornerRadius="12"
                            Padding="14,9,14,11"
                            Margin="0,2,0,0">
                        <Border.RenderTransform>
                            <TranslateTransform x:Name="CurrentSlide" Y="0"/>
                        </Border.RenderTransform>
                        <ScrollViewer x:Name="CurrentScroller" VerticalScrollBarVisibility="Auto" HorizontalScrollBarVisibility="Disabled">
                            <StackPanel>
                                <StackPanel x:Name="SrcHeaderRow" Orientation="Horizontal" Margin="0,0,0,3">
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
                                           Margin="9,0,0,7">
                                    <TextBlock.Effect>
                                        <DropShadowEffect x:Name="SrcShadow" Color="#000000" BlurRadius="5" ShadowDepth="1" Opacity="0.88"/>
                                    </TextBlock.Effect>
                                </TextBlock>

                                <StackPanel x:Name="TrnHeaderRow" Orientation="Horizontal" Margin="0,0,0,3">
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
                                        <DropShadowEffect x:Name="TrnShadow" Color="#000000" BlurRadius="7" ShadowDepth="1.5" Opacity="0.95"/>
                                    </TextBlock.Effect>
                                </TextBlock>
                            </StackPanel>
                        </ScrollViewer>
                    </Border>
                </Grid>

                <!-- 右下角可見縮放把手（增大點擊熱區，拖曳順暢不與位置錨點衝突） -->
                <Thumb x:Name="ResizeGrip"
                       Grid.RowSpan="2"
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
$fontDownBtn      = $window.FindName("FontDownBtn")
$fontSizeBtn      = $window.FindName("FontSizeBtn")
$fontUpBtn        = $window.FindName("FontUpBtn")
$toggleSrcBtn     = $window.FindName("ToggleSrcBtn")
$toggleHistBtn    = $window.FindName("ToggleHistBtn")
$winSizeBtn       = $window.FindName("WinSizeBtn")
$opacityBtn       = $window.FindName("OpacityBtn")
$closeBtn         = $window.FindName("CloseBtn")
$rootBorder       = $window.FindName("RootBorder")
$rootShadow       = $window.FindName("RootShadow")
$auroraBar        = $window.FindName("AuroraBar")
$mainContentGrid  = $window.FindName("MainContentGrid")
$dragArea         = $window.FindName("DragArea")
$subtitleAreaGrid = $window.FindName("SubtitleAreaGrid")
$historyRow       = $window.FindName("HistoryRow")
$currentRow       = $window.FindName("CurrentRow")
$resizeGrip       = $window.FindName("ResizeGrip")
$historyScroller  = $window.FindName("HistoryScroller")
$historyPanel     = $window.FindName("HistoryPanel")
$dividerLine      = $window.FindName("DividerLine")
$currentCard      = $window.FindName("CurrentCard")
$currentScroller  = $window.FindName("CurrentScroller")
$currentSlide     = $window.FindName("CurrentSlide")
$srcHeaderRow     = $window.FindName("SrcHeaderRow")
$trnHeaderRow     = $window.FindName("TrnHeaderRow")
$srcHeaderLabel   = $window.FindName("SrcHeaderLabel")
$trnHeaderLabel   = $window.FindName("TrnHeaderLabel")
$currentSrcText   = $window.FindName("CurrentSrcText")
$currentTrnText   = $window.FindName("CurrentTrnText")
$trnShadow        = $window.FindName("TrnShadow")

$script:IsDragging = $false
$script:IsResizing = $false
$script:TrnFontSize = 27.0
$script:SrcFontSize = 15.5
$script:HistTrnFontSize = 17.5
$script:HistSrcFontSize = 13.0
$script:BgMode = 0
$script:ShowHistory = $false
$script:ShowSource  = $true
$script:WinPresetIdx = 0
$script:LastLayoutStamp = ""
$script:SuppressLayoutSave = $false
$script:LayoutDirtyAt = [DateTime]::MinValue
$script:LastScreenSig = ""
$script:TopmostTickCounter = 0

$winPresets = @(
    @{ Name = "迷你";   Width = 760.0;  Height = 140.0 },
    @{ Name = "精巧";   Width = 880.0;  Height = 195.0 },
    @{ Name = "標準";   Width = 1080.0; Height = 285.0 },
    @{ Name = "寬螢幕"; Width = 1360.0; Height = 360.0 }
)

# 預設位置置中貼近目前螢幕工作區最下方（不遮擋影片主畫面）
$initWa = [System.Windows.SystemParameters]::WorkArea
$window.Width  = [Math]::Max($window.MinWidth,  [Math]::Min($initWa.Width - 16,  $window.Width))
$window.Height = [Math]::Max($window.MinHeight, [Math]::Min($initWa.Height - 16, $window.Height))
$window.Left   = [Math]::Max($initWa.Left + 10, ($initWa.Width - $window.Width) / 2 + $initWa.Left)
$window.Top    = [Math]::Max($initWa.Top + 10,  $initWa.Bottom - $window.Height - 10)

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

$transparentBrush = [System.Windows.Media.Brushes]::Transparent
$cinemaPillBg     = New-FrozenBrush "#5C050914"
$pureHitBg        = New-FrozenBrush "#03000000"
$cardGlassBg      = New-FrozenBrush "#1CFFFFFF"
$btnOnFg          = New-FrozenBrush "#7DD3FC"
$btnOffFg         = New-FrozenBrush "#94A3B8"

# 4 種低遮擋～高對比背景風格（0 = 透明無框電影字幕預設，空白區域自動穿透點擊）
$bgThemes = @(
    @{ Name = "透明"; Floating = $true;  IdleCardBg = $cinemaPillBg; Normal = $transparentBrush;                               Hover = (New-FrozenGradient "#B80C1326" "#B0161D38"); IdleShadow = 0.0;  IdleChrome = 0.0  },
    @{ Name = "純字"; Floating = $true;  IdleCardBg = $pureHitBg;    Normal = $transparentBrush;                               Hover = (New-FrozenGradient "#B80C1326" "#B0161D38"); IdleShadow = 0.0;  IdleChrome = 0.0  },
    @{ Name = "輕霧"; Floating = $false; IdleCardBg = $cardGlassBg;  Normal = (New-FrozenGradient "#680C1326" "#60161D38");    Hover = (New-FrozenGradient "#C4101933" "#BC1D264A"); IdleShadow = 0.35; IdleChrome = 0.42 },
    @{ Name = "深底"; Floating = $false; IdleCardBg = $cardGlassBg;  Normal = (New-FrozenGradient "#D80C1326" "#D0161D38");    Hover = (New-FrozenGradient "#EA101933" "#E41D264A"); IdleShadow = 0.65; IdleChrome = 0.72 }
)

$normalBorder   = New-FrozenBrush "#44FFFFFF"
$hoverBorder    = New-FrozenBrush "#AA38BDF8"
$histCardBg     = New-FrozenBrush "#12FFFFFF"
$histCardBorder = New-FrozenBrush "#1AFFFFFF"
$histSrcFg      = New-FrozenBrush "#9FB0C8"
$histTrnFg      = New-FrozenBrush "#E2EBF8"
$script:CurrentStateBorder = New-FrozenBrush "#36FFFFFF"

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
    $showChrome = $script:IsHovered -or $script:IsDragging -or $script:IsResizing
    $isFloating = [bool]$theme.Floating

    if ($showChrome) {
        $rootBorder.Background  = $theme.Hover
        $rootBorder.BorderBrush = $hoverBorder
        $rootShadow.Opacity     = 0.55
        $auroraBar.Opacity      = 1.0
        $dragArea.Opacity       = 1.0
        $dragArea.IsHitTestVisible = $true
        $quickToolbar.Opacity   = 1.0
        $resizeGrip.Opacity     = 1.0
        $resizeGrip.IsHitTestVisible = $true
        $currentCard.Background = $cardGlassBg
        $currentCard.BorderBrush = $script:CurrentStateBorder
    } else {
        $rootBorder.Background  = $theme.Normal
        $rootBorder.BorderBrush = if ($isFloating) { $transparentBrush } else { $normalBorder }
        $rootShadow.Opacity     = [double]$theme.IdleShadow
        $auroraBar.Opacity      = if ($isFloating) { 0.0 } else { 0.85 }
        $dragArea.Opacity       = if ($isFloating) { 0.0 } else { 1.0 }
        $dragArea.IsHitTestVisible = (-not $isFloating)
        $quickToolbar.Opacity   = [double]$theme.IdleChrome
        $resizeGrip.Opacity     = [double]$theme.IdleChrome
        $resizeGrip.IsHitTestVisible = (-not $isFloating)
        $currentCard.Background = $theme.IdleCardBg
        $currentCard.BorderBrush = if ($isFloating) { $transparentBrush } else { $script:CurrentStateBorder }
    }

    if ($isFloating) {
        $currentCard.HorizontalAlignment = [System.Windows.HorizontalAlignment]::Center
        $currentCard.VerticalAlignment   = [System.Windows.VerticalAlignment]::Bottom
        $currentSrcText.TextAlignment    = [System.Windows.TextAlignment]::Center
        $currentTrnText.TextAlignment    = [System.Windows.TextAlignment]::Center
        $trnShadow.BlurRadius            = 6
        $trnShadow.Opacity               = 1.0
    } else {
        $currentCard.HorizontalAlignment = [System.Windows.HorizontalAlignment]::Stretch
        $currentCard.VerticalAlignment   = [System.Windows.VerticalAlignment]::Stretch
        $currentSrcText.TextAlignment    = [System.Windows.TextAlignment]::Left
        $currentTrnText.TextAlignment    = [System.Windows.TextAlignment]::Left
        $trnShadow.BlurRadius            = 8
        $trnShadow.Opacity               = 0.85
    }

    # 同步按鈕文字與狀態顏色
    $wNow = if ($window.ActualWidth -gt 0) { [double]$window.ActualWidth } else { [double]$window.Width }
    $opacityBtn.Content    = if ($wNow -lt 540) { "◐" } else { "◐ $($theme.Name)" }
    $toggleSrcBtn.Foreground  = if ($script:ShowSource)  { $btnOnFg } else { $btnOffFg }
    $toggleHistBtn.Foreground = if ($script:ShowHistory) { $btnOnFg } else { $btnOffFg }
}

function Get-ScreenSignature {
    $wa = [System.Windows.SystemParameters]::WorkArea
    $vl = [System.Windows.SystemParameters]::VirtualScreenLeft
    $vt = [System.Windows.SystemParameters]::VirtualScreenTop
    $vw = [System.Windows.SystemParameters]::VirtualScreenWidth
    $vh = [System.Windows.SystemParameters]::VirtualScreenHeight
    return "$([Math]::Round($wa.Left)),$([Math]::Round($wa.Top)),$([Math]::Round($wa.Width)),$([Math]::Round($wa.Height))|$([Math]::Round($vl)),$([Math]::Round($vt)),$([Math]::Round($vw)),$([Math]::Round($vh))"
}

function Ensure-OverlayTopmost {
    if (-not $window.IsVisible) { return }
    if ($window.WindowState -eq [System.Windows.WindowState]::Minimized) { return }
    try {
        $hwnd = (New-Object System.Windows.Interop.WindowInteropHelper($window)).Handle
        if ($hwnd -ne [IntPtr]::Zero) {
            [LiveSubWin32Topmost]::AssertTopmost($hwnd)
        }
    } catch {}
}

function Clamp-WindowToWorkArea([switch]$ForcePrimary) {
    $wa = [System.Windows.SystemParameters]::WorkArea
    $vLeft   = [System.Windows.SystemParameters]::VirtualScreenLeft
    $vTop    = [System.Windows.SystemParameters]::VirtualScreenTop
    $vWidth  = [System.Windows.SystemParameters]::VirtualScreenWidth
    $vHeight = [System.Windows.SystemParameters]::VirtualScreenHeight
    $vRight  = $vLeft + $vWidth
    $vBottom = $vTop  + $vHeight

    # 動態限制視窗大小不超過目前螢幕工作區（螢幕解析度縮小或 DPI 放大時不超出螢幕）
    $maxW = [Math]::Max($window.MinWidth,  $wa.Width  - 16)
    $maxH = [Math]::Max($window.MinHeight, $wa.Height - 16)
    if ($window.Width  -gt $maxW) { $window.Width  = $maxW }
    if ($window.Height -gt $maxH) { $window.Height = $maxH }
    if ($window.Width  -lt $window.MinWidth)  { $window.Width  = $window.MinWidth  }
    if ($window.Height -lt $window.MinHeight) { $window.Height = $window.MinHeight }

    # 多螢幕環境若視窗完整在副螢幕內則保留；若拔除副螢幕或解析度縮小導致超出，立刻拉回主螢幕可見區域
    $onSecondary = $false
    if (-not $ForcePrimary -and ($vWidth -gt $wa.Width + 20 -or $vHeight -gt $wa.Height + 20)) {
        $cx = $window.Left + ($window.Width / 2.0)
        $cy = $window.Top  + ($window.Height / 2.0)
        $inPrimary = ($cx -ge $wa.Left -and $cx -le $wa.Right -and $cy -ge $wa.Top -and $cy -le $wa.Bottom)
        $inVirtual = ($window.Left -ge $vLeft -and ($window.Left + $window.Width) -le $vRight -and $window.Top -ge $vTop -and ($window.Top + $window.Height) -le $vBottom)
        if (-not $inPrimary -and $inVirtual) {
            $onSecondary = $true
        }
    }

    if (-not $onSecondary) {
        $maxLeft = [Math]::Max($wa.Left, $wa.Right  - $window.Width)
        $maxTop  = [Math]::Max($wa.Top,  $wa.Bottom - $window.Height)
        $window.Left = [Math]::Max($wa.Left, [Math]::Min($maxLeft, $window.Left))
        $window.Top  = [Math]::Max($wa.Top,  [Math]::Min($maxTop,  $window.Top))
    }
}

function Request-ScrollCurrentToBottom {
    $currentScroller.ScrollToEnd()
    try {
        $null = $window.Dispatcher.BeginInvoke(
            [Action]{ $currentScroller.ScrollToEnd() },
            [System.Windows.Threading.DispatcherPriority]::Loaded
        )
    } catch {}
}

function Update-ResponsiveLayout {
    $w = if ($window.ActualWidth  -gt 0) { [double]$window.ActualWidth  } else { [double]$window.Width  }
    $h = if ($window.ActualHeight -gt 0) { [double]$window.ActualHeight } else { [double]$window.Height }
    if ([double]::IsNaN($w) -or $w -le 0) { $w = 860.0 }
    if ([double]::IsNaN($h) -or $h -le 0) { $h = 175.0 }

    $isFloating = [bool]$bgThemes[$script:BgMode].Floating

    # 1. 寬度響應：窄視窗時自動精簡頂部狀態列，防止文字與按鈕重疊
    if ($w -lt 740) {
        $statusLabel.Visibility = [System.Windows.Visibility]::Collapsed
    } else {
        $statusLabel.Visibility = [System.Windows.Visibility]::Visible
    }
    if ($w -lt 540) {
        $winSizeBtn.Content = "⛶"
        $opacityBtn.Content = "◐"
    } else {
        $winSizeBtn.Content = "⛶ $($winPresets[$script:WinPresetIdx].Name)"
        $opacityBtn.Content = "◐ $($bgThemes[$script:BgMode].Name)"
    }

    # 2. 高度響應：三段式自適應（寬裕 / 精巧 / 超精巧條狀），永不裁切目前繁中譯文
    $isUltraCompact = ($h -lt 190)
    $isCompact      = ($h -lt 265)
    $hideHeaders    = ($isFloating -or $h -lt 235)

    if ($isUltraCompact) {
        $rootBorder.Margin      = [System.Windows.Thickness]::new(4)
        $mainContentGrid.Margin = [System.Windows.Thickness]::new(10, 4, 10, 5)
        $dragArea.Margin        = [System.Windows.Thickness]::new(0, 0, 0, 3)
        $currentCard.Padding    = if ($isFloating) { [System.Windows.Thickness]::new(14, 5, 14, 6) } else { [System.Windows.Thickness]::new(9, 4, 9, 5) }
        $currentCard.Margin     = [System.Windows.Thickness]::new(0)
        $chromeH = 50.0
    } elseif ($isCompact) {
        $rootBorder.Margin      = [System.Windows.Thickness]::new(6)
        $mainContentGrid.Margin = [System.Windows.Thickness]::new(14, 6, 14, 8)
        $dragArea.Margin        = [System.Windows.Thickness]::new(0, 0, 0, 5)
        $currentCard.Padding    = if ($isFloating) { [System.Windows.Thickness]::new(16, 6, 16, 7) } else { [System.Windows.Thickness]::new(11, 6, 11, 7) }
        $currentCard.Margin     = [System.Windows.Thickness]::new(0, 1, 0, 0)
        $chromeH = 64.0
    } else {
        $rootBorder.Margin      = [System.Windows.Thickness]::new(10)
        $mainContentGrid.Margin = [System.Windows.Thickness]::new(20, 11, 20, 14)
        $dragArea.Margin        = [System.Windows.Thickness]::new(0, 0, 0, 8)
        $currentCard.Padding    = if ($isFloating) { [System.Windows.Thickness]::new(18, 8, 18, 9) } else { [System.Windows.Thickness]::new(14, 9, 14, 11) }
        $currentCard.Margin     = [System.Windows.Thickness]::new(0, 2, 0, 0)
        $chromeH = 82.0
    }

    $availH = if ($subtitleAreaGrid.ActualHeight -gt 24) {
        [double]$subtitleAreaGrid.ActualHeight
    } else {
        [Math]::Max(44.0, $h - $chromeH)
    }

    # 歷史區僅在「使用者開啟歷史」且高度足夠時顯示（預設關閉，將視線干擾降到最低）
    if ((-not $script:ShowHistory) -or $isCompact -or $availH -lt 175) {
        $historyScroller.Visibility = [System.Windows.Visibility]::Collapsed
        $historyRow.Height = [System.Windows.GridLength]::new(0)
        $currentRow.Height = [System.Windows.GridLength]::new(1, [System.Windows.GridUnitType]::Star)
        $currentCard.MaxHeight = [double]::PositiveInfinity
    } else {
        $historyScroller.Visibility = [System.Windows.Visibility]::Visible
        $historyRow.Height = [System.Windows.GridLength]::new(1, [System.Windows.GridUnitType]::Star)
        $currentRow.Height = [System.Windows.GridLength]::Auto
        $currentCard.MaxHeight = [Math]::Max(64.0, $availH)
    }

    # 原文顯示開關（可一鍵隱藏外語原文，只留最清爽的繁中字幕）
    if (-not $script:ShowSource) {
        $srcHeaderRow.Visibility   = [System.Windows.Visibility]::Collapsed
        $currentSrcText.Visibility = [System.Windows.Visibility]::Collapsed
    } else {
        $currentSrcText.Visibility = [System.Windows.Visibility]::Visible
        $srcHeaderRow.Visibility   = if ($hideHeaders) { [System.Windows.Visibility]::Collapsed } else { [System.Windows.Visibility]::Visible }
    }

    # 電影無框模式或精巧高度下自動隱藏「原文／繁體中文譯文」小標題
    if ($hideHeaders) {
        $trnHeaderRow.Visibility = [System.Windows.Visibility]::Collapsed
        $currentSrcText.Margin   = [System.Windows.Thickness]::new(0, 0, 0, 2)
        $currentTrnText.Margin   = [System.Windows.Thickness]::new(0)
    } else {
        $trnHeaderRow.Visibility = [System.Windows.Visibility]::Visible
        $currentSrcText.Margin   = [System.Windows.Thickness]::new(9, 0, 0, 7)
        $currentTrnText.Margin   = [System.Windows.Thickness]::new(9, 0, 0, 0)
    }

    # 超精巧條狀時將原文改為單行省略，保證繁體中文主譯文完整清晰顯示
    if ($h -lt 155) {
        $currentSrcText.TextWrapping = [System.Windows.TextWrapping]::NoWrap
        $currentSrcText.TextTrimming = [System.Windows.TextTrimming]::CharacterEllipsis
    } else {
        $currentSrcText.TextWrapping = [System.Windows.TextWrapping]::Wrap
        $currentSrcText.TextTrimming = [System.Windows.TextTrimming]::None
    }

    # 3. 視覺自適應字體縮放（只暫時調整顯示大小，不覆寫使用者偏好字體；拉大視窗自動恢復）
    $cardInnerH = [Math]::Max(30.0, $availH - ($currentCard.Padding.Top + $currentCard.Padding.Bottom + 4.0))
    $fitRatio = if (-not $script:ShowSource) { 0.48 } elseif ($isUltraCompact) { 0.34 } else { 0.30 }
    $maxFitTrn = if ($isUltraCompact -or $isCompact) {
        [Math]::Max(13.0, [Math]::Round($cardInnerH * $fitRatio, 1))
    } else {
        56.0
    }
    $effTrn = [Math]::Min($script:TrnFontSize, $maxFitTrn)
    $effSrc = [Math]::Max(10.5, [Math]::Round($effTrn * 0.56, 1))

    $currentTrnText.FontSize = $effTrn
    $currentSrcText.FontSize = $effSrc

    Apply-BgTheme
    Request-ScrollCurrentToBottom
}

$window.Add_SizeChanged({
    Update-ResponsiveLayout
    if (-not $script:SuppressLayoutSave) {
        $script:LayoutDirtyAt = [DateTime]::UtcNow
    }
})

$window.Add_StateChanged({
    if ($window.WindowState -ne [System.Windows.WindowState]::Minimized) {
        Update-ResponsiveLayout
        Ensure-OverlayTopmost
    }
})

$window.Add_Deactivated({
    Ensure-OverlayTopmost
})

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
            showHistory = $script:ShowHistory
            showSource  = $script:ShowSource
            updatedBy   = "overlay"
        }
        $json = ConvertTo-Json -InputObject $payload -Depth 2
        [System.IO.File]::WriteAllText($layoutConfigPath, $json, (New-Object System.Text.UTF8Encoding $false))
        $fi = [System.IO.FileInfo]::new($layoutConfigPath)
        $script:LastLayoutStamp = "$($fi.LastWriteTimeUtc.Ticks):$($fi.Length)"
    } catch {}
}

function Apply-SubtitleFontSize([double]$newTrnSize, [switch]$SkipSave, [switch]$AllowAutoGrow) {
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

    # 3. 僅在使用者主動放大字體時才適度增高視窗（不再於載入或縮小視窗時硬拉大）
    if ($AllowAutoGrow -and -not $script:IsResizing) {
        $wa = [System.Windows.SystemParameters]::WorkArea
        $minNeededHeight = [Math]::Min($wa.Height - 40, $clamped * 3.8 + 110)
        if ($window.Height -lt $minNeededHeight) {
            $delta = $minNeededHeight - $window.Height
            $window.Height = $minNeededHeight
            $window.Top = [Math]::Max($wa.Top + 10, $window.Top - $delta)
            Clamp-WindowToWorkArea
        }
    }

    Update-ResponsiveLayout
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
            }
            if ($null -ne $cfg.showHistory) {
                $script:ShowHistory = [bool]$cfg.showHistory
            }
            if ($null -ne $cfg.showSource) {
                $script:ShowSource = [bool]$cfg.showSource
            }
            if ($null -ne $cfg.trnFontSize) {
                Apply-SubtitleFontSize ([double]$cfg.trnFontSize) -SkipSave
            }
            Clamp-WindowToWorkArea
            Update-ResponsiveLayout
        } finally {
            $script:SuppressLayoutSave = $false
        }
    } catch {}
}

Apply-BgTheme
Apply-SubtitleFontSize $script:TrnFontSize -SkipSave
Load-OverlayLayout
Clamp-WindowToWorkArea
Update-ResponsiveLayout
$script:LastScreenSig = Get-ScreenSignature

# 監聽系統解析度 / DPI / 螢幕插拔變更，即時拉回可見區域並維持最上層顯示
$script:DisplayChangedHandler = [System.EventHandler]{
    param($s, $e)
    try {
        $null = $window.Dispatcher.BeginInvoke([Action]{
            Clamp-WindowToWorkArea
            Update-ResponsiveLayout
            Ensure-OverlayTopmost
            $script:LastScreenSig = Get-ScreenSignature
        })
    } catch {}
}
[Microsoft.Win32.SystemEvents]::add_DisplaySettingsChanged($script:DisplayChangedHandler)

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
})

$rootBorder.Add_MouseLeave({
    $script:IsHovered = $false
    Apply-BgTheme
})

$fontDownBtn.Add_Click({ Apply-SubtitleFontSize ($script:TrnFontSize - 2.0) })
$fontUpBtn.Add_Click({   Apply-SubtitleFontSize ($script:TrnFontSize + 2.0) -AllowAutoGrow })
$fontSizeBtn.Add_Click({ Apply-SubtitleFontSize 27.0 })

$toggleSrcBtn.Add_Click({
    $script:ShowSource = -not $script:ShowSource
    Update-ResponsiveLayout
    Save-OverlayLayout
})

$toggleHistBtn.Add_Click({
    $script:ShowHistory = -not $script:ShowHistory
    if ($script:ShowHistory -and $window.Height -lt 280) {
        $wa = [System.Windows.SystemParameters]::WorkArea
        $oldBottom = $window.Top + $window.Height
        $window.Height = [Math]::Min($wa.Height - 24, 290.0)
        $window.Top    = $oldBottom - $window.Height
        Clamp-WindowToWorkArea
    }
    Update-ResponsiveLayout
    Save-OverlayLayout
})

$winSizeBtn.Add_Click({
    $script:WinPresetIdx = ($script:WinPresetIdx + 1) % $winPresets.Count
    $preset = $winPresets[$script:WinPresetIdx]
    $wa = [System.Windows.SystemParameters]::WorkArea
    $oldBottom = $window.Top + $window.Height
    $oldCenterX = $window.Left + ($window.Width / 2.0)
    $window.Width  = [Math]::Min($wa.Width - 24,  $preset.Width)
    $window.Height = [Math]::Min($wa.Height - 24, $preset.Height)
    $window.Left   = $oldCenterX - ($window.Width / 2.0)
    $window.Top    = $oldBottom - $window.Height
    Clamp-WindowToWorkArea
    Update-ResponsiveLayout
    Save-OverlayLayout
})

$opacityBtn.Add_Click({
    $script:BgMode = ($script:BgMode + 1) % $bgThemes.Count
    Update-ResponsiveLayout
    Save-OverlayLayout
})

$resizeGrip.Add_DragStarted({
    $script:IsResizing = $true
    Apply-BgTheme
})

$resizeGrip.Add_DragDelta({
    param($sender, $e)
    $wa = [System.Windows.SystemParameters]::WorkArea
    $window.Width  = [Math]::Max($window.MinWidth,  [Math]::Min($wa.Width - 16,  $window.Width  + $e.HorizontalChange))
    $window.Height = [Math]::Max($window.MinHeight, [Math]::Min($wa.Height - 16, $window.Height + $e.VerticalChange))
})

$resizeGrip.Add_DragCompleted({
    $script:IsResizing = $false
    $script:IsHovered  = [bool]$rootBorder.IsMouseOver
    Clamp-WindowToWorkArea
    Update-ResponsiveLayout
    Save-OverlayLayout
})

# Ctrl + 滾輪即時微調字幕大小
$window.Add_PreviewMouseWheel({
    param($sender, $e)
    if (([System.Windows.Input.Keyboard]::Modifiers -band [System.Windows.Input.ModifierKeys]::Control) -ne 0) {
        $step = if ($e.Delta -gt 0) { 2.0 } else { -2.0 }
        if ($step -gt 0) {
            Apply-SubtitleFontSize ($script:TrnFontSize + $step) -AllowAutoGrow
        } else {
            Apply-SubtitleFontSize ($script:TrnFontSize + $step)
        }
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
        Apply-BgTheme
        try {
            $window.DragMove()
            Save-OverlayLayout
        } finally {
            $script:IsDragging = $false
            $script:IsHovered  = [bool]$rootBorder.IsMouseOver
            Apply-BgTheme
        }
    }
})

$window.Add_KeyDown({
    param($sender, $e)
    $ctrl = ([System.Windows.Input.Keyboard]::Modifiers -band [System.Windows.Input.ModifierKeys]::Control) -ne 0
    if ($e.Key -eq [System.Windows.Input.Key]::Escape) {
        $window.Close()
    } elseif ($ctrl -and ($e.Key -eq [System.Windows.Input.Key]::OemPlus -or $e.Key -eq [System.Windows.Input.Key]::Add)) {
        Apply-SubtitleFontSize ($script:TrnFontSize + 2.0) -AllowAutoGrow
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
    # 定期偵測螢幕解析度/工作區變化與維持最上層（防止退出全螢幕影片或縮小螢幕後字幕被蓋住或跑出畫面）
    $script:TopmostTickCounter++
    if ($script:TopmostTickCounter -ge 15) {
        $script:TopmostTickCounter = 0
        if (-not $script:IsDragging -and -not $script:IsResizing -and $window.WindowState -eq [System.Windows.WindowState]::Normal) {
            $curScreenSig = Get-ScreenSignature
            if ($curScreenSig -ne $script:LastScreenSig) {
                $script:LastScreenSig = $curScreenSig
                Clamp-WindowToWorkArea
                Update-ResponsiveLayout
            }
            Ensure-OverlayTopmost
        }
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

    $sig = "$($data.segmentId)|$($data.state)|$($data.sourceText)|$($data.translatedText)|$($data.engineLabel)|$histSig"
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
    Request-ScrollCurrentToBottom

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
    $script:CurrentStateBorder = $sb.CardBorder
    Apply-BgTheme

    $engineLabelRaw = [string]$data.engineLabel
    if ($stateKey -eq "loading") {
        $engineBadge.Visibility = [System.Windows.Visibility]::Collapsed
        $statusLabel.Text = if (-not [string]::IsNullOrWhiteSpace($engineLabelRaw)) { $engineLabelRaw } else { "正在暖機語音與翻譯引擎 · 請稍候..." }
    } elseif ($stateKey -eq "ready") {
        $engineBadge.Visibility = [System.Windows.Visibility]::Collapsed
        $statusLabel.Text = if (-not [string]::IsNullOrWhiteSpace($engineLabelRaw)) { $engineLabelRaw } else { "就緒 · 偵測到語音立即翻譯" }
    } elseif ($stateKey -eq "interim") {
        $engineBadge.Visibility = [System.Windows.Visibility]::Collapsed
        $statusLabel.Text = "即時聆聽中 · 可拖曳縮放／Ctrl+滾輪調字體"
    } else {
        $engine = [string]$data.engine
        $engineLabel = $engineLabelRaw
        $latText = ""
        if ($null -ne $data.latencyMs -and [int]$data.latencyMs -ge 0) {
            $latText = " · $([int]$data.latencyMs)ms"
        }
        if (-not [string]::IsNullOrWhiteSpace($engineLabel)) {
            $hasIcon = $engineLabel.StartsWith("⚡") -or $engineLabel.StartsWith("🎵") -or $engineLabel.StartsWith("🎬") -or $engineLabel.StartsWith("🎙")
            $prefix = if ($hasIcon) { "" } elseif ($engine -eq "cloud") { "☁ " } else { "💻 " }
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
    try {
        if ($null -ne $script:DisplayChangedHandler) {
            [Microsoft.Win32.SystemEvents]::remove_DisplaySettingsChanged($script:DisplayChangedHandler)
        }
    } catch {}
    Save-OverlayLayout
})

$timer.Start()
$null = $window.ShowDialog()
