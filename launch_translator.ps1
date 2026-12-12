Add-Type -AssemblyName PresentationFramework
Add-Type -AssemblyName PresentationCore
Add-Type -AssemblyName WindowsBase
Add-Type -AssemblyName System.Security

$workDir = "C:\live-sub-translator"
Set-Location $workDir

$script:PythonProc  = $null
$script:OverlayProc = $null
$script:EventSubs   = @()
$script:RuntimeLog  = Join-Path $workDir "logs\runtime.log"

[xml]$xaml = @"
<Window Icon="C:\live-sub-translator\app.ico" xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
        xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
        xmlns:shell="clr-namespace:System.Windows.Shell;assembly=PresentationFramework"
        Title="全場景即時翻譯軟體 · Live Sub Translator"
        Width="720"
        Height="780"
        MinWidth="620"
        MinHeight="540"
        WindowStartupLocation="CenterScreen"
        WindowStyle="None"
        AllowsTransparency="True"
        Background="Transparent"
        ResizeMode="CanResize">
    <shell:WindowChrome.WindowChrome>
        <shell:WindowChrome CaptionHeight="0"
                            ResizeBorderThickness="9"
                            GlassFrameThickness="0"
                            CornerRadius="0"/>
    </shell:WindowChrome.WindowChrome>
    <Window.Resources>
        <Style x:Key="WinCtrlBtn" TargetType="Button">
            <Setter Property="Width" Value="30"/>
            <Setter Property="Height" Value="30"/>
            <Setter Property="Background" Value="#20FFFFFF"/>
            <Setter Property="Foreground" Value="#CBD5E1"/>
            <Setter Property="BorderBrush" Value="#26FFFFFF"/>
            <Setter Property="BorderThickness" Value="1"/>
            <Setter Property="Cursor" Value="Hand"/>
            <Setter Property="Template">
                <Setter.Value>
                    <ControlTemplate TargetType="Button">
                        <Border x:Name="Bd"
                                Background="{TemplateBinding Background}"
                                BorderBrush="{TemplateBinding BorderBrush}"
                                BorderThickness="{TemplateBinding BorderThickness}"
                                CornerRadius="8">
                            <ContentPresenter HorizontalAlignment="Center" VerticalAlignment="Center"/>
                        </Border>
                        <ControlTemplate.Triggers>
                            <Trigger Property="IsMouseOver" Value="True">
                                <Setter TargetName="Bd" Property="Background" Value="#3E38BDF8"/>
                                <Setter TargetName="Bd" Property="BorderBrush" Value="#9938BDF8"/>
                                <Setter Property="Foreground" Value="#FFFFFF"/>
                            </Trigger>
                        </ControlTemplate.Triggers>
                    </ControlTemplate>
                </Setter.Value>
            </Setter>
        </Style>

        <Style x:Key="ToolPillBtn" TargetType="Button">
            <Setter Property="Padding" Value="11,8"/>
            <Setter Property="Margin" Value="0,0,6,0"/>
            <Setter Property="Background" Value="#1B2338"/>
            <Setter Property="Foreground" Value="#CBD5E1"/>
            <Setter Property="BorderBrush" Value="#32415E"/>
            <Setter Property="BorderThickness" Value="1"/>
            <Setter Property="FontFamily" Value="Microsoft JhengHei UI"/>
            <Setter Property="FontSize" Value="11.5"/>
            <Setter Property="FontWeight" Value="SemiBold"/>
            <Setter Property="Cursor" Value="Hand"/>
            <Setter Property="Template">
                <Setter.Value>
                    <ControlTemplate TargetType="Button">
                        <Border x:Name="Bd"
                                Background="{TemplateBinding Background}"
                                BorderBrush="{TemplateBinding BorderBrush}"
                                BorderThickness="{TemplateBinding BorderThickness}"
                                CornerRadius="9"
                                Padding="{TemplateBinding Padding}">
                            <ContentPresenter HorizontalAlignment="Center" VerticalAlignment="Center"/>
                        </Border>
                        <ControlTemplate.Triggers>
                            <Trigger Property="IsMouseOver" Value="True">
                                <Setter TargetName="Bd" Property="Background" Value="#253352"/>
                                <Setter TargetName="Bd" Property="BorderBrush" Value="#60A5FA"/>
                            </Trigger>
                        </ControlTemplate.Triggers>
                    </ControlTemplate>
                </Setter.Value>
            </Setter>
        </Style>

        <Style x:Key="PrimaryCtaBtn" TargetType="Button">
            <Setter Property="Padding" Value="22,10"/>
            <Setter Property="Foreground" Value="#FFFFFF"/>
            <Setter Property="FontFamily" Value="Microsoft JhengHei UI"/>
            <Setter Property="FontSize" Value="13.5"/>
            <Setter Property="FontWeight" Value="Bold"/>
            <Setter Property="Cursor" Value="Hand"/>
            <Setter Property="Template">
                <Setter.Value>
                    <ControlTemplate TargetType="Button">
                        <Border x:Name="Bd"
                                Background="{TemplateBinding Background}"
                                CornerRadius="11"
                                Padding="{TemplateBinding Padding}">
                            <Border.Effect>
                                <DropShadowEffect Color="#0EA5E9" BlurRadius="16" ShadowDepth="0" Opacity="0.45"/>
                            </Border.Effect>
                            <ContentPresenter HorizontalAlignment="Center" VerticalAlignment="Center"/>
                        </Border>
                        <ControlTemplate.Triggers>
                            <Trigger Property="IsMouseOver" Value="True">
                                <Setter TargetName="Bd" Property="Opacity" Value="0.92"/>
                            </Trigger>
                            <Trigger Property="IsPressed" Value="True">
                                <Setter TargetName="Bd" Property="Opacity" Value="0.82"/>
                            </Trigger>
                        </ControlTemplate.Triggers>
                    </ControlTemplate>
                </Setter.Value>
            </Setter>
        </Style>

        <!-- 首頁三模式大卡片按鈕樣式 -->
        <Style x:Key="HomeModeCardBtn" TargetType="Button">
            <Setter Property="Cursor" Value="Hand"/>
            <Setter Property="Margin" Value="0,0,0,12"/>
            <Setter Property="HorizontalContentAlignment" Value="Stretch"/>
            <Setter Property="Template">
                <Setter.Value>
                    <ControlTemplate TargetType="Button">
                        <Border x:Name="CardBd"
                                Background="{TemplateBinding Background}"
                                BorderBrush="{TemplateBinding BorderBrush}"
                                BorderThickness="1.5"
                                CornerRadius="16"
                                Padding="18,16">
                            <ContentPresenter/>
                        </Border>
                        <ControlTemplate.Triggers>
                            <Trigger Property="IsMouseOver" Value="True">
                                <Setter TargetName="CardBd" Property="Opacity" Value="0.93"/>
                                <Setter TargetName="CardBd" Property="BorderThickness" Value="2"/>
                            </Trigger>
                            <Trigger Property="IsPressed" Value="True">
                                <Setter TargetName="CardBd" Property="Opacity" Value="0.84"/>
                            </Trigger>
                        </ControlTemplate.Triggers>
                    </ControlTemplate>
                </Setter.Value>
            </Setter>
        </Style>

        <!-- 語言卡片：透過 TagAccent 或各自 Style 展現活力發光色 -->
        <Style x:Key="LangCardBase" TargetType="RadioButton">
            <Setter Property="Cursor" Value="Hand"/>
            <Setter Property="Margin" Value="0,0,0,8"/>
            <Setter Property="Template">
                <Setter.Value>
                    <ControlTemplate TargetType="RadioButton">
                        <Border x:Name="CardBorder"
                                Background="#192036"
                                BorderBrush="#2C3957"
                                BorderThickness="1.2"
                                CornerRadius="13"
                                Padding="14,11">
                            <ContentPresenter/>
                        </Border>
                        <ControlTemplate.Triggers>
                            <Trigger Property="IsMouseOver" Value="True">
                                <Setter TargetName="CardBorder" Property="Background" Value="#222C4A"/>
                                <Setter TargetName="CardBorder" Property="BorderBrush" Value="#64748B"/>
                            </Trigger>
                            <Trigger Property="IsChecked" Value="True">
                                <Setter TargetName="CardBorder" Property="Background" Value="{Binding Background, RelativeSource={RelativeSource TemplatedParent}}"/>
                                <Setter TargetName="CardBorder" Property="BorderBrush" Value="{Binding BorderBrush, RelativeSource={RelativeSource TemplatedParent}}"/>
                            </Trigger>
                        </ControlTemplate.Triggers>
                    </ControlTemplate>
                </Setter.Value>
            </Setter>
        </Style>
    </Window.Resources>

    <Border CornerRadius="20"
            BorderBrush="#42FFFFFF"
            BorderThickness="1.2"
            Margin="12"
            ClipToBounds="True">
        <Border.Background>
            <LinearGradientBrush StartPoint="0,0" EndPoint="1,1">
                <GradientStop Color="#F80F1529" Offset="0.0"/>
                <GradientStop Color="#F8151B36" Offset="0.55"/>
                <GradientStop Color="#F81A1838" Offset="1.0"/>
            </LinearGradientBrush>
        </Border.Background>
        <Border.Effect>
            <DropShadowEffect Color="#000000" BlurRadius="30" ShadowDepth="7" Opacity="0.76"/>
        </Border.Effect>

        <Grid>
            <Grid.RowDefinitions>
                <RowDefinition Height="4"/>
                <RowDefinition Height="*"/>
            </Grid.RowDefinitions>

            <!-- 頂部極光漸層光條 -->
            <Border Grid.Row="0" CornerRadius="20,20,0,0">
                <Border.Background>
                    <LinearGradientBrush StartPoint="0,0" EndPoint="1,0">
                        <GradientStop Color="#38BDF8" Offset="0.0"/>
                        <GradientStop Color="#818CF8" Offset="0.38"/>
                        <GradientStop Color="#F472B6" Offset="0.72"/>
                        <GradientStop Color="#34D399" Offset="1.0"/>
                    </LinearGradientBrush>
                </Border.Background>
            </Border>

            <ScrollViewer Grid.Row="1" VerticalScrollBarVisibility="Auto" HorizontalScrollBarVisibility="Disabled">
                <StackPanel Margin="24,20,24,22">
                <!-- 頂部標題列與動態運行燈號 -->
                <Grid Margin="0,0,0,16">
                    <StackPanel>
                        <StackPanel Orientation="Horizontal" VerticalAlignment="Center">
                            <Image Source="C:\live-sub-translator\app.ico"
                                   Width="40" Height="40"
                                   Margin="0,0,12,0"
                                   RenderOptions.BitmapScalingMode="HighQuality"
                                   VerticalAlignment="Center">
                                <Image.Effect>
                                    <DropShadowEffect Color="#38BDF8" BlurRadius="14" ShadowDepth="0" Opacity="0.45"/>
                                </Image.Effect>
                            </Image>
                            <StackPanel VerticalAlignment="Center">
                                <StackPanel Orientation="Horizontal" VerticalAlignment="Center">
                                    <TextBlock Text="Live Sub Translator"
                                               Foreground="#F8FAFC"
                                               FontFamily="Microsoft JhengHei UI"
                                               FontSize="19"
                                               FontWeight="Bold"/>
                                    <Border x:Name="StatusBadge"
                                            Background="#22304C"
                                            BorderBrush="#3B4E73"
                                            BorderThickness="1"
                                            CornerRadius="10"
                                            Padding="9,2.5"
                                            Margin="11,1,0,0"
                                            VerticalAlignment="Center">
                                        <StackPanel Orientation="Horizontal" VerticalAlignment="Center">
                                            <Border x:Name="StatusDot"
                                                    Width="7" Height="7"
                                                    CornerRadius="4"
                                                    Background="#94A3B8"
                                                    Margin="0,0,6,0"
                                                    VerticalAlignment="Center"/>
                                            <TextBlock x:Name="StatusBadgeText"
                                                       Text="待機中"
                                                       Foreground="#CBD5E1"
                                                       FontFamily="Microsoft JhengHei UI"
                                                       FontSize="11"
                                                       FontWeight="Bold"/>
                                        </StackPanel>
                                    </Border>
                                </StackPanel>
                                <TextBlock Text="先選場景：直播即聽即翻 · 聽音樂網搜同步歌詞 · 看影片抓官方字幕翻繁中"
                                           Foreground="#94A7C4"
                                           FontFamily="Microsoft JhengHei UI"
                                           FontSize="11.5"
                                           Margin="0,2,0,0"/>
                            </StackPanel>
                        </StackPanel>
                    </StackPanel>

                    <StackPanel Orientation="Horizontal" HorizontalAlignment="Right" VerticalAlignment="Top">
                        <Button x:Name="MinBtn" Content="—" Margin="0,0,6,0" FontSize="12" Style="{StaticResource WinCtrlBtn}" ToolTip="最小化視窗"/>
                        <Button x:Name="CloseBtn" Content="✕" FontSize="13" Style="{StaticResource WinCtrlBtn}" ToolTip="關閉應用程式並停止翻譯"/>
                    </StackPanel>
                </Grid>

                <!-- ==================== 第 1 頁：首頁場景選擇 ==================== -->
                <StackPanel x:Name="PageHome" Visibility="Visible">
                    <TextBlock Text="請先選擇這次要使用的翻譯模式"
                               Foreground="#E2E8F0"
                               FontFamily="Microsoft JhengHei UI"
                               FontSize="15"
                               FontWeight="Bold"
                               Margin="2,4,0,4"/>
                    <TextBlock Text="選擇後會進入該模式專屬設定頁，隨時可按「← 切換模式」返回。"
                               Foreground="#94A7C4"
                               FontFamily="Microsoft JhengHei UI"
                               FontSize="11.5"
                               Margin="2,0,0,16"/>

                    <!-- 模式 1：直播即時翻譯 -->
                    <Button x:Name="HomeLiveBtn" Style="{StaticResource HomeModeCardBtn}"
                            Background="#162844" BorderBrush="#38BDF8">
                        <Grid>
                            <Grid.ColumnDefinitions>
                                <ColumnDefinition Width="52"/>
                                <ColumnDefinition Width="*"/>
                                <ColumnDefinition Width="Auto"/>
                            </Grid.ColumnDefinitions>
                            <Border Grid.Column="0" Width="44" Height="44" CornerRadius="12"
                                    Background="#2638BDF8" BorderBrush="#6638BDF8" BorderThickness="1"
                                    HorizontalAlignment="Left" VerticalAlignment="Center">
                                <TextBlock Text="🔴" FontSize="20" HorizontalAlignment="Center" VerticalAlignment="Center"/>
                            </Border>
                            <StackPanel Grid.Column="1" VerticalAlignment="Center" Margin="4,0,12,0">
                                <StackPanel Orientation="Horizontal" VerticalAlignment="Center">
                                    <TextBlock Text="[1] 直播即時翻譯" Foreground="#F8FAFC" FontFamily="Microsoft JhengHei UI" FontSize="16" FontWeight="Bold"/>
                                    <Border Background="#2838BDF8" CornerRadius="6" Padding="7,1.5" Margin="8,0,0,0" VerticalAlignment="Center">
                                        <TextBlock Text="LIVE 語音" Foreground="#7DD3FC" FontFamily="Microsoft JhengHei UI" FontSize="10" FontWeight="Bold"/>
                                    </Border>
                                </StackPanel>
                                <TextBlock Text="即時監聽電腦音源 · Gemini 原生聽音訊直譯 ＋ 本機微調 Whisper/Ollama 熱備援 ＋ 自動蒸餾學習"
                                           Foreground="#A8B8D0" FontFamily="Microsoft JhengHei UI" FontSize="11.5" TextWrapping="Wrap" Margin="0,5,0,0"/>
                            </StackPanel>
                            <TextBlock Grid.Column="2" Text="進入 →" Foreground="#7DD3FC" FontFamily="Microsoft JhengHei UI" FontSize="12.5" FontWeight="Bold" VerticalAlignment="Center"/>
                        </Grid>
                    </Button>

                    <!-- 模式 2：聽音樂跟隨歌詞 -->
                    <Button x:Name="HomeMusicBtn" Style="{StaticResource HomeModeCardBtn}"
                            Background="#311834" BorderBrush="#F472B6">
                        <Grid>
                            <Grid.ColumnDefinitions>
                                <ColumnDefinition Width="52"/>
                                <ColumnDefinition Width="*"/>
                                <ColumnDefinition Width="Auto"/>
                            </Grid.ColumnDefinitions>
                            <Border Grid.Column="0" Width="44" Height="44" CornerRadius="12"
                                    Background="#28F472B6" BorderBrush="#66F472B6" BorderThickness="1"
                                    HorizontalAlignment="Left" VerticalAlignment="Center">
                                <TextBlock Text="🎵" FontSize="20" HorizontalAlignment="Center" VerticalAlignment="Center"/>
                            </Border>
                            <StackPanel Grid.Column="1" VerticalAlignment="Center" Margin="4,0,12,0">
                                <StackPanel Orientation="Horizontal" VerticalAlignment="Center">
                                    <TextBlock Text="[2] 聽音樂跟隨歌詞" Foreground="#F8FAFC" FontFamily="Microsoft JhengHei UI" FontSize="16" FontWeight="Bold"/>
                                    <Border Background="#28F472B6" CornerRadius="6" Padding="7,1.5" Margin="8,0,0,0" VerticalAlignment="Center">
                                        <TextBlock Text="自動切歌同步" Foreground="#F9A8D4" FontFamily="Microsoft JhengHei UI" FontSize="10" FontWeight="Bold"/>
                                    </Border>
                                </StackPanel>
                                <TextBlock Text="自動偵測 Spotify / YouTube Music / 瀏覽器正在播的歌 · 抓官方字幕或網搜同步歌詞翻成繁中即時跟隨"
                                           Foreground="#C9B0CE" FontFamily="Microsoft JhengHei UI" FontSize="11.5" TextWrapping="Wrap" Margin="0,5,0,0"/>
                            </StackPanel>
                            <TextBlock Grid.Column="2" Text="進入 →" Foreground="#F9A8D4" FontFamily="Microsoft JhengHei UI" FontSize="12.5" FontWeight="Bold" VerticalAlignment="Center"/>
                        </Grid>
                    </Button>

                    <!-- 模式 3：看影片官方字幕 -->
                    <Button x:Name="HomeVideoBtn" Style="{StaticResource HomeModeCardBtn}"
                            Background="#12312D" BorderBrush="#34D399">
                        <Grid>
                            <Grid.ColumnDefinitions>
                                <ColumnDefinition Width="52"/>
                                <ColumnDefinition Width="*"/>
                                <ColumnDefinition Width="Auto"/>
                            </Grid.ColumnDefinitions>
                            <Border Grid.Column="0" Width="44" Height="44" CornerRadius="12"
                                    Background="#2834D399" BorderBrush="#6634D399" BorderThickness="1"
                                    HorizontalAlignment="Left" VerticalAlignment="Center">
                                <TextBlock Text="🎬" FontSize="20" HorizontalAlignment="Center" VerticalAlignment="Center"/>
                            </Border>
                            <StackPanel Grid.Column="1" VerticalAlignment="Center" Margin="4,0,12,0">
                                <StackPanel Orientation="Horizontal" VerticalAlignment="Center">
                                    <TextBlock Text="[3] 看影片官方字幕" Foreground="#F8FAFC" FontFamily="Microsoft JhengHei UI" FontSize="16" FontWeight="Bold"/>
                                    <Border Background="#2834D399" CornerRadius="6" Padding="7,1.5" Margin="8,0,0,0" VerticalAlignment="Center">
                                        <TextBlock Text="官方字幕直翻" Foreground="#6EE7B7" FontFamily="Microsoft JhengHei UI" FontSize="10" FontWeight="Bold"/>
                                    </Border>
                                </StackPanel>
                                <TextBlock Text="貼上 YouTube 影片網址 · 優先抓取官方手動字幕批次翻成台灣繁體中文 · 支援進度同步與匯出 .srt"
                                           Foreground="#A5CFC6" FontFamily="Microsoft JhengHei UI" FontSize="11.5" TextWrapping="Wrap" Margin="0,5,0,0"/>
                            </StackPanel>
                            <TextBlock Grid.Column="2" Text="進入 →" Foreground="#6EE7B7" FontFamily="Microsoft JhengHei UI" FontSize="12.5" FontWeight="Bold" VerticalAlignment="Center"/>
                        </Grid>
                    </Button>

                    <Grid Margin="2,6,2,0">
                        <Button x:Name="HomeLogsBtn" Content="📂 開啟逐字稿／SRT 資料夾" HorizontalAlignment="Left" Style="{StaticResource ToolPillBtn}"/>
                        <TextBlock Text="快捷鍵：按 1 / 2 / 3 快速選擇模式"
                                   Foreground="#64748B" FontFamily="Microsoft JhengHei UI" FontSize="11"
                                   HorizontalAlignment="Right" VerticalAlignment="Center"/>
                    </Grid>
                </StackPanel>

                <!-- ==================== 第 2 頁：該模式專屬細項設定頁 ==================== -->
                <StackPanel x:Name="PageDetail" Visibility="Collapsed">
                    <!-- 頂部返回導覽列 -->
                    <Grid Margin="0,0,0,12">
                        <StackPanel Orientation="Horizontal" VerticalAlignment="Center">
                            <Button x:Name="BackHomeBtn" Content="← 切換模式"
                                    Height="30" Padding="12,0" Margin="0,0,10,0"
                                    Background="#1E293B" Foreground="#E2E8F0"
                                    BorderBrush="#475569" BorderThickness="1"
                                    FontFamily="Microsoft JhengHei UI" FontSize="12" FontWeight="Bold" Cursor="Hand"
                                    ToolTip="返回首頁重新選擇直播、聽音樂或看影片模式（快捷鍵 Esc）"/>
                            <Border x:Name="DetailModeBadge" Background="#1D334D" BorderBrush="#38BDF8" BorderThickness="1"
                                    CornerRadius="9" Padding="11,4" VerticalAlignment="Center">
                                <TextBlock x:Name="DetailModeBadgeText" Text="🔴 直播即時翻譯模式"
                                           Foreground="#7DD3FC" FontFamily="Microsoft JhengHei UI" FontSize="12" FontWeight="Bold"/>
                            </Border>
                        </StackPanel>
                    </Grid>

                <!-- 聽音樂 / 看影片 專屬來源與時間軸同步面板 -->
                <Border x:Name="MediaModeCard" Visibility="Collapsed"
                        Background="#17203A" BorderBrush="#38BDF8" BorderThickness="1.2"
                        CornerRadius="14" Padding="15,12" Margin="0,0,0,11">
                    <StackPanel>
                        <Grid Margin="0,0,0,6">
                            <TextBlock x:Name="MediaCardTitle" Text="🎵 音樂來源（留空即自動偵測正在播的歌）"
                                       Foreground="#F9A8D4" FontFamily="Microsoft JhengHei UI" FontSize="12" FontWeight="Bold"/>
                            <CheckBox x:Name="AutoSmtcChk" Content="🎧 自動偵測播放器與跟隨時間軸 (SMTC)"
                                      IsChecked="True" HorizontalAlignment="Right"
                                      Foreground="#7DD3FC" FontFamily="Microsoft JhengHei UI" FontSize="11" FontWeight="SemiBold"
                                      VerticalContentAlignment="Center" Cursor="Hand"
                                      ToolTip="自動讀取 Spotify / YouTube Music / Chrome / Edge 的歌名與播放秒數，切歌自動切換歌詞"/>
                        </Grid>
                        <Grid Margin="0,0,0,6">
                            <Grid.ColumnDefinitions>
                                <ColumnDefinition Width="*"/>
                                <ColumnDefinition Width="30"/>
                            </Grid.ColumnDefinitions>
                            <TextBox x:Name="MediaInputBox" Grid.Column="0" Height="30" Padding="8,5"
                                     Background="#0E1324" Foreground="#F8FAFC" BorderBrush="#36466B" CaretBrush="#38BDF8"
                                     FontFamily="Microsoft JhengHei UI" FontSize="12"
                                     ToolTip="可貼上 YouTube / YouTube Music 網址，或直接輸入歌名／歌手（留空則由 Windows SMTC 自動偵測正在播放的音樂）"/>
                            <Button x:Name="ClearMediaBtn" Grid.Column="1" Content="✕" Height="30" Margin="5,0,0,0"
                                    Background="#222D47" Foreground="#94A3B8" BorderBrush="#37486B" BorderThickness="1"
                                    FontSize="11" Cursor="Hand" ToolTip="清空網址／歌名"/>
                        </Grid>
                        <TextBlock x:Name="MediaCardHint"
                                   Text="💡 聽音樂模式：貼 YouTube 網址會優先抓官方字幕；若無字幕或留空，自動從網路搜尋同步時間軸歌詞並翻成繁體中文跟隨播放。"
                                   Foreground="#94A7C4" FontFamily="Microsoft JhengHei UI" FontSize="10.5" TextWrapping="Wrap" Margin="0,0,0,8"/>

                        <!-- 即時播放進度與字幕偏移微調列 -->
                        <Border Background="#10172A" BorderBrush="#28375A" BorderThickness="1" CornerRadius="9" Padding="10,7">
                            <Grid>
                                <Grid.RowDefinitions>
                                    <RowDefinition Height="Auto"/>
                                    <RowDefinition Height="Auto"/>
                                </Grid.RowDefinitions>
                                <TextBlock x:Name="MediaProgressText" Grid.Row="0"
                                           Text="⏳ 待機中 · 啟動後自動顯示曲目進度與翻譯狀態"
                                           Foreground="#CBD5E1" FontFamily="Microsoft JhengHei UI" FontSize="11" Margin="0,0,0,6"
                                           TextTrimming="CharacterEllipsis"/>
                                <StackPanel Grid.Row="1" Orientation="Horizontal">
                                    <Button x:Name="MediaPauseBtn" Content="⏯ 暫停/繼續" Height="25" Padding="9,0" Margin="0,0,5,0"
                                            Background="#1E293B" Foreground="#F8FAFC" BorderBrush="#475569" BorderThickness="1" FontSize="11" Cursor="Hand"/>
                                    <Button x:Name="MediaBack2Btn" Content="⏪ -2s" Height="25" Padding="8,0" Margin="0,0,4,0"
                                            Background="#1E293B" Foreground="#7DD3FC" BorderBrush="#334155" BorderThickness="1" FontSize="11" Cursor="Hand"/>
                                    <Button x:Name="MediaBackHalfBtn" Content="◀ -0.5s" Height="25" Padding="8,0" Margin="0,0,4,0"
                                            Background="#1E293B" Foreground="#7DD3FC" BorderBrush="#334155" BorderThickness="1" FontSize="11" Cursor="Hand"/>
                                    <Button x:Name="MediaResetOffBtn" Content="0s" Height="25" Padding="7,0" Margin="0,0,4,0"
                                            Background="#1E293B" Foreground="#CBD5E1" BorderBrush="#334155" BorderThickness="1" FontSize="11" Cursor="Hand" ToolTip="重設偏移為 0 秒"/>
                                    <Button x:Name="MediaFwdHalfBtn" Content="+0.5s ▶" Height="25" Padding="8,0" Margin="0,0,4,0"
                                            Background="#1E293B" Foreground="#6EE7B7" BorderBrush="#334155" BorderThickness="1" FontSize="11" Cursor="Hand"/>
                                    <Button x:Name="MediaFwd2Btn" Content="+2s ⏩" Height="25" Padding="8,0" Margin="0,0,8,0"
                                            Background="#1E293B" Foreground="#6EE7B7" BorderBrush="#334155" BorderThickness="1" FontSize="11" Cursor="Hand"/>
                                    <Button x:Name="MediaExportSrtBtn" Content="💾 匯出 .srt" Height="25" Padding="9,0"
                                            Background="#1A365D" Foreground="#FDE68A" BorderBrush="#38BDF8" BorderThickness="1" FontSize="11" FontWeight="Bold" Cursor="Hand"
                                            ToolTip="將已翻好的雙語歌詞／官方字幕匯出成 .srt 字幕檔至 logs 資料夾"/>
                                </StackPanel>
                            </Grid>
                        </Border>
                    </StackPanel>
                </Border>

                <!-- 語言選擇 2×2 活力卡片區 -->
                <Grid x:Name="LangCardGrid" Margin="0,0,0,6">
                    <Grid.ColumnDefinitions>
                        <ColumnDefinition Width="*"/>
                        <ColumnDefinition Width="10"/>
                        <ColumnDefinition Width="*"/>
                    </Grid.ColumnDefinitions>
                    <Grid.RowDefinitions>
                        <RowDefinition Height="Auto"/>
                        <RowDefinition Height="Auto"/>
                    </Grid.RowDefinitions>

                    <RadioButton x:Name="OptKo" Grid.Row="0" Grid.Column="0"
                                 Style="{StaticResource LangCardBase}"
                                 Background="#1D334D" BorderBrush="#38BDF8"
                                 IsChecked="True" Tag="ko">
                        <Grid>
                            <StackPanel>
                                <TextBlock Text="[1] 韓文模式" Foreground="#F8FAFC" FontFamily="Microsoft JhengHei UI" FontSize="14" FontWeight="Bold"/>
                                <TextBlock Text="韓綜 · 偶像直播 · 主語還原與語氣調校" Foreground="#9DB0CA" FontFamily="Microsoft JhengHei UI" FontSize="11" Margin="0,3,0,0"/>
                            </StackPanel>
                            <Border Background="#2838BDF8" BorderBrush="#6638BDF8" BorderThickness="1" CornerRadius="7" Padding="7,2" HorizontalAlignment="Right" VerticalAlignment="Top">
                                <TextBlock Text="KO" Foreground="#7DD3FC" FontFamily="Consolas" FontWeight="Bold" FontSize="11"/>
                            </Border>
                        </Grid>
                    </RadioButton>

                    <RadioButton x:Name="OptJa" Grid.Row="0" Grid.Column="2"
                                 Style="{StaticResource LangCardBase}"
                                 Background="#3A1D38" BorderBrush="#F472B6"
                                 Tag="ja">
                        <Grid>
                            <StackPanel>
                                <TextBlock Text="[2] 日文模式" Foreground="#F8FAFC" FontFamily="Microsoft JhengHei UI" FontSize="14" FontWeight="Bold"/>
                                <TextBlock Text="動畫 · VTuber 直播 · 口語語尾調校" Foreground="#9DB0CA" FontFamily="Microsoft JhengHei UI" FontSize="11" Margin="0,3,0,0"/>
                            </StackPanel>
                            <Border Background="#28F472B6" BorderBrush="#66F472B6" BorderThickness="1" CornerRadius="7" Padding="7,2" HorizontalAlignment="Right" VerticalAlignment="Top">
                                <TextBlock Text="JA" Foreground="#F9A8D4" FontFamily="Consolas" FontWeight="Bold" FontSize="11"/>
                            </Border>
                        </Grid>
                    </RadioButton>

                    <RadioButton x:Name="OptEn" Grid.Row="1" Grid.Column="0"
                                 Style="{StaticResource LangCardBase}"
                                 Background="#163834" BorderBrush="#34D399"
                                 Tag="en">
                        <Grid>
                            <StackPanel>
                                <TextBlock Text="[3] 英文模式" Foreground="#F8FAFC" FontFamily="Microsoft JhengHei UI" FontSize="14" FontWeight="Bold"/>
                                <TextBlock Text="歐美實況 · 技術講座 · 保留品牌原稱" Foreground="#9DB0CA" FontFamily="Microsoft JhengHei UI" FontSize="11" Margin="0,3,0,0"/>
                            </StackPanel>
                            <Border Background="#2834D399" BorderBrush="#6634D399" BorderThickness="1" CornerRadius="7" Padding="7,2" HorizontalAlignment="Right" VerticalAlignment="Top">
                                <TextBlock Text="EN" Foreground="#6EE7B7" FontFamily="Consolas" FontWeight="Bold" FontSize="11"/>
                            </Border>
                        </Grid>
                    </RadioButton>

                    <RadioButton x:Name="OptAuto" Grid.Row="1" Grid.Column="2"
                                 Style="{StaticResource LangCardBase}"
                                 Background="#3A2D16" BorderBrush="#FBBF24"
                                 Tag="">
                        <Grid>
                            <StackPanel>
                                <TextBlock Text="[4] 自動偵測語言" Foreground="#F8FAFC" FontFamily="Microsoft JhengHei UI" FontSize="14" FontWeight="Bold"/>
                                <TextBlock Text="多語系混雜影片 · 逐句自動辨識" Foreground="#9DB0CA" FontFamily="Microsoft JhengHei UI" FontSize="11" Margin="0,3,0,0"/>
                            </StackPanel>
                            <Border Background="#28FBBF24" BorderBrush="#66FBBF24" BorderThickness="1" CornerRadius="7" Padding="6,2" HorizontalAlignment="Right" VerticalAlignment="Top">
                                <TextBlock Text="AUTO" Foreground="#FDE68A" FontFamily="Consolas" FontWeight="Bold" FontSize="10.5"/>
                            </Border>
                        </Grid>
                    </RadioButton>
                </Grid>

                <!-- 核心模型與效能模式設定區 -->
                <Border x:Name="LiveEngineCard" Background="#161D32" BorderBrush="#2D3B5B" BorderThickness="1" CornerRadius="14" Padding="15,13" Margin="0,0,0,11">
                    <StackPanel>
                        <Grid x:Name="LiveEngineRow" Margin="0,0,0,10">
                            <Grid.ColumnDefinitions>
                                <ColumnDefinition x:Name="AsrColDef" Width="1.15*"/>
                                <ColumnDefinition x:Name="Gap1ColDef" Width="10"/>
                                <ColumnDefinition Width="1*"/>
                                <ColumnDefinition x:Name="Gap2ColDef" Width="10"/>
                                <ColumnDefinition x:Name="PerfColDef" Width="0.9*"/>
                            </Grid.ColumnDefinitions>

                            <StackPanel x:Name="AsrPanel" Grid.Column="0">
                                <TextBlock Text="語音辨識模型 (Whisper)" Foreground="#7DD3FC" FontFamily="Microsoft JhengHei UI" FontSize="11" FontWeight="Bold" Margin="0,0,0,5"/>
                                <ComboBox x:Name="AsrModelBox" SelectedIndex="0" Height="29" FontFamily="Microsoft JhengHei UI" FontSize="11.5">
                                    <ComboBoxItem Content="whisper-large-v3-turbo-ko (微調專屬)" Tag="models\whisper-large-v3-turbo-ko-ct2"/>
                                    <ComboBoxItem Content="large-v3 (最高精度)" Tag="large-v3"/>
                                    <ComboBoxItem Content="medium (較省顯存)" Tag="medium"/>
                                </ComboBox>
                            </StackPanel>

                            <StackPanel x:Name="OllamaPanel" Grid.Column="2">
                                <TextBlock Text="本機翻譯引擎 (Ollama)" Foreground="#C4B5FD" FontFamily="Microsoft JhengHei UI" FontSize="11" FontWeight="Bold" Margin="0,0,0,5"/>
                                <ComboBox x:Name="ModelBox" SelectedIndex="0" Height="29" FontFamily="Microsoft JhengHei UI" FontSize="11.5">
                                    <ComboBoxItem Content="qwen2.5-sub-tw:3b (微調專屬 · 極速)" Tag="qwen2.5-sub-tw:3b"/>
                                    <ComboBoxItem Content="qwen2.5:7b (推薦均衡)" Tag="qwen2.5:7b"/>
                                    <ComboBoxItem Content="translategemma:4b (Google)" Tag="translategemma:4b"/>
                                    <ComboBoxItem Content="gemma2:9b (高精準)" Tag="gemma2:9b"/>
                                </ComboBox>
                            </StackPanel>

                            <StackPanel x:Name="PerfPanel" Grid.Column="4">
                                <TextBlock Text="效能與流暢度模式" Foreground="#6EE7B7" FontFamily="Microsoft JhengHei UI" FontSize="11" FontWeight="Bold" Margin="0,0,0,5"/>
                                <ComboBox x:Name="PerfModeBox" SelectedIndex="0" Height="29" FontFamily="Microsoft JhengHei UI" FontSize="11.5">
                                    <ComboBoxItem Content="⚡ 平衡高速 (推薦)" Tag="balanced"/>
                                    <ComboBoxItem Content="🚀 極速省資源" Tag="turbo"/>
                                    <ComboBoxItem Content="🎯 高精準精修" Tag="accurate"/>
                                </ComboBox>
                            </StackPanel>
                        </Grid>

                        <StackPanel x:Name="SubjectSection">
                            <TextBlock Text="直播主 / 團體（輸入後可立即聯網抓取關鍵字，或啟動時自動抓取給 Whisper 與 Ollama）" Foreground="#A8B8D0" FontFamily="Microsoft JhengHei UI" FontSize="11" FontWeight="SemiBold" Margin="0,0,0,5"/>
                            <Grid>
                                <Grid.ColumnDefinitions>
                                    <ColumnDefinition Width="*"/>
                                    <ColumnDefinition Width="Auto"/>
                                    <ColumnDefinition Width="Auto"/>
                                    <ColumnDefinition Width="30"/>
                                </Grid.ColumnDefinitions>
                                <ComboBox x:Name="SubjectBox"
                                          Grid.Column="0"
                                          IsEditable="True"
                                          IsTextSearchEnabled="True"
                                          StaysOpenOnEdit="True"
                                          Height="29"
                                          VerticalContentAlignment="Center"
                                          FontFamily="Microsoft JhengHei UI"
                                          FontSize="12"
                                          ToolTip="輸入直播主或團體名稱（如 NMIXX、吳海媛、星街彗星），點右側「抓取關鍵字」即時由網路＋Ollama建立專屬詞庫"/>
                                <Button x:Name="FetchGlossaryBtn"
                                        Grid.Column="1"
                                        Content="🌐 抓取關鍵字"
                                        Height="29"
                                        Padding="10,0"
                                        Margin="6,0,0,0"
                                        Background="#1A365D"
                                        Foreground="#7DD3FC"
                                        BorderBrush="#38BDF8"
                                        BorderThickness="1"
                                        FontFamily="Microsoft JhengHei UI"
                                        FontSize="11"
                                        FontWeight="Bold"
                                        Cursor="Hand"
                                        ToolTip="立即聯網搜尋 Wikipedia / Wikidata / 網頁梗，並由目前選取的 Ollama 模型萃取專屬翻譯關鍵字"/>
                                <Button x:Name="ViewGlossaryBtn"
                                        Grid.Column="2"
                                        Content="📋 詞庫"
                                        Height="29"
                                        Padding="9,0"
                                        Margin="5,0,0,0"
                                        Background="#222D47"
                                        Foreground="#C4B5FD"
                                        BorderBrush="#6366F1"
                                        BorderThickness="1"
                                        FontFamily="Microsoft JhengHei UI"
                                        FontSize="11"
                                        FontWeight="SemiBold"
                                        Cursor="Hand"
                                        ToolTip="檢視、手動新增或刪除該直播主／團體的專屬翻譯關鍵字"/>
                                <Button x:Name="ClearSubjectBtn"
                                        Grid.Column="3"
                                        Content="✕"
                                        Height="29"
                                        Margin="5,0,0,0"
                                        Background="#222D47"
                                        Foreground="#94A3B8"
                                        BorderBrush="#37486B"
                                        BorderThickness="1"
                                        FontSize="11"
                                        Cursor="Hand"
                                        ToolTip="清空目前輸入框"/>
                            </Grid>
                            <Border x:Name="SubjectStatusBar"
                                    Background="#11192E"
                                    BorderBrush="#253456"
                                    BorderThickness="1"
                                    CornerRadius="8"
                                    Padding="9,5"
                                    Margin="0,7,0,0"
                                    Visibility="Collapsed">
                                <TextBlock x:Name="SubjectStatusText"
                                           Text=""
                                           Foreground="#93C5FD"
                                           FontFamily="Microsoft JhengHei UI"
                                           FontSize="11"
                                           TextWrapping="Wrap"/>
                            </Border>
                        </StackPanel>
                    </StackPanel>
                </Border>

                <!-- 線上 AI 混合增強與資安隱私設定列 -->
                <Border Background="#161D32" BorderBrush="#2D3B5B" BorderThickness="1" CornerRadius="14" Padding="15,12" Margin="0,0,0,16">
                    <StackPanel>
                        <Grid>
                            <Grid.ColumnDefinitions>
                                <ColumnDefinition Width="215"/>
                                <ColumnDefinition Width="12"/>
                                <ColumnDefinition Width="*"/>
                            </Grid.ColumnDefinitions>
                            <StackPanel Grid.Column="0">
                                <TextBlock Text="🎙 雲端原生聽譯 / 精修引擎" Foreground="#F9A8D4" FontFamily="Microsoft JhengHei UI" FontSize="11" FontWeight="Bold" Margin="0,0,0,5"/>
                                <ComboBox x:Name="CloudModelBox" SelectedIndex="0" IsEnabled="True" Height="29" FontFamily="Microsoft JhengHei UI" FontSize="11.5">
                                    <ComboBoxItem Content="⚡ Gemini 3.5 Flash-Lite (原生聽譯·極速推薦)" Tag="gemini-3.5-flash-lite"/>
                                    <ComboBoxItem Content="🎙 Gemini 4 Hydrogen (原生聽譯·高精準)" Tag="gemini-4-hydrogen"/>
                                    <ComboBoxItem Content="GitHub Models (GPT-4o mini)" Tag="gpt-4o-mini"/>
                                    <ComboBoxItem Content="Groq Llama 3.3 70B" Tag="llama-3.3-70b-versatile"/>
                                </ComboBox>
                            </StackPanel>
                            <StackPanel Grid.Column="2">
                                <Grid Margin="0,0,0,5">
                                    <TextBlock Text="Gemini / 雲端 API Key（填 AIza / AQ 即啟用原生聽譯）" Foreground="#A8B8D0" FontFamily="Microsoft JhengHei UI" FontSize="11" FontWeight="SemiBold"/>
                                    <TextBlock Text="🔐 DPAPI 加密" Foreground="#6EE7B7" FontFamily="Microsoft JhengHei UI" FontSize="10.5" FontWeight="Bold" HorizontalAlignment="Right"/>
                                </Grid>
                                <Grid>
                                    <Grid.ColumnDefinitions>
                                        <ColumnDefinition Width="*"/>
                                        <ColumnDefinition Width="Auto"/>
                                        <ColumnDefinition Width="30"/>
                                    </Grid.ColumnDefinitions>
                                    <PasswordBox x:Name="ApiKeyBox"
                                                 Grid.Column="0"
                                                 Height="29"
                                                 Padding="8,5"
                                                 Background="#0E1324"
                                                 Foreground="#F8FAFC"
                                                 BorderBrush="#36466B"
                                                 CaretBrush="#38BDF8"
                                                 FontFamily="Consolas"
                                                 FontSize="12"
                                                 ToolTip="填入 Google AI Studio Gemini API Key (AIza...) 立即啟用原生聽音訊直譯；以 Windows DPAPI 加密儲存"/>
                                    <Button x:Name="TestKeyBtn"
                                            Grid.Column="1"
                                            Content="🔑 測試"
                                            Height="29"
                                            Padding="8,0"
                                            Margin="5,0,0,0"
                                            Background="#1A365D"
                                            Foreground="#7DD3FC"
                                            BorderBrush="#38BDF8"
                                            BorderThickness="1"
                                            FontFamily="Microsoft JhengHei UI"
                                            FontSize="11"
                                            FontWeight="Bold"
                                            Cursor="Hand"
                                            ToolTip="立即測試目前的 Gemini API Key 是否可連線至原生音訊翻譯引擎"/>
                                    <Button x:Name="ClearKeyBtn"
                                            Grid.Column="2"
                                            Content="✕"
                                            Height="29"
                                            Margin="5,0,0,0"
                                            Background="#222D47"
                                            Foreground="#FCA5A5"
                                            BorderBrush="#37486B"
                                            BorderThickness="1"
                                            FontSize="11"
                                            Cursor="Hand"
                                            ToolTip="立即清除已儲存的 API Key"/>
                                </Grid>
                            </StackPanel>
                        </Grid>

                        <Grid Margin="0,10,0,0">
                            <Grid.ColumnDefinitions>
                                <ColumnDefinition Width="1.25*"/>
                                <ColumnDefinition Width="12"/>
                                <ColumnDefinition Width="1*"/>
                            </Grid.ColumnDefinitions>
                            <StackPanel Grid.Column="0">
                                <Grid Margin="0,0,0,4">
                                    <TextBlock Text="字幕字體大小（即時連動懸浮視窗）" Foreground="#7DD3FC" FontFamily="Microsoft JhengHei UI" FontSize="11" FontWeight="Bold"/>
                                    <TextBlock x:Name="SubFontLabel" Text="27 pt" Foreground="#FDE68A" FontFamily="Consolas" FontSize="11.5" FontWeight="Bold" HorizontalAlignment="Right"/>
                                </Grid>
                                <Grid>
                                    <Grid.ColumnDefinitions>
                                        <ColumnDefinition Width="28"/>
                                        <ColumnDefinition Width="*"/>
                                        <ColumnDefinition Width="28"/>
                                    </Grid.ColumnDefinitions>
                                    <Button x:Name="SubFontDownBtn" Grid.Column="0" Content="A-" Height="24" Background="#222D47" Foreground="#CBD5E1" BorderBrush="#37486B" BorderThickness="1" FontSize="10.5" FontWeight="Bold" Cursor="Hand"/>
                                    <Slider x:Name="SubFontSlider" Grid.Column="1" Minimum="16" Maximum="56" Value="27" TickFrequency="1" IsSnapToTickEnabled="True" VerticalAlignment="Center" Margin="8,0,8,0" ToolTip="拖曳即時調整懸浮視窗的原文與繁中字幕大小（16~56pt）"/>
                                    <Button x:Name="SubFontUpBtn" Grid.Column="2" Content="A+" Height="24" Background="#222D47" Foreground="#CBD5E1" BorderBrush="#37486B" BorderThickness="1" FontSize="10.5" FontWeight="Bold" Cursor="Hand"/>
                                </Grid>
                            </StackPanel>
                            <StackPanel Grid.Column="2">
                                <TextBlock Text="字幕視窗尺寸（亦可直接拖曳邊框）" Foreground="#6EE7B7" FontFamily="Microsoft JhengHei UI" FontSize="11" FontWeight="Bold" Margin="0,0,0,4"/>
                                <ComboBox x:Name="SubSizeBox" SelectedIndex="0" Height="26" FontFamily="Microsoft JhengHei UI" FontSize="11.5">
                                    <ComboBoxItem Content="迷你條 (760 × 140 · 最不擋視線)" Tag="760x140"/>
                                    <ComboBoxItem Content="精巧 (880 × 195)" Tag="880x195"/>
                                    <ComboBoxItem Content="標準 (1080 × 285)" Tag="1080x285"/>
                                    <ComboBoxItem Content="寬螢幕 (1360 × 360)" Tag="1360x360"/>
                                </ComboBox>
                            </StackPanel>
                        </Grid>

                        <Grid Margin="0,10,0,0">
                            <Grid.ColumnDefinitions>
                                <ColumnDefinition Width="Auto"/>
                                <ColumnDefinition Width="*"/>
                            </Grid.ColumnDefinitions>
                            <TextBlock Grid.Column="0" Text="字幕底色風格：" Foreground="#FDE68A" FontFamily="Microsoft JhengHei UI" FontSize="11" FontWeight="Bold" VerticalAlignment="Center" Margin="0,0,8,0"/>
                            <ComboBox x:Name="SubBgStyleBox" Grid.Column="1" SelectedIndex="0" Height="26" FontFamily="Microsoft JhengHei UI" FontSize="11.5">
                                <ComboBoxItem Content="🎬 透明無框（電影字幕 · 移開滑鼠自動隱藏工具列、空白穿透點擊）" Tag="0"/>
                                <ComboBoxItem Content="✨ 純字浮動（極致透明 · 完全無底框、文字加強陰影）" Tag="1"/>
                                <ComboBoxItem Content="🌫 輕霧玻璃（半透明柔光底框）" Tag="2"/>
                                <ComboBoxItem Content="🖥 深色高對比（完整深色卡片）" Tag="3"/>
                            </ComboBox>
                        </Grid>

                        <Grid Margin="0,10,0,0">
                            <CheckBox x:Name="PrivacyModeChk"
                                      Content="🔒 隱私無痕模式（不留存逐字稿至硬碟 · 結束時自動清除字幕暫存）"
                                      Foreground="#93C5FD"
                                      FontFamily="Microsoft JhengHei UI"
                                      FontSize="11.5"
                                      FontWeight="SemiBold"
                                      VerticalContentAlignment="Center"
                                      Cursor="Hand"
                                      ToolTip="啟用後所有對話僅即時顯示於畫面，不寫入 logs/*.txt 逐字稿"/>
                        </Grid>
                    </StackPanel>
                </Border>

                <!-- 底部操作工具列與啟停主按鈕 -->
                <Grid>
                    <StackPanel Orientation="Horizontal" HorizontalAlignment="Left" VerticalAlignment="Center">
                        <Button x:Name="LogsBtn" Content="📂 逐字稿" Style="{StaticResource ToolPillBtn}"/>
                        <Button x:Name="GlossaryBtn" Content="✨ 詞庫" Foreground="#7DD3FC" Style="{StaticResource ToolPillBtn}" ToolTip="編輯全域固定詞庫 (CUSTOM_GLOSSARY)"/>
                        <Button x:Name="DistillBtn" Content="🧠 蒸餾訓練" Foreground="#FDE68A" Style="{StaticResource ToolPillBtn}" ToolTip="使用線上 Gemini 累積的高品質翻譯紀錄，反哺微調本機 Ollama 模型（完成後自動清理暫存）"/>
                        <Button x:Name="RuntimeLogBtn" Content="📟 日誌" Foreground="#6EE7B7" Style="{StaticResource ToolPillBtn}" ToolTip="檢視背景語音辨識與翻譯日誌"/>
                        <Button x:Name="ClearLogsBtn" Content="🗑" Foreground="#FCA5A5" Margin="0" Style="{StaticResource ToolPillBtn}" ToolTip="清空逐字稿文字檔"/>
                    </StackPanel>
                    <Button x:Name="ToggleBtn"
                            Content="▶ 啟動即時翻譯"
                            HorizontalAlignment="Right"
                            Style="{StaticResource PrimaryCtaBtn}">
                        <Button.Background>
                            <LinearGradientBrush StartPoint="0,0" EndPoint="1,0">
                                <GradientStop Color="#0EA5E9" Offset="0.0"/>
                                <GradientStop Color="#6366F1" Offset="1.0"/>
                            </LinearGradientBrush>
                        </Button.Background>
                    </Button>
                </Grid>
                </StackPanel> <!-- End PageDetail -->
                </StackPanel>
            </ScrollViewer>

            <!-- 主控台右下角縮放把手 -->
            <Thumb x:Name="MainResizeGrip"
                   Grid.Row="1"
                   HorizontalAlignment="Right"
                   VerticalAlignment="Bottom"
                   Width="24"
                   Height="24"
                   Margin="0,0,4,4"
                   Cursor="SizeNWSE"
                   Opacity="0.68"
                   ToolTip="拖曳調整主控台視窗大小">
                <Thumb.Template>
                    <ControlTemplate>
                        <Border Background="Transparent">
                            <TextBlock Text="◢"
                                       Foreground="#7DD3FC"
                                       FontSize="14"
                                       HorizontalAlignment="Right"
                                       VerticalAlignment="Bottom"/>
                        </Border>
                    </ControlTemplate>
                </Thumb.Template>
            </Thumb>
        </Grid>
    </Border>
