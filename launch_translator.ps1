Add-Type -AssemblyName PresentationFramework
Add-Type -AssemblyName PresentationCore
Add-Type -AssemblyName WindowsBase

$workDir = "C:\live-sub-translator"
Set-Location $workDir

$script:PythonProc  = $null
$script:OverlayProc = $null
$script:RuntimeLog  = Join-Path $workDir "logs\runtime.log"

[xml]$xaml = @"
<Window Icon="C:\live-sub-translator\app.ico" xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
        xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
        Title="即時雙語字幕系統"
        Width="640"
        SizeToContent="Height"
        WindowStartupLocation="CenterScreen"
        WindowStyle="None"
        AllowsTransparency="True"
        Background="Transparent"
        ResizeMode="NoResize">
    <Window.Resources>
        <Style x:Key="LangCardStyle" TargetType="RadioButton">
            <Setter Property="Cursor" Value="Hand"/>
            <Setter Property="Margin" Value="0,0,0,8"/>
            <Setter Property="Template">
                <Setter.Value>
                    <ControlTemplate TargetType="RadioButton">
                        <Border x:Name="CardBorder"
                                Background="#171C27"
                                BorderBrush="#2A3344"
                                BorderThickness="1"
                                CornerRadius="12"
                                Padding="15,11">
                            <ContentPresenter/>
                        </Border>
                        <ControlTemplate.Triggers>
                            <Trigger Property="IsMouseOver" Value="True">
                                <Setter TargetName="CardBorder" Property="Background" Value="#202839"/>
                                <Setter TargetName="CardBorder" Property="BorderBrush" Value="#52617A"/>
                            </Trigger>
                            <Trigger Property="IsChecked" Value="True">
                                <Setter TargetName="CardBorder" Property="Background" Value="#142A3E"/>
                                <Setter TargetName="CardBorder" Property="BorderBrush" Value="#38BDF8"/>
                            </Trigger>
                        </ControlTemplate.Triggers>
                    </ControlTemplate>
                </Setter.Value>
            </Setter>
        </Style>
    </Window.Resources>
    <Border Background="#F4141822"
            BorderBrush="#3EFFFFFF"
            BorderThickness="1"
            CornerRadius="18"
            Padding="26,22,26,24"
            Margin="10">
        <Border.Effect>
            <DropShadowEffect Color="#000000" BlurRadius="28" ShadowDepth="6" Opacity="0.72"/>
        </Border.Effect>
        <StackPanel>
            <!-- 頂部標題列與運行狀態燈號 -->
            <Grid Margin="0,0,0,16">
                <StackPanel>
                    <StackPanel Orientation="Horizontal">
                        <TextBlock Text="即時雙語字幕應用程式"
                                   Foreground="#F8FAFC"
                                   FontFamily="Microsoft JhengHei UI"
                                   FontSize="19"
                                   FontWeight="Bold"/>
                        <Border x:Name="StatusBadge"
                                Background="#1E293B"
                                CornerRadius="6"
                                Padding="8,2"
                                Margin="10,2,0,0"
                                VerticalAlignment="Center">
                            <TextBlock x:Name="StatusBadgeText"
                                       Text="待機中"
                                       Foreground="#94A3B8"
                                       FontFamily="Microsoft JhengHei UI"
                                       FontSize="11"
                                       FontWeight="Bold"/>
                        </Border>
                    </StackPanel>
                    <TextBlock Text="選擇來源語言，配置完成後即可開始即時翻譯"
                               Foreground="#A0AEC1"
                               FontFamily="Microsoft JhengHei UI"
                               FontSize="12.5"
                               Margin="0,4,0,0"/>
                </StackPanel>
                <StackPanel Orientation="Horizontal" HorizontalAlignment="Right" VerticalAlignment="Top">
                    <Button x:Name="MinBtn"
                            Content="—"
                            Width="28" Height="28"
                            Margin="0,0,6,0"
                            Background="#1E293B"
                            BorderThickness="0"
                            Foreground="#CBD5E1"
                            FontSize="12"
                            Cursor="Hand"
                            ToolTip="最小化視窗"/>
                    <Button x:Name="CloseBtn"
                            Content="✕"
                            Width="28" Height="28"
                            Background="#1E293B"
                            BorderThickness="0"
                            Foreground="#CBD5E1"
                            FontSize="13"
                            Cursor="Hand"
                            ToolTip="關閉應用程式並停止翻譯"/>
                </StackPanel>
            </Grid>

            <!-- 語言選擇卡片區 -->
            <RadioButton x:Name="OptKo" Style="{StaticResource LangCardStyle}" IsChecked="True" Tag="ko">
                <Grid>
                    <StackPanel>
                        <TextBlock Text="[1] 韓文模式 (ko)" Foreground="#F8FAFC" FontFamily="Microsoft JhengHei UI" FontSize="14.5" FontWeight="Bold"/>
                        <TextBlock Text="韓綜、實況、Vlog 專用 · 啟用韓文主語還原與語氣詞調校" Foreground="#94A3B8" FontFamily="Microsoft JhengHei UI" FontSize="11.5" Margin="0,2,0,0"/>
                    </StackPanel>
                    <TextBlock Text="KO" Foreground="#38BDF8" FontWeight="Bold" FontSize="13" HorizontalAlignment="Right" VerticalAlignment="Center"/>
                </Grid>
            </RadioButton>
            <RadioButton x:Name="OptJa" Style="{StaticResource LangCardStyle}" Tag="ja">
                <Grid>
                    <StackPanel>
                        <TextBlock Text="[2] 日文模式 (ja)" Foreground="#F8FAFC" FontFamily="Microsoft JhengHei UI" FontSize="14.5" FontWeight="Bold"/>
                        <TextBlock Text="動畫、VTuber 直播、日劇 · 啟用日文語尾推測與口語調校" Foreground="#94A3B8" FontFamily="Microsoft JhengHei UI" FontSize="11.5" Margin="0,2,0,0"/>
                    </StackPanel>
                    <TextBlock Text="JA" Foreground="#F472B6" FontWeight="Bold" FontSize="13" HorizontalAlignment="Right" VerticalAlignment="Center"/>
                </Grid>
            </RadioButton>
            <RadioButton x:Name="OptEn" Style="{StaticResource LangCardStyle}" Tag="en">
                <Grid>
                    <StackPanel>
                        <TextBlock Text="[3] 英文模式 (en)" Foreground="#F8FAFC" FontFamily="Microsoft JhengHei UI" FontSize="14.5" FontWeight="Bold"/>
                        <TextBlock Text="歐美實況、技術講座、Podcast · 保留專有名詞原稱" Foreground="#94A3B8" FontFamily="Microsoft JhengHei UI" FontSize="11.5" Margin="0,2,0,0"/>
                    </StackPanel>
                    <TextBlock Text="EN" Foreground="#34D399" FontWeight="Bold" FontSize="13" HorizontalAlignment="Right" VerticalAlignment="Center"/>
                </Grid>
            </RadioButton>
            <RadioButton x:Name="OptAuto" Style="{StaticResource LangCardStyle}" Tag="">
                <Grid>
                    <StackPanel>
                        <TextBlock Text="[4] 自動偵測語言 (Auto)" Foreground="#F8FAFC" FontFamily="Microsoft JhengHei UI" FontSize="14.5" FontWeight="Bold"/>
                        <TextBlock Text="適合多語系混雜影片 · 每句自動辨識語系並翻譯" Foreground="#94A3B8" FontFamily="Microsoft JhengHei UI" FontSize="11.5" Margin="0,2,0,0"/>
                    </StackPanel>
                    <TextBlock Text="AUTO" Foreground="#FBBF24" FontWeight="Bold" FontSize="12" HorizontalAlignment="Right" VerticalAlignment="Center"/>
                </Grid>
            </RadioButton>

            <!-- 本機模型與直播主設定區 -->
            <Border Background="#151A25" BorderBrush="#30394B" BorderThickness="1" CornerRadius="12" Padding="14,12" Margin="0,4,0,12">
                <Grid>
                    <Grid.ColumnDefinitions>
                        <ColumnDefinition Width="155"/>
                        <ColumnDefinition Width="12"/>
                        <ColumnDefinition Width="*"/>
                    </Grid.ColumnDefinitions>
                    <StackPanel Grid.Column="0">
                        <TextBlock Text="本機翻譯引擎" Foreground="#A8B5C8" FontFamily="Microsoft JhengHei UI" FontSize="11.5" FontWeight="SemiBold" Margin="0,0,0,5"/>
                        <ComboBox x:Name="ModelBox" SelectedIndex="0" Height="28" FontFamily="Microsoft JhengHei UI" FontSize="12">
                            <ComboBoxItem Content="qwen2.5:7b (推薦)" Tag="qwen2.5:7b"/>
                            <ComboBoxItem Content="translategemma:4b (Google本地翻譯)" Tag="translategemma:4b"/>
                            <ComboBoxItem Content="qwen2.5-sub-tw:3b (微調專屬)" Tag="qwen2.5-sub-tw:3b"/>
                            <ComboBoxItem Content="qwen2.5:3b (極速)" Tag="qwen2.5:3b"/>
                        </ComboBox>
                    </StackPanel>
                    <StackPanel Grid.Column="2">
                        <TextBlock Text="直播主 / 團體（自動載入專屬詞庫）" Foreground="#A8B5C8" FontFamily="Microsoft JhengHei UI" FontSize="11.5" FontWeight="SemiBold" Margin="0,0,0,5"/>
                        <Grid>
                            <Grid.ColumnDefinitions>
                                <ColumnDefinition Width="*"/>
                                <ColumnDefinition Width="26"/>
                            </Grid.ColumnDefinitions>
                            <ComboBox x:Name="SubjectBox"
                                      Grid.Column="0"
                                      IsEditable="True"
                                      IsTextSearchEnabled="True"
                                      StaysOpenOnEdit="True"
                                      Height="28"
                                      VerticalContentAlignment="Center"
                                      FontFamily="Microsoft JhengHei UI"
                                      FontSize="12"
                                      ToolTip="輸入新名稱自動聯網抓詞庫，或點右側箭頭選取曾看過的直播主"/>
                            <Button x:Name="ClearSubjectBtn"
                                    Grid.Column="1"
                                    Content="✕"
                                    Height="28"
                                    Margin="4,0,0,0"
                                    Background="#1E293B"
                                    Foreground="#94A3B8"
                                    BorderBrush="#334155"
                                    BorderThickness="1"
                                    FontSize="11"
                                    Cursor="Hand"
                                    ToolTip="清空目前輸入框"/>
                        </Grid>
                    </StackPanel>
                </Grid>
            </Border>

            <!-- 線上 AI 混合增強設定列 -->
            <Border Background="#151A25" BorderBrush="#30394B" BorderThickness="1" CornerRadius="12" Padding="14,11" Margin="0,0,0,16">
                <Grid>
                    <Grid.ColumnDefinitions>
                        <ColumnDefinition Width="195"/>
                        <ColumnDefinition Width="12"/>
                        <ColumnDefinition Width="*"/>
                    </Grid.ColumnDefinitions>
                    <StackPanel Grid.Column="0">
                        <TextBlock Text="雲端精修引擎" Foreground="#A8B5C8" FontFamily="Microsoft JhengHei UI" FontSize="11.5" FontWeight="SemiBold" Margin="0,0,0,5"/>
                        <ComboBox x:Name="CloudModelBox" SelectedIndex="0" IsEnabled="True" Height="28" FontFamily="Microsoft JhengHei UI" FontSize="12">
                            <ComboBoxItem Content="GitHub Models (GPT-4o mini)" Tag="gpt-4o-mini"/>
                            <ComboBoxItem Content="Google Gemini (gemini-2.0-flash)" Tag="gemini-2.0-flash"/>
                            <ComboBoxItem Content="Groq Llama 3.3 70B" Tag="llama-3.3-70b-versatile"/>
                            <ComboBoxItem Content="OpenRouter (Free)" Tag="google/gemini-2.0-flash-exp:free"/>
                        </ComboBox>
                    </StackPanel>
                    <StackPanel Grid.Column="2">
                        <TextBlock Text="線上 AI API Key（填入後定稿走雲端，留空純本機）" Foreground="#A8B5C8" FontFamily="Microsoft JhengHei UI" FontSize="11.5" FontWeight="SemiBold" Margin="0,0,0,5"/>
                        <PasswordBox x:Name="ApiKeyBox"
                                     Height="28"
                                     Padding="6,4"
                                     Background="#0F131A"
                                     Foreground="#F8FAFC"
                                     BorderBrush="#334155"
                                     CaretBrush="#38BDF8"
                                     FontFamily="Consolas"
                                     FontSize="12"
                                     ToolTip="填入免費 API Key（如 GitHub github_pat_... / Groq / OpenRouter）走雲端定稿，留空則使用純本機 Ollama"/>
                    </StackPanel>
                </Grid>
            </Border>

            <!-- 底部操作工具列與啟停主按鈕 -->
            <Grid>
                <StackPanel Orientation="Horizontal" HorizontalAlignment="Left">
                    <Button x:Name="LogsBtn"
                            Content="逐字稿目錄"
                            Padding="9,8"
                            Margin="0,0,6,0"
                            Background="#1E293B"
                            Foreground="#CBD5E1"
                            BorderBrush="#334155"
                            BorderThickness="1"
                            FontFamily="Microsoft JhengHei UI"
                            FontSize="11.5"
                            Cursor="Hand"/>
                    <Button x:Name="GlossaryBtn"
                            Content="自訂詞庫"
                            Padding="9,8"
                            Margin="0,0,6,0"
                            Background="#1E293B"
                            Foreground="#38BDF8"
                            BorderBrush="#334155"
                            BorderThickness="1"
                            FontFamily="Microsoft JhengHei UI"
                            FontSize="11.5"
                            Cursor="Hand"/>
                    <Button x:Name="RuntimeLogBtn"
                            Content="運行日誌"
                            Padding="9,8"
                            Margin="0,0,6,0"
                            Background="#1E293B"
                            Foreground="#A7F3D0"
                            BorderBrush="#334155"
                            BorderThickness="1"
                            FontFamily="Microsoft JhengHei UI"
                            FontSize="11.5"
                            Cursor="Hand"
                            ToolTip="檢視背景語音辨識與翻譯日誌"/>
                    <Button x:Name="ClearLogsBtn"
                            Content="清空逐字稿"
                            Padding="9,8"
                            Background="#1E293B"
                            Foreground="#F87171"
                            BorderBrush="#334155"
                            BorderThickness="1"
                            FontFamily="Microsoft JhengHei UI"
                            FontSize="11.5"
                            Cursor="Hand"/>
                </StackPanel>
                <Button x:Name="ToggleBtn"
                        Content="▶ 啟動即時翻譯"
                        HorizontalAlignment="Right"
                        Padding="18,9"
                        Background="#0284C7"
                        Foreground="#FFFFFF"
                        BorderThickness="0"
                        FontFamily="Microsoft JhengHei UI"
                        FontSize="13.5"
                        FontWeight="Bold"
                        Cursor="Hand"/>
            </Grid>
        </StackPanel>
    </Border>