</Window>
"@

$reader = New-Object System.Xml.XmlNodeReader $xaml
$window = [Windows.Markup.XamlReader]::Load($reader)

$minBtn          = $window.FindName("MinBtn")
$closeBtn        = $window.FindName("CloseBtn")
$pageHome        = $window.FindName("PageHome")
$pageDetail      = $window.FindName("PageDetail")
$homeLiveBtn     = $window.FindName("HomeLiveBtn")
$homeMusicBtn    = $window.FindName("HomeMusicBtn")
$homeVideoBtn    = $window.FindName("HomeVideoBtn")
$homeLogsBtn     = $window.FindName("HomeLogsBtn")
$backHomeBtn     = $window.FindName("BackHomeBtn")
$detailModeBadge = $window.FindName("DetailModeBadge")
$detailModeBadgeText = $window.FindName("DetailModeBadgeText")
$langCardGrid    = $window.FindName("LangCardGrid")
$asrColDef       = $window.FindName("AsrColDef")
$gap1ColDef      = $window.FindName("Gap1ColDef")
$gap2ColDef      = $window.FindName("Gap2ColDef")
$perfColDef      = $window.FindName("PerfColDef")
$asrPanel        = $window.FindName("AsrPanel")
$perfPanel       = $window.FindName("PerfPanel")
$subjectSection  = $window.FindName("SubjectSection")
$mediaModeCard   = $window.FindName("MediaModeCard")
$mediaCardTitle  = $window.FindName("MediaCardTitle")
$mediaCardHint   = $window.FindName("MediaCardHint")
$mediaInputBox   = $window.FindName("MediaInputBox")
$clearMediaBtn   = $window.FindName("ClearMediaBtn")
$autoSmtcChk     = $window.FindName("AutoSmtcChk")
$mediaProgressText = $window.FindName("MediaProgressText")
$mediaPauseBtn   = $window.FindName("MediaPauseBtn")
$mediaBack2Btn   = $window.FindName("MediaBack2Btn")
$mediaBackHalfBtn = $window.FindName("MediaBackHalfBtn")
$mediaResetOffBtn = $window.FindName("MediaResetOffBtn")
$mediaFwdHalfBtn = $window.FindName("MediaFwdHalfBtn")
$mediaFwd2Btn    = $window.FindName("MediaFwd2Btn")
$mediaExportSrtBtn = $window.FindName("MediaExportSrtBtn")
$liveEngineRow   = $window.FindName("LiveEngineRow")
$statusBadge     = $window.FindName("StatusBadge")
$script:CurrentSceneMode = "live"
$statusDot       = $window.FindName("StatusDot")
$statusBadgeText = $window.FindName("StatusBadgeText")
$optKo           = $window.FindName("OptKo")
$optJa           = $window.FindName("OptJa")
$optEn           = $window.FindName("OptEn")
$optAuto         = $window.FindName("OptAuto")
$asrModelBox     = $window.FindName("AsrModelBox")
$modelBox        = $window.FindName("ModelBox")
$perfModeBox     = $window.FindName("PerfModeBox")
$subjectBox        = $window.FindName("SubjectBox")
$fetchGlossaryBtn  = $window.FindName("FetchGlossaryBtn")
$viewGlossaryBtn   = $window.FindName("ViewGlossaryBtn")
$clearSubjectBtn   = $window.FindName("ClearSubjectBtn")
$subjectStatusBar  = $window.FindName("SubjectStatusBar")
$subjectStatusText = $window.FindName("SubjectStatusText")
$logsBtn         = $window.FindName("LogsBtn")
$glossaryBtn     = $window.FindName("GlossaryBtn")
$distillBtn      = $window.FindName("DistillBtn")
$runtimeLogBtn   = $window.FindName("RuntimeLogBtn")
$clearLogsBtn    = $window.FindName("ClearLogsBtn")
$toggleBtn         = $window.FindName("ToggleBtn")
$cloudModelBox     = $window.FindName("CloudModelBox")
$apiKeyBox         = $window.FindName("ApiKeyBox")
$testKeyBtn        = $window.FindName("TestKeyBtn")
$clearKeyBtn       = $window.FindName("ClearKeyBtn")
$privacyModeChk    = $window.FindName("PrivacyModeChk")
$subFontSlider     = $window.FindName("SubFontSlider")
$subFontLabel      = $window.FindName("SubFontLabel")
$subFontDownBtn    = $window.FindName("SubFontDownBtn")
$subFontUpBtn      = $window.FindName("SubFontUpBtn")
$subSizeBox        = $window.FindName("SubSizeBox")
$subBgStyleBox     = $window.FindName("SubBgStyleBox")
$mainResizeGrip    = $window.FindName("MainResizeGrip")
$overlayLayoutFile = Join-Path $workDir "logs\overlay_layout.json"
$script:SuppressOverlaySync = $false

# ---- 資安核心：DPAPI 金鑰加密、Windows ACL 鎖定與安全命令列跳脫 ----
$script:DpapiEntropy = [System.Text.Encoding]::UTF8.GetBytes("LiveSubTranslator::DPAPI::v1")

function Protect-ApiKey([string]$plain) {
    if ([string]::IsNullOrWhiteSpace($plain)) { return "" }
    $raw = [System.Text.Encoding]::UTF8.GetBytes($plain.Trim())
    $enc = [System.Security.Cryptography.ProtectedData]::Protect(
        $raw, $script:DpapiEntropy, [System.Security.Cryptography.DataProtectionScope]::CurrentUser
    )
    return "dpapi:" + [Convert]::ToBase64String($enc)
}

function Unprotect-ApiKey([string]$stored) {
    if ([string]::IsNullOrWhiteSpace($stored)) { return "" }
    if ($stored.StartsWith("dpapi:")) {
        try {
            $enc = [Convert]::FromBase64String($stored.Substring(6))
            $raw = [System.Security.Cryptography.ProtectedData]::Unprotect(
                $enc, $script:DpapiEntropy, [System.Security.Cryptography.DataProtectionScope]::CurrentUser
            )
            return [System.Text.Encoding]::UTF8.GetString($raw)
        } catch {
            return ""
        }
    }
    return $stored.Trim()
}