</Window>
"@

$reader = New-Object System.Xml.XmlNodeReader $xaml
$window = [Windows.Markup.XamlReader]::Load($reader)

$minBtn          = $window.FindName("MinBtn")
$closeBtn        = $window.FindName("CloseBtn")
$statusBadge     = $window.FindName("StatusBadge")
$statusBadgeText = $window.FindName("StatusBadgeText")
$optKo           = $window.FindName("OptKo")
$optJa           = $window.FindName("OptJa")
$optEn           = $window.FindName("OptEn")
$optAuto         = $window.FindName("OptAuto")
$modelBox        = $window.FindName("ModelBox")
$subjectBox      = $window.FindName("SubjectBox")
$clearSubjectBtn = $window.FindName("ClearSubjectBtn")
$logsBtn         = $window.FindName("LogsBtn")
$glossaryBtn     = $window.FindName("GlossaryBtn")
$runtimeLogBtn   = $window.FindName("RuntimeLogBtn")
$clearLogsBtn    = $window.FindName("ClearLogsBtn")
$toggleBtn       = $window.FindName("ToggleBtn")
$cloudModelBox   = $window.FindName("CloudModelBox")
$apiKeyBox       = $window.FindName("ApiKeyBox")

$configFile = Join-Path $workDir "logs\app_config.json" if (Test-Path -LiteralPath $configFile) {
    try {
        $cfg = [System.IO.File]::ReadAllText($configFile, [System.Text.Encoding]::UTF8) | ConvertFrom-Json
        if ($cfg.apiKey) { $apiKeyBox.Password = [string]$cfg.apiKey } if ($cfg.cloudModel) {
            for ($i = 0; $i -lt $cloudModelBox.Items.Count; $i++) {
                if ($cloudModelBox.Items[$i].Tag -eq $cfg.cloudModel) { $cloudModelBox.SelectedIndex = $i
                    break
                }
            }
        }
    } catch {}
}