function Set-PrivateFileAcl([string]$filePath) {
    if (-not (Test-Path -LiteralPath $filePath)) { return }
    try {
        $principal = if ($env:USERDOMAIN) { "$($env:USERDOMAIN)\$($env:USERNAME)" } else { $env:USERNAME }
        & icacls.exe $filePath /inheritance:r /grant:r "${principal}:(F)" "SYSTEM:(F)" | Out-Null
    } catch {}
}

function Format-WinArg([string]$arg) {
    if ($null -eq $arg) { return '""' }
    $escaped = $arg -replace '(\\*)"', '$1$1\"'
    $escaped = $escaped -replace '(\\+)$', '$1$1'
    return '"' + $escaped + '"'
}

function Save-AppConfig([string]$apiKeyPlain, [string]$cloudModelVal, [string]$asrModelVal, [string]$llmModelVal, [string]$perfModeVal, [string]$langVal, [bool]$privacyVal, [string]$appModeVal = "live") {
    try {
        $logDir = Split-Path -Parent $configFile
        if (-not (Test-Path -LiteralPath $logDir)) { New-Item -ItemType Directory -Path $logDir | Out-Null }
        $cfgObj = @{
            apiKeyProtected = (Protect-ApiKey $apiKeyPlain)
            cloudModel      = $cloudModelVal
            asrModel        = $asrModelVal
            llmModel        = $llmModelVal
            perfMode        = $perfModeVal
            lang            = $langVal
            privacyMode     = $privacyVal
            appMode         = $appModeVal
        }
        $cfgJson = ConvertTo-Json -InputObject $cfgObj -Depth 2
        [System.IO.File]::WriteAllText($configFile, $cfgJson, (New-Object System.Text.UTF8Encoding $false))
        Set-PrivateFileAcl $configFile
    } catch {}
}

# 預先 Freeze 狀態切換用漸層與畫刷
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
        [System.Windows.Point]::new(1, 0)
    )
    $g.Freeze()
    return $g
}

function Get-CurrentSceneMode {
    return $script:CurrentSceneMode
}

$modeLiveBg       = New-FrozenBrush "#1D334D"
$modeLiveBorder   = New-FrozenBrush "#38BDF8"
$modeLiveText     = New-FrozenBrush "#7DD3FC"
$modeMusicBg      = New-FrozenBrush "#3A1D38"
$mediaBorderPink  = New-FrozenBrush "#F472B6"
$mediaTitlePink   = New-FrozenBrush "#F9A8D4"
$modeVideoBg      = New-FrozenBrush "#163834"
$mediaBorderGreen = New-FrozenBrush "#34D399"
$mediaTitleGreen  = New-FrozenBrush "#6EE7B7"

function Update-SceneModeUI {
    $m = Get-CurrentSceneMode
    $isRunning = ($null -ne $script:PythonProc -and -not $script:PythonProc.HasExited)
    if ($m -eq "live") {
        $detailModeBadge.Background  = $modeLiveBg
        $detailModeBadge.BorderBrush = $modeLiveBorder
        $detailModeBadgeText.Text    = "🔴 直播即時翻譯模式"
        $detailModeBadgeText.Foreground = $modeLiveText

        $mediaModeCard.Visibility  = [System.Windows.Visibility]::Collapsed
        $langCardGrid.Visibility   = [System.Windows.Visibility]::Visible
        $asrPanel.Visibility       = [System.Windows.Visibility]::Visible
        $perfPanel.Visibility      = [System.Windows.Visibility]::Visible
        $asrColDef.Width           = [System.Windows.GridLength]::new(1.15, [System.Windows.GridUnitType]::Star)
        $gap1ColDef.Width          = [System.Windows.GridLength]::new(10)
        $gap2ColDef.Width          = [System.Windows.GridLength]::new(10)
        $perfColDef.Width          = [System.Windows.GridLength]::new(0.9, [System.Windows.GridUnitType]::Star)
        $liveEngineRow.Margin      = [System.Windows.Thickness]::new(0, 0, 0, 10)
        $subjectSection.Visibility = [System.Windows.Visibility]::Visible
        $glossaryBtn.Visibility    = [System.Windows.Visibility]::Visible
        $distillBtn.Visibility     = [System.Windows.Visibility]::Visible
        if (-not $isRunning) { $toggleBtn.Content = "▶ 啟動直播即時翻譯" }
    } elseif ($m -eq "music") {
        $detailModeBadge.Background  = $modeMusicBg
        $detailModeBadge.BorderBrush = $mediaBorderPink
        $detailModeBadgeText.Text    = "🎵 聽音樂跟隨歌詞模式"
        $detailModeBadgeText.Foreground = $mediaTitlePink

        $mediaModeCard.Visibility  = [System.Windows.Visibility]::Visible
        $mediaModeCard.BorderBrush = $mediaBorderPink
        $mediaCardTitle.Text       = "🎵 音樂網址 / 歌名（留空即自動偵測正在播的歌）"
        $mediaCardTitle.Foreground = $mediaTitlePink
        $autoSmtcChk.Content       = "🎧 自動偵測播放器與跟隨時間軸 (SMTC)"
        $mediaCardHint.Text        = "💡 貼 YouTube / YT Music 網址優先抓官方字幕；若無字幕或留空，自動從網路搜尋同步歌詞並翻成繁中跟隨播放（切歌自動換詞）。"

        $langCardGrid.Visibility   = [System.Windows.Visibility]::Collapsed
        $asrPanel.Visibility       = [System.Windows.Visibility]::Collapsed
        $perfPanel.Visibility      = [System.Windows.Visibility]::Collapsed
        $asrColDef.Width           = [System.Windows.GridLength]::new(0)
        $gap1ColDef.Width          = [System.Windows.GridLength]::new(0)
        $gap2ColDef.Width          = [System.Windows.GridLength]::new(0)
        $perfColDef.Width          = [System.Windows.GridLength]::new(0)
        $liveEngineRow.Margin      = [System.Windows.Thickness]::new(0)
        $subjectSection.Visibility = [System.Windows.Visibility]::Collapsed
        $glossaryBtn.Visibility    = [System.Windows.Visibility]::Collapsed
        $distillBtn.Visibility     = [System.Windows.Visibility]::Collapsed
        if (-not $isRunning) { $toggleBtn.Content = "▶ 啟動音樂歌詞跟隨" }
    } else {
        $detailModeBadge.Background  = $modeVideoBg
        $detailModeBadge.BorderBrush = $mediaBorderGreen
        $detailModeBadgeText.Text    = "🎬 看影片官方字幕模式"
        $detailModeBadgeText.Foreground = $mediaTitleGreen

        $mediaModeCard.Visibility  = [System.Windows.Visibility]::Visible
        $mediaModeCard.BorderBrush = $mediaBorderGreen
        $mediaCardTitle.Text       = "🎬 YouTube 影片網址（抓取官方字幕翻成繁體中文）"
        $mediaCardTitle.Foreground = $mediaTitleGreen
        $autoSmtcChk.Content       = "🔄 自動跟隨瀏覽器播放進度 (SMTC)"
        $mediaCardHint.Text        = "💡 請貼上 YouTube 影片網址（支援 &t=30s 起始秒數），優先抓取官方手動字幕並批次翻成繁中，可即時微調時間軸與匯出 .srt。"

        $langCardGrid.Visibility   = [System.Windows.Visibility]::Visible
        $asrPanel.Visibility       = [System.Windows.Visibility]::Collapsed
        $perfPanel.Visibility      = [System.Windows.Visibility]::Collapsed
        $asrColDef.Width           = [System.Windows.GridLength]::new(0)
        $gap1ColDef.Width          = [System.Windows.GridLength]::new(0)
        $gap2ColDef.Width          = [System.Windows.GridLength]::new(0)
        $perfColDef.Width          = [System.Windows.GridLength]::new(0)
        $liveEngineRow.Margin      = [System.Windows.Thickness]::new(0, 0, 0, 10)
        $subjectSection.Visibility = [System.Windows.Visibility]::Visible
        $glossaryBtn.Visibility    = [System.Windows.Visibility]::Collapsed
        $distillBtn.Visibility     = [System.Windows.Visibility]::Collapsed
        if (-not $isRunning) { $toggleBtn.Content = "▶ 啟動影片官方字幕" }
    }
}

function Enter-SceneMode([string]$mode) {
    $script:CurrentSceneMode = $mode
    Update-SceneModeUI
    $pageHome.Visibility   = [System.Windows.Visibility]::Collapsed
    $pageDetail.Visibility = [System.Windows.Visibility]::Visible
    if ($mode -eq "video") { [void]$mediaInputBox.Focus() }
}

function Return-ToHome {
    if ($null -ne $script:PythonProc -and -not $script:PythonProc.HasExited) {
        $ans = [System.Windows.MessageBox]::Show("目前正在翻譯中，是否停止翻譯並返回模式選擇頁？", "切換模式", "YesNo", "Question")
        if ($ans -ne "Yes") { return }
        Stop-TranslationEngine
    }
    $pageDetail.Visibility = [System.Windows.Visibility]::Collapsed
    $pageHome.Visibility   = [System.Windows.Visibility]::Visible
}

$homeLiveBtn.Add_Click({ Enter-SceneMode "live" })
$homeMusicBtn.Add_Click({ Enter-SceneMode "music" })
$homeVideoBtn.Add_Click({ Enter-SceneMode "video" })
$backHomeBtn.Add_Click({ Return-ToHome })
$homeLogsBtn.Add_Click({
    $logDir = Join-Path $workDir "logs"
    if (-not (Test-Path -LiteralPath $logDir)) { New-Item -ItemType Directory -Path $logDir | Out-Null }
    Start-Process "explorer.exe" -ArgumentList $logDir
})
$clearMediaBtn.Add_Click({ $mediaInputBox.Text = ""; $mediaInputBox.Focus() })

$script:MediaCtrlFile  = Join-Path $workDir "logs\media_ctrl.json"
$script:MediaStateFile = Join-Path $workDir "logs\media_state.json"
$script:MediaStateTimer = $null