# 載入直播主歷史名單
$historyFile = Join-Path $workDir "logs\streamer_history.json"
$script:StreamerHistory = [System.Collections.Generic.List[string]]::new()
if (Test-Path -LiteralPath $historyFile) {
    try {
        $loaded = [System.IO.File]::ReadAllText($historyFile, [System.Text.Encoding]::UTF8) | ConvertFrom-Json
        foreach ($entry in @($loaded)) {
            $val = [string]$entry
            if (-not [string]::IsNullOrWhiteSpace($val) -and -not $script:StreamerHistory.Contains($val.Trim())) {
                $script:StreamerHistory.Add($val.Trim())
            }
        }
    } catch {}
}
foreach ($item in $script:StreamerHistory) {
    [void]$subjectBox.Items.Add($item)
}

$window.Add_MouseLeftButtonDown({
    param($sender, $e)
    if ($e.ButtonState -eq [System.Windows.Input.MouseButtonState]::Pressed) {
        try { $window.DragMove() } catch {}
    }
})

$minBtn.Add_Click({ $window.WindowState = [System.Windows.WindowState]::Minimized })

$clearSubjectBtn.Add_Click({
    $subjectBox.Text = ""
    $subjectBox.SelectedIndex = -1
    $subjectBox.Focus()
})

function Stop-TranslationEngine {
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
    $toggleBtn.Content = "▶ 啟動即時翻譯"
    $toggleBtn.Background = [System.Windows.Media.BrushConverter]::new().ConvertFromString("#0284C7")
    $statusBadge.Background = [System.Windows.Media.BrushConverter]::new().ConvertFromString("#1E293B")
    $statusBadgeText.Text = "待機中"
    $statusBadgeText.Foreground = [System.Windows.Media.BrushConverter]::new().ConvertFromString("#94A3B8")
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

    $selectedItem = $modelBox.SelectedItem
    $llmModel = if ($selectedItem -and $selectedItem.Tag) { [string]$selectedItem.Tag } else { "qwen2.5:7b" }
    $subjectName = $subjectBox.Text.Trim()

    # 更新直播主歷史紀錄
    if (-not [string]::IsNullOrWhiteSpace($subjectName)) {
        $updatedList = [System.Collections.Generic.List[string]]::new()
        $updatedList.Add($subjectName)
        foreach ($oldItem in $script:StreamerHistory) {
            if ($oldItem -ne $subjectName -and $updatedList.Count -lt 15) {
                $updatedList.Add($oldItem)
            }
        }
        $script:StreamerHistory = $updatedList
        $subjectBox.Items.Clear()
        foreach ($item in $script:StreamerHistory) { [void]$subjectBox.Items.Add($item) }
        $subjectBox.Text = $subjectName
        $jsonOut = ConvertTo-Json -InputObject @($updatedList) -Depth 2
        [System.IO.File]::WriteAllText($historyFile, $jsonOut, (New-Object System.Text.UTF8Encoding $false))
    }

    # 1. 無黑框啟動桌面置頂字幕視窗 (overlay.ps1)
    $ovPath = Join-Path $workDir "windows-client\overlay.ps1"
    $script:OverlayProc = Start-Process -FilePath "powershell.exe" -ArgumentList "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$ovPath`"" -WorkingDirectory $workDir -PassThru

    # 2. 無黑框背景啟動 Python 語音翻譯管線，並將輸出寫入 runtime.log
    $pyExe = Join-Path $workDir ".venv\Scripts\python.exe"
    $pyScript = Join-Path $workDir "python-pipeline\live_translator.py"

        $apiKeyVal = $apiKeyBox.Password.Trim()
    $cloudSel = $cloudModelBox.SelectedItem
    $cloudModelVal = if ($cloudSel -and $cloudSel.Tag) { [string]$cloudSel.Tag } else { "gemini-3-flash-preview" }
    try {
        $cfgJson = ConvertTo-Json -InputObject @{ apiKey = $apiKeyVal; cloudModel = $cloudModelVal } -Depth 2
        [System.IO.File]::WriteAllText($configFile, $cfgJson, (New-Object System.Text.UTF8Encoding $false))
    } catch {}

    $pyArgsList = @("-u", "-X", "utf8", "`"$pyScript`"", "--llm", $llmModel)
    $pyArgsList += @("--cloud-model", $cloudModelVal)
    if (-not [string]::IsNullOrWhiteSpace($apiKeyVal)) {
        $pyArgsList += @("--api-key", "`"$apiKeyVal`"")
    }
    if (-not [string]::IsNullOrWhiteSpace($selectedLang)) {
        $pyArgsList += @("--lang", $selectedLang)
    }
    if (-not [string]::IsNullOrWhiteSpace($subjectName)) {
        $pyArgsList += @("--subject", "`"$subjectName`"")
    }

    [System.IO.File]::WriteAllText($script:RuntimeLog, "=== 啟動時間: $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') ===`r`n", (New-Object System.Text.UTF8Encoding $false))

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

    $proc = New-Object System.Diagnostics.Process
    $proc.StartInfo = $psi
    $proc.EnableRaisingEvents = $true

    $logPathCopy = $script:RuntimeLog
    $appendBlock = {
        param($sender, $e)
        if (-not [string]::IsNullOrEmpty($e.Data)) {
            try {
                [System.IO.File]::AppendAllText($using:logPathCopy, $e.Data + "`r`n", (New-Object System.Text.UTF8Encoding $false))
            } catch {}
        }
    }

    Register-ObjectEvent -InputObject $proc -EventName "OutputDataReceived" -Action $appendBlock | Out-Null
    Register-ObjectEvent -InputObject $proc -EventName "ErrorDataReceived" -Action $appendBlock | Out-Null

    [void]$proc.Start()
    $proc.BeginOutputReadLine()
    $proc.BeginErrorReadLine()
    $script:PythonProc = $proc

    $toggleBtn.Content = "⏹ 停止翻譯"
    $toggleBtn.Background = [System.Windows.Media.BrushConverter]::new().ConvertFromString("#DC2626")
    $statusBadge.Background = [System.Windows.Media.BrushConverter]::new().ConvertFromString("#064E3B")
    $statusBadgeText.Text = "運行中"
    $statusBadgeText.Foreground = [System.Windows.Media.BrushConverter]::new().ConvertFromString("#34D399")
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
    Stop-TranslationEngine
    $window.Close()
})

$window.Add_Closed({
    Stop-TranslationEngine
})

$window.Add_KeyDown({
    param($sender, $e)
    if ($subjectBox.IsKeyboardFocusWithin) {
        if ($e.Key -eq [System.Windows.Input.Key]::Enter) { Start-TranslationEngine }
        return
    }
    switch ($e.Key) {
        ([System.Windows.Input.Key]::D1)    { $optKo.IsChecked = $true }
        ([System.Windows.Input.Key]::NumPad1) { $optKo.IsChecked = $true }
        ([System.Windows.Input.Key]::D2)    { $optJa.IsChecked = $true }
        ([System.Windows.Input.Key]::NumPad2) { $optJa.IsChecked = $true }
        ([System.Windows.Input.Key]::D3)    { $optEn.IsChecked = $true }
        ([System.Windows.Input.Key]::NumPad3) { $optEn.IsChecked = $true }
        ([System.Windows.Input.Key]::D4)    { $optAuto.IsChecked = $true }
        ([System.Windows.Input.Key]::NumPad4) { $optAuto.IsChecked = $true }
        ([System.Windows.Input.Key]::Enter) { Start-TranslationEngine }
    }
})

$null = $window.ShowDialog()