function Send-MediaControl([string]$action, $val = $null) {
    try {
        $dir = Split-Path -Parent $script:MediaCtrlFile
        if (-not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Path $dir | Out-Null }
        $obj = @{
            action = $action
            value  = $val
            tsMs   = [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds()
        }
        [System.IO.File]::WriteAllText($script:MediaCtrlFile, (ConvertTo-Json $obj -Compress), (New-Object System.Text.UTF8Encoding $false))
    } catch {}
}

$mediaPauseBtn.Add_Click({ Send-MediaControl "toggle_pause" })
$mediaBack2Btn.Add_Click({ Send-MediaControl "offset_delta" -2.0 })
$mediaBackHalfBtn.Add_Click({ Send-MediaControl "offset_delta" -0.5 })
$mediaResetOffBtn.Add_Click({ Send-MediaControl "offset_reset" 0.0 })
$mediaFwdHalfBtn.Add_Click({ Send-MediaControl "offset_delta" 0.5 })
$mediaFwd2Btn.Add_Click({ Send-MediaControl "offset_delta" 2.0 })
$mediaExportSrtBtn.Add_Click({
    Send-MediaControl "export_srt"
    [System.Windows.MessageBox]::Show("已送出雙語 .srt 字幕匯出指令！檔案會儲存至 logs 資料夾（可點左下角「📂 逐字稿」查看）。", "匯出 .srt 字幕", "OK", "Information") | Out-Null
})

$ctaStartBrush     = New-FrozenGradient "#0EA5E9" "#6366F1"
$ctaStopBrush      = New-FrozenGradient "#F43F5E" "#DC2626"
$badgeIdleBg       = New-FrozenBrush "#22304C"
$badgeIdleBorder   = New-FrozenBrush "#3B4E73"
$badgeIdleDot      = New-FrozenBrush "#94A3B8"
$badgeIdleText     = New-FrozenBrush "#CBD5E1"
$badgeRunBg        = New-FrozenBrush "#0D3D30"
$badgeRunBorder    = New-FrozenBrush "#34D399"
$badgeRunDot       = New-FrozenBrush "#34D399"
$badgeRunText      = New-FrozenBrush "#6EE7B7"

$pulseAnim = New-Object System.Windows.Media.Animation.DoubleAnimation
$pulseAnim.From = 1.0
$pulseAnim.To = 0.28
$pulseAnim.Duration = [System.Windows.Duration]::new([TimeSpan]::FromMilliseconds(950))
$pulseAnim.AutoReverse = $true
$pulseAnim.RepeatBehavior = [System.Windows.Media.Animation.RepeatBehavior]::Forever

function Select-ComboByTag($combo, [string]$tagVal) {
    if ([string]::IsNullOrWhiteSpace($tagVal)) { return }
    for ($i = 0; $i -lt $combo.Items.Count; $i++) {
        if ([string]$combo.Items[$i].Tag -eq $tagVal) {
            $combo.SelectedIndex = $i
            break
        }
    }
}

# 若本機尚未存在微調後的 Whisper 模型，將第一項自動退回官方 large-v3-turbo（避免選單同時出現兩個 turbo）
if (-not (Test-Path -LiteralPath (Join-Path $workDir "models\whisper-large-v3-turbo-ko-ct2\model.bin"))) {
    $asrModelBox.Items[0].Content = "large-v3-turbo (官方預設)"
    $asrModelBox.Items[0].Tag     = "large-v3-turbo"
}

$configFile = Join-Path $workDir "logs\app_config.json"
if (Test-Path -LiteralPath $configFile) {
    try {
        $cfg = [System.IO.File]::ReadAllText($configFile, [System.Text.Encoding]::UTF8) | ConvertFrom-Json
        $migratedPlaintext = $false
        if ($cfg.apiKeyProtected) {
            $apiKeyBox.Password = Unprotect-ApiKey ([string]$cfg.apiKeyProtected)
        } elseif ($cfg.apiKey) {
            # 自動將舊版明文 apiKey 遷移為 Windows DPAPI 加密格式
            $apiKeyBox.Password = [string]$cfg.apiKey
            $migratedPlaintext = $true
        }
        if ($cfg.cloudModel) {
            $cm = [string]$cfg.cloudModel
            if ($cm -match '^gemini-(1\.|2\.)') { $cm = "gemini-4-hydrogen" }
            Select-ComboByTag $cloudModelBox $cm
        }
        if ($cfg.asrModel)   { Select-ComboByTag $asrModelBox ([string]$cfg.asrModel) }
        if ($cfg.llmModel)   { Select-ComboByTag $modelBox ([string]$cfg.llmModel) }
        if ($cfg.perfMode)   { Select-ComboByTag $perfModeBox ([string]$cfg.perfMode) }
        if ($null -ne $cfg.privacyMode) { $privacyModeChk.IsChecked = [bool]$cfg.privacyMode }
        if ($null -ne $cfg.lang) {
            foreach ($opt in @($optKo, $optJa, $optEn, $optAuto)) {
                if ([string]$opt.Tag -eq [string]$cfg.lang) { $opt.IsChecked = $true; break }
            }
        }
        if ($cfg.appMode) {
            $script:CurrentSceneMode = [string]$cfg.appMode
        }
        if ($migratedPlaintext) {
            $asrInit = if ($asrModelBox.SelectedItem -and $asrModelBox.SelectedItem.Tag) { [string]$asrModelBox.SelectedItem.Tag } else { "large-v3-turbo" }
            $llmInit = if ($modelBox.SelectedItem -and $modelBox.SelectedItem.Tag) { [string]$modelBox.SelectedItem.Tag } else { "qwen2.5:7b" }
            $perfInit = if ($perfModeBox.SelectedItem -and $perfModeBox.SelectedItem.Tag) { [string]$perfModeBox.SelectedItem.Tag } else { "balanced" }
            $cloudInit = if ($cloudModelBox.SelectedItem -and $cloudModelBox.SelectedItem.Tag) { [string]$cloudModelBox.SelectedItem.Tag } else { "gpt-4o-mini" }
            $langInit = if ($null -ne $cfg.lang) { [string]$cfg.lang } else { "ko" }
            Save-AppConfig $apiKeyBox.Password $cloudInit $asrInit $llmInit $perfInit $langInit ([bool]$privacyModeChk.IsChecked)
        }
    } catch {}
}
Update-SceneModeUI

# 載入直播主歷史名單（不分大小寫去重）
$historyFile = Join-Path $workDir "logs\streamer_history.json"
$script:StreamerHistory = [System.Collections.Generic.List[string]]::new()
$seenHistory = [System.Collections.Generic.HashSet[string]]::new([System.StringComparer]::OrdinalIgnoreCase)
if (Test-Path -LiteralPath $historyFile) {
    try {
        $loaded = [System.IO.File]::ReadAllText($historyFile, [System.Text.Encoding]::UTF8) | ConvertFrom-Json
        foreach ($entry in @($loaded)) {
            $val = ([string]$entry).Trim()
            if (-not [string]::IsNullOrWhiteSpace($val) -and $seenHistory.Add($val)) {
                $script:StreamerHistory.Add($val)
            }
        }
    } catch {}
}
foreach ($item in $script:StreamerHistory) {
    [void]$subjectBox.Items.Add($item)
}

# 載入既有懸浮字幕字體、風格與視窗尺寸設定並即時連動
function Sync-OverlayLayoutFromLauncher([Nullable[double]]$fontSize = $null, [string]$sizeTag = "", [Nullable[int]]$bgMode = $null) {
    if ($script:SuppressOverlaySync) { return }
    try {
        $dir = Split-Path -Parent $overlayLayoutFile
        if (-not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Path $dir | Out-Null }
        $obj = @{
            width       = 860
            height      = 175
            trnFontSize = 27
            bgMode      = 0
            showHistory = $false
            showSource  = $true
            updatedBy   = "launcher"
        }
        if (Test-Path -LiteralPath $overlayLayoutFile) {
            try {
                $existing = [System.IO.File]::ReadAllText($overlayLayoutFile, [System.Text.Encoding]::UTF8) | ConvertFrom-Json
                if ($null -ne $existing.width)       { $obj.width       = [int]$existing.width }
                if ($null -ne $existing.height)      { $obj.height      = [int]$existing.height }
                if ($null -ne $existing.left)        { $obj.left        = [int]$existing.left }
                if ($null -ne $existing.top)         { $obj.top         = [int]$existing.top }
                if ($null -ne $existing.trnFontSize) { $obj.trnFontSize = [int]$existing.trnFontSize }
                if ($null -ne $existing.bgMode)      { $obj.bgMode      = [int]$existing.bgMode }
                if ($null -ne $existing.showHistory) { $obj.showHistory = [bool]$existing.showHistory }
                if ($null -ne $existing.showSource)  { $obj.showSource  = [bool]$existing.showSource }
            } catch {}
        }
        if ($null -ne $fontSize) {
            $obj.trnFontSize = [int][Math]::Max(16, [Math]::Min(56, [Math]::Round($fontSize)))
        }
        if ($sizeTag -match '^(\d+)x(\d+)$') {
            $obj.width  = [int]$Matches[1]
            $obj.height = [int]$Matches[2]
        }
        if ($null -ne $bgMode) {
            $obj.bgMode = [int][Math]::Max(0, [Math]::Min(3, $bgMode))
        }
        $json = ConvertTo-Json -InputObject $obj -Depth 2
        [System.IO.File]::WriteAllText($overlayLayoutFile, $json, (New-Object System.Text.UTF8Encoding $false))
    } catch {}
}

if (Test-Path -LiteralPath $overlayLayoutFile) {
    try {
        $script:SuppressOverlaySync = $true
        $ovCfg = [System.IO.File]::ReadAllText($overlayLayoutFile, [System.Text.Encoding]::UTF8) | ConvertFrom-Json
        if ($null -ne $ovCfg.trnFontSize) {
            $fs = [Math]::Max(16, [Math]::Min(56, [int]$ovCfg.trnFontSize))
            $subFontSlider.Value = $fs
            $subFontLabel.Text = "$fs pt"
        }
        if ($null -ne $ovCfg.width -and $null -ne $ovCfg.height) {
            Select-ComboByTag $subSizeBox "$([int]$ovCfg.width)x$([int]$ovCfg.height)"
        }
        if ($null -ne $ovCfg.bgMode) {
            Select-ComboByTag $subBgStyleBox "$([int]$ovCfg.bgMode)"
        }
    } catch {} finally {
        $script:SuppressOverlaySync = $false
    }
}

$subFontSlider.Add_ValueChanged({
    $val = [int][Math]::Round($subFontSlider.Value)
    $subFontLabel.Text = "$val pt"
    Sync-OverlayLayoutFromLauncher -fontSize $val
})

$subFontDownBtn.Add_Click({
    $subFontSlider.Value = [Math]::Max($subFontSlider.Minimum, $subFontSlider.Value - 2)
})

$subFontUpBtn.Add_Click({
    $subFontSlider.Value = [Math]::Min($subFontSlider.Maximum, $subFontSlider.Value + 2)
})

$subSizeBox.Add_SelectionChanged({
    if ($null -ne $subSizeBox.SelectedItem -and $subSizeBox.SelectedItem.Tag) {
        Sync-OverlayLayoutFromLauncher -sizeTag ([string]$subSizeBox.SelectedItem.Tag)
    }
})

$subBgStyleBox.Add_SelectionChanged({
    if ($null -ne $subBgStyleBox.SelectedItem -and $null -ne $subBgStyleBox.SelectedItem.Tag) {
        Sync-OverlayLayoutFromLauncher -bgMode ([int]$subBgStyleBox.SelectedItem.Tag)
    }
})

$mainResizeGrip.Add_DragDelta({
    param($sender, $e)
    $wa = [System.Windows.SystemParameters]::WorkArea
    $window.Width  = [Math]::Max($window.MinWidth,  [Math]::Min($wa.Width - 20,  $window.Width  + $e.HorizontalChange))
    $window.Height = [Math]::Max($window.MinHeight, [Math]::Min($wa.Height - 20, $window.Height + $e.VerticalChange))
})

$window.Add_MouseLeftButtonDown({
    param($sender, $e)
    if ($e.ButtonState -eq [System.Windows.Input.MouseButtonState]::Pressed) {
        $src = $e.OriginalSource
        while ($null -ne $src) {
            if ($src -is [System.Windows.Controls.Primitives.Thumb] -or
                $src -is [System.Windows.Controls.Slider] -or
                $src -is [System.Windows.Controls.Button] -or
                $src -is [System.Windows.Controls.ComboBox] -or
                $src -is [System.Windows.Controls.TextBox] -or
                $src -is [System.Windows.Controls.PasswordBox] -or
                $src -is [System.Windows.Controls.CheckBox] -or
                $src -is [System.Windows.Controls.RadioButton] -or
                $src -is [System.Windows.Controls.Primitives.ScrollBar]) {
                return
            }
            $src = [System.Windows.Media.VisualTreeHelper]::GetParent($src)
        }
        try { $window.DragMove() } catch {}
    }
})

$minBtn.Add_Click({ $window.WindowState = [System.Windows.WindowState]::Minimized })

$clearSubjectBtn.Add_Click({
    $subjectBox.Text = ""
    $subjectBox.SelectedIndex = -1
    $subjectStatusBar.Visibility = [System.Windows.Visibility]::Collapsed
    $subjectBox.Focus()
})

# ---- 直播主／團體專屬詞庫查詢、背景抓取與管理視窗 ----
$script:FetchProc   = $null
$script:FetchTimer  = $null
$script:HealthTimer = $null
$statusMutedBrush   = New-FrozenBrush "#94A3B8"
$statusOkBrush      = New-FrozenBrush "#6EE7B7"
$statusInfoBrush    = New-FrozenBrush "#7DD3FC"
$statusWarnBrush    = New-FrozenBrush "#FDE68A"

function Get-SubjectSlug([string]$subject) {
    $clean = ($subject -replace '[\x00-\x1f<>`"\\]+', ' ').Trim()
    if ($clean.Length -gt 60) { $clean = $clean.Substring(0, 60) }
    $safe = ($clean -replace '[^0-9A-Za-z\u4e00-\u9fff\uac00-\ud7a3\u3040-\u30ff_-]+', '_').Trim('_').ToLowerInvariant()
    $sha = [System.Security.Cryptography.SHA256]::Create()
    $bytes = [System.Text.Encoding]::UTF8.GetBytes($clean.ToLowerInvariant())
    $hash = ([BitConverter]::ToString($sha.ComputeHash($bytes)) -replace '-', '').ToLowerInvariant().Substring(0, 8)
    $sha.Dispose()
    if ([string]::IsNullOrWhiteSpace($safe)) { return "subject_$hash" }
    $prefix = if ($safe.Length -gt 32) { $safe.Substring(0, 32) } else { $safe }
    return "${prefix}_${hash}"
}

function Get-SubjectGlossaryFile([string]$subject) {
    $gdir = Join-Path $workDir "logs\glossaries"
    return Join-Path $gdir ("$(Get-SubjectSlug $subject).json")
}

function Save-StreamerHistory([string]$subjectName) {
    if ([string]::IsNullOrWhiteSpace($subjectName)) { return }
    $cleanName = $subjectName.Trim()
    $updatedList = [System.Collections.Generic.List[string]]::new()
    $seen = [System.Collections.Generic.HashSet[string]]::new([System.StringComparer]::OrdinalIgnoreCase)
    if ($seen.Add($cleanName)) { $updatedList.Add($cleanName) }
    foreach ($oldItem in $script:StreamerHistory) {
        $trimmed = ([string]$oldItem).Trim()
        if (-not [string]::IsNullOrWhiteSpace($trimmed) -and $seen.Add($trimmed) -and $updatedList.Count -lt 15) {
            $updatedList.Add($trimmed)
        }
    }
    $script:StreamerHistory = $updatedList
    $subjectBox.Items.Clear()
    foreach ($item in $script:StreamerHistory) { [void]$subjectBox.Items.Add($item) }
    $subjectBox.Text = $cleanName
    $logDir = Split-Path -Parent $historyFile
    if (-not (Test-Path -LiteralPath $logDir)) { New-Item -ItemType Directory -Path $logDir | Out-Null }
    $jsonOut = ConvertTo-Json -InputObject @($updatedList) -Depth 2
    [System.IO.File]::WriteAllText($historyFile, $jsonOut, (New-Object System.Text.UTF8Encoding $false))
    Set-PrivateFileAcl $historyFile
}

function Update-SubjectGlossaryPreview([string]$subjectName) {
    $clean = ($subjectName -replace '[\x00-\x1f<>`"\\]+', ' ').Trim()
    if ([string]::IsNullOrWhiteSpace($clean)) {
        $subjectStatusBar.Visibility = [System.Windows.Visibility]::Collapsed
        return
    }
    $gpath = Get-SubjectGlossaryFile $clean
    if (-not (Test-Path -LiteralPath $gpath)) {
        $subjectStatusText.Text = "💡 尚未建立「$clean」詞庫：按右側「🌐 抓取關鍵字」立即預抓，或啟動翻譯時自動抓取。"
        $subjectStatusText.Foreground = $statusMutedBrush
        $subjectStatusBar.Visibility = [System.Windows.Visibility]::Visible
        return
    }
    try {
        $g = [System.IO.File]::ReadAllText($gpath, [System.Text.Encoding]::UTF8) | ConvertFrom-Json
        $props = @($g.terms.PSObject.Properties)
        $cnt = $props.Count
        $preview = ($props | Select-Object -First 6 | ForEach-Object { "$($_.Name)→$($_.Value)" }) -join " · "
        $sumNote = if ($g.summary) { "`n📖 $($g.summary)" } else { "" }
        $subjectStatusText.Text = "✨ 已就緒「$clean」專屬詞庫（$cnt 組）：$preview$sumNote"
        $subjectStatusText.Foreground = $statusOkBrush
        $subjectStatusBar.Visibility = [System.Windows.Visibility]::Visible
    } catch {
        $subjectStatusBar.Visibility = [System.Windows.Visibility]::Collapsed
    }
}

$subjectBox.Add_SelectionChanged({
    if ($null -ne $subjectBox.SelectedItem) {
        Update-SubjectGlossaryPreview ([string]$subjectBox.SelectedItem)
    }
})

$subjectBox.Add_LostFocus({
    Update-SubjectGlossaryPreview $subjectBox.Text
})

function Start-GlossaryFetch([switch]$ForceRefresh) {
    $subj = ($subjectBox.Text -replace '[\x00-\x1f<>`"\\]+', ' ').Trim()
    if ([string]::IsNullOrWhiteSpace($subj)) {
        [System.Windows.MessageBox]::Show("請先在「直播主 / 團體」輸入框填入名稱（例如 NMIXX、吳海媛、星街彗星）。", "抓取關鍵字", "OK", "Information") | Out-Null
        $subjectBox.Focus()
        return
    }
    if ($subj.Length -gt 60) { $subj = $subj.Substring(0, 60) }
    if ($null -ne $script:FetchProc -and -not $script:FetchProc.HasExited) { return }

    Save-StreamerHistory $subj

    $selectedLang = ""
    foreach ($opt in @($optKo, $optJa, $optEn, $optAuto)) {
        if ($opt.IsChecked -eq $true) { $selectedLang = [string]$opt.Tag; break }
    }
    $llmSel = $modelBox.SelectedItem
    $llmVal = if ($llmSel -and $llmSel.Tag) { [string]$llmSel.Tag } else { "qwen2.5:7b" }

    $fetchGlossaryBtn.IsEnabled = $false
    $fetchGlossaryBtn.Content = "⏳ 抓取中..."
    $subjectStatusText.Text = "🌐 正在並行搜尋 Wikipedia / Wikidata / 網頁並由 Ollama ($llmVal) 萃取「$subj」關鍵字..."
    $subjectStatusText.Foreground = $statusInfoBrush
    $subjectStatusBar.Visibility = [System.Windows.Visibility]::Visible

    $pyExe = Join-Path $workDir ".venv\Scripts\python.exe"
    $gScript = Join-Path $workDir "python-pipeline\subject_glossary.py"
    $logDir = Join-Path $workDir "logs"
    if (-not (Test-Path -LiteralPath $logDir)) { New-Item -ItemType Directory -Path $logDir | Out-Null }

    $argsList = @(
        "-u", "-X", "utf8", (Format-WinArg $gScript),
        "--subject", (Format-WinArg $subj),
        "--lang", (Format-WinArg $selectedLang),
        "--llm", (Format-WinArg $llmVal),
        "--json-out"
    )
    if ($ForceRefresh) { $argsList += "--refresh" }

    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $pyExe
    $psi.Arguments = ($argsList -join " ")
    $psi.WorkingDirectory = $workDir
    $psi.UseShellExecute = $false
    $psi.CreateNoWindow = $true
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $psi.StandardOutputEncoding = [System.Text.Encoding]::UTF8
    $psi.StandardErrorEncoding = [System.Text.Encoding]::UTF8
    $psi.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8"
    $psi.EnvironmentVariables["PYTHONUTF8"] = "1"

    $proc = New-Object System.Diagnostics.Process
    $proc.StartInfo = $psi
    [void]$proc.Start()
    $script:FetchProc = $proc
    $script:FetchOutTask = $proc.StandardOutput.ReadToEndAsync()
    $script:FetchErrTask = $proc.StandardError.ReadToEndAsync()
    $script:FetchSubject = $subj

    if ($null -eq $script:FetchTimer) {
        $script:FetchTimer = New-Object System.Windows.Threading.DispatcherTimer
        $script:FetchTimer.Interval = [TimeSpan]::FromMilliseconds(220)
        $script:FetchTimer.Add_Tick({
            if ($null -eq $script:FetchProc -or -not $script:FetchProc.HasExited) { return }
            $script:FetchTimer.Stop()
            $exitCode = $script:FetchProc.ExitCode
            $outTxt = try { $script:FetchOutTask.GetAwaiter().GetResult() } catch { "" }
            $errTxt = try { $script:FetchErrTask.GetAwaiter().GetResult() } catch { "" }
            $script:FetchProc.Dispose()
            $script:FetchProc = $null
            $fetchGlossaryBtn.IsEnabled = $true
            $fetchGlossaryBtn.Content = "🌐 抓取關鍵字"

            if ($exitCode -eq 0 -and -not [string]::IsNullOrWhiteSpace($outTxt)) {
                try {
                    $res = $outTxt | ConvertFrom-Json
                    $cnt = if ($res.terms) { @($res.terms.PSObject.Properties).Count } else { 0 }
                    if ($cnt -gt 0) {
                        Update-SubjectGlossaryPreview $script:FetchSubject
                        return
                    }
                } catch {}
            }
            $msg = if (-not [string]::IsNullOrWhiteSpace($errTxt)) { ($errTxt.Trim() -split "`r?`n")[0] } else { "查無公開資料或網路／Ollama 連線失敗" }
            $subjectStatusText.Text = "⚠ 無法取得「$($script:FetchSubject)」詞庫：$msg"
            $subjectStatusText.Foreground = $statusWarnBrush
            $subjectStatusBar.Visibility = [System.Windows.Visibility]::Visible
        })
    }
    $script:FetchTimer.Start()
}

$fetchGlossaryBtn.Add_Click({
    Start-GlossaryFetch -ForceRefresh
})

function Show-SubjectGlossaryDialog {
    $subj = ($subjectBox.Text -replace '[\x00-\x1f<>`"\\]+', ' ').Trim()
    if ([string]::IsNullOrWhiteSpace($subj)) {
        [System.Windows.MessageBox]::Show("請先輸入或選擇一個直播主／團體名稱，再檢視其專屬詞庫。", "專屬關鍵字詞庫", "OK", "Information") | Out-Null
        return
    }
    $gpath = Get-SubjectGlossaryFile $subj
    $termsMap = [ordered]@{}
    $summaryStr = ""
    $updatedAt = "尚未抓取"
    if (Test-Path -LiteralPath $gpath) {
        try {
            $g = [System.IO.File]::ReadAllText($gpath, [System.Text.Encoding]::UTF8) | ConvertFrom-Json
            $summaryStr = [string]$g.summary
            if ($g.updatedAt) { $updatedAt = [string]$g.updatedAt }
            foreach ($p in $g.terms.PSObject.Properties) {
                $termsMap[[string]$p.Name] = [string]$p.Value
            }
        } catch {}
    }

    [xml]$dlgXaml = @"
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
        xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
        Title="專屬翻譯關鍵字詞庫"
        Width="540" Height="480"
        WindowStartupLocation="CenterOwner"
        Background="#101529"
        ResizeMode="CanResize">
    <Grid Margin="18">
        <Grid.RowDefinitions>
            <RowDefinition Height="Auto"/>
            <RowDefinition Height="Auto"/>
            <RowDefinition Height="*"/>
            <RowDefinition Height="Auto"/>
            <RowDefinition Height="Auto"/>
        </Grid.RowDefinitions>

        <StackPanel Grid.Row="0" Margin="0,0,0,10">
            <TextBlock x:Name="DlgTitle" Foreground="#F8FAFC" FontFamily="Microsoft JhengHei UI" FontSize="16" FontWeight="Bold"/>
            <TextBlock x:Name="DlgSub" Foreground="#94A7C4" FontFamily="Microsoft JhengHei UI" FontSize="11.5" TextWrapping="Wrap" Margin="0,3,0,0"/>
        </StackPanel>

        <Grid Grid.Row="1" Margin="0,0,0,8">
            <Grid.ColumnDefinitions>
                <ColumnDefinition Width="*"/>
                <ColumnDefinition Width="8"/>
                <ColumnDefinition Width="*"/>
                <ColumnDefinition Width="8"/>
                <ColumnDefinition Width="Auto"/>
            </Grid.ColumnDefinitions>
            <TextBox x:Name="NewKeyBox" Grid.Column="0" Height="28" Padding="6,4" Background="#161D32" Foreground="#F8FAFC" BorderBrush="#36466B" FontFamily="Microsoft JhengHei UI" FontSize="12" ToolTip="輸入原文關鍵字（如 오해원、엔써）"/>
            <TextBox x:Name="NewValBox" Grid.Column="2" Height="28" Padding="6,4" Background="#161D32" Foreground="#F8FAFC" BorderBrush="#36466B" FontFamily="Microsoft JhengHei UI" FontSize="12" ToolTip="輸入台灣繁體中文譯名（如 吳海媛、NSWER）"/>
            <Button x:Name="AddTermBtn" Grid.Column="4" Content="＋ 新增 / 更新" Padding="10,4" Background="#0284C7" Foreground="#FFFFFF" BorderThickness="0" FontFamily="Microsoft JhengHei UI" FontSize="11.5" FontWeight="Bold" Cursor="Hand"/>
        </Grid>

        <ListBox x:Name="TermList" Grid.Row="2" Background="#141B30" Foreground="#E2E8F0" BorderBrush="#2D3B5B" FontFamily="Microsoft JhengHei UI" FontSize="12.5" Padding="4"/>

        <TextBlock Grid.Row="3" Text="上方左側填原文（韓/日/英）、右側填繁中譯名；Whisper 辨識與 Ollama 翻譯都會自動套用此詞庫。" Foreground="#94A3B8" FontFamily="Microsoft JhengHei UI" FontSize="10.5" Margin="0,8,0,10"/>

        <Grid Grid.Row="4">
            <Button x:Name="DelTermBtn" Content="🗑 刪除選取" HorizontalAlignment="Left" Padding="11,6" Background="#3B1D2A" Foreground="#FCA5A5" BorderBrush="#7F1D1D" BorderThickness="1" FontFamily="Microsoft JhengHei UI" FontSize="11.5" Cursor="Hand"/>
            <StackPanel Orientation="Horizontal" HorizontalAlignment="Right">
                <Button x:Name="SaveTermsBtn" Content="💾 儲存並關閉" Padding="14,6" Margin="0,0,8,0" Background="#059669" Foreground="#FFFFFF" BorderThickness="0" FontFamily="Microsoft JhengHei UI" FontSize="12" FontWeight="Bold" Cursor="Hand"/>
                <Button x:Name="CancelDlgBtn" Content="關閉" Padding="12,6" Background="#222D47" Foreground="#CBD5E1" BorderBrush="#37486B" BorderThickness="1" FontFamily="Microsoft JhengHei UI" FontSize="12" Cursor="Hand"/>
            </StackPanel>
        </Grid>
    </Grid>
</Window>
"@
    $dlg = [Windows.Markup.XamlReader]::Load((New-Object System.Xml.XmlNodeReader $dlgXaml))
    $dlg.Owner = $window
    $dlgTitle     = $dlg.FindName("DlgTitle")
    $dlgSub       = $dlg.FindName("DlgSub")
    $newKeyBox    = $dlg.FindName("NewKeyBox")
    $newValBox    = $dlg.FindName("NewValBox")
    $addTermBtn   = $dlg.FindName("AddTermBtn")
    $termList     = $dlg.FindName("TermList")
    $delTermBtn   = $dlg.FindName("DelTermBtn")
    $saveTermsBtn = $dlg.FindName("SaveTermsBtn")
    $cancelDlgBtn = $dlg.FindName("CancelDlgBtn")

    $dlgTitle.Text = "✨ 「$subj」專屬翻譯關鍵字（共 $($termsMap.Count) 組）"
    $dlgSub.Text = if ($summaryStr) { "$summaryStr  ·  更新於 $updatedAt" } else { "更新時間：$updatedAt（可點主畫面「🌐 抓取關鍵字」由網路＋Ollama 自動產生）" }

    $refreshList = {
        $termList.Items.Clear()
        foreach ($k in $termsMap.Keys) {
            [void]$termList.Items.Add("$k  →  $($termsMap[$k])")
        }
        $dlgTitle.Text = "✨ 「$subj」專屬翻譯關鍵字（共 $($termsMap.Count) 組）"
    }
    & $refreshList

    $addTermBtn.Add_Click({
        $k = ($newKeyBox.Text -replace '[\x00-\x1f<>`"\\]+', ' ').Trim()
        $v = ($newValBox.Text -replace '[\x00-\x1f<>`"\\]+', ' ').Trim()
        if ([string]::IsNullOrWhiteSpace($k) -or [string]::IsNullOrWhiteSpace($v)) { return }
        $existingKey = $null
        foreach ($ek in @($termsMap.Keys)) {
            if ([string]::Equals([string]$ek, $k, [System.StringComparison]::OrdinalIgnoreCase)) {
                $existingKey = [string]$ek
                break
            }
        }
        if ($null -ne $existingKey -and $existingKey -ne $k) { $termsMap.Remove($existingKey) }
        $termsMap[$k] = $v
        $newKeyBox.Text = ""
        $newValBox.Text = ""
        & $refreshList
    })

    $delTermBtn.Add_Click({
        if ($termList.SelectedIndex -lt 0) { return }
        $selText = [string]$termList.SelectedItem
        $k = ($selText -split "  →  ", 2)[0]
        if ($termsMap.Contains($k)) { $termsMap.Remove($k) }
        & $refreshList
    })

    $saveTermsBtn.Add_Click({
        $gdir = Split-Path -Parent $gpath
        if (-not (Test-Path -LiteralPath $gdir)) { New-Item -ItemType Directory -Path $gdir | Out-Null }
        $curLang = "auto"
        foreach ($opt in @($optKo, $optJa, $optEn, $optAuto)) {
            if ($opt.IsChecked -eq $true -and -not [string]::IsNullOrWhiteSpace([string]$opt.Tag)) {
                $curLang = [string]$opt.Tag
                break
            }
        }
        $outObj = @{
            subject   = $subj
            lang      = $curLang
            updatedAt = (Get-Date -Format "yyyy-MM-dd HH:mm:ss")
            sources   = @("manual/cached")
            summary   = $summaryStr
            terms     = $termsMap
        }
        [System.IO.File]::WriteAllText($gpath, (ConvertTo-Json $outObj -Depth 3), (New-Object System.Text.UTF8Encoding $false))
        Set-PrivateFileAcl $gpath
        Update-SubjectGlossaryPreview $subj
        $dlg.Close()
    })

    $cancelDlgBtn.Add_Click({ $dlg.Close() })
    $null = $dlg.ShowDialog()
}

$viewGlossaryBtn.Add_Click({
    Show-SubjectGlossaryDialog
})

$testKeyBtn.Add_Click({
    $k = $apiKeyBox.Password.Trim()
    if ([string]::IsNullOrWhiteSpace($k)) {
        [System.Windows.MessageBox]::Show("請先貼上 Google AI Studio Gemini API Key（AIza... 開頭）。`n免費申請網址：https://aistudio.google.com/apikey", "測試連線", "OK", "Information") | Out-Null
        return
    }
    $cloudSel = $cloudModelBox.SelectedItem
    $cloudModelVal = if ($cloudSel -and $cloudSel.Tag) { [string]$cloudSel.Tag } else { "gemini-4-hydrogen" }
    $testKeyBtn.IsEnabled = $false
    $testKeyBtn.Content = "⏳ 測試中"
    try {
        $pyExe = Join-Path $workDir ".venv\Scripts\python.exe"
        $gAudio = Join-Path $workDir "python-pipeline\gemini_audio.py"
        $psi = New-Object System.Diagnostics.ProcessStartInfo
        $psi.FileName = $pyExe
        $psi.Arguments = "-u -X utf8 $(Format-WinArg $gAudio) --test-key --model $(Format-WinArg $cloudModelVal)"
        $psi.WorkingDirectory = $workDir
        $psi.UseShellExecute = $false
        $psi.CreateNoWindow = $true
        $psi.RedirectStandardOutput = $true
        $psi.RedirectStandardError = $true
        $psi.StandardOutputEncoding = [System.Text.Encoding]::UTF8
        $psi.StandardErrorEncoding = [System.Text.Encoding]::UTF8
        $psi.EnvironmentVariables["PYTHONUTF8"] = "1"
        $psi.EnvironmentVariables["ONLINE_AI_API_KEY"] = $k
        $p = [System.Diagnostics.Process]::Start($psi)
        $outTxt = $p.StandardOutput.ReadToEnd()
        $errTxt = $p.StandardError.ReadToEnd()
        $p.WaitForExit(15000) | Out-Null
        if (-not $p.HasExited) { try { $p.Kill() } catch {} }
        $msg = "連線測試未回傳結果：$errTxt"
        $icon = "Warning"
        if (-not [string]::IsNullOrWhiteSpace($outTxt)) {
            try {
                $res = $outTxt.Trim() | ConvertFrom-Json
                $msg = [string]$res.message
                if ($res.ok) { $icon = "Information" }
            } catch { $msg = $outTxt.Trim() }
        }
        [System.Windows.MessageBox]::Show($msg, "Gemini 原生音訊連線測試", "OK", $icon) | Out-Null
    } catch {
        [System.Windows.MessageBox]::Show("測試執行失敗：$($_.Exception.Message)", "連線測試", "OK", "Error") | Out-Null
    } finally {
        $testKeyBtn.IsEnabled = $true
        $testKeyBtn.Content = "🔑 測試"
    }
})

$clearKeyBtn.Add_Click({
    $apiKeyBox.Password = ""
    $asrVal = if ($asrModelBox.SelectedItem -and $asrModelBox.SelectedItem.Tag) { [string]$asrModelBox.SelectedItem.Tag } else { "large-v3-turbo" }
    $llmVal = if ($modelBox.SelectedItem -and $modelBox.SelectedItem.Tag) { [string]$modelBox.SelectedItem.Tag } else { "qwen2.5:7b" }
    $perfVal = if ($perfModeBox.SelectedItem -and $perfModeBox.SelectedItem.Tag) { [string]$perfModeBox.SelectedItem.Tag } else { "balanced" }
    $cloudVal = if ($cloudModelBox.SelectedItem -and $cloudModelBox.SelectedItem.Tag) { [string]$cloudModelBox.SelectedItem.Tag } else { "gpt-4o-mini" }
    $langVal = "ko"
    foreach ($opt in @($optKo, $optJa, $optEn, $optAuto)) { if ($opt.IsChecked -eq $true) { $langVal = [string]$opt.Tag; break } }
    Save-AppConfig "" $cloudVal $asrVal $llmVal $perfVal $langVal ([bool]$privacyModeChk.IsChecked)
})

function Stop-TranslationEngine {
    if ($null -ne $script:HealthTimer) {
        try { $script:HealthTimer.Stop() } catch {}
    }
    if ($null -ne $script:MediaStateTimer) {
        try { $script:MediaStateTimer.Stop() } catch {}
    }
    foreach ($sub in $script:EventSubs) {
        try { Unregister-Event -SubscriptionId $sub.Id -ErrorAction SilentlyContinue } catch {}
    }
    $script:EventSubs = @()

    if ($null -ne $script:PythonProc) {
        try {
            if (-not $script:PythonProc.HasExited) { $script:PythonProc.Kill() }
        } catch {}
        $script:PythonProc = $null
    }
    if ($null -ne $script:OverlayProc) {
        try {
            if (-not $script:OverlayProc.HasExited) { $script:OverlayProc.Kill() }
        } catch {}
        $script:OverlayProc = $null
    }
    # 停止時清除暫存字幕檔，避免最後辨識內容殘留於磁碟
    $liveSubFile = Join-Path $workDir "windows-client\live-sub.json"
    Remove-Item -LiteralPath $liveSubFile -Force -ErrorAction SilentlyContinue

    $toggleBtn.Background = $ctaStartBrush
    $statusBadge.Background = $badgeIdleBg
    $statusBadge.BorderBrush = $badgeIdleBorder
    $statusDot.Background = $badgeIdleDot
    $statusDot.BeginAnimation([System.Windows.UIElement]::OpacityProperty, $null)
    $statusDot.Opacity = 1.0
    $statusBadgeText.Text = "待機中"
    $statusBadgeText.Foreground = $badgeIdleText
    $mediaProgressText.Text = "⏳ 待機中 · 啟動後自動顯示曲目進度與翻譯狀態"
    Update-SceneModeUI
}

function Stop-GlossaryFetchProcess {
    if ($null -ne $script:FetchTimer) {
        try { $script:FetchTimer.Stop() } catch {}
    }
    if ($null -ne $script:FetchProc) {
        try {
            if (-not $script:FetchProc.HasExited) { $script:FetchProc.Kill() }
            $script:FetchProc.Dispose()
        } catch {}
        $script:FetchProc = $null
    }
}

function Start-TranslationEngine {
    Stop-TranslationEngine

    $logDir = Join-Path $workDir "logs"
    if (-not (Test-Path -LiteralPath $logDir)) { New-Item -ItemType Directory -Path $logDir | Out-Null }

    $selectedLang = ""
    foreach ($opt in @($optKo, $optJa, $optEn, $optAuto)) {
        if ($opt.IsChecked -eq $true) {
            $selectedLang = [string]$opt.Tag
            break
        }
    }

    $asrSel = $asrModelBox.SelectedItem
    $asrModelVal = if ($asrSel -and $asrSel.Tag) { [string]$asrSel.Tag } else { "large-v3-turbo" }

    $selectedItem = $modelBox.SelectedItem
    $llmModel = if ($selectedItem -and $selectedItem.Tag) { [string]$selectedItem.Tag } else { "qwen2.5:7b" }

    $perfSel = $perfModeBox.SelectedItem
    $perfModeVal = if ($perfSel -and $perfSel.Tag) { [string]$perfSel.Tag } else { "balanced" }

    $subjectName = ($subjectBox.Text -replace '[\x00-\x1f<>`"\\]+', ' ').Trim()
    if ($subjectName.Length -gt 60) { $subjectName = $subjectName.Substring(0, 60) }

    $sceneMode = Get-CurrentSceneMode
    $mediaRaw = ($mediaInputBox.Text -replace '[\x00-\x1f<>`"\\]+', ' ').Trim()
    if ($sceneMode -eq "video" -and [string]::IsNullOrWhiteSpace($mediaRaw)) {
        [System.Windows.MessageBox]::Show("請先在上方貼上 YouTube 影片網址，系統才能抓取官方字幕並翻譯成繁體中文！", "看影片模式", "OK", "Information") | Out-Null
        $mediaInputBox.Focus()
        return
    }

    # 更新直播主歷史紀錄
    Save-StreamerHistory $subjectName

    # 1. 無黑框啟動桌面置頂字幕視窗 (overlay.ps1)
    $ovPath = Join-Path $workDir "windows-client\overlay.ps1"
    $script:OverlayProc = Start-Process -FilePath "powershell.exe" -ArgumentList "-STA -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$ovPath`"" -WorkingDirectory $workDir -PassThru

    # 2. 無黑框背景啟動對應 Python 管線，金鑰僅經由子程序環境變數傳遞（絕不出現於命令列）
    $pyExe = Join-Path $workDir ".venv\Scripts\python.exe"
    $apiKeyVal = $apiKeyBox.Password.Trim()
    $cloudSel = $cloudModelBox.SelectedItem
    $cloudModelVal = if ($cloudSel -and $cloudSel.Tag) { [string]$cloudSel.Tag } else { "gemini-3.5-flash-lite" }
    $privacyVal = [bool]$privacyModeChk.IsChecked

    Save-AppConfig $apiKeyVal $cloudModelVal $asrModelVal $llmModel $perfModeVal $selectedLang $privacyVal $sceneMode

    if ($sceneMode -eq "live") {
        $pyScript = Join-Path $workDir "python-pipeline\live_translator.py"
        $pyArgsList = @(
            "-u", "-X", "utf8", (Format-WinArg $pyScript),
            "--asr-model", (Format-WinArg $asrModelVal),
            "--llm", (Format-WinArg $llmModel),
            "--cloud-model", (Format-WinArg $cloudModelVal)
        )
        if ($perfModeVal -eq "turbo") {
            $pyArgsList += @("--asr-beam", "1", "--interim-interval", "0", "--no-refine")
        } elseif ($perfModeVal -eq "accurate") {
            $pyArgsList += @("--asr-beam", "3", "--interim-interval", "0.6")
        } else {
            $pyArgsList += @("--asr-beam", "2", "--interim-interval", "0.5")
        }
        if ($privacyVal) { $pyArgsList += "--no-save-transcript" }
        if (-not [string]::IsNullOrWhiteSpace($selectedLang)) { $pyArgsList += @("--lang", (Format-WinArg $selectedLang)) }
        if (-not [string]::IsNullOrWhiteSpace($subjectName)) { $pyArgsList += @("--subject", (Format-WinArg $subjectName)) }
    } else {
        $pyScript = Join-Path $workDir "python-pipeline\media_sync_translator.py"
        $pyArgsList = @(
            "-u", "-X", "utf8", (Format-WinArg $pyScript),
            "--mode", $sceneMode,
            "--llm", (Format-WinArg $llmModel),
            "--cloud-model", (Format-WinArg $cloudModelVal)
        )
        if (-not [string]::IsNullOrWhiteSpace($mediaRaw)) {
            if ($mediaRaw -match '^https?://') {
                $pyArgsList += @("--url", (Format-WinArg $mediaRaw))
            } else {
                $pyArgsList += @("--query", (Format-WinArg $mediaRaw))
            }
        }
        if (-not [bool]$autoSmtcChk.IsChecked) { $pyArgsList += "--no-smtc" }
        if ($privacyVal) { $pyArgsList += "--no-save-transcript" }
        if (-not [string]::IsNullOrWhiteSpace($selectedLang)) { $pyArgsList += @("--lang", (Format-WinArg $selectedLang)) }
        if (-not [string]::IsNullOrWhiteSpace($subjectName)) { $pyArgsList += @("--subject", (Format-WinArg $subjectName)) }
    }

    [System.IO.File]::WriteAllText($script:RuntimeLog, "=== 啟動時間: $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') | 場景: $sceneMode | 模式: $perfModeVal | 隱私無痕: $privacyVal ===`r`n", (New-Object System.Text.UTF8Encoding $false))
    Set-PrivateFileAcl $script:RuntimeLog

    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $pyExe
    $psi.Arguments = ($pyArgsList -join " ")
    $psi.WorkingDirectory = $workDir
    $psi.UseShellExecute = $false
    $psi.CreateNoWindow = $true
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $psi.StandardOutputEncoding = [System.Text.Encoding]::UTF8
    $psi.StandardErrorEncoding = [System.Text.Encoding]::UTF8
    $psi.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8"
    $psi.EnvironmentVariables["PYTHONUTF8"] = "1"
    if (-not [string]::IsNullOrWhiteSpace($apiKeyVal)) {
        $psi.EnvironmentVariables["ONLINE_AI_API_KEY"] = $apiKeyVal
    } elseif ($psi.EnvironmentVariables.ContainsKey("ONLINE_AI_API_KEY")) {
        $psi.EnvironmentVariables.Remove("ONLINE_AI_API_KEY")
    }

    $proc = New-Object System.Diagnostics.Process
    $proc.StartInfo = $psi
    $proc.EnableRaisingEvents = $true

    $appendBlock = {
        $data = $EventArgs.Data
        $targetLog = $Event.MessageData
        if (-not [string]::IsNullOrEmpty($data) -and -not [string]::IsNullOrEmpty($targetLog)) {
            try {
                [System.IO.File]::AppendAllText($targetLog, $data + "`r`n", (New-Object System.Text.UTF8Encoding $false))
            } catch {}
        }
    }

    $subOut = Register-ObjectEvent -InputObject $proc -EventName "OutputDataReceived" -MessageData $script:RuntimeLog -Action $appendBlock
    $subErr = Register-ObjectEvent -InputObject $proc -EventName "ErrorDataReceived" -MessageData $script:RuntimeLog -Action $appendBlock
    $script:EventSubs = @($subOut, $subErr)

    [void]$proc.Start()
    $proc.BeginOutputReadLine()
    $proc.BeginErrorReadLine()
    $script:PythonProc = $proc

    $toggleBtn.Content = "⏹ 停止翻譯"
    $toggleBtn.Background = $ctaStopBrush
    $statusBadge.Background = $badgeRunBg
    $statusBadge.BorderBrush = $badgeRunBorder
    $statusDot.Background = $badgeRunDot
    $statusDot.BeginAnimation([System.Windows.UIElement]::OpacityProperty, $pulseAnim)
    $statusBadgeText.Text = if ($sceneMode -eq "music") { "🎵 歌詞跟隨中" } elseif ($sceneMode -eq "video") { "🎬 影片字幕同步" } else { "LIVE 運行中" }
    $statusBadgeText.Foreground = $badgeRunText

    if ($sceneMode -ne "live") {
        if ($null -eq $script:MediaStateTimer) {
            $script:MediaStateTimer = New-Object System.Windows.Threading.DispatcherTimer
            $script:MediaStateTimer.Interval = [TimeSpan]::FromMilliseconds(500)
            $script:MediaStateTimer.Add_Tick({
                if (-not (Test-Path -LiteralPath $script:MediaStateFile)) { return }
                try {
                    $ms = [System.IO.File]::ReadAllText($script:MediaStateFile, [System.Text.Encoding]::UTF8) | ConvertFrom-Json
                    $posM = [math]::Floor([double]$ms.positionSec / 60)
                    $posS = [int]([double]$ms.positionSec % 60)
                    $durM = [math]::Floor([double]$ms.durationSec / 60)
                    $durS = [int]([double]$ms.durationSec % 60)
                    $playIcon = if ($ms.playing) { "▶" } else { "⏸" }
                    $offStr = if ([math]::Abs([double]$ms.offsetSec) -ge 0.05) { " · 偏移 $("{0:+0.0;-0.0}" -f [double]$ms.offsetSec)s" } else { "" }
                    $tName = if ($ms.title) { [string]$ms.title } else { "等待偵測曲目..." }
                    $mediaProgressText.Text = "$playIcon $("{0:00}:{1:00}" -f $posM, $posS)/$("{0:00}:{1:00}" -f $durM, $durS) · $tName [$($ms.sourceLabel) · 譯 $($ms.translatedCount)/$($ms.totalCount)]$offStr"
                } catch {}
            })
        }
        $script:MediaStateTimer.Start()
    }

    # 監控背景管線健康狀態：若 Python 異常退出，自動還原按鈕並提示最後錯誤訊息方便除錯
    if ($null -eq $script:HealthTimer) {
        $script:HealthTimer = New-Object System.Windows.Threading.DispatcherTimer
        $script:HealthTimer.Interval = [TimeSpan]::FromMilliseconds(1000)
        $script:HealthTimer.Add_Tick({
            if ($null -ne $script:PythonProc -and $script:PythonProc.HasExited) {
                $exitCode = 0
                try { $exitCode = $script:PythonProc.ExitCode } catch {}
                Stop-TranslationEngine
                if ($exitCode -ne 0) {
                    $tailMsg = "背景翻譯管線異常結束（代碼 $exitCode）。"
                    if (Test-Path -LiteralPath $script:RuntimeLog) {
                        try {
                            $lines = [System.IO.File]::ReadAllLines($script:RuntimeLog, [System.Text.Encoding]::UTF8)
                            $nonEmpty = @($lines | Where-Object { -not [string]::IsNullOrWhiteSpace($_) })
                            if ($nonEmpty.Count -gt 0) {
                                $lastLines = $nonEmpty | Select-Object -Last 6
                                $tailMsg = ($lastLines -join "`n")
                            }
                        } catch {}
                    }
                    [System.Windows.MessageBox]::Show(
                        "翻譯引擎已停止（代碼 $exitCode）：`n`n$tailMsg",
                        "執行異常提示",
                        "OK",
                        "Warning"
                    ) | Out-Null
                }
            }
        })
    }
    $script:HealthTimer.Start()
}

$toggleBtn.Add_Click({
    if ($null -ne $script:PythonProc -and -not $script:PythonProc.HasExited) {
        Stop-TranslationEngine
    } else {
        Start-TranslationEngine
    }
})

foreach ($opt in @($optKo, $optJa, $optEn, $optAuto)) {
    $opt.Add_MouseDoubleClick({ Start-TranslationEngine })
}

$logsBtn.Add_Click({
    $logDir = Join-Path $workDir "logs"
    if (-not (Test-Path -LiteralPath $logDir)) { New-Item -ItemType Directory -Path $logDir | Out-Null }
    Start-Process "explorer.exe" -ArgumentList $logDir
})

$glossaryBtn.Add_Click({
    $pyFile = Join-Path $workDir "python-pipeline\live_translator.py"
    if (-not (Test-Path -LiteralPath $pyFile)) { return }
    $lineNum = 1
    $lines = [System.IO.File]::ReadAllLines($pyFile, [System.Text.Encoding]::UTF8)
    for ($i = 0; $i -lt $lines.Count; $i++) {
        if ($lines[$i] -match "^CUSTOM_GLOSSARY\s*=") { $lineNum = $i + 1; break }
    }
    $codeCmd = Get-Command "code" -ErrorAction SilentlyContinue
    if ($codeCmd) {
        Start-Process -FilePath $codeCmd.Source -ArgumentList @("-g", "`"${pyFile}:${lineNum}`"") -WindowStyle Hidden
    } else {
        Start-Process -FilePath "notepad.exe" -ArgumentList "`"$pyFile`""
    }
})

$distillBtn.Add_Click({
    $distillFile = Join-Path $workDir "logs\gemini_distill_pairs.jsonl"
    $count = 0
    if (Test-Path -LiteralPath $distillFile) {
        try {
            $lines = [System.IO.File]::ReadAllLines($distillFile, [System.Text.Encoding]::UTF8)
            foreach ($ln in $lines) {
                if (-not [string]::IsNullOrWhiteSpace($ln)) { $count++ }
            }
        } catch {}
    }
    if ($count -lt 10) {
        [System.Windows.MessageBox]::Show(
            "目前已收集 $count 句線上 Gemini 黃金翻譯語料（logs\gemini_distill_pairs.jsonl）。`n`n請先取消勾選「隱私無痕模式」，用 Gemini 原生聽譯觀看直播累積至少 100~300 句後再啟動蒸餾訓練，本機 Ollama 模型才能明顯變準！",
            "Gemini 蒸餾訓練本機模型",
            "OK",
            "Information"
        ) | Out-Null
        return
    }
    $hint = if ($count -lt 100) {
        "⚠️ 目前僅累積 $count 句（建議累積達 100~300 句效果最佳，約觀看 30~60 分鐘直播）。`n本次將自動混入 600 句口語保底語料並將 Gemini 語料加權 2 倍。"
    } else {
        "✨ 語料數量充足（共 $count 句 Gemini 黃金翻譯）！將以 QLoRA 蒸餾訓練並更新本機 Ollama 模型 qwen2.5-sub-tw:3b。"
    }
    $confirm = [System.Windows.MessageBox]::Show(
        "$hint`n`n訓練流程會先停止目前即時翻譯以釋放 GPU 顯存，完成後將自動匯入 Ollama 並自動清理所有訓練暫存與快取空間。`n`n是否立即開始訓練？",
        "啟動 Gemini → 本機 Ollama 蒸餾訓練",
        "YesNo",
        "Question"
    )
    if ($confirm -ne "Yes") { return }

    Stop-TranslationEngine
    $pyExe = Join-Path $workDir ".venv\Scripts\python.exe"
    $trainScript = Join-Path $workDir "training\train_qwen_sub.py"
    $forceFlag = if ($count -lt 100) { " --force" } else { "" }
    $cmd = "Set-Location '$workDir'; & '$pyExe' -u '$trainScript' --from-gemini-logs --mix-hf 600 --epochs 1.5 --auto-clean$forceFlag"
    Start-Process "powershell.exe" -ArgumentList "-NoExit -ExecutionPolicy Bypass -Command `"$cmd`"" -WorkingDirectory $workDir
})

$runtimeLogBtn.Add_Click({
    if (-not (Test-Path -LiteralPath $script:RuntimeLog)) {
        [System.Windows.MessageBox]::Show("尚未啟動翻譯，目前沒有運行日誌。", "運行日誌", "OK", "Information") | Out-Null
        return
    }
    Start-Process "powershell.exe" -ArgumentList "-NoExit -Command `"Get-Content -LiteralPath '$($script:RuntimeLog)' -Encoding UTF8 -Tail 40 -Wait`""
})

$clearLogsBtn.Add_Click({
    $logDir = Join-Path $workDir "logs"
    if (-not (Test-Path -LiteralPath $logDir)) { return }
    $txtFiles = @(Get-ChildItem -LiteralPath $logDir -Filter "*.txt" -File -ErrorAction SilentlyContinue)
    if ($txtFiles.Count -eq 0) {
        [System.Windows.MessageBox]::Show("目前沒有任何逐字稿文字檔需要刪除。", "清空逐字稿", "OK", "Information") | Out-Null
        return
    }
    $confirm = [System.Windows.MessageBox]::Show(
        "確定要永久刪除 logs 資料夾內的 $($txtFiles.Count) 個直播逐字稿文字檔嗎？",
        "確認清空逐字稿",
        "YesNo",
        "Warning"
    )
    if ($confirm -eq "Yes") {
        $deleted = 0
        foreach ($f in $txtFiles) {
            try { Remove-Item -LiteralPath $f.FullName -Force -ErrorAction Stop; $deleted++ } catch {}
        }
        [System.Windows.MessageBox]::Show("已成功刪除 $deleted 個逐字稿文字檔！", "清理完成", "OK", "Information") | Out-Null
    }
})

$closeBtn.Add_Click({
    Stop-GlossaryFetchProcess
    Stop-TranslationEngine
    $window.Close()
})

$window.Add_Closed({
    Stop-GlossaryFetchProcess
    Stop-TranslationEngine
})

$window.Add_KeyDown({
    param($sender, $e)
    if ($pageHome.Visibility -eq [System.Windows.Visibility]::Visible) {
        switch ($e.Key) {
            ([System.Windows.Input.Key]::D1)      { Enter-SceneMode "live" }
            ([System.Windows.Input.Key]::NumPad1) { Enter-SceneMode "live" }
            ([System.Windows.Input.Key]::D2)      { Enter-SceneMode "music" }
            ([System.Windows.Input.Key]::NumPad2) { Enter-SceneMode "music" }
            ([System.Windows.Input.Key]::D3)      { Enter-SceneMode "video" }
            ([System.Windows.Input.Key]::NumPad3) { Enter-SceneMode "video" }
        }
        return
    }
    if ($subjectBox.IsKeyboardFocusWithin -or $mediaInputBox.IsKeyboardFocusWithin -or $apiKeyBox.IsKeyboardFocusWithin) {
        if ($e.Key -eq [System.Windows.Input.Key]::Enter -and -not $apiKeyBox.IsKeyboardFocusWithin) { Start-TranslationEngine }
        return
    }
    switch ($e.Key) {
        ([System.Windows.Input.Key]::Escape)  { Return-ToHome }
        ([System.Windows.Input.Key]::D1)      { $optKo.IsChecked = $true }
        ([System.Windows.Input.Key]::NumPad1) { $optKo.IsChecked = $true }
        ([System.Windows.Input.Key]::D2)      { $optJa.IsChecked = $true }
        ([System.Windows.Input.Key]::NumPad2) { $optJa.IsChecked = $true }
        ([System.Windows.Input.Key]::D3)      { $optEn.IsChecked = $true }
        ([System.Windows.Input.Key]::NumPad3) { $optEn.IsChecked = $true }
        ([System.Windows.Input.Key]::D4)      { $optAuto.IsChecked = $true }
        ([System.Windows.Input.Key]::NumPad4) { $optAuto.IsChecked = $true }
        ([System.Windows.Input.Key]::Enter)   { Start-TranslationEngine }
    }
})

$null = $window.ShowDialog()
