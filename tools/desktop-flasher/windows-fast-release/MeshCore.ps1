param([switch]$SmokeTest, [string]$PreviewPath, [string]$BackupPreviewPath)

if ($MeshCorePortableSmoke) { $SmokeTest = $true }

$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
[Windows.Forms.Application]::EnableVisualStyles()

$appDirectory = if ($MeshCorePortableDirectory) { $MeshCorePortableDirectory }
    elseif (Test-Path -LiteralPath (Join-Path $PSScriptRoot 'ommesh.ico')) { $PSScriptRoot }
    else { Split-Path -Parent $PSScriptRoot }
$exe = Join-Path $appDirectory 'engine\python.exe'
$fontFamily = 'Segoe UI'
$headingFamily = 'Segoe UI Semibold'
$headingStyle = [Drawing.FontStyle]::Regular
$form = New-Object Windows.Forms.Form
$form.Icon = [Drawing.Icon]::new((Join-Path $appDirectory 'ommesh.ico'))
$form.Text = 'MeshCore OTA 1.5.0'
$form.AutoScaleDimensions = [Drawing.SizeF]::new(96, 96)
$form.AutoScaleMode = 'Dpi'
$form.ClientSize = [Drawing.Size]::new(820, 690)
$form.MinimumSize = [Drawing.Size]::new(682, 470)
$form.StartPosition = 'CenterScreen'
$uiFont = [Drawing.Font]::new($fontFamily, 10)
$form.Font = $uiFont
$palette = @{
    Screen = [Drawing.ColorTranslator]::FromHtml('#EDF4FF')
    Surface = [Drawing.Color]::White
    Brand = [Drawing.ColorTranslator]::FromHtml('#102C54')
    Subtitle = [Drawing.ColorTranslator]::FromHtml('#BDD5FA')
    Ink = [Drawing.ColorTranslator]::FromHtml('#172B47')
    Muted = [Drawing.ColorTranslator]::FromHtml('#405777')
    Stroke = [Drawing.ColorTranslator]::FromHtml('#CBD9ED')
    Field = [Drawing.ColorTranslator]::FromHtml('#F5F8FE')
    Accent = [Drawing.ColorTranslator]::FromHtml('#1856B0')
    AccentLight = [Drawing.ColorTranslator]::FromHtml('#E0ECFF')
    ActionEdge = [Drawing.ColorTranslator]::FromHtml('#708FB8')
    ActionHover = [Drawing.ColorTranslator]::FromHtml('#D0E3FF')
    Disabled = [Drawing.ColorTranslator]::FromHtml('#E8EFF8')
    Error = [Drawing.ColorTranslator]::FromHtml('#B3261E')
    ErrorLight = [Drawing.ColorTranslator]::FromHtml('#F9DEDC')
}
$form.BackColor = $palette.Screen
$form.ForeColor = $palette.Ink
$sectionFont = [Drawing.Font]::new($headingFamily, 15, $headingStyle)
$buttonFont = [Drawing.Font]::new($headingFamily, 10, $headingStyle)
$smallFont = [Drawing.Font]::new($fontFamily, 9)
$titleFont = [Drawing.Font]::new($headingFamily, 18, $headingStyle)
$logFont = [Drawing.Font]::new('Consolas', 10)
$newline = [Environment]::NewLine

function Get-UiDpi($control) {
    $property = $control.PSObject.Properties['DeviceDpi']
    if ($property -and [int]$property.Value -gt 0) { return [int]$property.Value }
    return 96
}

function Set-ButtonTheme($button, [string]$appearance = 'Soft') {
    $button.FlatStyle = 'Flat'
    $button.Font = $buttonFont
    $button.Cursor = [Windows.Forms.Cursors]::Hand
    $button.FlatAppearance.BorderSize = 1
    $button.UseVisualStyleBackColor = $false
    $button.Tag = @{
        Fill = switch ($appearance) {
            'Primary' { $palette.Accent }
            'Quiet' { $palette.Field }
            default { $palette.AccentLight }
        }
        Text = if ($appearance -eq 'Primary') { $palette.Surface } else { $palette.Accent }
        Edge = if ($appearance -eq 'Primary') { $palette.Accent } else { $palette.ActionEdge }
        Disabled = $palette.Disabled
        DisabledEdge = $palette.Stroke
        Muted = $palette.Muted
    }
    $button.BackColor = $button.Tag.Fill
    $button.ForeColor = $button.Tag.Text
    $button.FlatAppearance.BorderColor = $button.Tag.Edge
    $button.FlatAppearance.MouseOverBackColor = if ($appearance -eq 'Primary') { $palette.Brand } else { $palette.ActionHover }
    $button.FlatAppearance.MouseDownBackColor = $button.FlatAppearance.MouseOverBackColor
    $button.Add_EnabledChanged({
        param($sender, $eventArgs)
        $sender.BackColor = if ($sender.Enabled) { $sender.Tag.Fill } else { $sender.Tag.Disabled }
        $sender.ForeColor = if ($sender.Enabled) { $sender.Tag.Text } else { $sender.Tag.Muted }
        $sender.FlatAppearance.BorderColor = if ($sender.Enabled) { $sender.Tag.Edge } else { $sender.Tag.DisabledEdge }
        $sender.Cursor = if ($sender.Enabled) { [Windows.Forms.Cursors]::Hand } else { [Windows.Forms.Cursors]::Default }
    })
}

# Keep native radio semantics while giving the role and release filters real button surfaces.
function Set-FilterTheme([Windows.Forms.RadioButton]$choice) {
    Set-ButtonTheme $choice 'Quiet'
    $choice.Appearance = 'Button'
    $choice.TextAlign = 'MiddleCenter'
    $choice.FlatAppearance.CheckedBackColor = $palette.Accent
    $choice.Tag.IdleFill = $palette.Field
    $choice.Tag.IdleEdge = $palette.ActionEdge
    $choice.Tag.IdleText = $palette.Accent
    $choice.Tag.IdleHover = $palette.ActionHover
    $choice.Tag.SelectedFill = $palette.Accent
    $choice.Tag.SelectedText = $palette.Surface
    $choice.Tag.SelectedHover = $palette.Brand
    $choice.Add_EnabledChanged({
        param($sender, $eventArgs)
        $sender.FlatAppearance.CheckedBackColor = if ($sender.Enabled) { $sender.Tag.SelectedFill } else { $sender.Tag.Disabled }
    })
    $choice.Add_CheckedChanged({
        param($sender, $eventArgs)
        $colors = $sender.Tag
        $colors.Fill = if ($sender.Checked) { $colors.SelectedFill } else { $colors.IdleFill }
        $colors.Text = if ($sender.Checked) { $colors.SelectedText } else { $colors.IdleText }
        $colors.Edge = if ($sender.Checked) { $colors.SelectedFill } else { $colors.IdleEdge }
        $sender.FlatAppearance.MouseOverBackColor = if ($sender.Checked) { $colors.SelectedHover } else { $colors.IdleHover }
        $sender.FlatAppearance.MouseDownBackColor = $sender.FlatAppearance.MouseOverBackColor
        if ($sender.Enabled) {
            $sender.BackColor = $colors.Fill
            $sender.ForeColor = $colors.Text
            $sender.FlatAppearance.BorderColor = $colors.Edge
        }
    })
}

function Add-Control($type, $caption, $x, $y, $width, $height, $parent, [string]$appearance = 'Soft') {
    $control = New-Object "Windows.Forms.$type"
    $control.Text = $caption
    if ($type -eq 'Button') { Set-ButtonTheme $control $appearance }
    if ($type -in @('TextBox','ListBox','ComboBox')) {
        $control.BackColor = $palette.Field
        $control.ForeColor = $palette.Ink
    }
    if ($type -in @('TextBox','ListBox')) { $control.BorderStyle = 'FixedSingle' }
    if ($type -eq 'ComboBox') { $control.FlatStyle = 'Flat' }
    $control.SetBounds($x, $y, $width, $height)
    $parent.Controls.Add($control)
    return $control
}

$shell = Add-Control TableLayoutPanel '' 0 0 820 690 $form
$shell.Dock = 'Fill'
$shell.ColumnCount = 1
$shell.RowCount = 3
$null = $shell.ColumnStyles.Add([Windows.Forms.ColumnStyle]::new('Percent', 100))
$null = $shell.RowStyles.Add([Windows.Forms.RowStyle]::new('Absolute', 72))
$null = $shell.RowStyles.Add([Windows.Forms.RowStyle]::new('Percent', 100))
$drawerRow = [Windows.Forms.RowStyle]::new('Absolute', 66)
$null = $shell.RowStyles.Add($drawerRow)

function Add-ShellPanel([int]$row, [Drawing.Color]$color) {
    $panel = [Windows.Forms.Panel]::new()
    $panel.Width = 820
    $panel.Margin = [Windows.Forms.Padding]::Empty
    $panel.Dock = 'Fill'
    $panel.BackColor = $color
    $shell.Controls.Add($panel, 0, $row)
    return $panel
}

$header = Add-ShellPanel 0 $palette.Brand
$brandIcon = Add-Control PictureBox '' 22 16 40 40 $header
$brandIcon.SizeMode = 'Zoom'
$brandImagePath = Join-Path $appDirectory 'ommesh.png'
$brandIcon.Image = if (Test-Path -LiteralPath $brandImagePath) {
    [Drawing.Image]::FromFile($brandImagePath)
} else { $form.Icon.ToBitmap() }
$brandTitle = Add-Control Label 'MeshCore OTA' 74 9 270 34 $header
$brandTitle.Font = $titleFont
$brandTitle.ForeColor = $palette.Surface
$brandSubtitle = Add-Control Label 'Обновление и восстановление нод' 76 42 354 22 $header
$brandSubtitle.ForeColor = $palette.Subtitle
$brandSubtitle.Font = $smallFont

$viewport = Add-ShellPanel 1 $palette.Screen
$viewport.AutoScroll = $true
$page = Add-Control Panel '' 0 0 820 482 $viewport
$page.Dock = 'Top'

function Add-Card([int]$top, [int]$height, [string]$caption) {
    $card = Add-Control Panel '' 16 $top 788 $height $page
    $card.BackColor = $palette.Surface
    $card.Anchor = 'Top, Left, Right'
    $title = Add-Control Label $caption 14 11 318 32 $card
    $title.Font = $sectionFont
    return $card
}

$connection = Add-Card 12 264 'Подключение'
$methodTiles = Add-Control TableLayoutPanel '' 16 48 756 40 $connection
$methodTiles.Anchor = 'Top, Left, Right'
$methodTiles.ColumnCount = 3
$methodTiles.RowCount = 1
foreach ($column in 1..3) {
    $null = $methodTiles.ColumnStyles.Add([Windows.Forms.ColumnStyle]::new('Percent', 100 / 3))
}
$transportButtons = @()
foreach ($item in @(@('USB',0),@('Wi-Fi',2),@('Bluetooth',1))) {
    $tile = Add-Control Button $item[0] 0 0 240 40 $methodTiles
    $tile.Margin = [Windows.Forms.Padding]::new(0,0,6,0)
    $tile.Dock = 'Fill'
    $tile.Tag.Mode = [int]$item[1]
    $transportButtons += $tile
}
$transportButtons[2].Margin = [Windows.Forms.Padding]::new(0)
$targetLabel = Add-Control Label 'Устройство' 16 94 266 18 $connection
$targetLabel.Font = $smallFont
$targetLabel.ForeColor = $palette.Muted
# Hidden logical mode state: 0=USB, 1=MeshCore BLE, 2=TCP, 3=Nordic Legacy DFU over BLE.
$method = Add-Control ComboBox '' 0 0 1 1 $connection
$method.Visible = $false
$method.TabStop = $false
$method.Items.AddRange(@('USB','Bluetooth','Wi-Fi / TCP','Bluetooth · загрузчик nRF52'))
$address = Add-Control ComboBox '' 16 114 756 29 $connection
$address.Anchor = 'Top, Left, Right'
$address.DropDownWidth = 470
$addressLabel = Add-Control Label '' 287 145 485 24 $connection
$addressLabel.Anchor = 'Top, Left, Right'
$addressLabel.Font = $smallFont
$addressLabel.ForeColor = $palette.Muted
$wifiProfile = Add-Control ComboBox '' 16 147 250 26 $connection
$wifiProfile.DropDownStyle = 'DropDownList'
$wifiProfile.AccessibleName = 'Режим Wi-Fi'
$wifiProfile.Items.AddRange(@('Компаньон (TCP)','Репитер (веб)'))
$wifiProfile.SelectedIndex = 0
$wifiProfile.Visible = $false
$webCodeLabel = Add-Control Label 'Код из fw wifi' 287 153 126 21 $connection
$webCodeLabel.Font = $smallFont
$webCodeLabel.ForeColor = $palette.Muted
$webCode = Add-Control TextBox '' 420 149 96 24 $connection
$webCode.UseSystemPasswordChar = $false
$webCode.MaxLength = 6
$webCode.AccessibleName = 'Шестизначный код обновления репитера'
$webCode.Visible = $webCodeLabel.Visible = $false
$webBoardLabel = Add-Control Label 'Модель репитера' 16 185 128 21 $connection
$webBoardLabel.Font = $smallFont
$webBoardLabel.ForeColor = $palette.Muted
$webBoard = Add-Control ComboBox '' 150 178 366 27 $connection
$webBoard.AccessibleName = 'Модель Wi-Fi репитера'
$webBoard.DropDownStyle = 'DropDownList'
$webBoards = [ordered]@{
    'Выберите модель ESP-репитера' = 0
    'Heltec V4' = 1
    'Heltec V3' = 2
    'Seeed XIAO ESP32-C6' = 3
    'Heltec Wireless Paper' = 6
    'LilyGO T3-S3' = 8
}
$webBoard.Items.AddRange([object[]]@($webBoards.Keys))
$webBoard.SelectedIndex = 0
$webBoard.Visible = $webBoardLabel.Visible = $false
$pinLabel = Add-Control Label 'PIN Bluetooth' 16 153 115 21 $connection
$pinLabel.ForeColor = $palette.Muted
$pinLabel.Font = $smallFont
$pin = Add-Control TextBox '' 136 149 70 24 $connection
$pin.UseSystemPasswordChar = $true
$pin.MaxLength = 6
$modelLabel = Add-Control Label 'Модель платы' 16 153 104 22 $connection
$modelLabel.ForeColor = $palette.Muted
$modelLabel.Font = $smallFont
$model = Add-Control ComboBox '' 120 149 151 26 $connection
$model.DropDownWidth = 225
$model.DropDownStyle = 'DropDownList'
$boards = [ordered]@{
    'Выберите модель' = ''
    'Heltec T096' = 'heltec-t096'
    'Heltec T114' = 'heltec-t114'
    'Pro Micro (FakeTec)' = 'promicro'
    'LilyGO T-Echo' = 't-echo'
}
$model.Items.AddRange([object[]]@($boards.Keys))
$model.SelectedIndex = 0
$diskButton = Add-Control Button 'USB-диск UF2…' 16 147 163 29 $connection
$deviceDetails = Add-Control Label 'Подключите устройство и проверьте его.' 16 179 756 39 $connection
$deviceDetails.Anchor = 'Top, Left, Right'
$deviceDetails.BackColor = $palette.Field
$deviceDetails.Padding = [Windows.Forms.Padding]::new(10, 3, 10, 3)
$deviceDetails.TextAlign = 'MiddleLeft'
$deviceDetails.AutoEllipsis = $true
$find = Add-Control Button 'Найти устройства' 16 224 220 32 $connection
$help = Add-Control Button 'Справка' 244 224 130 32 $connection 'Quiet'
$info = Add-Control Button 'Проверить устройство' 572 224 200 32 $connection 'Quiet'
$info.Anchor = 'Top, Right'
$usbConsole = Add-Control Button 'USB-консоль…' 16 263 220 32 $connection 'Quiet'
$usbFlash = Add-Control Button 'Резервная копия / восстановление' 244 263 338 32 $connection

$firmwareCard = Add-Card 288 214 'Прошивка'
$fileField = Add-Control Panel '' 16 43 708 33 $firmwareCard
$fileField.BackColor = $palette.Field
$fileField.Anchor = 'Top, Left, Right'
$firmware = Add-Control TextBox '' 9 8 690 23 $fileField
$firmware.Anchor = 'Top, Left, Right'
$firmware.BorderStyle = 'None'
$firmware.ReadOnly = $true
$firmware.AccessibleName = 'Файл прошивки'
$clearFile = Add-Control Button '×' 732 43 40 32 $firmwareCard 'Quiet'
$clearFile.Anchor = 'Top, Right'
$clearFile.AccessibleName = 'Снять выбор файла'
$sources = Add-Control TableLayoutPanel '' 16 81 756 35 $firmwareCard
$sources.Anchor = 'Top, Left, Right'
$sources.ColumnCount = 3
$sources.RowCount = 1
for ($column = 0; $column -lt 3; $column++) {
    $null = $sources.ColumnStyles.Add([Windows.Forms.ColumnStyle]::new('Percent', 100 / 3))
}
$browse = Add-Control Button 'Выбрать файл' 0 0 370 35 $sources
$browse.Margin = [Windows.Forms.Padding]::new(0, 0, 4, 0)
$browse.Dock = 'Fill'
$catalog = Add-Control Button 'Из GitHub' 0 0 370 35 $sources
$catalog.Margin = [Windows.Forms.Padding]::new(4, 0, 4, 0)
$catalog.Dock = 'Fill'
$offline = Add-Control Button 'Офлайн' 0 0 240 35 $sources
$offline.Margin = [Windows.Forms.Padding]::new(4, 0, 0, 0)
$offline.Dock = 'Fill'
$fileFit = Add-Control Label '' 16 121 756 38 $firmwareCard
$fileFit.Anchor = 'Top, Left, Right'
$fileFit.Visible = $false
$update = Add-Control Button 'Обновить прошивку' 16 124 756 42 $firmwareCard 'Primary'
$update.Anchor = 'Top, Left, Right'
$eraseFlash = Add-Control CheckBox 'Очистить память перед прошивкой' 16 124 526 26 $firmwareCard
$eraseFlash.BackColor = $palette.Surface
$exportDfu = Add-Control Button 'Сохранить DFU ZIP' 16 173 171 33 $firmwareCard 'Quiet'
$resetDfu = Add-Control Button 'Перезагрузить плату…' 195 173 246 33 $firmwareCard 'Quiet'

$journal = Add-ShellPanel 2 $palette.Surface
$grip = Add-Control Panel '' 0 3 820 14 $journal
$grip.Anchor = 'Top, Left, Right'
$grip.Cursor = [Windows.Forms.Cursors]::SizeNS
$grip.AccessibleName = 'Изменить высоту журнала'
$handle = Add-Control Panel '' 392 5 36 4 $grip
$handle.BackColor = $palette.Muted
$handle.Cursor = [Windows.Forms.Cursors]::SizeNS
$grip.Add_Resize({ $handle.Left = [Math]::Max(0, ($grip.ClientSize.Width - $handle.Width) / 2) })
$progressArea = Add-Control Panel '' 20 19 780 39 $journal
$progressArea.Anchor = 'Top, Left, Right'
$progressArea.Visible = $false
$progressTitle = Add-Control Label '' 0 0 675 23 $progressArea
$progressTitle.Anchor = 'Top, Left, Right'
$progressTitle.Font = $buttonFont
$progressTitle.ForeColor = $palette.Brand
$progressTitle.TextAlign = 'MiddleLeft'
$progressValue = Add-Control Label '' 675 0 105 23 $progressArea
$progressValue.Anchor = 'Top, Right'
$progressValue.Font = $buttonFont
$progressValue.ForeColor = $palette.Accent
$progressValue.TextAlign = 'MiddleRight'
$track = Add-Control Panel '' 0 26 780 9 $progressArea
$track.Anchor = 'Top, Left, Right'
$track.BackColor = $palette.Stroke
$track.AccessibleName = 'Ход операции'
$track.AccessibleRole = 'ProgressBar'
$progressFill = Add-Control Panel '' 0 0 0 9 $track
$progressFill.BackColor = $palette.Accent
$journalHeading = Add-Control Label 'Журнал' 20 26 81 27 $journal
$journalHeading.Font = $buttonFont
$journalHeading.TextAlign = 'MiddleLeft'
$journalToggle = Add-Control Button 'Развернуть' 680 23 120 34 $journal 'Quiet'
$journalToggle.Anchor = 'Top, Right'
$status = Add-Control Label 'Готово к работе' 107 26 560 27 $journal
$status.Anchor = 'Top, Left, Right'
$status.TextAlign = 'MiddleLeft'
$status.ForeColor = $palette.Muted
$status.AutoEllipsis = $true
$saveJournal = Add-Control CheckBox 'Сохранять журнал в Загрузки' 20 60 315 25 $journal
$saveJournal.Visible = $false
$log = Add-Control TextBox '' 20 88 780 130 $journal
$log.Multiline = $true
$log.ReadOnly = $true
$log.ScrollBars = 'Both'
$log.WordWrap = $false
$log.Font = $logFont
$log.Visible = $false

$ports = @{ Values = @() }
$state = @{
    Process = $null; Output = $null; Errors = $null; Mode = ''; Text = ''
    Drive = $null; PendingRoot = ''; BleDevices = @{}; DeviceKey = ''; Device = $null
    BleModeChanging = $false; UpdatingBleRows = $false; ActiveBleKey = ''; ScanSelection = ''; ScanStoppedForSelection = $false; Verification = ''
    AutoCheckKey = ''; QueuedDeviceKey = ''; PendingUpdate = $null
    WifiModeChosen = $false; WifiCheckKey = ''; WifiCheckResult = ''; WifiCatalogSource = ''; WifiCatalogBoard = 0; WifiDiscoverKey = ''; WifiProbeUrl = ''
    JournalOpen = $false; JournalHeight = 320; JournalDrag = $null
    ProgressTitle = ''; ProgressPercent = -1; BluetoothErrorText = ''; DfuResetOutcome = ''; DfuResetError = ''; LibrarySource = 'cm4ker/meshcore-rs'; PendingLibraryCheck = $null; SelectedCatalogBin = $null
}
$transferModes = @('EspBackup','EspRestore','EspRestoreSettings','EspRestoreSettingsOnly','EspRestoreKeyOnly','Download','ExternalDownload','LibrarySync','Update','WifiWeb','USBFlash','NewNode','DfuWrite','Uf2Write')
$structuredModes = @('AppVersion','UsbDiscovery','Info','Catalog','WifiWebCatalog','WifiDiscover','Download','Uf2Info','BleScan','Library','LibraryIndex','UsbCatalogIndex','ExternalDownload','LibrarySync','LibraryCheck')
$operationTitles = @{
    EspBackup = 'Сохранение резервной копии ESP'
    EspRestore = 'Восстановление полной копии ESP'
    EspRestoreSettings = 'Восстановление ключа и настроек ESP'
    EspRestoreSettingsOnly = 'Восстановление только настроек ESP'
    EspRestoreKeyOnly = 'Восстановление только ключа ESP'
    AppVersion = 'Проверка версии MeshCore OTA'
    UsbDiscovery = 'Поиск USB-нод'
    Download = 'Загрузка прошивки из GitHub'
    Library = 'Чтение сохранённых прошивок'
    LibraryIndex = 'Загрузка списка выпусков'
    UsbCatalogIndex = 'Прошивки из GitHub'
    ExternalDownload = 'Загрузка файла из GitHub'
    LibrarySync = 'Загрузка офлайн-набора'
    LibraryCheck = 'Проверка сохранённого файла'
    Update = 'Обновление прошивки'
    WifiWeb = 'Обновление репитера по Wi-Fi'
    WifiWebCheck = 'Проверка веб-страницы репитера'
    WifiWebCatalog = 'Прошивки репитера из GitHub'
    WifiDiscover = 'Поиск компаньонов в локальной сети'
    USBFlash = 'Запись прошивки через USB'
    NewNode = 'Запись прошивки со сбросом'
    DfuWrite = 'Запись прошивки через загрузчик nRF52'
    DfuReset = 'Перезагрузка загрузчика nRF52'
    Uf2Write = 'Запись UF2 на устройство'
    Info = 'Проверка устройства'
    Uf2Info = 'Проверка диска загрузчика UF2'
    List = 'Поиск устройств Bluetooth'
    BleScan = 'Поиск устройств и загрузчиков Bluetooth'
    Catalog = 'Загрузка каталога GitHub'
    Export = 'Сохранение DFU-пакета'
}
$controls = @($pin,$model,$wifiProfile,$webCode,$webBoard,$find,$browse,$info,$update,$usbFlash,$diskButton,$exportDfu,$resetDfu,$catalog,$offline,$clearFile) + $transportButtons
$tips = New-Object Windows.Forms.ToolTip
$tips.AutoPopDelay = 15000
$tips.SetToolTip($pin, 'Введите шестизначный PIN, который показывает устройство.')
$tips.SetToolTip($webCode, 'Введите свежий шестизначный код из fw wifi. Код не сохраняется.')
$tips.SetToolTip($usbFlash, 'Установка через загрузчик ESP отдельно от обычного обновления.')
$tips.SetToolTip($resetDfu, 'Перезагружает выбранный Bluetooth-загрузчик nRF52 без файла и без записи прошивки.')
$tips.SetToolTip($info, 'Читает модель устройства и установленную сборку.')
$tips.SetToolTip($catalog, 'Показывает выпуски для модели и роли устройства.')
$tips.SetToolTip($offline, 'Скачайте набор заранее или выберите уже сохранённую прошивку.')
$tips.SetToolTip($grip, 'Потяните вверх, чтобы увеличить журнал. Нажатие раскрывает или сворачивает его.')
$tips.SetToolTip($handle, 'Потяните вверх, чтобы увеличить журнал.')

function Get-Formats {
    if (Test-WifiWeb) { return '.mcfw' }
    switch ($method.SelectedIndex) {
        0 { '.mcfw'; '.mcfd'; '.bin'; '.uf2' }
        1 { '.mcfw'; '.mcfd'; '.bin' }
        2 { '.mcfw'; '.mcfd' }
        3 { '.uf2' }
    }
}

function Get-FirmwareExtension {
    return [IO.Path]::GetExtension($firmware.Text).ToLowerInvariant()
}

function Uses-Uf2Drive {
    return $method.SelectedIndex -eq 0 -and ($null -ne $state.Drive -or (Get-FirmwareExtension) -eq '.uf2')
}

function Test-WifiWeb {
    if ($method.SelectedIndex -ne 2) { return $false }
    if ($state.WifiModeChosen) { return $wifiProfile.SelectedIndex -eq 1 }
    # Keep the older link-paste flow until a role is chosen explicitly.
    # A malformed URL remains in the web-validation path, never TCP.
    return $address.Text -match '[/\\?#@]'
}

function Get-WifiOtaPage([string]$text) {
    $value = $text.Trim()
    if ($value -cnotmatch '^http://((?:0|[1-9][0-9]{0,2})\.(?:0|[1-9][0-9]{0,2})\.(?:0|[1-9][0-9]{0,2})\.(?:0|[1-9][0-9]{0,2}))/(?:update)?\z') { return }
    $hostAddress = $Matches[1]
    $parts = @($hostAddress.Split('.') | ForEach-Object { [int]$_ })
    if ($parts | Where-Object { $_ -gt 255 }) { return }
    if ($parts[0] -eq 10 -or ($parts[0] -eq 172 -and $parts[1] -ge 16 -and $parts[1] -le 31) -or
        ($parts[0] -eq 192 -and $parts[1] -eq 168)) { return "http://$hostAddress/update" }
}

function Test-WifiCode([string]$code) {
    return $code -cmatch '\A[1-9][0-9]{5}\z'
}

function Get-WifiWebBoard {
    if ($webBoard.SelectedIndex -lt 1 -or $webBoard.SelectedIndex -ge $webBoards.Count) { return 0 }
    return [int](@($webBoards.Values)[$webBoard.SelectedIndex])
}

function Test-WifiCatalogAsset($asset,[string]$source,[int]$board) {
    return $asset -and $source -cin @('cm4ker/meshcore-rs','cm4ker/omcasm') -and
        $board -in @(1,2,3,6,8) -and $asset.source -ceq $source -and $asset.board -eq $board -and $asset.role -eq 1 -and $asset.format -ceq '.mcfw'
}

function Get-WifiDiscoveryRows($data) {
    $seen = @{}
    foreach ($row in @($data.devices | Select-Object -First 80)) {
        $hostName = [string]$row.host
        $portText = [string]$row.port
        if ($hostName -cnotmatch '\A(?:0|[1-9][0-9]{0,2})(?:\.(?:0|[1-9][0-9]{0,2})){3}\z' -or
            $portText -cnotmatch '\A[1-9][0-9]{0,4}\z' -or [int]$portText -gt 65535) { continue }
        $parts = @($hostName.Split('.') | ForEach-Object { [int]$_ })
        if ($parts | Where-Object { $_ -gt 255 }) { continue }
        if ($parts[0] -ne 10 -and !($parts[0] -eq 172 -and $parts[1] -ge 16 -and $parts[1] -le 31) -and
            !($parts[0] -eq 192 -and $parts[1] -eq 168) -and !($parts[0] -eq 169 -and $parts[1] -eq 254)) { continue }
        $endpoint = "${hostName}:$portText"
        if ($seen.ContainsKey($endpoint)) { continue }
        $seen[$endpoint] = $true
        $name = ([string]$row.name -replace '[\p{C}]',' ').Trim()
        if ($name.Length -gt 96) { $name = $name.Substring(0,96) }
        if (!$name) { $name = 'MeshCore' }
        @{ Endpoint=$endpoint; Label="$name · $endpoint" }
    }
}

function Get-Target {
    $value = $address.Text.Trim()
    switch ($method.SelectedIndex) {
        0 { return (Get-PortNumber $value) }
        2 {
            if (Test-WifiWeb) { return (Get-WifiOtaPage $value) }
            if ($value -match '[/\\?#@]') { return }
            if ($value -match '^(?:[a-z0-9][a-z0-9.-]*|\[[a-f0-9:]+\])$') { return "$($value):5000" }
            return $value
        }
        default {
            if ($value -match '\(((?:[0-9a-f]{2}:){5}[0-9a-f]{2})\)$') { return $Matches[1] }
            return $value
        }
    }
}

function Get-ContextKey {
    if (Test-WifiWeb) { return "2-web|$(Get-Target)" }
    return "$($method.SelectedIndex)|$(Get-Target)"
}

function Test-FullEspBin([string]$path) {
    if (!$path -or [IO.Path]::GetExtension($path) -ine '.bin') { return $false }
    try {
        $reader = [IO.BinaryReader]::new([IO.File]::OpenRead($path))
        try {
            if ($reader.BaseStream.Length -lt 65572 -or $reader.ReadByte() -ne 0xe9) { return $false }
            $reader.BaseStream.Position = 0x8000
            if ($reader.ReadUInt16() -ne 0x50aa) { return $false }
            $reader.BaseStream.Position = 0x10000
            $head = $reader.ReadBytes(36)
            return ($head.Length -eq 36 -and $head[0] -eq 0xe9 -and [BitConverter]::ToUInt32($head,32) -eq 0xabcd5432L)
        } finally { $reader.Dispose() }
    } catch { return $false }
}

function Test-EspAppBin([string]$path) {
    if (!$path -or [IO.Path]::GetExtension($path) -ine '.bin') { return $false }
    try {
        $reader = [IO.BinaryReader]::new([IO.File]::OpenRead($path))
        try {
            $head = $reader.ReadBytes(36)
            return $head.Length -eq 36 -and $head[0] -eq 0xe9 -and
                [BitConverter]::ToUInt16($head,12) -in @(9,13) -and
                [BitConverter]::ToUInt32($head,32) -eq 0xabcd5432L
        } finally { $reader.Dispose() }
    } catch { return $false }
}

function Get-FirmwareFit {
    if ($method.SelectedIndex -eq 0 -and $firmware.Text -and (Get-FirmwareExtension) -eq '.bin') {
        $bin = [IO.Path]::GetFileName($firmware.Text)
        if ($bin -ieq 'Heltec_V4.3_UI_0.22-update.bin') {
            return @{Blocked=$false; Text='SmartUI V4.3 OLED: загрузчик проверит разметку. Полная очистка недоступна.'}
        }
        if (Test-FullEspBin $firmware.Text) {
            return @{Blocked=$false; Text='Переход с MeshCore-RS? Сделайте резервную копию и прошейте полный BIN с очисткой.'}
        }
        if ($bin -like 'Heltec_v3_*.bin' -or (Test-EspAppBin $firmware.Text)) {
            return @{Blocked=$false; Text='BIN приложения. Полная очистка недоступна.'}
        }
        return @{Blocked=$true; Text='BIN выбран, но схема записи этого файла не поддерживается.'}
    }
    if ((Test-WifiWeb) -or $method.SelectedIndex -notin @(1,2) -or !$firmware.Text -or !$state.Device -or $state.DeviceKey -ne (Get-ContextKey)) { return }
    try {
        $reader = [IO.BinaryReader]::new([IO.File]::OpenRead($firmware.Text))
        try {
            $size = $reader.BaseStream.Length
            $prefix = $reader.ReadBytes(853)
        } finally { $reader.Dispose() }
        $extension = Get-FirmwareExtension
        $delta = $extension -eq '.mcfd'
        $payload = 0
        if ($prefix.Length -ge 4 -and [Text.Encoding]::ASCII.GetString($prefix,0,4) -ceq 'MCFW') {
            if ($prefix.Length -lt 54 -or $prefix[4] -ne 1 -or $prefix[52] -gt 31) { throw 'Повреждён заголовок выпуска.' }
            $count = 53 + $prefix[52]
            if ($count -ge $prefix.Length -or $prefix[$count] -gt 8) { throw 'Повреждён конверт выпуска.' }
            $offset = $count + 1 + 96 * $prefix[$count]
            $payload = $size - $offset - $(if ($delta) { 36 } else { 0 })
            $size = [BitConverter]::ToUInt32($prefix,12)
            if (!$size -or $(if ($delta) { $payload -lt 2 } else { $payload -ne $size })) { throw 'Неполный файл прошивки.' }
        } elseif ($extension -in @('.mcfw','.mcfd') -or !$size) {
            throw 'Файл не содержит образ прошивки.'
        }
        $device = $state.Device
        $capacity = $device.capacity
        if (!$capacity) { throw 'На плате нет слота обновления.' }
        $inPlace = $device.board -in @(7,9,10) -or ($device.board -eq 5 -and $device.build -ge 142)
        if ($inPlace) {
            if (!$delta) { throw 'Для обновления этой платы нужна дельта .mcfd для установленной сборки.' }
            if ($payload -gt $capacity) {
                return @{ Text = "Данные дельты занимают $payload Б, рабочая область — $capacity Б. Размер плана записи проверит плата."; Blocked = $false }
            }
        } elseif ($size -gt $capacity) {
            throw "Образ больше слота обновления. Образ — $size Б, слот — $capacity Б."
        }
    } catch { return @{ Text = $_.Exception.Message; Blocked = $true } }
}

$deviceTimer = New-Object Windows.Forms.Timer
$deviceTimer.Interval = 200
$deviceTimer.Add_Tick({
    $deviceTimer.Stop()
    if (!$state.Process -and $state.QueuedDeviceKey -eq (Get-ContextKey)) { Start-Ota 'Info' }
})

function Queue-DeviceCheck {
    $deviceTimer.Stop()
    if (Test-WifiWeb) { return }
    $key = Get-ContextKey
    if (!(Get-Target)) { $state.AutoCheckKey = ''; return }
    if ($method.SelectedIndex -eq 3 -or (Uses-Uf2Drive) -or $key -eq $state.AutoCheckKey) { return }
    $state.QueuedDeviceKey = $key
    $deviceTimer.Start()
}

function Get-BleObservation([string]$key = (Get-Target)) {
    if ($key -and $state.BleDevices -and $state.BleDevices.ContainsKey($key)) {
        return $state.BleDevices[$key]
    }
    return $null
}

function Get-SelectedDfuResetTarget {
    if ($state.Process -or $method.SelectedIndex -ne 3 -or $address.SelectedIndex -lt 0) { return }
    $key = Get-Target
    if ($key -ne $state.ActiveBleKey -or $key -notmatch '^(?:[0-9a-f]{2}:){5}[0-9a-f]{2}$') { return }
    $entry = Get-BleObservation $key
    if ($entry -and $entry.kind -eq 'dfu' -and $entry.address -eq $key) { return $entry }
}

function Get-Board {
    if ($method.SelectedIndex -eq 3) {
        $detected = Get-BleObservation
        if ($detected -and $detected.kind -eq 'dfu' -and $detected.board) { return $detected.board }
    } elseif ($state.Drive -and $state.Drive.board) { return $state.Drive.board }
    return $boards[$model.Text]
}

function Can-ResetEspAppData {
    if ($method.SelectedIndex -ne 0 -or (Uses-Uf2Drive) -or (Get-FirmwareExtension) -ne '.bin') { return $false }
    return [IO.Path]::GetFileName($firmware.Text) -ine 'Heltec_V4.3_UI_0.22-update.bin' -and
        !(Test-FullEspBin $firmware.Text) -and (Test-EspAppBin $firmware.Text)
}

function Can-EraseEspFlash {
    if ($method.SelectedIndex -ne 0 -or (Uses-Uf2Drive)) { return $false }
    if ((Get-FirmwareExtension) -eq '.bin') { return (Test-FullEspBin $firmware.Text) }
    if ((Get-FirmwareExtension) -ne '.mcfw') { return $false }
    try {
        $reader = [IO.BinaryReader]::new([IO.File]::OpenRead($firmware.Text))
        try { $header = $reader.ReadBytes(7) } finally { $reader.Dispose() }
        return $header.Length -eq 7 -and [Text.Encoding]::ASCII.GetString($header,0,4) -ceq 'MCFW' -and
            $header[4] -eq 1 -and $header[5] -in @(1,2,3,6,8) -and $header[6] -in @(1,2)
    } catch { return $false }
}

function Set-Controls {
    $busy = $null -ne $state.Process
    foreach ($control in $controls) { $control.Enabled = -not $busy }
    $usb = $method.SelectedIndex -eq 0
    $dfu = $method.SelectedIndex -eq 3
    $drive = Uses-Uf2Drive
    $wifi = $method.SelectedIndex -eq 2
    $web = Test-WifiWeb
    $pageUrl = if ($web) { Get-WifiOtaPage $address.Text } else { $null }
    $wifiProfile.Visible = $wifi
    $webCode.Visible = $webCodeLabel.Visible = $web
    $webBoard.Visible = $webBoardLabel.Visible = $web
    $connectionScale = (Get-UiDpi $connection) / 96
    $modelRow = if ($web) { 34 } else { 0 }
    $deviceDetails.Top = [int][Math]::Round((179 + $modelRow) * $connectionScale)
    $find.Top = $help.Top = $info.Top = [int][Math]::Round((224 + $modelRow) * $connectionScale)
    $usbConsole.Top = [int][Math]::Round(263 * $connectionScale)
    $usbFlash.Top = $usbConsole.Top
    $showUsbDeviceTools = $usb -and -not $drive
    $usbConsole.Visible = $showUsbDeviceTools
    $usbConsole.Enabled = $showUsbDeviceTools -and (-not $busy -or $state.Mode -in @('Info','UsbDiscovery'))
    $connection.Height = [int][Math]::Round((264 + $modelRow + $(if ($showUsbDeviceTools) { 38 } else { 0 })) * $connectionScale)
    $firmwareCard.Top = $connection.Bottom + [int][Math]::Round(12 * $connectionScale)
    $addressLabel.Visible = -not $web
    if ($wifi -and !$state.WifiModeChosen) { $wifiProfile.SelectedIndex = $(if ($web) { 1 } else { 0 }) }
    if ($wifi) {
        $addressLabel.Text = if ($web) { 'Ссылка /update из fw wifi, без кода' } else { 'IP-адрес, порт по умолчанию 5000' }
    }
    $targetLabel.Text = if ($web) { 'Локальная ссылка обновления' } elseif ($wifi) { 'Адрес компаньона' } elseif ($dfu) { 'Загрузчик' } elseif ($drive) { 'Диск загрузчика' } else { 'Устройство' }
    $scanning = $busy -and $state.Mode -eq 'BleScan' -and -not $state.ScanStoppedForSelection
    $address.Enabled = (-not $busy -or ($scanning -and $address.Items.Count -gt 0)) -and -not ($drive -and $state.Drive)
    foreach ($tile in $transportButtons) {
        $active = $tile.Tag.Mode -eq $method.SelectedIndex -or ($tile.Tag.Mode -eq 1 -and $dfu)
        $tile.Tag.Fill = if ($active) { $palette.Accent } else { $palette.AccentLight }
        $tile.Tag.Text = if ($active) { $palette.Surface } else { $palette.Accent }
        $tile.Tag.Edge = if ($active) { $palette.Accent } else { $palette.ActionEdge }
        $tile.BackColor = if ($tile.Enabled) { $tile.Tag.Fill } else { $tile.Tag.Disabled }
        $tile.ForeColor = if ($tile.Enabled) { $tile.Tag.Text } else { $tile.Tag.Muted }
        $tile.FlatAppearance.BorderColor = if ($tile.Enabled) { $tile.Tag.Edge } else { $tile.Tag.DisabledEdge }
        $tile.FlatAppearance.MouseOverBackColor = if ($active) { $palette.Brand } else { $palette.ActionHover }
        $tile.FlatAppearance.MouseDownBackColor = $tile.FlatAppearance.MouseOverBackColor
        $tile.AccessibleDescription = if ($active) { 'Выбранный способ подключения' } else { 'Выбрать способ подключения' }
    }
    $ble = $method.SelectedIndex -eq 1
    $pinLabel.Visible = $ble
    $pin.Visible = $ble
    $diskButton.Visible = $usb -and (-not $drive -or $null -ne $state.Drive -and $state.Drive.board)
    $showModel = $dfu -or ($drive -and $state.Drive -and -not $state.Drive.board)
    $model.Visible = $showModel
    $modelLabel.Visible = $showModel
    $seen = if ($ble -or $dfu) { Get-BleObservation } else { $null }
    $known = if ($dfu -and $seen.kind -eq 'dfu') { $seen } else { $null }
    if ($known -and $known.kind -eq 'dfu' -and $known.board -and $known.board -in $boards.Values) {
        $model.SelectedIndex = [array]::IndexOf(@($boards.Values),$known.board)
        $model.Enabled = $false
    }
    $find.Enabled = -not $busy -and -not $web
    $find.Visible = -not $web
    $help.Left = if ($web) { $find.Left } else { $find.Right + $find.Left / 2 }
    $find.Text = if ($wifi) { 'Найти компаньона' } elseif ($ble -or $dfu) { 'Найти Bluetooth-устройства' } else { 'Найти устройства' }
    $showUsbTools = $usb -and -not $drive
    $usbFlash.Visible = $showUsbTools
    $usbFlash.Enabled = -not $busy
    $eraseContext = if ($showUsbTools) { (Get-ContextKey) + '|' + $firmware.Text } else { '' }
    if ($eraseFlash.Tag -cne $eraseContext) {
        $eraseFlash.Tag = $eraseContext
        $eraseFlash.Checked = $false
    }
    $canResetData = Can-ResetEspAppData
    $eraseFlash.Text = if ($canResetData) { 'Сбросить настройки и ключ' } else { 'Очистить память перед прошивкой' }
    $canErase = (Can-EraseEspFlash) -or $canResetData
    $eraseFlash.Visible = $showUsbTools -and $canErase
    $eraseFlash.Enabled = $showUsbTools -and !$busy -and $canErase
    if (!$canErase) { $eraseFlash.Checked = $false }
    $info.Visible = -not $dfu
    $info.Text = if ($web) { 'Найти страницу' } else { 'Проверить устройство' }
    $tips.SetToolTip($info, $(if ($web) { 'Проверяет URL, а если он пуст, ищет страницу по 192.168.4.1. Без файла и кода.' } else { 'Читает модель устройства и установленную сборку.' }))
    if ($web) { $info.Enabled = -not $busy -and ([bool]$pageUrl -or !$address.Text.Trim()) }
    $exportDfu.Visible = $dfu -or $drive
    $exportDfu.Enabled = -not $busy -and (Get-FirmwareExtension) -eq '.uf2'
    $resetDfu.Visible = $dfu
    $resetDfu.Enabled = [bool](Get-SelectedDfuResetTarget)
    $update.Text = if ($web) { 'Прошить репитер по Wi-Fi' } elseif ($dfu) { 'Установить UF2 по Bluetooth' } elseif ($drive) { 'Прошить UF2 по USB' } elseif ($eraseFlash.Checked) { if ($canResetData) { 'Прошить со сбросом данных' } else { 'Прошить с очисткой' } } else { 'Обновить прошивку' }
    $fit = Get-FirmwareFit
    $fileFit.Text = $fit.Text
    $fileFit.ForeColor = if ($fit.Blocked) { $palette.Error } else { $palette.Muted }
    $fileFit.Visible = [bool]$fit
    $invalidSelection = $seen.kind -eq 'ambiguous' -or ($dfu -and $seen.kind -ne 'dfu') -or
        ($ble -and $seen.kind -eq 'dfu')
    $update.Enabled = -not $busy -and ((Get-FirmwareExtension) -in @(Get-Formats)) -and -not $fit.Blocked -and -not $invalidSelection
    if ($web) {
        $hasWebBoard = [bool](Get-WifiWebBoard)
        $browse.Enabled = -not $busy -and $hasWebBoard
        $update.Enabled = -not $busy -and $hasWebBoard -and [bool]$pageUrl -and (Test-WifiCode $webCode.Text) -and (Get-FirmwareExtension) -eq '.mcfw'
    }
    if ($invalidSelection) {
        $info.Enabled = $false
    }
    $gap = [int][Math]::Round(8 * (Get-UiDpi $firmwareCard) / 96)
    $rowTop = if ($fit) { $fileFit.Bottom + $gap } else { $sources.Bottom + $gap }
    $eraseFlash.Top = $rowTop
    $update.Top = if ($showUsbTools -and $canErase) { $eraseFlash.Bottom + $gap } else { $rowTop }
    foreach ($button in @($exportDfu,$resetDfu)) { $button.Top = $update.Bottom + $gap }
    $actionsBottom = if ($dfu -or $drive) { $exportDfu.Bottom } else { $update.Bottom }
    $firmwareCard.Height = $actionsBottom + $update.Left
    $page.Height = $firmwareCard.Bottom + $connection.Top
    $clearFile.Enabled = -not $busy -and [bool]$firmware.Text
    if ($web) {
        $webState = if ($state.WifiCheckKey -eq (Get-ContextKey)) { $state.WifiCheckResult } else { '' }
        $deviceDetails.Text = if (!$pageUrl) {
            'Вставьте ссылку /update без кода или найдите страницу в локальной сети.'
        } elseif ($webState -eq 'available') {
            'Веб-страница доступна. Модель и версия не проверены.'
        } elseif ($webState -eq 'unavailable') {
            'Веб-страница недоступна. Проверьте сеть и ссылку.'
        } else {
            'Выберите модель, введите код и прикрепите полный подписанный .mcfw. Веб-проверка не требует этих данных.'
        }
    } elseif ($drive -and $state.Drive) {
        $deviceDetails.Text = (($state.Drive.model, "UF2-загрузчик $($state.Drive.version) · $($state.Drive.softdevice)") -join $newline)
    } elseif ($dfu -and $known -and $known.kind -eq 'dfu') {
        $deviceDetails.Text = if ($known.board) { "Загрузчик распознан · $($model.Text)" } else { 'Загрузчик обнаружен. Выберите модель платы.' }
    } elseif ($seen.kind -eq 'ambiguous' -or $invalidSelection) {
        $deviceDetails.Text = 'Режим устройства не подтверждён. Повторите поиск и выберите устройство.'
    } elseif ($state.Device -and $state.DeviceKey -eq (Get-ContextKey)) {
        $deviceDetails.Text = $state.Device.summary
    } else {
        $deviceDetails.Text = if ($dfu) { 'Переведите плату в BLE OTA и запустите поиск.' } else { 'Подключите устройство и проверьте его.' }
    }
    $tips.SetToolTip($deviceDetails, $deviceDetails.Text)
    $tips.SetToolTip($firmware, $firmware.Text)
    $tips.SetToolTip($fileFit, $fileFit.Text)
    $formats = @(Get-Formats)
    $tips.SetToolTip($browse,'Поддерживаемые файлы — ' + ($formats -join ', ') + '.')
}

function Show-Notice($message) { $null = [Windows.Forms.MessageBox]::Show($form,$message,$form.Text) }

function Show-DetailsDialog([string]$title,[string]$message) {
    $dialog = New-Object Windows.Forms.Form
    try {
        $dialog.Text = $title
        $dialog.Font = $form.Font
        $dialog.Icon = $form.Icon
        $dialog.StartPosition = 'CenterParent'
        $dialog.AutoScaleDimensions = [Drawing.SizeF]::new(96, 96)
        $dialog.AutoScaleMode = 'Dpi'
        $dialog.BackColor = $palette.Surface
        $dialog.ClientSize = [Drawing.Size]::new(690,450)
        $dialog.FormBorderStyle = 'FixedDialog'
        $dialog.MinimizeBox = $false
        $dialog.MaximizeBox = $false
        $heading = Add-Control Label $title 18 14 654 34 $dialog
        $heading.ForeColor = $palette.Ink
        $heading.Font = $sectionFont
        $content = Add-Control TextBox $message 18 56 654 336 $dialog
        $content.Multiline = $true
        $content.ReadOnly = $true
        $content.ScrollBars = 'Vertical'
        $content.Text = ($message -replace '\r?\n',$newline)
        $content.SelectionLength = 0
        $close = Add-Control Button 'Закрыть' 552 405 120 32 $dialog 'Quiet'
        $close.DialogResult = 'Cancel'
        $dialog.CancelButton = $close
        $dialog.ActiveControl = $close
        $check = Add-Control Button 'Проверить версию приложения' 18 405 260 32 $dialog
        $check.DialogResult = 'Yes'
        $check.Enabled = !$state.Process
        $result = $dialog.ShowDialog($form)
        if ($result -eq 'Yes' -and !$state.Process) {
            Start-Engine 'AppVersion' 'ota_app.py' @('--check-app-version')
        }
    } finally { $dialog.Dispose() }
}

$help.Add_Click({
    $modeIntro = switch ($method.SelectedIndex) {
        0 { 'Подключите плату кабелем с передачей данных. Выберите COM-порт. Если порт один, программа подставит его сама.', '', 'Для первой установки ESP выберите полный образ, отметьте «Очистить память перед прошивкой» и нажмите «Обновить прошивку». Стирание удаляет ключ, настройки, каналы, контакты и сопряжения. «Резервная копия / восстановление» сохраняет полный снимок основной флеш-памяти ESP в .mcobak. Восстанавливайте его на плате той же модели и ревизии. Для MeshCore RS можно сохранить только ключ ноды или только настройки. Архивы без пароля; не публикуйте их и не запускайте две ноды с одним ключом.', '', 'Для UF2 переведите nRF52 в USB-загрузчик. Нажмите «USB-диск UF2…», выберите его диск и файл для точной модели и роли.' }
        1 { 'Включите Bluetooth и откройте окно обновления на плате. Для репитера MeshCore-RS его можно открыть командой fw ble в консоли.', '', 'Нажмите «Найти Bluetooth-устройства» и выберите MeshCore для обычного обновления или загрузчик nRF52 для UF2. Проверка MeshCore начнётся при выборе. Если устройство показывает PIN, введите его.' }
        2 {
            if (Test-WifiWeb) {
                'Выберите «Репитер (веб)». Вставьте локальную ссылку /update из fw wifi без кода. «Найти страницу» проверяет доступность указанного адреса, а если его нет, пробует 192.168.4.1. Модель и версия не распознаются.', '', 'Выберите точную модель ESP-репитера и полный подписанный .mcfw через «Из GitHub», «Офлайн» или «Выбрать файл». Введите свежий код на этой странице, затем нажмите «Прошить репитер по Wi-Fi» и подтвердите запись.'
            } else {
                'Выберите «Компаньон (TCP)». Подключите компьютер и плату к одной сети. Нажмите «Найти компаньона» или введите адрес вручную, затем нажмите «Проверить устройство». Если порт отличается от 5000, добавьте его через двоеточие.', '', 'Для TCP нужен подписанный .mcfw или .mcfd; плата должна доверять ключу выпуска.'
            }
        }
        3 { 'Переведите плату в BLE OTA, нажмите «Найти Bluetooth-устройства» и выберите загрузчик nRF52. Если модель не распозналась, укажите её вручную.', '', 'Нажмите «Из GitHub» и выберите роль или откройте локальный .uf2. Нажмите «Установить UF2 по Bluetooth» и подтвердите запись. Кнопка «Сохранить DFU ZIP» сохраняет пакет для отдельного прошивальщика и не записывает плату.', '', '«Перезагрузить плату…» отправляет команду выбранному загрузчику без записи и без файла.' }
    }
    $steps = @('Все действия по прошивке вы выполняете на свой страх и риск. Сохраните нужные данные и не отключайте питание во время записи.', '') + @($modeIntro)
    if ($method.SelectedIndex -ne 3 -and -not (Uses-Uf2Drive)) {
        $steps += '', '1. Проверьте устройство. Появятся модель, версия и сборка.', '2. В «Из GitHub» и «Офлайн» доступны все четыре источника даже без подключения платы. Дельта .mcfd подходит только для указанной исходной сборки и образа.', '3. Нажмите «Обновить прошивку», сверьте файл и подтвердите запись. Если новая сборка не подтвердилась после перезапуска, проверьте устройство, не повторяя запись.'
    }
    $steps += '', 'Перед работой без интернета сохраните набор в «Офлайн». «Развернуть» открывает журнал.'
    Show-DetailsDialog $method.Text ($steps -join $newline)
})

function Set-JournalLayout {
    $offset = if ($state.ProgressTitle) { 42 } else { 0 }
    $scale = (Get-UiDpi $form) / 96
    $available = [Math]::Floor(($shell.ClientSize.Height - $header.Height) / $scale) - $offset - 74
    $maximum = [Math]::Max(148, $available)
    $height = if ($state.JournalOpen) { [Math]::Min($state.JournalHeight, $maximum) } else { 66 }
    $journalHeading.Top = [Math]::Round((26 + $offset) * $scale)
    $status.Top = $journalHeading.Top
    $journalToggle.Top = [Math]::Round((23 + $offset) * $scale)
    $saveJournal.Top = [Math]::Round((60 + $offset) * $scale)
    $log.Top = [Math]::Round((88 + $offset) * $scale)
    $drawerRow.Height = [Math]::Round(($height + $offset) * $scale)
    $log.Visible = $state.JournalOpen
    $saveJournal.Visible = $state.JournalOpen
    $journalToggle.Text = if ($state.JournalOpen) { 'Свернуть' } else { 'Развернуть' }
    $shell.PerformLayout()
    $log.Height = [Math]::Max(1, $journal.ClientSize.Height - $log.Top - $log.Left / 2)
}

function Switch-Journal {
    $state.JournalOpen = -not $state.JournalOpen
    Set-JournalLayout
    if ($state.JournalOpen) {
        $log.SelectionStart = $log.TextLength
        $log.ScrollToCaret()
    }
}

function Resize-Journal([double]$height) {
    $wasOpen = $state.JournalOpen
    $state.JournalOpen = $height -ge 110
    if ($state.JournalOpen) { $state.JournalHeight = [Math]::Max(148, $height) }
    Set-JournalLayout
    if ($state.JournalOpen -and !$wasOpen) {
        $log.SelectionStart = $log.TextLength
        $log.ScrollToCaret()
    }
}

function Start-JournalDrag($sender, $eventArgs) {
    if ($eventArgs.Button -ne [Windows.Forms.MouseButtons]::Left) { return }
    $scale = (Get-UiDpi $form) / 96
    $offset = if ($state.ProgressTitle) { 42 } else { 0 }
    $state.JournalDrag = @{
        Y = [Windows.Forms.Cursor]::Position.Y
        Height = $drawerRow.Height / $scale - $offset
        Moved = $false
    }
    $sender.Capture = $true
}

function Move-JournalDrag($sender) {
    $drag = $state.JournalDrag
    if (!$drag -or !$sender.Capture) { return }
    $distance = ($drag.Y - [Windows.Forms.Cursor]::Position.Y) / ((Get-UiDpi $form) / 96)
    if (!$drag.Moved -and [Math]::Abs($distance) -lt 5) { return }
    $drag.Moved = $true
    Resize-Journal ($drag.Height + $distance)
}

function Stop-JournalDrag($sender, $eventArgs) {
    if ($eventArgs.Button -ne [Windows.Forms.MouseButtons]::Left -or !$state.JournalDrag) { return }
    $moved = $state.JournalDrag.Moved
    $state.JournalDrag = $null
    $sender.Capture = $false
    if (!$moved) { Switch-Journal }
}

function Set-ProgressFill {
    $width = [Math]::Round($track.ClientSize.Width * [Math]::Max(0, $state.ProgressPercent) / 100)
    $progressFill.Size = [Drawing.Size]::new($width, $track.ClientSize.Height)
}

function Set-OperationProgress([string]$title, [int]$percent = -1, [switch]$Failed) {
    $visibilityChanged = [bool]$state.ProgressTitle -ne [bool]$title
    $state.ProgressTitle = $title
    $state.ProgressPercent = $percent
    $progressTitle.Text = $title
    $progressTitle.ForeColor = if ($Failed) { $palette.Error } else { $palette.Brand }
    $progressValue.ForeColor = if ($Failed) { $palette.Error } else { $palette.Accent }
    $progressValue.Text = if ($percent -ge 0) { "$percent%" } else { '—' }
    $track.AccessibleDescription = if ($percent -ge 0) { "$title, $percent%" } else { $title }
    $track.BackColor = if ($Failed) { $palette.ErrorLight } else { $palette.Stroke }
    $progressFill.BackColor = if ($Failed) { $palette.Error } else { $palette.Accent }
    Set-ProgressFill
    $progressArea.Visible = [bool]$title
    if ($visibilityChanged) { Set-JournalLayout }
}

$track.Add_Resize({ Set-ProgressFill })
$journalToggle.Add_Click({ Switch-Journal })
foreach ($part in @($grip,$handle)) {
    $part.Add_MouseDown({ param($sender,$eventArgs) Start-JournalDrag $sender $eventArgs })
    $part.Add_MouseMove({ param($sender,$eventArgs) Move-JournalDrag $sender })
    $part.Add_MouseUp({ param($sender,$eventArgs) Stop-JournalDrag $sender $eventArgs })
    $part.Add_MouseCaptureChanged({ param($sender,$eventArgs) if (!$sender.Capture) { $state.JournalDrag = $null } })
}
$form.Add_ClientSizeChanged({ Set-JournalLayout })
$journal.Add_Resize({
    $log.Width = [Math]::Max(1, $journal.ClientSize.Width - 2 * $log.Left)
    $log.Height = [Math]::Max(1, $journal.ClientSize.Height - $log.Top - $log.Left / 2)
})

function Get-PortNumber([string]$label) {
    if ($label -match '\((COM[0-9]+)\)$') { return $Matches[1] }
    return $label.Trim()
}

# SerialPort.GetPortNames gives usable addresses immediately. Friendly USB
# labels are optional and queried in an independent child, never via WMI on
# the UI thread, never before the first window, and never without ports.
$portLabels = @{ Work = $null; Pending = ''; Names = @{}; Updating = $false; Shown = $false }
function Stop-PortLabels {
    if (!$portLabels.Work) { return }
    $p = $portLabels.Work.Process
    try { if (!$p.HasExited) { $p.Kill() } } catch {}
    $p.Dispose()
    $portLabels.Work = $null
}

function Poll-PortLabels {
    if ($portLabels.Work) {
        $work = $portLabels.Work
        if (!$work.Process.HasExited -or !$work.Output.IsCompleted) {
            if ($work.Clock.Elapsed.TotalSeconds -ge 8) { Stop-PortLabels }
            return
        }
        try {
            if ($work.Process.ExitCode -eq 0 -and $work.Key -eq ($ports.Values -join ',') -and
                    $method.SelectedIndex -eq 0 -and !(Uses-Uf2Drive)) {
                $portLabels.Names = @{}
                $rows = ConvertFrom-Json -InputObject ($work.Output.GetAwaiter().GetResult())
                foreach ($entry in $rows) {
                    if ($entry.port -in $ports.Values -and $entry.port -match '^COM[0-9]+$') {
                        $safeName = ([string]$entry.name -replace '[\p{C}]',' ').Trim()
                        $safeName = ($safeName -replace ('\s*\(' + [regex]::Escape($entry.port) + '\)$'), '').Trim()
                        if ($safeName -and $safeName -ne $entry.port) {
                            $portLabels.Names[$entry.port] = "$safeName ($($entry.port))"
                        }
                    }
                }
            }
        } catch { } # Optional: retain bare COM labels on failure.
        finally { Stop-PortLabels }
    }
    if ($method.SelectedIndex -ne 0 -or (Uses-Uf2Drive) -or $state.Process -or !$portLabels.Shown -or $deviceTimer.Enabled) { return }
    if (!$address.DroppedDown -and $portLabels.Names.Count) {
        $portLabels.Updating = $true
        $address.BeginUpdate()
        try {
            for ($i=0; $i -lt $address.Items.Count; $i++) {
                $port = Get-PortNumber ([string]$address.Items[$i])
                if ($portLabels.Names.ContainsKey($port)) { $address.Items[$i] = $portLabels.Names[$port] }
            }
        } finally {
            $address.EndUpdate()
            $portLabels.Updating = $false
            $portLabels.Names = @{}
        }
    }
    if (!$portLabels.Pending) { return }
    $key = $portLabels.Pending
    $portLabels.Pending = ''
    if ($key -ne ($ports.Values -join ',') -or !(Test-Path -LiteralPath $exe -PathType Leaf)) { return }
    try {
        $start = [Diagnostics.ProcessStartInfo]::new()
        # Web Serial uses the bus-reported USB product where available,
        # falling back to the PnP friendly name. Run the same queries off-UI.
        $query = @'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding -ArgumentList $false
$rows = @()
$hasProperty = [bool](Get-Command Get-PnpDeviceProperty -ErrorAction SilentlyContinue)
try {
    if (Get-Command Get-CimInstance -ErrorAction SilentlyContinue) {
        $devices = Get-CimInstance Win32_PnPEntity -Filter "Name LIKE '%(COM%)'" -ErrorAction Stop
    } else {
        $devices = Get-WmiObject Win32_PnPEntity -Filter "Name LIKE '%(COM%)'" -ErrorAction Stop
    }
    foreach ($item in $devices) {
        if ($item.Name -notmatch '\((COM[0-9]+)\)$') { continue }
        $port = $Matches[1]
        $name = $item.Name
        $id = $item.PNPDeviceID
        if ($hasProperty -and $id -like 'USB\*') {
            try {
                $label = (Get-PnpDeviceProperty -InstanceId $id -KeyName DEVPKEY_Device_BusReportedDeviceDesc -ErrorAction Stop).Data
                if (!$label -and $id -match '&MI_') {
                    $parent = (Get-PnpDeviceProperty -InstanceId $id -KeyName DEVPKEY_Device_Parent -ErrorAction Stop).Data
                    if ($parent) { $label = (Get-PnpDeviceProperty -InstanceId $parent -KeyName DEVPKEY_Device_BusReportedDeviceDesc -ErrorAction Stop).Data }
                }
                if ($label -is [string] -and $label.Trim()) { $name = $label }
            } catch {}
        }
        if ($id -match '^USB\\VID_303A&PID_1001(?:&|\\|$)' -and $name -eq $item.Name) {
            $name = 'USB JTAG/serial debug unit'
        }
        $rows += @{port=$port; name=$name}
    }
} catch {}
ConvertTo-Json -InputObject @($rows) -Compress
'@
        $start.FileName = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
        $start.Arguments = '-NoLogo -NoProfile -NonInteractive -EncodedCommand ' +
            [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($query))
        $start.WorkingDirectory = $appDirectory
        $start.UseShellExecute = $false
        $start.CreateNoWindow = $true
        $start.RedirectStandardOutput = $true
        $start.RedirectStandardError = $true
        $start.StandardOutputEncoding = [Text.Encoding]::UTF8
        $process = [Diagnostics.Process]::Start($start)
        $portLabels.Work = @{ Key = $key; Process = $process; Output = $process.StandardOutput.ReadToEndAsync(); Clock = [Diagnostics.Stopwatch]::StartNew() }
        $null = $process.StandardError.ReadToEndAsync()
    } catch { Stop-PortLabels }
}

function Quote-Argument([string]$value) {
    return '"' + (($value -replace '(\\*)"', '$1$1\"') -replace '(\\+)$', '$1$1') + '"'
}



function Refresh-Ports([switch]$Force) {
    if ($method.SelectedIndex -ne 0 -or $address.DroppedDown -or (Uses-Uf2Drive)) { return }
    try { $current = @([IO.Ports.SerialPort]::GetPortNames() | Sort-Object { [int]($_ -replace '^COM','') }) }
    catch { return }
    if ($Force -or ($current -join ',') -ne ($ports.Values -join ',') -or $address.Items.Count -ne $current.Count) {
        $previous = Get-PortNumber $address.Text
        $portLabels.Names = @{}
        $portLabels.Pending = $current -join ','
        $portLabels.Updating = $true
        $address.BeginUpdate()
        try {
            $address.Items.Clear()
            foreach ($port in $current) { $null = $address.Items.Add($port) }
            $ports.Values = $current
            $address.Text = ''
            if ($previous -in $current) { $address.SelectedIndex = [array]::IndexOf($current,$previous) }
            # No automatic selection until a MeshCore reply confirms the device.
        } finally {
            $address.EndUpdate()
            $portLabels.Updating = $false
        }
        Set-Controls
        if ((Get-Target) -ne $previous) { Queue-DeviceCheck }
    }
    $addressLabel.Text = if ($current.Count) { 'Выберите COM-порт устройства' } else { 'Подключите плату по USB или выберите диск UF2.' }
}

function Get-SelectedCatalogEspBin {
    $record = $state.SelectedCatalogBin
    if ($record -and $record.Path -ceq $firmware.Text -and $record.Asset.source -ceq 'cm4ker/omcasm' -and
        $record.Asset.kind -ceq 'esp-app' -and !$record.Asset.export_only -and
        $record.Asset.board -in @(1,2,3,6,8)) { return $record.Asset }
}

function Set-Firmware([string]$path,$asset) {
    if ($path -and [IO.Path]::GetExtension($path).ToLowerInvariant() -notin @(Get-Formats)) {
        Show-Notice ('Допустимые форматы — ' + ((Get-Formats) -join ', ') + '.')
        return
    }
    if ($path -and [IO.Path]::GetExtension($path) -ine '.uf2' -and $state.Drive) {
        $state.Drive = $null
        $address.Text = ''
    }
    $state.SelectedCatalogBin = if ($asset -and $asset.kind -ceq 'esp-app' -and !$asset.export_only -and
        $asset.source -ceq 'cm4ker/omcasm' -and $asset.board -in @(1,2,3,6,8)) {
        @{ Path=$path; Asset=$asset }
    } else { $null }
    $firmware.Text = $path
    Set-Controls
    Refresh-Ports
}

function Add-BleScanRecord($device) {
    if (!$device -or $device.address -notmatch '^(?:[0-9a-f]{2}:){5}[0-9a-f]{2}$' -or
        $device.kind -notin @('meshcore','dfu','ambiguous')) { return }
    $id = $device.address
    $state.BleDevices[$id] = $device
    $safeName = ([string]$device.name -replace '[\p{C}]',' ').Trim()
    if (!$safeName) { $safeName = 'Bluetooth' }
    $kind = switch ($device.kind) {
        'meshcore' { 'MeshCore' }
        'dfu' { 'загрузчик nRF52' }
        'ambiguous' { 'тип не подтверждён' }
    }
    $label = "$safeName · $kind ($id)"
    $state.UpdatingBleRows = $true
    try {
        $row = -1
        for ($i=0; $i -lt $address.Items.Count; $i++) {
            if ($address.Items[$i].EndsWith("($id)",[StringComparison]::OrdinalIgnoreCase)) { $row=$i; break }
        }
        if ($row -lt 0) { $null = $address.Items.Add($label) }
        elseif ($address.Items[$row] -ne $label) { $address.Items[$row] = $label }
    } finally { $state.UpdatingBleRows = $false }
    $status.Text = "Найдено устройств Bluetooth: $($address.Items.Count). Можно выбрать в списке."
    Set-Controls
}

function Select-BleTarget([switch]$Manual) {
    if ($state.UpdatingBleRows -or $method.SelectedIndex -notin @(1,3)) { return }
    $key = Get-Target
    if ($key -notmatch '^(?:[0-9a-f]{2}:){5}[0-9a-f]{2}$') { return }
    $entry = Get-BleObservation $key
    if ($entry.kind -eq 'ambiguous') {
        $status.Text = 'Режим устройства не подтверждён. Повторите поиск Bluetooth.'
        Set-Controls
        return
    }
    if ($state.Process) {
        if ($state.Mode -ne 'BleScan' -or !$entry) { return }
        # The selected row is already shown. Release the WinRT watcher before opening GATT.
        $state.ScanSelection = $key
        $state.ScanStoppedForSelection = $true
        try { if (!$state.Process.HasExited) { $state.Process.Kill() } } catch {}
        Set-Controls
        return
    }
    if (!$entry -and !$Manual) { return }
    $next = if ($entry.kind -eq 'dfu') { 3 } else { 1 }
    if ($state.ActiveBleKey -ne $key) {
        $state.ActiveBleKey = $key
        $state.Device = $null
        $state.AutoCheckKey = ''
        $state.PendingUpdate = $null
        $model.SelectedIndex = 0
    }
    $state.BleModeChanging = $true
    try { $method.SelectedIndex = $next }
    finally { $state.BleModeChanging = $false }
    Set-Controls
    if ($next -eq 1) { Queue-DeviceCheck }
}

$method.Add_SelectedIndexChanged({
    Set-OperationProgress ''
    $state.Drive = $null
    $state.Device = $null
    $state.AutoCheckKey = ''
    $state.WifiModeChosen = $false
    $webCode.Clear()
    $webBoard.SelectedIndex = 0
    $state.WifiCheckKey = ''
    $state.WifiCheckResult = ''
    $wifiProfile.SelectedIndex = 0
    $model.SelectedIndex = 0
    if (!$state.BleModeChanging) {
        $state.ActiveBleKey = ''
        $state.BleDevices = @{}
        $address.Items.Clear()
        $address.Text = ''
        $pin.Clear()
    }
    $addressLabel.Text = @('Выберите COM-порт или USB-диск UF2',
        'Выберите устройство или введите адрес Bluetooth','IP-адрес, порт по умолчанию 5000',
        'Выбран загрузчик Bluetooth. Проверьте модель платы.')[$method.SelectedIndex]
    $extension = Get-FirmwareExtension
    if ($extension -and $extension -notin @(Get-Formats)) { $firmware.Clear() }
    Set-Controls
    Refresh-Ports
})
foreach ($tile in $transportButtons) {
    $tile.Add_Click({
        param($sender,$eventArgs)
        if ($sender.Tag.Mode -eq 1 -and $method.SelectedIndex -eq 3) { return }
        $method.SelectedIndex = $sender.Tag.Mode
    })
}
function Set-WifiProfile {
    if ($method.SelectedIndex -ne 2 -or $state.Process) { return }
    $state.WifiModeChosen = $true
    $webCode.Clear()
    $state.AutoCheckKey = ''
    $state.WifiCheckKey = ''
    $state.WifiCheckResult = ''
    $state.PendingUpdate = $null
    $state.Device = $null
    $deviceTimer.Stop()
    if ($wifiProfile.SelectedIndex -eq 1) {
        if (!(Get-WifiOtaPage $address.Text)) { $address.Text = '' }
        if ((Get-FirmwareExtension) -eq '.mcfd') { Set-Firmware '' }
    } else {
        $webBoard.SelectedIndex = 0
        if ($address.Text -match '[/\\?#@]') { $address.Text = '' }
    }
    Set-Controls
}
$wifiProfile.Add_SelectionChangeCommitted({ Set-WifiProfile })
$address.Add_TextChanged({
    if ($method.SelectedIndex -ge 0 -and !$state.UpdatingBleRows -and !$portLabels.Updating) {
        if ($webCode.Text) { $webCode.Clear() }
        if ($state.WifiCheckKey -and $state.WifiCheckKey -ne (Get-ContextKey)) {
            $state.WifiCheckKey = ''
            $state.WifiCheckResult = ''
        }
        Set-Controls
    }
})
$webBoard.Add_SelectionChangeCommitted({
    if (Test-WifiWeb) {
        # Selection is explicit; a previously attached file may be for another board.
        if ($firmware.Text) { Set-Firmware '' }
        Set-Controls
    }
})
$webCode.Add_TextChanged({
    if ($method.SelectedIndex -eq 2) { Set-Controls }
})
$webCode.Add_KeyDown({
    param($sender,$eventArgs)
    if ($eventArgs.KeyCode -eq 'Enter') { $eventArgs.SuppressKeyPress = $true }
})
$address.Add_SelectionChangeCommitted({
    if ($method.SelectedIndex -in @(1,3)) { Select-BleTarget }
    else { Queue-DeviceCheck }
})
$address.Add_KeyDown({
    param($sender,$eventArgs)
    if ($eventArgs.KeyCode -eq 'Enter' -and $method.SelectedIndex -in @(1,2,3)) {
        $eventArgs.SuppressKeyPress = $true
        if (Test-WifiWeb) { Start-Ota 'WifiWebCheck' }
        elseif ($method.SelectedIndex -eq 2) { Queue-DeviceCheck }
        else { Select-BleTarget -Manual }
    }
})
$method.SelectedIndex = 0

function Select-LocalFirmware([string[]]$formats) {
    $dialog = New-Object Windows.Forms.OpenFileDialog
    try {
        $dialog.Title = 'Выберите прошивку для вашей модели MeshCore'
        $pattern = ($formats | ForEach-Object { '*' + $_ }) -join ';'
        $dialog.Filter = "Файлы прошивки ($pattern)|$pattern"
        if ($dialog.ShowDialog($form) -eq 'OK') {
            Set-OperationProgress ''
            Set-Firmware $dialog.FileName
        }
    } finally { $dialog.Dispose() }
}
$browse.Add_Click({ Select-LocalFirmware @(Get-Formats) })
$clearFile.Add_Click({
    if ((Get-FirmwareExtension) -eq '.uf2' -and $state.Drive) {
        $state.Drive = $null
        $address.Text = ''
    }
    Set-Firmware ''
    Set-OperationProgress ''
    $status.Text = 'Выбор файла снят.'
})

function Select-DfuRole {
    $dialog = New-Object Windows.Forms.Form
    try {
        $dialog.Text = 'Роль прошивки UF2'
        $dialog.Font = $form.Font
        $dialog.Icon = $form.Icon
        $dialog.StartPosition = 'CenterParent'
        $dialog.AutoScaleDimensions = [Drawing.SizeF]::new(96, 96)
        $dialog.AutoScaleMode = 'Dpi'
        $dialog.BackColor = $palette.Surface
        $dialog.ClientSize = [Drawing.Size]::new(375,115)
        $dialog.FormBorderStyle = 'FixedDialog'
        $dialog.MinimizeBox = $false
        $dialog.MaximizeBox = $false
        $null = Add-Control Label "Выберите роль для платы $($model.Text)" 14 16 346 28 $dialog
        $choice = Add-Control Button 'Компаньон' 14 56 164 34 $dialog
        $choice.DialogResult = 'Yes'
        $choice = Add-Control Button 'Репитер' 191 56 164 34 $dialog
        $choice.DialogResult = 'No'
        $result = $dialog.ShowDialog($form)
        if ($result -eq 'Yes') { return 'companion' }
        if ($result -eq 'No') { return 'repeater' }
    } finally { $dialog.Dispose() }
    return ''
}

function Get-AssetDetails($asset) {
    $kind = switch ($asset.format) {
        '.mcfd' { "Дельта: r$($asset.base) → r$($asset.build)" }
        '.uf2' { 'Образ для загрузчика' }
        default { 'Полный образ' }
    }
    $size = if ($asset.size -lt 1024) { "$($asset.size) Б" } else { "$([Math]::Round($asset.size/1024)) КиБ" }
    $details = "$kind · $($asset.format) · $size"
    if ($asset.prerelease) { $details += ' · Предварительный выпуск' }
    if ($asset.issue) { $details += $newline + $asset.issue }
    return $details
}

function Get-CatalogChannel($items, [bool]$testChannel) {
    $items | Where-Object { [bool]$_.prerelease -eq $testChannel }
}

function Show-Catalog($data,[switch]$WebRepeater) {
    $items = @($data.assets | Where-Object { $null -ne $_ -and (!$WebRepeater -or (Test-WifiCatalogAsset $_ $data.source $state.WifiCatalogBoard)) })
    $dialog = New-Object Windows.Forms.Form
    try {
        $dialog.Text = if ($data.source -eq 'cm4ker/omcasm') { 'OMCASM' } else { 'MeshCore-RS' }
        $dialog.Icon = $form.Icon
        $dialog.Font = $form.Font
        $dialog.StartPosition = 'CenterParent'
        $dialog.AutoScaleDimensions = [Drawing.SizeF]::new(96, 96)
        $dialog.AutoScaleMode = 'Dpi'
        $dialog.BackColor = $palette.Surface
        $dialog.FormBorderStyle = 'FixedDialog'
        $dialog.ClientSize = [Drawing.Size]::new(680,345)
        $dialog.MinimizeBox = $false
        $dialog.MaximizeBox = $false
        $summary = if ($WebRepeater) {
            "$($webBoard.Text) · Репитер · Полная .mcfw. Устройство не проверялось."
        } elseif ($data.device.summary) { $data.device.summary } else { "Загрузчик UF2 · $($model.Text)" }
        $heading = Add-Control Label 'Прошивки из GitHub' 18 12 644 34 $dialog
        $heading.Font = [Drawing.Font]::new($dialog.Font.FontFamily, 15)
        $heading.ForeColor = $palette.Ink
        $summaryLabel = Add-Control Label $summary 18 51 644 41 $dialog
        $summaryLabel.ForeColor = $palette.Muted
        $channels = Add-Control Panel '' 18 95 644 35 $dialog
        $released = Add-Control RadioButton 'Релизные' 0 0 318 35 $channels
        $testing = Add-Control RadioButton 'Тестовые' 326 0 318 35 $channels
        foreach ($choice in @($released,$testing)) {
            Set-FilterTheme $choice
        }
        $released.Checked = $true
        $recommendations = Add-Control CheckBox 'Рекомендации' 18 134 295 27 $dialog
        $recommendations.Checked = $true
        $pick = @{ Asset = $null; Open = $false; Recommended = $null; Others = @(); Refreshing = $false }
        $card = Add-Control Panel '' 18 168 644 82 $dialog
        $cardTitle = Add-Control Label '' 14 9 615 25 $card
        $cardTitle.Font = $dialog.Font
        $cardTitle.ForeColor = $palette.Accent
        $cardDetail = Add-Control Label '' 14 37 615 40 $card
        $cardDetail.ForeColor = $palette.Ink
        $more = Add-Control Button 'Другие файлы' 18 263 198 36 $dialog
        $primary = Add-Control Button 'Скачать' 470 263 192 36 $dialog 'Primary'
        $primary.DialogResult = 'OK'
        if (!$WebRepeater -and $method.SelectedIndex -eq 0 -and !(Uses-Uf2Drive)) {
            $roles = Add-Control Button 'Репитер / Компаньон…' 18 305 220 32 $dialog
            $roles.DialogResult = 'Retry'
            $roles.Anchor = 'Bottom, Left'
        }
        $close = Add-Control Button 'Закрыть' 542 305 120 32 $dialog 'Quiet'
        foreach ($button in @($more,$primary,$close)) { $button.Font = $dialog.Font }
        $close.Anchor = 'Bottom, Right'
        $close.DialogResult = 'Cancel'
        $dialog.CancelButton = $close
        $list = Add-Control ListBox '' 18 312 644 181 $dialog
        $list.Visible = $false
        $detail = Add-Control Label '' 18 502 644 52 $dialog
        $detail.ForeColor = $palette.Muted
        $detail.Visible = $false
        $list.Add_SelectedIndexChanged({
            if (!$pick.Refreshing -and $list.SelectedIndex -ge 0 -and $list.SelectedIndex -lt $pick.Others.Count) {
                $pick.Asset = $pick.Others[$list.SelectedIndex]
                $detail.Text = Get-AssetDetails $pick.Asset
                $primary.Enabled = $true
            }
        })
        $toggleMore = {
            $list.Visible = $pick.Open
            $detail.Visible = $pick.Open
            $scale = (Get-UiDpi $dialog) / 96
            $list.Top = [int][Math]::Round($(if ($recommendations.Checked) { 312 } else { 168 }) * $scale)
            $list.Height = [int][Math]::Round($(if ($recommendations.Checked) { 181 } else { 320 }) * $scale)
            $primary.Top = [int][Math]::Round($(if ($recommendations.Checked) { 263 } else { 550 }) * $scale)
            $primary.Left = [int][Math]::Round($(if ($recommendations.Checked) { 470 } else { 350 }) * $scale)
            if ($pick.Open) {
                $dialog.ClientSize = [Drawing.Size]::new($dialog.ClientSize.Width, [Math]::Round(597 * $scale))
                $more.Text = 'Скрыть другие файлы'
                $more.Visible = $recommendations.Checked
                if ($list.SelectedIndex -lt 0 -and $list.Items.Count) { $list.SelectedIndex = 0 }
                $pick.Asset = if ($list.SelectedIndex -ge 0) { $pick.Others[$list.SelectedIndex] } else { $null }
                $detail.Text = if ($pick.Asset) { Get-AssetDetails $pick.Asset } else { 'Нет файлов для выбранных фильтров.' }
            } else {
                $dialog.ClientSize = [Drawing.Size]::new($dialog.ClientSize.Width, [Math]::Round(345 * $scale))
                $more.Visible = $recommendations.Checked
                $more.Text = "Другие файлы ($($pick.Others.Count))"
                $pick.Asset = $pick.Recommended
            }
            $primary.Enabled = $null -ne $pick.Asset
        }
        $refreshChannel = {
            $pick.Refreshing = $true
            try {
                $channelItems = @(Get-CatalogChannel $items $testing.Checked)
                $recommended = if ($recommendations.Checked -and !$WebRepeater -and !$data.device.factory -and
                    !$data.device.uf2 -and $data.device.board -gt 0 -and $data.device.role -in @(1,2)) {
                    $channelItems | Where-Object { !$_.issue -and $_.source -ceq $data.source -and $_.board -eq $data.device.board -and
                        $_.role -eq $data.device.role } | Select-Object -First 1
                }
                $card.BackColor = $palette.Field
                $cardDetail.Text = ''
                if ($recommended) {
                     $cardTitle.Text = if ($WebRepeater -or $data.device.factory) { "Доступно · $($recommended.tag)" } else { "Рекомендуем · $($recommended.tag)" }
                    $cardDetail.Text = Get-AssetDetails $recommended
                    $card.BackColor = $palette.AccentLight
                } elseif (!$WebRepeater -and $data.latest_installed) {
                    $cardTitle.Text = 'Установлена последняя версия'
                    if (!$channelItems.Count) {
                        $cardDetail.Text = if ($testing.Checked) { 'Тестовых файлов нет.' } else { 'Релизных файлов нет.' }
                    }
                } elseif (!$channelItems.Count) {
                    $cardTitle.Text = if ($testing.Checked) { 'Тестовых файлов для этой модели и роли нет.' } else { 'Релизных файлов для этой модели и роли нет.' }
                } else {
                    $cardTitle.Text = 'Подходящего обновления нет'
                    $cardDetail.Text = 'Откройте другие файлы, чтобы посмотреть причины.'
                }
                $pick.Recommended = $recommended
                $pick.Others = @($channelItems | Where-Object { $_ -ne $recommended })
                $list.Items.Clear()
                $detail.Text = ''
                foreach ($asset in $pick.Others) {
                    $badge = if ($asset.issue) { ' · архив' } else { '' }
                    $null = $list.Items.Add("$($asset.tag) · $($asset.format)$badge")
                }
                $more.Enabled = [bool]$pick.Others.Count
                $card.Visible = $recommendations.Checked
                $pick.Open = !$recommendations.Checked -or !$recommended
                & $toggleMore
            } finally { $pick.Refreshing = $false }
        }
        $released.Add_CheckedChanged({ if ($released.Checked) { & $refreshChannel } })
        $testing.Add_CheckedChanged({ if ($testing.Checked) { & $refreshChannel } })
        $recommendations.Add_CheckedChanged({ & $refreshChannel })
        $more.Add_Click({ $pick.Open = -not $pick.Open; & $toggleMore })
        & $refreshChannel
        $result = $dialog.ShowDialog($form)
        if ($result -eq 'Retry') { return @{ ChooseRole = $true } }
        if ($result -eq 'OK' -and $pick.Asset) {
            return $pick.Asset
        }
    } finally { $dialog.Dispose() }
    return $null
}

function Select-Uf2Disk {
    if ($state.Process) { return }
    $dialog = New-Object Windows.Forms.FolderBrowserDialog
    try {
        $dialog.Description = 'Выберите сам диск загрузчика UF2, например E:\'
        $dialog.ShowNewFolderButton = $false
        if ($dialog.ShowDialog($form) -ne 'OK') { return }
        $state.PendingRoot = $dialog.SelectedPath
        Start-Engine 'Uf2Info' 'nrf_flash.py' @('inspect',$state.PendingRoot)
    } finally { $dialog.Dispose() }
}

function Start-Engine([string]$mode,[string]$scriptName,[string[]]$arguments,[string]$uploadCode) {
    $start = New-Object Diagnostics.ProcessStartInfo
    $start.FileName = $exe
    $start.WorkingDirectory = $appDirectory
    $start.Arguments = (@('-X','utf8','-u',(Join-Path $appDirectory "engine\$scriptName")) + $arguments | ForEach-Object { Quote-Argument $_ }) -join ' '
    $start.UseShellExecute = $false
    $start.CreateNoWindow = $true
    $start.RedirectStandardOutput = $true
    $start.RedirectStandardError = $true
    $start.StandardOutputEncoding = [Text.Encoding]::UTF8
    $start.StandardErrorEncoding = [Text.Encoding]::UTF8
    $start.EnvironmentVariables['PYTHONIOENCODING'] = 'utf-8'
    $start.EnvironmentVariables['PYTHONUNBUFFERED'] = '1'
    $start.EnvironmentVariables['OTA_APP_REPORT_PROGRESS'] = '1'
    if ($uploadCode) { $start.RedirectStandardInput = $true }
    Start-EngineProcess $mode $start $uploadCode
}

function Start-EngineProcess([string]$mode, [Diagnostics.ProcessStartInfo]$start, [string]$uploadCode) {
    $log.Clear()
    $state.BluetoothErrorText = ''
    $state.Verification = ''
    $state.DfuResetOutcome = ''
    $state.DfuResetError = ''
    $tips.SetToolTip($status, '')
    Set-OperationProgress $operationTitles[$mode]
    try { $state.Process = [Diagnostics.Process]::Start($start) }
    catch {
        Set-OperationProgress 'Не удалось начать операцию' -Failed
        $status.Text = 'Не удалось запустить утилиту MeshCore.'
        $log.AppendText($_.Exception.Message + $newline)
        Save-OperationJournal $operationTitles[$mode] $status.Text $log.Text
        Show-Notice ($status.Text + ' ' + $_.Exception.Message)
        return
    }
    if ($uploadCode) {
        try { $state.Process.StandardInput.WriteLine($uploadCode) }
        catch { $log.AppendText('Не удалось передать код утилите.' + $newline) }
        finally { $state.Process.StandardInput.Close() }
    }
    $state.Mode = $mode
    $state.Text = ''
    $state.Output = $state.Process.StandardOutput.ReadLineAsync()
    $state.Errors = $state.Process.StandardError.ReadLineAsync()
    $status.Text = 'Подготовка…'
    Set-Controls
    $timer.Start()
}

function Get-WindowsDownloads {
    # Query the actual Known Folder, including Explorer's moved/network location.
    # Compile only on first use, never at GUI startup.
    if (!$script:windowsDownloads) {
        try {
            if (-not ('OtaAppDownloadFolder' -as [type])) {
                Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class OtaAppDownloadFolder {
    [DllImport("shell32.dll", ExactSpelling = true)]
    private static extern int SHGetKnownFolderPath(ref Guid id, uint flags, IntPtr token, out IntPtr path);
    public static string Get() {
        Guid id = new Guid("374DE290-123F-4565-9164-39C4925E467B");
        IntPtr path = IntPtr.Zero;
        try {
            // KF_FLAG_DONT_VERIFY: a redirected folder may not exist yet.
            return SHGetKnownFolderPath(ref id, 0x4000, IntPtr.Zero, out path) == 0
                ? Marshal.PtrToStringUni(path) : null;
        } finally { if (path != IntPtr.Zero) Marshal.FreeCoTaskMem(path); }
    }
}
'@
            }
            $script:windowsDownloads = [OtaAppDownloadFolder]::Get()
        } catch { } # Registry covers constrained hosts without Add-Type.
        if (!$script:windowsDownloads) {
            $locations = Get-ItemProperty -LiteralPath 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders' -ErrorAction SilentlyContinue
            $downloadKey = '{374DE290-123F-4565-9164-39C4925E467B}'
            if ($locations -and $locations.$downloadKey) {
                $configured = [Environment]::ExpandEnvironmentVariables([string]$locations.$downloadKey)
                if ([IO.Path]::IsPathRooted($configured)) { $script:windowsDownloads = $configured }
            }
        }
        if (!$script:windowsDownloads) {
            $script:windowsDownloads = Join-Path ([Environment]::GetFolderPath('UserProfile')) 'Downloads'
        }
    }
    return $script:windowsDownloads
}

function Get-DownloadDirectory {
    # The engine creates folders as needed and reports write errors to the UI.
    return Join-Path (Get-WindowsDownloads) 'ota-app\Firmware'
}

function Get-LegacyDownloadDirectory {
    return Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'ota-app\Firmware'
}

function Get-LibraryBrowseDirectory([string]$directory,[string]$legacy,[string]$source,$asset) {
    $branch = switch -CaseSensitive ($source) {
        'cm4ker/omcasm' { 'library-omcasm' }
        'meshcore-dev/MeshCore' { 'meshcore-official' }
        'YaziAranea/MeshCore' { 'yaziaranea-smartui' }
        default { 'library' }
    }
    $root = Join-Path $directory $branch
    if (!$asset -or $asset.tag -cnotmatch '^[A-Za-z0-9](?:[A-Za-z0-9._-]{0,94}[A-Za-z0-9])?\z') { return $root }
    $current = Join-Path $root "release-$($asset.tag)"
    if ($asset.path) {
        # A conflicting legacy file may remain in its original folder. Accept
        # only its exact library/release directory, not arbitrary engine paths.
        $old = Join-Path (Join-Path $legacy $branch) "release-$($asset.tag)"
        $selectedFolder = [IO.Path]::GetDirectoryName([IO.Path]::GetFullPath([string]$asset.path))
        if ([string]::Equals($selectedFolder,$old,[StringComparison]::OrdinalIgnoreCase)) { return $old }
    }
    return $current
}

function Open-LibraryFolder($source,$asset,$owner) {
    try {
        $path = Get-LibraryBrowseDirectory (Get-DownloadDirectory) (Get-LegacyDownloadDirectory) $source $asset
        $null = [IO.Directory]::CreateDirectory($path)
        $start = New-Object Diagnostics.ProcessStartInfo
        $start.FileName = $path
        $start.UseShellExecute = $true
        $start.Verb = 'open'
        $process = [Diagnostics.Process]::Start($start)
        if ($process) { $process.Dispose() }
    } catch {
        $null = [Windows.Forms.MessageBox]::Show($owner,"Не удалось открыть папку прошивок.`n$($_.Exception.Message)",'MeshCore OTA','OK','Warning')
    }
}

function Save-OperationJournal([string]$operation, [string]$result, [string]$transcript, [switch]$Quiet) {
    if (!$saveJournal.Checked) { return }
    try {
        $directory = Get-WindowsDownloads
        $null = [IO.Directory]::CreateDirectory($directory)
        $now = [DateTime]::Now
        $name = 'ota-app-' + $now.ToString('yyyyMMdd-HHmmss-fff') + '-' + [Guid]::NewGuid().ToString('N').Substring(0,6) + '.txt'
        $destination = Join-Path $directory $name
        $transportName = if (Test-WifiWeb) { 'Wi-Fi · Репитер (веб)' } elseif ($method.SelectedIndex -eq 2) { 'Wi-Fi · Компаньон (TCP)' } else { $method.Text }
        $heading = @('ota-app 1.5.0', $now.ToString('yyyy-MM-dd HH:mm:ss'), "$operation · $transportName", $result, '')
        [IO.File]::WriteAllText($destination, ($heading -join $newline) + $newline + $transcript.TrimEnd() + $newline, [Text.UTF8Encoding]::new($false))
        if (!$Quiet) { $log.AppendText("Журнал сохранён в Загрузки · $name$newline") }
    } catch {
        $log.AppendText("Не удалось сохранить журнал в Загрузки · $($_.Exception.Message)$newline")
    }
}

function Start-Library([string]$operation, [string[]]$arguments) {
    if (!$state.Process) {
        Start-Engine $operation 'firmware_library.py' (@('--directory',(Get-DownloadDirectory),'--legacy-directory',(Get-LegacyDownloadDirectory),'--source',$state.LibrarySource) + $arguments)
    }
}

$offline.Add_Click({
    $source = Select-FirmwareSource
    if (!$source) { return }
    $state.LibrarySource = $source
    $device = if ($state.DeviceKey -eq (Get-ContextKey) -and -not $state.Drive -and $method.SelectedIndex -ne 3) {
        $state.Device
    } else { $null }
    $nrfIds = @{'t-echo'=4; 'promicro'=5; 'heltec-t114'=7; 'heltec-t096'=9}
    $slug = Get-Board
    $boardId = if ($slug) { [int]$nrfIds[$slug] } else { 0 }
    $formats = if ($state.Drive) { @('.uf2') } else { @(Get-Formats) }
    $context = @{ device=$device; board=$boardId; formats=@($formats); browse_all=$true; usb=$method.SelectedIndex -eq 0 -and !$state.Drive }
    if (Test-WifiWeb) {
        $context.device = $null
        $context.board = Get-WifiWebBoard
        if ($context.board) { $context.role = 1 }
    }
    $encoded = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes((ConvertTo-Json -InputObject $context -Depth 6 -Compress)))
    Start-Library 'Library' @('list',$encoded)
})

function New-LibraryDialog([string]$title, [int]$width, [int]$height) {
    $dialog = New-Object Windows.Forms.Form
    $dialog.Text = $title
    $dialog.Icon = $form.Icon
    $dialog.Font = $form.Font
    $dialog.StartPosition = 'CenterParent'
    $dialog.AutoScaleDimensions = [Drawing.SizeF]::new(96, 96)
    $dialog.AutoScaleMode = 'Dpi'
    $dialog.BackColor = $palette.Surface
    $dialog.FormBorderStyle = 'FixedDialog'
    $dialog.ClientSize = [Drawing.Size]::new($width,$height)
    $dialog.MinimizeBox = $false
    $dialog.MaximizeBox = $false
    $heading = Add-Control Label $title 18 12 ($width-36) 34 $dialog
    $heading.Font = $sectionFont
    $heading.ForeColor = $palette.Ink
    return $dialog
}

function Show-Library($data,[switch]$TestLayout) {
    $items = @($data.files | Where-Object { $null -ne $_ })
    $deltas = @($items | Where-Object format -eq '.mcfd')
    $visible = @{ Rows = @() }
    $sourceLabel = Get-FirmwareSourceLabel $data.source
    $dialog = New-LibraryDialog "Офлайн-библиотека · $sourceLabel" 680 473
    try {
        $null = Add-Control Label "Сохранено $($data.total) · Доступно в этом режиме $($items.Count)" 18 52 644 24 $dialog
        $note = if ($data.device) { $data.device } else { 'Проверьте устройство, чтобы подобрать прошивку по модели и сборке.' }
        $details = Add-Control Label $note 18 80 644 36 $dialog
        $details.ForeColor = $palette.Muted
        $onlyDelta = Add-Control CheckBox "Только дельты .mcfd ($($deltas.Count))" 18 115 644 28 $dialog
        $onlyDelta.Enabled = $deltas.Count -gt 0
        if (!$TestLayout -and $method.SelectedIndex -eq 0 -and !(Uses-Uf2Drive)) {
            $onlyDelta.Width = 358
            $roles = Add-Control Button 'Репитер / Компаньон…' 422 115 240 28 $dialog
            $roles.DialogResult = 'Ignore'
        }
        $list = Add-Control ListBox '' 18 151 644 204 $dialog
        $empty = if ($data.total) { 'Нет сохранённых прошивок с выбранными фильтрами.' } else {
            'Скачайте набор заранее, чтобы прошивать без интернета.'
        }
        $fileDetails = Add-Control Label $empty 18 366 644 51 $dialog
        $fileDetails.ForeColor = $palette.Muted
        $use = Add-Control Button 'Выбрать' 502 422 160 35 $dialog 'Primary'
        $use.DialogResult = 'OK'
        $use.Enabled = $false
        $download = Add-Control Button 'Скачать набор…' 18 422 178 35 $dialog
        $download.DialogResult = 'Retry'
        $openFolder = Add-Control Button 'Открыть папку' 204 422 174 35 $dialog
        $openFolder.Add_Click({
            $asset = if ($list.SelectedIndex -ge 0) { $visible.Rows[$list.SelectedIndex] } else { $null }
            Open-LibraryFolder $data.source $asset $dialog
        })
        $close = Add-Control Button 'Закрыть' 386 422 108 35 $dialog 'Quiet'
        $close.DialogResult = 'Cancel'
        $dialog.CancelButton = $close
        $list.Add_SelectedIndexChanged({
            if ($list.SelectedIndex -lt 0) {
                $use.Enabled = $false
                $fileDetails.Text = $empty
                return
            }
            $asset = $visible.Rows[$list.SelectedIndex]
            $description = @($asset.name,"Выпуск $($asset.tag)")
            if ($asset.issue) {
                $prefix = if ($asset.enabled) { 'Только через USB-загрузчик · ' } else { '' }
                $description += "$prefix$($asset.issue)"
            }
            $fileDetails.Text = $description -join $newline
            $selectable = $asset.enabled -and !$asset.export_only -and
                ($asset.source -cnotin @('meshcore-dev/MeshCore','YaziAranea/MeshCore') -or
                    ($method.SelectedIndex -eq 0 -or $asset.format -eq '.uf2' -and $method.SelectedIndex -eq 3)) -and
                ($asset.format -ne '.bin' -or ($method.SelectedIndex -eq 0 -and !(Uses-Uf2Drive)))
            $use.Text = if ($selectable) { 'Выбрать' } else { 'К файлу' }
            $use.Enabled = $true
            $visible.Selectable = $selectable
        })
        $list.Add_DoubleClick({ if ($use.Enabled) { $use.PerformClick() } })
        $refresh = {
            $selected = if ($list.SelectedIndex -ge 0) { $visible.Rows[$list.SelectedIndex] } else { $null }
            $visible.Rows = @(if ($onlyDelta.Checked) { $deltas } else { $items })
            $list.BeginUpdate()
            try {
                $list.Items.Clear()
                foreach ($asset in $visible.Rows) { $null = $list.Items.Add($asset.label) }
                if ($visible.Rows.Count) {
                    $list.SelectedIndex = [Math]::Max(0, [array]::IndexOf($visible.Rows, $selected))
                }
            } finally { $list.EndUpdate() }
        }
        $onlyDelta.Add_CheckedChanged($refresh)
        & $refresh
        if ($TestLayout) {
            if (!$openFolder.Enabled -or $download.Right -gt $openFolder.Left -or
                $openFolder.Right -gt $close.Left -or $openFolder.Bottom -gt $dialog.ClientSize.Height) {
                throw 'Offline library folder button is missing or overlaps another control.'
            }
            return
        }
        $answer = $dialog.ShowDialog($form)
        if ($answer -eq 'Retry') { return @{ download = $true } }
        if ($answer -eq 'Ignore') { return @{ roles = $true } }
        if ($answer -eq 'OK' -and $use.Enabled -and $list.SelectedIndex -ge 0) {
            $asset = $visible.Rows[$list.SelectedIndex]
            if (!$visible.Selectable) { Open-LibraryFolder $data.source $asset $form; return }
            return @{ asset = $asset }
        }
    } finally { $dialog.Dispose() }
}

function Show-LibraryIndex($data) {
    $versions = @($data.versions)
    $boardIds = @(0) + @($data.boards.PSObject.Properties | Sort-Object Value | ForEach-Object { [int]$_.Name })
    $roleIds = @(0,2,1,3)
    $sourceLabel = Get-FirmwareSourceLabel $data.source
    $dialog = New-LibraryDialog "Скачать набор · $sourceLabel" 560 333
    try {
        $null = Add-Control Label 'Выпуск' 18 52 524 22 $dialog
        $version = Add-Control ComboBox '' 18 77 524 27 $dialog
        $version.DropDownStyle = 'DropDownList'
        foreach ($release in $versions) {
            $suffix = if ($release.prerelease) { ' · предварительный' } else { '' }
            $null = $version.Items.Add("$($release.tag)$suffix")
        }
        $null = Add-Control Label 'Модель' 18 118 524 22 $dialog
        $boardPick = Add-Control ComboBox '' 18 143 524 27 $dialog
        $boardPick.DropDownStyle = 'DropDownList'
        $null = $boardPick.Items.Add('Все платы')
        foreach ($id in $boardIds | Select-Object -Skip 1) {
            $null = $boardPick.Items.Add($data.boards.PSObject.Properties["$id"].Value)
        }
        $null = Add-Control Label 'Роль' 18 184 524 22 $dialog
        $rolePick = Add-Control ComboBox '' 18 209 524 27 $dialog
        $rolePick.DropDownStyle = 'DropDownList'
        $rolePick.Items.AddRange(@('Все роли','Компаньон','Репитер','Сервер'))
        $summary = Add-Control Label '' 18 248 524 28 $dialog
        $summary.ForeColor = $palette.Muted
        $download = Add-Control Button 'Скачать' 377 282 165 35 $dialog 'Primary'
        $download.DialogResult = 'OK'
        $close = Add-Control Button 'Закрыть' 253 282 115 35 $dialog 'Quiet'
        $close.DialogResult = 'Cancel'
        $dialog.CancelButton = $close
        $boardPick.SelectedIndex = $rolePick.SelectedIndex = 0
        if ($versions.Count) { $version.SelectedIndex = 0 }
        if (Test-WifiWeb) {
            $boardPick.SelectedIndex = [Math]::Max(0,[array]::IndexOf($boardIds,[int](Get-WifiWebBoard)))
            $rolePick.SelectedIndex = [array]::IndexOf($roleIds,1)
        } elseif ($state.Device -and $state.DeviceKey -eq (Get-ContextKey)) {
            $boardPick.SelectedIndex = [Math]::Max(0,[array]::IndexOf($boardIds,[int]$state.Device.board))
            $rolePick.SelectedIndex = [Math]::Max(0,[array]::IndexOf($roleIds,[int]$state.Device.role))
        }
        $refresh = {
            if ($version.SelectedIndex -lt 0) { $download.Enabled = $false; $summary.Text = 'Нет доступных выпусков.'; return }
            $boardId = $boardIds[$boardPick.SelectedIndex]
            $roleId = $roleIds[$rolePick.SelectedIndex]
            $files = @($versions[$version.SelectedIndex].assets | Where-Object {
                (!$boardId -or $_.board -eq $boardId) -and (!$roleId -or $_.role -eq $roleId)
            })
            $download.Enabled = $files.Count -gt 0
            $summary.Text = if ($files.Count) {
                $size = ($files | Measure-Object size -Sum).Sum / 1MB
                'Файлов: {0} · {1:N1} МиБ' -f $files.Count,$size
            } else { 'Для выбранной модели и роли файлов нет.' }
        }
        foreach ($box in @($version,$boardPick,$rolePick)) { $box.Add_SelectedIndexChanged($refresh) }
        & $refresh
        if ($dialog.ShowDialog($form) -eq 'OK' -and $download.Enabled) {
            return @($versions[$version.SelectedIndex].tag, $boardIds[$boardPick.SelectedIndex], $roleIds[$rolePick.SelectedIndex])
        }
    } finally { $dialog.Dispose() }
}

function Get-DetectedCatalogBoard($device) {
    if (!$device) { return 0 }
    if (!$device.text_only) { return [int]$device.board }
    switch -Exact ($device.model) {
        'Heltec V4' {1} 'Heltec V4 OLED' {1} 'Heltec V4.3 OLED' {1}
        'Heltec V3' {2} 'Seeed XIAO ESP32-C6' {3} 'XIAO ESP32-C6' {3}
        'Heltec Wireless Paper' {6} 'LilyGO T3-S3' {8} default {0}
    }
}

function Get-ExactExternalModel([string]$name) {
    # Never map different revisions or regional boards to one family.
    $name = ($name.Trim() -replace '_',' ' -replace '\s+',' ').ToLowerInvariant()
    switch ($name) {
        'heltec v4 oled' { return 'heltec v4' }
        'heltec v4.3 oled' { return 'heltec v4.3' }
        default { return $name }
    }
}

function Test-DownloadedAsset($asset,[string]$path,$device,[bool]$external) {
    if (!$asset -or $asset.export_only -or $asset.issue -or !$path -or ![IO.File]::Exists($path) -or [IO.Path]::GetFileName($path) -cne $asset.name) { return $false }
    $extension = [IO.Path]::GetExtension($path).ToLowerInvariant()
    if ($extension -cne $asset.format -or $extension -notin @(Get-Formats)) { return $false }
    if (Test-WifiWeb) {
        return !$external -and (Test-WifiCatalogAsset $asset $asset.source (Get-WifiWebBoard))
    }
    if ($external) {
        if ($asset.source -cnotin @('meshcore-dev/MeshCore','YaziAranea/MeshCore')) { return $false }
        if ($extension -eq '.uf2') {
            if ($method.SelectedIndex -notin @(0,3)) { return $false }
            if ($device) { return (Get-DetectedCatalogBoard $device) -in @(4,5,7,9,10) -and $device.role -eq $asset.role -and
                (Get-ExactExternalModel $device.model) -ceq (Get-ExactExternalModel $asset.model) }
            return [bool](Get-ExactExternalModel $asset.model)
        }
        if ($method.SelectedIndex -ne 0 -or (Uses-Uf2Drive) -or $extension -ne '.bin') { return $false }
        if (!$device) { return $true }
        if ($device.role -notin @(1,2) -or $device.role -ne $asset.role) { return $false }
        $modelName = Get-ExactExternalModel $device.model
        if (!$modelName -or $modelName -cne (Get-ExactExternalModel $asset.model)) { return $false }
        if ($extension -eq '.uf2') { return (Get-DetectedCatalogBoard $device) -in @(4,5,7,9,10) }
        # Selection is independent from the flash gate. Non-installable
        # files still appear in the field with the specific reason.
        return $extension -eq '.bin' -and !(Uses-Uf2Drive)
    }
    if ($asset.source -cnotin @('cm4ker/meshcore-rs','cm4ker/omcasm')) { return $false }
    if ($extension -eq '.bin') {
        return $asset.source -ceq 'cm4ker/omcasm' -and $asset.kind -ceq 'esp-app' -and $asset.board -in @(1,2,3,6,8) -and
            $method.SelectedIndex -eq 0 -and !(Uses-Uf2Drive)
    }
    $board = Get-DetectedCatalogBoard $device
    if (($board -gt 0 -and $board -ne $asset.board) -or
        ($device -and $device.role -in @(1,2) -and $device.role -ne $asset.role)) { return $false }
    if ($extension -eq '.mcfd' -and (!$device -or !$device.build -or $device.build -ne $asset.base)) { return $false }
    return $true
}

function Test-DownloadSerialPresent {
    if ($method.SelectedIndex -ne 0 -or (Uses-Uf2Drive)) { return $true }
    $selected = Get-Target
    if (!$selected) { return $true } # Catalog downloads without a selected port are allowed.
    try { return $selected -in @([IO.Ports.SerialPort]::GetPortNames()) } catch { return $false }
}

function Complete-FirmwareDownload($data,[bool]$external) {
    $request = $state.PendingDownload
    $state.PendingDownload = $null
    if ($request -and $request.Key -eq (Get-ContextKey) -and (Test-DownloadSerialPresent)) {
        $device = if ($state.DeviceKey -eq (Get-ContextKey)) { $state.Device } else { $null }
        if (Test-DownloadedAsset $request.Asset $data.path $device $external) {
            Set-Firmware $data.path $request.Asset
            $status.Text = if ($external -and $request.Asset.name -like '*-update.bin') {
                'BIN сохранён и выбран. Совместимость проверяется перед записью через ESP.'
            } else { 'Файл из GitHub сохранён и выбран.' }
            return
        }
    }
    $status.Text = if ($request.Asset.export_only) { 'Файл сохранён для ручного использования. Программа не прошивает этот формат.' }
        else { 'Файл сохранён в «Загрузки», но не выбран для текущего подключения.' }
    $log.AppendText($data.path + $newline)
}

function Get-FirmwareSourceLabel([string]$source) {
    switch -CaseSensitive ($source) {
        'cm4ker/omcasm' {'OMCASM'}
        'meshcore-dev/MeshCore' {'MeshCore · meshcore-dev (официальный)'}
        'YaziAranea/MeshCore' {'MeshCore · YaziAranea'}
        default {'MeshCore-RS'}
    }
}

function Show-UsbCatalog($data,[switch]$TestLayout) {
    $project = Get-FirmwareSourceLabel $data.source
    $external = [bool]$data.external
    $dialog = New-LibraryDialog "Прошивки из GitHub · $project" 690 478
    try {
        $note = if ($external) {'Совместимые файлы доступны для USB, но не для MeshCore-RS OTA.'}
            else {'Можно скачать без подключения платы. Выбор файла не запускает прошивку.'}
        $null = Add-Control Label $note 18 53 652 23 $dialog
        $null = Add-Control Label 'Роль' 18 86 260 19 $dialog
        $null = Add-Control Label 'Модель' 300 86 370 19 $dialog
        $rolePanel = Add-Control Panel '' 18 108 270 35 $dialog
        $companion = Add-Control RadioButton 'Компаньон' 0 0 128 33 $rolePanel
        $repeater = Add-Control RadioButton 'Репитер' 133 0 130 33 $rolePanel
        $allRoles = Add-Control RadioButton 'Все' 202 0 66 33 $rolePanel
        $allRoles.Visible = $data.source -ceq 'cm4ker/omcasm'
        if ($data.source -ceq 'cm4ker/omcasm') { $companion.Width = 103; $repeater.Left = 103; $repeater.Width = 86 }
        $room = Add-Control RadioButton 'Сервер' 180 0 84 33 $rolePanel
        $room.Visible = $external -and $data.source -eq 'meshcore-dev/MeshCore'
        if ($room.Visible) {
            $companion.Width = 105
            $repeater.Left = 109
            $repeater.Width = 68
        }
        if ($data.source -eq 'YaziAranea/MeshCore') {
            $companion.Text = 'SmartUI'
            $repeater.Visible = $false
        }
        $model = Add-Control ComboBox '' 300 109 370 31 $dialog
        $model.DropDownStyle = 'DropDownList'
        $modelIds = @(0) + @($data.boards.PSObject.Properties | Sort-Object Value | ForEach-Object { [int]$_.Name })
        $null = $model.Items.Add('Все модели')
        foreach ($id in $modelIds | Select-Object -Skip 1) { $null = $model.Items.Add($data.boards.PSObject.Properties["$id"].Value) }
        $channelPanel = Add-Control Panel '' 18 152 310 33 $dialog
        $released = Add-Control RadioButton 'Релизные' 0 0 140 32 $channelPanel
        $testing = Add-Control RadioButton 'Тестовые' 148 0 140 32 $channelPanel
        foreach ($choice in @($companion,$repeater,$room,$allRoles,$released,$testing)) {
            Set-FilterTheme $choice
        }
        $model.SelectedIndex = 0
        $companion.Checked = $true
        if ($data.source -ceq 'cm4ker/omcasm') { $allRoles.Checked = $true }
        $released.Checked = $true
        if (!@($data.versions | Where-Object { !$_.prerelease }).Count -and
            @($data.versions | Where-Object prerelease).Count) { $testing.Checked = $true }
        $recommendations = Add-Control CheckBox 'Рекомендации' 334 151 336 28 $dialog
        $recommendations.Checked = $true
        $device = if (!$TestLayout -and $state.DeviceKey -eq (Get-ContextKey)) { $state.Device } else { $null }
        $detectedBoard = Get-DetectedCatalogBoard $device
        if ($external) {
            $detectedBoard = 0
            $deviceModel = if ($device) { Get-ExactExternalModel $device.model } else { '' }
            if ($deviceModel) {
                $matchesModel = @($data.boards.PSObject.Properties | Where-Object { (Get-ExactExternalModel $_.Value) -ceq $deviceModel })
                if ($matchesModel.Count -eq 1) { $detectedBoard = [int]$matchesModel[0].Name }
            }
        }
        if ($detectedBoard -and $device.role -in @(1,2) -and $device.role -in @(if ($external) { $data.roles } else { 1;2 })) {
            $model.SelectedIndex = [Math]::Max(0,[array]::IndexOf($modelIds,[int]$detectedBoard))
            if ($data.source -cne 'cm4ker/omcasm' -and $device.role -eq 1) { $repeater.Checked = $true }
        }
        $list = Add-Control ListBox '' 18 196 652 178 $dialog
        $summary = Add-Control Label '' 18 385 652 38 $dialog
        $close = Add-Control Button 'Закрыть' 408 429 120 31 $dialog 'Quiet'
        $close.DialogResult = 'Cancel'
        $dialog.CancelButton = $close
        $download = Add-Control Button 'Скачать' 538 429 132 31 $dialog 'Primary'
        $download.DialogResult = 'OK'
        $dialog.AcceptButton = $download
        if (!$external -and $device.build -and $device.role -in @(1,2) -and (Get-Target)) {
            $recommend = Add-Control Button 'Подобрать для платы' 18 429 194 31 $dialog 'Quiet'
            $recommend.DialogResult = 'Retry'
        }
        $values = @{Rows=@()}
        $refresh = {
            $needed = $modelIds[$model.SelectedIndex]
            $roleId = if ($allRoles.Checked) { 0 } elseif ($room.Checked) { 3 } elseif ($repeater.Checked) { 1 } else { 2 }
            $formats = if ($external -or $data.source -ceq 'cm4ker/omcasm') { @('.bin','.uf2','.zip','.mcfw') } else { @('.mcfw','.uf2') }
            $values.Rows = @(foreach ($v in $data.versions) {
                if ([bool]$v.prerelease -ne $testing.Checked) { continue }
                $v.assets | Where-Object { (!$roleId -or $_.role -eq $roleId -or $_.kind -ceq 'installer') -and $_.format -in $formats -and (!$needed -or $_.board -eq $needed -or $_.kind -ceq 'installer') }
            })
            $list.Items.Clear()
            $recommended = if ($recommendations.Checked -and $device -and $detectedBoard -and $needed -eq $detectedBoard -and $device.role -eq $roleId) {
                $values.Rows | Where-Object {
                    $_.source -ceq $data.source -and (!$external -or ($_.format -eq '.bin' -and
                        ($_.name -like '*-merged.bin' -or ($_.name -like 'Heltec_v3_*.bin' -and
                        (Get-DetectedCatalogBoard $device) -eq 2))) -or ($_.format -eq '.uf2' -and
                        (Get-DetectedCatalogBoard $device) -in @(4,5,7,9,10)))
                } | Select-Object -First 1
            }
            foreach ($asset in $values.Rows) {
                $badge = if ($asset.export_only) { 'Только скачать · ' } elseif ($recommended -and $asset -eq $recommended) { 'Рекомендация · ' } else { '' }
                [void]$list.Items.Add("$badge$($asset.tag)  ·  $($asset.name)")
            }
            if ($recommended) { $list.SelectedIndex = [array]::IndexOf($values.Rows,$recommended) }
            elseif ($list.Items.Count) { $list.SelectedIndex = 0 }
            $download.Enabled = $list.SelectedIndex -ge 0
            $summary.Text = if ($values.Rows.Count -and $external) { "Файлов: $($values.Rows.Count). Сохранение в системные «Загрузки»." }
                            elseif ($values.Rows.Count) { "Файлов: $($values.Rows.Count). Полные образы. Дельты подбираются для подключённой платы." }
                            elseif ($testing.Checked) { 'Нет тестовых файлов для выбранных фильтров.' }
                            else { 'Нет релизных файлов. Можно посмотреть вкладку «Тестовые».' }
        }
        $model.Add_SelectedIndexChanged($refresh)
        $recommendations.Add_CheckedChanged($refresh)
        foreach ($radio in @($companion,$repeater,$room,$allRoles,$released,$testing)) { $radio.Add_CheckedChanged($refresh) }
        $list.Add_SelectedIndexChanged({ $download.Enabled = $list.SelectedIndex -ge 0 })
        $list.Add_DoubleClick({ if ($download.Enabled) { $download.PerformClick() } })
        & $refresh
        if ($TestLayout) {
            if ($values.Rows.Count -ne 1 -or $values.Rows[0].name -ne 'comp.mcfw' -or !$download.Enabled) {
                throw 'Default USB catalog should list only full companion release images.'
            }
            if ($companion.BackColor -ne $palette.Accent -or $companion.ForeColor -ne $palette.Surface -or
                $repeater.FlatAppearance.BorderColor -ne $palette.ActionEdge -or $repeater.ForeColor -ne $palette.Accent) {
                throw 'Catalog must visibly distinguish selected and unselected filter buttons.'
            }
            $repeater.Checked = $true
            if ($values.Rows.Count -ne 1 -or $values.Rows[0].name -ne 'rep.mcfw') { throw 'USB catalog repeater filter failed.' }
            $testing.Checked = $true
            if ($values.Rows.Count -ne 1 -or $values.Rows[0].name -ne 'test.mcfw') { throw 'USB catalog test channel filter failed.' }
            $model.SelectedIndex = 2
            if ($values.Rows.Count -or $download.Enabled) { throw 'USB catalog must disable download when the model does not match.' }
            if ($download.BackColor -ne $palette.Disabled -or $download.FlatAppearance.BorderColor -ne $palette.Stroke) {
                throw 'Unavailable catalog downloads must use the disabled button style.'
            }
            return
        }
        $answer = $dialog.ShowDialog($form)
        if ($answer -eq 'Retry' -and $device.build) { return @{ Recommend=$true } }
        if ($answer -eq 'OK' -and $list.SelectedIndex -ge 0) { return @{ Asset=$values.Rows[$list.SelectedIndex] } }
    } finally { $dialog.Dispose() }
}

function Select-FirmwareSource {
    $dialog = New-Object Windows.Forms.Form
    try {
        $dialog.Text = 'Источник прошивок'
        $dialog.Font = $form.Font
        $dialog.Icon = $form.Icon
        $dialog.StartPosition = 'CenterParent'
        $dialog.AutoScaleDimensions = [Drawing.SizeF]::new(96, 96)
        $dialog.AutoScaleMode = 'Dpi'
        $dialog.BackColor = $palette.Surface
        $dialog.ClientSize = [Drawing.Size]::new(390,229)
        $dialog.FormBorderStyle = 'FixedDialog'
        $dialog.MinimizeBox = $false
        $dialog.MaximizeBox = $false
        $choice = Add-Control Button 'MeshCore-RS' 16 15 358 38 $dialog
        $choice.DialogResult = 'Yes'
        $choice = Add-Control Button 'OMCASM' 16 68 358 38 $dialog
        $choice.DialogResult = 'No'
        $choice = Add-Control Button 'MeshCore · YaziAranea' 16 121 358 38 $dialog
        $choice.DialogResult = 'Retry'
        $choice = Add-Control Button 'MeshCore · meshcore-dev (официальный)' 16 174 358 38 $dialog
        $choice.DialogResult = 'Ignore'
        $result = $dialog.ShowDialog($form)
        if ($result -eq 'Retry') { return 'YaziAranea/MeshCore' }
        if ($result -eq 'Ignore') { return 'meshcore-dev/MeshCore' }
        if ($result -eq 'Yes') { return 'cm4ker/meshcore-rs' }
        if ($result -eq 'No') { return 'cm4ker/omcasm' }
    } finally { $dialog.Dispose() }
    return ''
}

function Start-Catalog($arguments, [string]$source) {
    if ($method.SelectedIndex -eq 3 -or (Uses-Uf2Drive)) {
        if ($method.SelectedIndex -eq 0 -and -not $state.Drive) { Select-Uf2Disk; return }
        $board = Get-Board
        if (!$board) { Show-Notice 'Выберите точную модель платы.'; return }
        $role = Select-DfuRole
        if ($role) { Start-Engine 'Catalog' 'ota_app.py' @('--catalog','--catalog-source',$source,'--uf2-board',$board,'--uf2-role',$role) }
    } else {
        Start-Engine 'Catalog' 'ota_app.py' ($arguments + @('--catalog','--catalog-source',$source))
    }
}

function Confirm-Flash([string]$text,[switch]$Warning) {
    $icon = if ($Warning) { 'Warning' } else { 'Question' }
    $text += $newline + $newline + 'Все действия по прошивке вы выполняете на свой страх и риск. Возможны потеря данных и неработоспособность платы. Результат и сохранность данных не гарантируются. Сделайте резервную копию и обеспечьте стабильное питание.'
    return [Windows.Forms.MessageBox]::Show($form,$text,$form.Text,'YesNo',$icon,'Button2') -eq 'Yes'
}

function Confirm-DfuReset([string]$name,[string]$key) {
    $message = "Перезагрузить выбранный загрузчик Bluetooth?" + $newline + $newline +
        "$name ($key)" + $newline + $newline + 'Файл не нужен. Прошивка не записывается. Не перезагружайте плату во время записи из другого приложения.'
    return [Windows.Forms.MessageBox]::Show($form,$message,$form.Text,'YesNo','Question','Button2') -eq 'Yes'
}

function Request-DfuReset {
    if ($state.Process) { return }
    $entry = Get-SelectedDfuResetTarget
    if (!$entry) { Show-Notice 'Найдите и выберите загрузчик nRF52 в списке Bluetooth.'; return }
    $key = [string]$entry.address
    $name = ([string]$entry.name -replace '[\p{C}]',' ').Trim()
    if (!$name) { $name = 'Загрузчик nRF52' }
    if (!(Confirm-DfuReset $name $key)) { return }
    $stillSelected = Get-SelectedDfuResetTarget
    if (!$stillSelected -or $stillSelected.address -ne $key) { return }
    Start-Engine 'DfuReset' 'nrf_flash.py' @('dfu-reset',$key)
}

function Clear-DfuResetSelection {
    $key = Get-Target
    if ($key -and $state.BleDevices.ContainsKey($key)) { $state.BleDevices.Remove($key) }
    $state.ActiveBleKey = ''
    $state.Device = $null
    $state.AutoCheckKey = ''
    $state.UpdatingBleRows = $true
    try {
        $row = $address.SelectedIndex
        $address.SelectedIndex = -1
        $address.Text = ''
        if ($row -ge 0 -and $row -lt $address.Items.Count) { $address.Items.RemoveAt($row) }
    } finally { $state.UpdatingBleRows = $false }
}

function Select-WifiCompanion($rows) {
    $dialog = New-LibraryDialog 'Компаньоны в локальной сети' 560 328
    try {
        $null = Add-Control Label 'Выберите адрес. Поиск не проверяет прошивку или модель.' 18 51 524 26 $dialog
        $list = Add-Control ListBox '' 18 80 524 178 $dialog
        foreach ($row in $rows) { $null = $list.Items.Add($row.Label) }
        $use = Add-Control Button 'Подставить адрес' 374 274 168 34 $dialog 'Primary'
        $use.DialogResult = 'OK'
        $use.Enabled = $false
        $close = Add-Control Button 'Закрыть' 244 274 119 34 $dialog 'Quiet'
        $close.DialogResult = 'Cancel'
        $dialog.CancelButton = $close
        $list.Add_SelectedIndexChanged({ $use.Enabled = $list.SelectedIndex -ge 0 })
        $list.Add_DoubleClick({ if ($use.Enabled) { $use.PerformClick() } })
        if ($dialog.ShowDialog($form) -eq 'OK' -and $list.SelectedIndex -ge 0) {
            return $rows[$list.SelectedIndex].Endpoint
        }
    } finally { $dialog.Dispose() }
}

function Start-Ota([string]$mode) {
    if ($state.Process -or $mode -eq 'NewNode') { return }
    $resetAppData = $false
    if ($mode -eq 'Update' -and $eraseFlash.Checked) {
        $eraseFlash.Checked = $false
        if (Can-ResetEspAppData) { $resetAppData = $true; $mode = 'USBFlash' }
        elseif (Can-EraseEspFlash) { $mode = 'NewNode' }
        else { Show-Notice 'Для этого файла очистка не поддерживается.'; return }
    }
    if ($mode -eq 'WifiDiscover') {
        if ($method.SelectedIndex -eq 2 -and !(Test-WifiWeb)) {
            $state.WifiDiscoverKey = Get-ContextKey
            Start-Engine 'WifiDiscover' 'ota_app.py' @('--discover-wifi')
        }
        return
    }
    if ($mode -eq 'Catalog') {
        $source = Select-FirmwareSource
        if ($source) {
            $state.LibrarySource = $source
            Start-Library 'UsbCatalogIndex' @('github-catalog')
        }
        return
    }
    if (Test-WifiWeb) {
        if ($mode -in @('Info','WifiWebCheck','WifiWebFind','Update')) {
            $uri = Get-WifiOtaPage $address.Text
            $probeDefault = $mode -eq 'WifiWebFind' -and !$address.Text.Trim()
            if ($probeDefault) { $uri = 'http://192.168.4.1/update' }
            if (!$uri) {
                Show-Notice 'Вставьте локальный адрес http://…/update из команды fw wifi, без кода.'
                return
            }
            if ($mode -ne 'Update') {
                $state.WifiCheckKey = Get-ContextKey
                $state.WifiProbeUrl = if ($probeDefault) { $uri } else { '' }
                $state.WifiCheckResult = ''
                Start-Engine 'WifiWebCheck' 'wifi_ota_page.py' @('--check',$uri)
                return
            }
            $board = Get-WifiWebBoard
            if (!$board) { Show-Notice 'Выберите точную модель ESP-репитера.'; return }
            $chosen = $firmware.Text
            if (!$chosen -or (Get-FirmwareExtension) -ne '.mcfw') {
                Show-Notice 'Выберите полный подписанный .mcfw для этой модели в роли «репитер».'
                return
            }
            $code = [string]$webCode.Text
            if (!(Test-WifiCode $code)) {
                Show-Notice 'Введите свежий шестизначный код из fw wifi в поле «Код из fw wifi».'
                return
            }
            $name = [IO.Path]::GetFileName($chosen)
            $question = "Прошить $($webBoard.Text) (репитер) по локальной сети?" + $newline + $newline +
                "$uri" + $newline + "$name" + $newline + $newline +
                'Сверьте адрес, роль и файл. Используйте доверенную локальную сеть. Не отключайте питание.'
            if (!(Confirm-Flash $question -Warning)) { return }
            if ($state.Process -or !(Test-WifiWeb) -or (Get-WifiOtaPage $address.Text) -cne $uri -or
                (Get-WifiWebBoard) -ne $board -or $firmware.Text -cne $chosen -or
                (Get-FirmwareExtension) -ne '.mcfw' -or $webCode.Text -cne $code) {
                Show-Notice 'Адрес, модель, режим, файл или код изменились. Подтвердите прошивку заново.'
                return
            }
            $webCode.Clear()
            Start-Engine 'WifiWeb' 'wifi_ota_page.py' @('--board',"$board",$uri,$chosen) $code
        }
        return
    }
    if ($mode -in @('WifiWebCheck','WifiWebFind')) { return }
    if ($method.SelectedIndex -eq 2 -and $address.Text -match '[/\\?#@]') {
        Show-Notice 'Для ссылки /update выберите «Репитер (веб)». Для TCP нужен IP-адрес.'
        return
    }
    $transport = $method.SelectedIndex
    if ($mode -eq 'List') {
        switch ($transport) {
            0 {
                Set-OperationProgress ''
                if (Uses-Uf2Drive) { $state.Drive = $null; $address.Text = '' }
                if ((Get-FirmwareExtension) -eq '.uf2') { Set-Firmware '' }
                $script:usbProbeKey = ''
                $script:usbForceProbe = $true
                Refresh-Ports -Force
                $log.Lines = [string[]]@($address.Items)
                $status.Text = "Найдено COM-портов: $($ports.Values.Count)."
                Save-OperationJournal 'Поиск USB-устройств' $status.Text $log.Text
            }
            { $_ -in @(1,3) } {
                $method.SelectedIndex = 1
                $state.AutoCheckKey = ''
                $state.Device = $null
                $state.ActiveBleKey = ''
                $state.BleDevices = @{}
                $state.ScanSelection = ''
                $state.ScanStoppedForSelection = $false
                $address.Items.Clear()
                $address.Text = ''
                Start-Engine 'BleScan' 'ota_app.py' @('--scan-ble-combined')
            }
        }
        return
    }
    $target = Get-Target
    $drive = Uses-Uf2Drive
    if ($transport -in @(1,3) -and $mode -ne 'Export') {
        $observed = Get-BleObservation $target
        if ($observed.kind -eq 'ambiguous' -or ($transport -eq 3 -and $observed.kind -ne 'dfu') -or
            ($transport -eq 1 -and $observed.kind -eq 'dfu')) {
            Show-Notice 'Найдите и выберите устройство нужного типа в списке Bluetooth.'
            return
        }
    }
    if ($mode -eq 'Info' -and $drive) { Select-Uf2Disk; return }
    $flashing = $mode -in @('Update','USBFlash','NewNode','Export')
    if ($flashing) {
        if (!$firmware.Text) { $browse.PerformClick() }
        if (!$firmware.Text) { return }
        $extension = Get-FirmwareExtension
        if ($extension -notin @(Get-Formats) -or -not (Test-Path -LiteralPath $firmware.Text -PathType Leaf)) {
            Show-Notice 'Выберите существующий файл поддерживаемого формата.'
            return
        }
        $fileName = [IO.Path]::GetFileName($firmware.Text)
        $merged = Test-FullEspBin $firmware.Text
        $smartUi = $fileName -ieq 'Heltec_V4.3_UI_0.22-update.bin'
        $catalogEsp = Get-SelectedCatalogEspBin
        $appEsp = Test-EspAppBin $firmware.Text
        $direct = $merged -or $fileName -like 'Heltec_v3_*.bin' -or $smartUi -or $appEsp
        if ($transport -eq 0 -and $extension -eq '.bin' -and !$direct) {
            Show-Notice 'Для этого BIN схема записи не поддерживается. Запись не начата.'
            return
        }
        if ($direct -and $mode -eq 'Update') {
            if ($transport -ne 0 -or $drive) { Show-Notice 'Этот образ ESP устанавливается через USB.'; return }
            $mode = 'USBFlash'
        }
        if ($direct -and -not $merged -and $mode -eq 'NewNode') {
            Show-Notice 'Для полной очистки Heltec V3 выберите *-merged.bin для своей модели.'
            return
        }
    }
    if ($mode -eq 'Export') {
        $dialog = New-Object Windows.Forms.SaveFileDialog
        try {
            $dialog.Filter = 'Пакет DFU (*.zip)|*.zip'
            $dialog.FileName = [IO.Path]::GetFileNameWithoutExtension($fileName)+'-dfu.zip'
            if ($dialog.ShowDialog($form) -eq 'OK') {
                Start-Engine 'Export' 'nrf_flash.py' @('export',$firmware.Text,$dialog.FileName)
            }
        } finally { $dialog.Dispose() }
        return
    }
    if ($mode -eq 'Update' -and $extension -eq '.uf2') {
        if ($transport -eq 0 -and -not $state.Drive) { Select-Uf2Disk; return }
        $board = Get-Board
        if (!$board) { Show-Notice 'Выберите точную модель платы.'; return }
        if ($transport -eq 3 -and $target -notmatch '^(?:[0-9a-f]{2}:){5}[0-9a-f]{2}$') {
            Show-Notice 'Найдите и выберите загрузчик.'
            return
        }
        $destination = if ($transport -eq 3) { $target } else { $state.Drive.root }
        if (-not (Confirm-Flash ("Установить $fileName на $($destination)?" + $newline + $newline + "Сверьте модель и роль файла."))) { return }
        if ($transport -eq 3) {
            Start-Engine 'DfuWrite' 'nrf_flash.py' @('dfu',$target,$firmware.Text,$board)
        } else {
            Start-Engine 'Uf2Write' 'nrf_flash.py' @('write',$firmware.Text,$destination,'--board',$board)
        }
        return
    }
    $patterns = @('^COM[0-9]+$','^(?:[0-9a-f]{2}:){5}[0-9a-f]{2}$','^(?:[a-z0-9][a-z0-9.-]*|\[[a-f0-9:]+\]):[0-9]{1,5}$')
    if ($transport -gt 2 -or $target -notmatch $patterns[$transport]) {
        Show-Notice ('Проверьте адрес подключения. ' + $addressLabel.Text)
        return
    }
    if ($mode -eq 'Update' -and $transport -eq 0 -and $state.Device -and
        $state.DeviceKey -eq (Get-ContextKey) -and $state.Device.text_only) {
        Show-ManualUsb
        return
    }
    if ($mode -in @('USBFlash','NewNode')) {
        if ($transport -ne 0 -or $extension -notin @('.mcfw','.bin')) { Show-Notice 'Для загрузчика ESP выберите полный образ .mcfw или .bin.'; return }
        $message = "Установить $fileName на устройство $target через загрузчик ESP?" + $newline + $newline + 'Сверьте модель и роль. Оставьте USB подключённым до конца записи.'
        $arguments = @('--port',$target,$firmware.Text)
        if ($merged) {
            $message += $newline + $newline + 'Образ содержит загрузчик и таблицу разделов и перезапишет данные в занимаемой области флеш-памяти.'
            if ($mode -ne 'NewNode') {
                $message += $newline + $newline + 'При переходе с MeshCore-RS старые настройки могут мешать работе. Сначала сохраните ключ и настройки, затем включите «Очистить память перед прошивкой».'
            }
        } elseif ($smartUi) {
            $message += $newline + $newline + 'Только для Heltec V4.3 OLED с совместимой разметкой SmartUI. Записывается приложение в app0 без полной очистки. Для чистого перехода с MeshCore-RS сделайте резервную копию и выберите полный BIN.'
        } elseif ($appEsp) {
            $label = if ($catalogEsp.model) { " · $($catalogEsp.model)" } else { '' }
            $message += $newline + $newline + "Приложение ESP$label. Загрузчик и таблица разделов сохраняются. Сверьте маркировку платы."
            if ($resetAppData) {
                $message += $newline + $newline + 'Будут удалены ключ ноды, настройки, каналы, контакты и сопряжения. Сначала сделайте резервную копию. При неизвестной разметке записи не будет.'
                $arguments += '--reset-app-data'
            }
        }
        if ($mode -eq 'NewNode' -and $extension -eq '.mcfw') {
            $header = New-Object byte[] 7
            $models = @{1='Heltec V4';2='Heltec V3';3='Seeed XIAO ESP32-C6';6='Heltec Wireless Paper';8='LilyGO T3-S3'}
            $roles = @{1='Репитер';2='Компаньон'}
            try {
                $stream = [IO.File]::OpenRead($firmware.Text)
                try { $count = $stream.Read($header,0,$header.Length) } finally { $stream.Dispose() }
            } catch { Show-Notice 'Не удалось прочитать файл .mcfw.'; return }
            $espModel = $models[[int]$header[5]]
            $espRole = $roles[[int]$header[6]]
            if ($count -ne 7 -or [Text.Encoding]::ASCII.GetString($header,0,4) -cne 'MCFW' -or $header[4] -ne 1 -or !$espModel -or !$espRole) {
                Show-Notice 'Нужен файл .mcfw для поддерживаемой ESP-платы.'
                return
            }
            $message += $newline + $newline + "$espModel · $espRole. Сверьте маркировку платы."
            $message += $newline + $newline + 'Вся флеш-память будет очищена. Ключ, настройки и данные будут удалены.'
            $arguments += '--factory'
        } elseif ($mode -eq 'NewNode') {
            $message += $newline + $newline + $(if ($merged) {
                'Вся флеш-память будет очищена перед записью. Настройки и данные будут удалены.'
            } else { 'Будут удалены прежний ключ, настройки, контакты, каналы и сопряжения обеих ролей.' })
            $arguments += '--new-node'
        }
        if (Confirm-Flash $message -Warning) {
            if ($state.Process -or $method.SelectedIndex -ne 0 -or (Uses-Uf2Drive) -or
                (Get-Target) -cne $target -or $firmware.Text -cne $arguments[2]) {
                Show-Notice 'USB-порт или файл изменился. Подтвердите прошивку заново.'
                return
            }
            Start-Engine $mode 'usb_flash.py' $arguments
        }
        return
    }
    $arguments = @(@('--port','--ble','--tcp')[$transport],$target)
    if ($transport -eq 1 -and $pin.Text) {
        if ($pin.Text -notmatch '^[0-9]{6}$') { Show-Notice 'Введите шестизначный PIN.'; return }
        $arguments += @('--pin',$pin.Text)
    }
    switch ($mode) {
        'Info' {
            $state.AutoCheckKey = Get-ContextKey
            $state.Device = $null
            Start-Engine 'Info' 'ota_app.py' ($arguments + '--device-json')
        }
        'Update' {
            if ($transport -in @(1,2) -and (!$state.Device -or $state.DeviceKey -ne (Get-ContextKey))) {
                $state.PendingUpdate = @{ Key = Get-ContextKey; File = $firmware.Text }
                Start-Ota 'Info'
                if (!$state.Process) { $state.PendingUpdate = $null }
                return
            }
            $fit = Get-FirmwareFit
            if ($fit.Blocked) { Show-Notice $fit.Text; return }
            $message = "Обновить устройство $target файлом $fileName?" + $newline + $newline + 'Оставьте плату подключённой до окончания записи.'
            if ($fit) { $message += $newline + $newline + $fit.Text }
            if (Confirm-Flash $message) {
                Start-Engine 'Update' 'ota_app.py' ($arguments + $firmware.Text)
            }
        }
    }
}


function Finish-Engine([int]$exitCode) {
    if ($state.Mode -eq 'WifiWebCheck') {
        $probe = $state.WifiProbeUrl
        $state.WifiProbeUrl = ''
        if (!(Test-WifiWeb) -or $state.WifiCheckKey -ne (Get-ContextKey)) { return }
        if ($exitCode -eq 0 -and $probe -ceq 'http://192.168.4.1/update' -and !$address.Text.Trim()) {
            $address.Text = $probe
            $state.WifiCheckKey = Get-ContextKey
        }
        $state.WifiCheckResult = if ($exitCode -eq 0) { 'available' } else { 'unavailable' }
        $status.Text = if ($exitCode -eq 0) {
            'Веб-страница доступна. Модель и версия не проверены.'
        } else {
            'Веб-страница недоступна. Введите локальный адрес вручную или см. журнал.'
        }
        $tips.SetToolTip($status,$status.Text)
        Set-Controls
        return
    }
    if ($state.Mode -eq 'WifiDiscover') {
        if ($method.SelectedIndex -ne 2 -or (Test-WifiWeb) -or $state.WifiDiscoverKey -ne (Get-ContextKey)) { return }
        $rows = if ($exitCode -eq 0) { @(Get-WifiDiscoveryRows (ConvertFrom-Json $state.Text)) } else { @() }
        if (!$rows) {
            $status.Text = 'Компаньоны не найдены. Введите IP-адрес и порт вручную.'
            return
        }
        $status.Text = 'Выберите найденный адрес или введите его вручную.'
        Set-Controls
        $endpoint = Select-WifiCompanion @($rows)
        if ($endpoint -and !$state.Process -and $method.SelectedIndex -eq 2 -and !(Test-WifiWeb) -and
            $state.WifiDiscoverKey -eq (Get-ContextKey) -and $endpoint -cin @($rows | ForEach-Object { $_.Endpoint })) {
            $state.Device = $null
            $state.AutoCheckKey = ''
            $address.Text = $endpoint
            $status.Text = 'Адрес подставлен. Нажмите «Проверить устройство».'
            Set-Controls
        }
        return
    }
    if ($state.Mode -eq 'DfuReset' -and $state.DfuResetOutcome -eq 'unconfirmed') {
        Clear-DfuResetSelection
        $status.Text = 'Связь прервалась до подтверждения команды. Проверьте плату и выполните поиск Bluetooth заново.'
        $tips.SetToolTip($status,$status.Text)
        return
    }
    if ($state.Mode -eq 'DfuReset' -and $state.DfuResetOutcome -eq 'still_connected') {
        $status.Text = 'Команда принята, но отключение Bluetooth не подтверждено. Проверьте плату.'
        $tips.SetToolTip($status,$status.Text)
        return
    }
    if ($exitCode -ne 0) {
        if ($state.Mode -eq 'DfuReset' -and $state.DfuResetError) {
            $status.Text = $state.DfuResetError
            $tips.SetToolTip($status,$status.Text)
            return
        }
        if ($state.Mode -eq 'Update' -and $state.Verification -in @('unknown','different_build','wrong_target')) {
            $state.Device = $null
            $state.AutoCheckKey = ''
            $status.Text = 'Результат не подтверждён. Проверьте устройство, не повторяйте прошивку.'
            $log.AppendText($status.Text + $newline)
            $tips.SetToolTip($status,$status.Text)
            return
        }
        $status.Text = if ($state.BluetoothErrorText) { $state.BluetoothErrorText } else {
            "Ошибка операции (код $exitCode). Подробности в журнале."
        }
        $tips.SetToolTip($status,$status.Text)
        if ($state.Mode -eq 'BleScan' -and $state.BluetoothErrorText) { Show-Notice $state.BluetoothErrorText }
        return
    }
    switch ($state.Mode) {
        'EspRestoreSettingsOnly' {
            $state.Device = $null
            $state.AutoCheckKey = ''
            $status.Text = 'Настройки восстановлены. Ключ и прошивка не менялись.'
        }
        'EspRestoreKeyOnly' {
            $state.Device = $null
            $state.AutoCheckKey = ''
            $status.Text = 'Ключ восстановлен. Настройки и прошивка не менялись.'
        }
       'UsbDiscovery' {
           if ($method.SelectedIndex -ne 0 -or (Uses-Uf2Drive) -or $address.DroppedDown) { return }
            $selectionBefore = Get-Target
           $data = ConvertFrom-Json $state.Text
           $present = @([IO.Ports.SerialPort]::GetPortNames() | Sort-Object)
           if (($present -join ',') -cne ((@($ports.Values) | Sort-Object) -join ',') -or
               ($present -join ',') -cne ((@($data.ports) | Sort-Object) -join ',')) {
               $script:usbProbeKey = ''
               return
           }
           $found = @($data.nodes | Where-Object { $_ -and $_.port -in $ports.Values -and ($_.device.role -in @(1,2) -or $_.device.text_only) })
           if ($selectionBefore) { $address.SelectedIndex = [array]::IndexOf($ports.Values,$selectionBefore) }
           if ($found.Count -eq 1 -and !$selectionBefore) {
               $port = [string]$found[0].port
               $index = [array]::IndexOf($ports.Values,$port)
               if ($index -ge 0 -and $index -lt $address.Items.Count) {
                   $address.SelectedIndex = $index
                   $state.Device = $found[0].device
                   $state.DeviceKey = Get-ContextKey
                   $state.AutoCheckKey = $state.DeviceKey
                   $deviceTimer.Stop()
               }
               $status.Text = 'USB-нода выбрана автоматически.'
           } elseif ($found.Count -gt 0) {
               $status.Text = "Найдено USB-нод: $($found.Count). Выберите устройство."
           } else {
               $status.Text = 'Порты найдены, но нода не ответила. Выберите USB-устройство вручную.'
           }
       }
       'AppVersion' {
            $data = ConvertFrom-Json $state.Text
            $published = [string]$data.published
            if ($published -cnotmatch '^[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}$') { throw 'Некорректная версия в ответе.' }
            $status.Text = "MeshCore OTA: установлено $($data.installed), опубликовано $published."
            if ($data.relation -ceq 'newer') {
                $answer = [Windows.Forms.MessageBox]::Show($form,($status.Text + $newline + 'Открыть новый выпуск на GitHub?'),'Версия MeshCore OTA','YesNo','Question','Button2')
                if ($answer -eq 'Yes') {
                    Start-Process "https://github.com/AVA55LV/meshcore-rs/releases/tag/ota-app-v$published"
                }
            } elseif ($data.relation -ceq 'current') { Show-Notice ($status.Text + ' Установлена последняя опубликованная версия.') }
            else { Show-Notice ($status.Text + ' Установленная сборка новее опубликованной.') }
        }
        'Info' {
            $state.Device = ConvertFrom-Json $state.Text
            $state.DeviceKey = Get-ContextKey
            $log.AppendText(($state.Device.summary -replace '\r?\n',$newline) + $newline)
            $status.Text = if ($state.Device.text_only) { 'Модель прочитана через USB-консоль.' } else { 'Сведения об устройстве прочитаны.' }
        }
        { $_ -in @('Catalog','WifiWebCatalog') } {
            $data = ConvertFrom-Json $state.Text
            $webCatalog = $state.Mode -eq 'WifiWebCatalog'
            if ($webCatalog -and (!(Test-WifiWeb) -or $data.source -cne $state.WifiCatalogSource -or (Get-WifiWebBoard) -ne $state.WifiCatalogBoard)) { return }
            if (!$webCatalog -and !$data.device.factory -and $data.device.summary) {
                $state.Device = $data.device
                $state.DeviceKey = Get-ContextKey
            }
            $status.Text = 'Каталог выпусков загружен.'
            Set-Controls
            $asset = Show-Catalog $data -WebRepeater:$webCatalog
            if ($asset -and $asset.ChooseRole) { Show-FactoryFiles -CatalogOnly; return }
            if ($asset -and (!$webCatalog -or ((Test-WifiWeb) -and (Test-WifiCatalogAsset $asset $state.WifiCatalogSource $state.WifiCatalogBoard)))) {
                $encoded = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes((ConvertTo-Json -InputObject $asset -Depth 6 -Compress)))
                $state.PendingDownload = @{ Key=(Get-ContextKey); Asset=$asset }
                Start-Engine 'Download' 'ota_app.py' @('--download-release',$encoded,'--download-dir',(Get-DownloadDirectory))
            }
        }
        'Download' {
            $data = ConvertFrom-Json $state.Text
            Complete-FirmwareDownload $data $false
            $log.AppendText($status.Text + $newline)
        }
        'Library' {
            $status.Text = 'Сохранённые прошивки прочитаны.'
            Set-Controls
            $selection = Show-Library (ConvertFrom-Json $state.Text)
            if ($selection.roles) { Show-FactoryFiles -LibraryOnly }
            elseif ($selection.download) { Start-Library 'LibraryIndex' @('index') }
            elseif ($selection.asset) {
                $state.PendingLibraryCheck = @{ Key=(Get-ContextKey); Asset=$selection.asset }
                Start-Library 'LibraryCheck' @('check',$selection.asset.path,$selection.asset.digest)
            }
        }
        'UsbCatalogIndex' {
            $data = ConvertFrom-Json $state.Text
            $status.Text = 'Список выпусков загружен.'
            Set-Controls
            $selection = Show-UsbCatalog $data
            if ($selection.Recommend) {
                $target = Get-Target
                if (!$target) { return }
                $arguments = switch ($method.SelectedIndex) {
                    0 { '--port'; $target }
                    1 { '--ble'; $target; if ($pin.Text -match '^[0-9]{6}$') { '--pin'; $pin.Text } }
                    2 { if (!(Test-WifiWeb)) { '--tcp'; $target } }
                }
                if (@($arguments).Count) { Start-Catalog $arguments $data.source }
            } elseif ($selection.Asset -and $selection.Asset.source -ceq $data.source) {
                $state.PendingDownload = @{ Key=(Get-ContextKey); Asset=$selection.Asset }
                $encoded = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes((ConvertTo-Json -InputObject $selection.Asset -Depth 6 -Compress)))
                if ($data.external) {
                    $state.LibrarySource = $data.source
                    Start-Library 'ExternalDownload' @('download-external',$encoded)
                } else {
                    Start-Engine 'Download' 'ota_app.py' @('--download-release',$encoded,'--download-dir',(Get-DownloadDirectory))
                }
            }
        }
        'ExternalDownload' {
            Complete-FirmwareDownload (ConvertFrom-Json $state.Text) $true
        }
        'LibraryIndex' {
            $status.Text = 'Список выпусков загружен.'
            Set-Controls
            $selection = @(Show-LibraryIndex (ConvertFrom-Json $state.Text))
            if ($selection.Count -eq 3) { Start-Library 'LibrarySync' (@('sync') + $selection) }
        }
        'LibrarySync' {
            $result = ConvertFrom-Json $state.Text
            $status.Text = "Скачано: $($result.downloaded). Уже в библиотеке: $($result.existing)."
            $log.AppendText($status.Text + $newline)
        }
        'LibraryCheck' {
            $data = ConvertFrom-Json $state.Text
            $request = $state.PendingLibraryCheck
            $state.PendingLibraryCheck = $null
            $asset = $request.Asset
            $device = if ($state.DeviceKey -eq (Get-ContextKey)) { $state.Device } else { $null }
            $external = $asset.source -cin @('meshcore-dev/MeshCore','YaziAranea/MeshCore')
            if ($request -and $request.Key -eq (Get-ContextKey) -and
                (Test-DownloadedAsset $asset $data.path $device $external)) {
                Set-Firmware $data.path $asset
                $status.Text = 'Выбрана сохранённая прошивка.'
            } else { $status.Text = 'Файл остался в библиотеке: не выбран для текущего подключения.' }
        }
        'Uf2Info' {
            $state.Drive = ConvertFrom-Json $state.Text
            if ($state.Drive.PSObject.Properties['root']) { $state.Drive.root = $state.PendingRoot }
            else { $state.Drive | Add-Member -NotePropertyName root -NotePropertyValue $state.PendingRoot }
            if ($state.Drive.board -in $boards.Values) { $model.SelectedIndex = [array]::IndexOf(@($boards.Values),$state.Drive.board) }
            $address.Items.Clear()
            $address.Text = $state.Drive.root
            $addressLabel.Text = 'Выбран диск загрузчика UF2.'
            if ((Get-FirmwareExtension) -ne '.uf2') { $firmware.Clear() }
            $status.Text = 'Диск UF2 проверен.'
            $log.AppendText("$($state.Drive.model) · UF2 $($state.Drive.version)" + $newline)
        }
        'BleScan' {
            $count = $address.Items.Count
            $status.Text = "Найдено устройств Bluetooth: $count."
            if ($state.ScanSelection) {
                if ((Get-Target) -eq $state.ScanSelection) { Select-BleTarget }
            } elseif ($count -eq 1) {
                $address.SelectedIndex = 0
                Select-BleTarget
            }
            $state.ScanSelection = ''
            $state.ScanStoppedForSelection = $false
        }
        'Export' { $status.Text = 'DFU-пакет сохранён.' }
        'WifiWeb' { $status.Text = 'Плата приняла образ. Запуск новой сборки ещё не подтверждён.' }
        'DfuReset' {
            if ($state.DfuResetOutcome -eq 'disconnected') {
                Clear-DfuResetSelection
                $status.Text = 'Загрузчик отключился. Ищите устройство заново; запуск прошивки не проверен.'
            } else {
                $status.Text = 'Перезагрузка не подтверждена. Проверьте плату и повторите поиск Bluetooth.'
            }
        }
        default {
            $state.Device = $null
            if ($state.Mode -eq 'Uf2Write') { $state.Drive = $null; $address.Text = '' }
            Set-Firmware ''
            $status.Text = if ($state.Mode -eq 'Update' -and $state.Verification -eq 'confirmed') {
                'Запись завершена. Новая сборка подтверждена после перезапуска.'
            } else { 'Запись закончена. Дождитесь перезапуска и проверьте устройство.' }
        }
    }
}

$timer = New-Object Windows.Forms.Timer
$timer.Interval = 80
$portTimer = New-Object Windows.Forms.Timer
$portTimer.Interval = 1000
$script:usbProbeKey = ''
$script:usbForceProbe = $false
$portTimer.Add_Tick({
   if ($state.Process) { return }
   Refresh-Ports
   Poll-PortLabels
   if ($method.SelectedIndex -ne 0 -or (Uses-Uf2Drive) -or $address.DroppedDown) { return }
   $key = $ports.Values -join ','
   if (!$key) { $script:usbProbeKey = ''; return }
   if (!$script:usbForceProbe -and ((Get-Target) -or $key -ceq $script:usbProbeKey)) { return }
    $script:usbForceProbe = $false
   $script:usbProbeKey = $key
   Start-Engine 'UsbDiscovery' 'ota_app.py' @('--discover-usb')
})

function Receive-EngineLine([string]$stream, [string]$line) {
    if ($stream -eq 'Errors' -and $state.Mode -eq 'DfuReset' -and $line.Trim()) {
        $state.DfuResetError = $line.Trim()
    }
    if ($stream -eq 'Errors' -and $line.StartsWith('Bluetooth. ', [StringComparison]::Ordinal)) {
        $state.BluetoothErrorText = $line
    }
    if ($stream -eq 'Output' -and $state.Mode -eq 'BleScan') {
        try { Add-BleScanRecord (ConvertFrom-Json $line -ErrorAction Stop) }
        catch { $log.AppendText($line + $newline) }
        return
    }
    if ($stream -eq 'Output' -and $state.Mode -eq 'DfuReset' -and
        $line -cmatch '^DFU_RESET_STATUS (disconnected|still_connected|unconfirmed)$') {
        $state.DfuResetOutcome = $Matches[1]
        return
    }
    if ($stream -eq 'Output' -and $state.Mode -eq 'Update' -and
        $line -cmatch '^OTA_VERIFY_STATUS (confirmed|unknown|different_build|wrong_target)$') {
        $state.Verification = $Matches[1]
        return
    }
    if ($line.StartsWith('OTA_PROGRESS ', [StringComparison]::Ordinal)) {
        if ($state.Mode -in $transferModes -and $line -cmatch '\AOTA_PROGRESS ([0-9]{1,19}) ([0-9]{1,19})\z') {
            $current = [uint64]$Matches[1]
            $total = [uint64]$Matches[2]
            if ($total -gt 0 -and $current -le $total) {
                $percent = [int][Math]::Min(99, [Math]::Floor(100.0 * $current / $total))
                $title = $operationTitles[$state.Mode]
                if ($current -eq $total) {
                    $title = if ($state.Mode -in @('Download','LibrarySync')) { 'Проверка загрузки' } else { 'Ожидание подтверждения записи' }
                }
                if ($percent -gt $state.ProgressPercent -or ($percent -eq $state.ProgressPercent -and $current -eq $total -and $title -ne $state.ProgressTitle)) {
                    Set-OperationProgress $title $percent
                }
            }
        }
        return
    }
    if ($stream -eq 'Output' -and $state.Mode -in $structuredModes) {
        $state.Text += $line + $newline
    }
    if ($stream -eq 'Errors' -or $state.Mode -notin $structuredModes) {
        $log.AppendText($line + $newline)
        if ($line.Trim()) { $status.Text = $line.Trim() }
    }
}

function Receive-EngineOutput {
    if (!$state.Process) { return }
    foreach ($stream in @('Output','Errors')) {
        for ($i = 0; $i -lt 150 -and $state[$stream] -and $state[$stream].IsCompleted; $i++) {
            $line = $state[$stream].GetAwaiter().GetResult()
            if ($null -eq $line) { $state[$stream] = $null; break }
            Receive-EngineLine $stream $line
            $reader = if ($stream -eq 'Output') { $state.Process.StandardOutput } else { $state.Process.StandardError }
            $state[$stream] = $reader.ReadLineAsync()
        }
    }
    if ($state.Output -or $state.Errors -or -not $state.Process.HasExited) { return }
    $timer.Stop()
    $exitCode = $state.Process.ExitCode
    if ($state.Mode -eq 'BleScan' -and $state.ScanStoppedForSelection) { $exitCode = 0 }
    $state.Process.Dispose()
    $state.Process = $null
    $mode = $state.Mode
    $transcript = $log.Text
    $result = if ($exitCode -eq 0) { 'Операция завершена.' } else { "Ошибка операции (код $exitCode)." }
    $transfer = $mode -in $transferModes
    try {
        if ($mode -eq 'Update' -and $state.Verification -in @('unknown','different_build','wrong_target')) {
            Set-OperationProgress 'Результат записи не подтверждён' $state.ProgressPercent
            $result = 'Результат не подтверждён.'
        } elseif ($exitCode -ne 0) { Set-OperationProgress 'Операция прервана' $state.ProgressPercent -Failed }
        elseif (-not $transfer) { Set-OperationProgress '' }
        Finish-Engine $exitCode
        if ($mode -eq 'DfuReset') { $result = $status.Text }
        if ($exitCode -eq 0 -and $transfer) {
            $title = if ($mode -in @('Download','ExternalDownload','LibrarySync')) { 'Загрузка завершена' } else { 'Запись завершена' }
            Set-OperationProgress $title 100
        }
    }
    catch {
        $log.AppendText($_.Exception.Message + $newline)
        $status.Text = 'Ошибка обработки результата. Подробности в журнале.'
        $result = $status.Text
        Set-OperationProgress 'Операция прервана' $state.ProgressPercent -Failed
    }
    if (!$state.Process) { $transcript = $log.Text }
    Save-OperationJournal $operationTitles[$mode] $result $transcript -Quiet:($null -ne $state.Process)
    Set-Controls
    if ($mode -eq 'Info' -and $state.PendingUpdate) {
        $pending = $state.PendingUpdate
        $state.PendingUpdate = $null
        if ($exitCode -eq 0 -and $state.Device -and $pending.Key -eq (Get-ContextKey) -and $pending.File -eq $firmware.Text) {
            Start-Ota 'Update'
        }
    }
}
$timer.Add_Tick({ Receive-EngineOutput })

function Show-FactoryFiles([switch]$CatalogOnly,[switch]$LibraryOnly) {
    if ($state.Process -or $method.SelectedIndex -ne 0 -or (Uses-Uf2Drive)) { return }
    $dialog = New-LibraryDialog $(if ($CatalogOnly -or $LibraryOnly) { 'Роль и модель прошивки' } else { 'Установить со стиранием данных' }) 540 325
    try {
        $null = Add-Control Label 'Для GitHub и офлайна выберите точную модель ESP и роль.' 16 55 507 24 $dialog
        $model = Add-Control ComboBox '' 16 83 255 28 $dialog
        $model.DropDownStyle = 'DropDownList'
        $model.Items.AddRange([object[]]@('Heltec V4','Heltec V3','Seeed XIAO ESP32-C6','Heltec Wireless Paper','LilyGO T3-S3'))
        $models = @(1,2,3,6,8)
        $role = Add-Control ComboBox '' 286 83 238 28 $dialog
        $role.DropDownStyle = 'DropDownList'
        $role.Items.AddRange([object[]]@('Репитер','Компаньон'))
        $current = Add-Control Button 'Использовать выбранный файл' 16 127 252 34 $dialog
        $current.DialogResult = 'Yes'
        $current.Enabled = (Get-FirmwareExtension) -in @('.mcfw','.bin')
        $local = Add-Control Button 'Выбрать файл с ПК' 286 127 238 34 $dialog
        $local.DialogResult = 'Retry'
        $github = Add-Control Button 'Из GitHub' 16 171 252 34 $dialog
        $github.DialogResult = 'OK'
        $offlineChoice = Add-Control Button 'Офлайн' 286 171 238 34 $dialog
        $offlineChoice.DialogResult = 'Ignore'
        if ($CatalogOnly) { $current.Visible = $local.Visible = $offlineChoice.Visible = $false }
        if ($LibraryOnly) { $current.Visible = $local.Visible = $github.Visible = $false }
        $github.Enabled = $offlineChoice.Enabled = $false
        $enable = { $github.Enabled = $offlineChoice.Enabled = $model.SelectedIndex -ge 0 -and $role.SelectedIndex -ge 0 }
        $model.Add_SelectedIndexChanged($enable)
        $role.Add_SelectedIndexChanged($enable)
        $hint = if ($CatalogOnly -or $LibraryOnly) { 'Будут показаны полные образы. Выбор другой роли не запускает запись.' } else { 'Выбор файла не запускает запись. Для прошивки снова откройте установку со стиранием.' }
        $null = Add-Control Label $hint 16 216 506 47 $dialog
        $cancel = Add-Control Button 'Отмена' 396 270 128 34 $dialog 'Quiet'
        $cancel.DialogResult = 'Cancel'
        $dialog.CancelButton = $cancel
        $choice = $dialog.ShowDialog($form)
        if ($choice -eq 'Yes' -and $current.Enabled) { Start-Ota 'NewNode'; return }
        if ($choice -eq 'Retry') {
            # Attach only; canceling the system picker cannot flash an old selection.
            Select-LocalFirmware @('.mcfw','.bin')
            return
        }
        if ($choice -notin @('OK','Ignore') -or !$github.Enabled) { return }
        $boardId = $models[$model.SelectedIndex]
        $roleId = $role.SelectedIndex + 1
        $source = Select-FirmwareSource
        if (!$source -or $state.Process -or $method.SelectedIndex -ne 0 -or (Uses-Uf2Drive)) { return }
        if ($choice -eq 'OK') {
            Start-Engine 'Catalog' 'ota_app.py' @('--factory-catalog',"$boardId","$roleId",'--catalog-source',$source)
        } else {
            $state.LibrarySource = $source
            $context = @{device=$null; board=$boardId; role=$roleId; formats=@('.mcfw'); usb=$true}
            $encoded = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes((ConvertTo-Json -InputObject $context -Compress)))
            Start-Library 'Library' @('list',$encoded)
        }
    } finally { $dialog.Dispose() }
}

function Get-UsbConsoleLine([string]$text, [string]$ending) {
    $text = $text.Trim()
    if (!$text -or $text -match '[\p{Cc}]' -or [Text.Encoding]::UTF8.GetByteCount($text) -gt 512) {
        throw 'Введите одну команду без управляющих символов (не более 512 байт).'
    }
    $suffix = switch ($ending) {
        'LF' { "`n" }
        'CR' { "`r" }
        'CRLF' { "`r`n" }
        default { throw 'Выберите окончание строки.' }
    }
    return $text + $suffix
}

$script:UsbConsoleCommands = (
# CONSOLE_CATALOG_BEGIN
@'
both	read	ver	ver	Версия и номер сборки.
both	read	mcrs	mcrs	Идентификатор сборки MeshCore RS.
both	read	board	board	Модель платы по данным прошивки.
both	read	get name	get name	Имя ноды.
both	read	get radio	get radio	Частота, полоса, SF и CR.
both	read	get freq	get freq	Частота LoRa.
both	read	get tx	get tx	Настроенная мощность передачи.
both	read	get af	get af	Параметр airtime factor.
both	read	get dutycycle	get dutycycle	Настройка ограничения эфирного времени.
both	read	get rxdelay	get rxdelay	Настройка задержки приёма.
both	read	get cad	get cad	Настройка проверки занятости канала.
both	read	get radio.rxgain	get radio.rxgain	Настройка усиления приёмника.
both	read	fw	fw	Состояние и возможности обновления.
both	read	get fw.root	get fw.root	Отпечатки доверенных ключей обновления.
both	read	get fw.owner	get fw.owner	Отпечатки ключей владельца.
both	read	get fw.auto	get fw.auto	Режим автоматического обновления.
both	read	get fw.channel	get fw.channel	Выбранный канал обновлений.
both	read	get fw.source	get fw.source	Выбранный источник обновлений.
both	read	get wifi.status	get wifi.status	Состояние Wi-Fi на плате с Wi-Fi.
rep	read	neighbors	neighbors	Список известных соседей репитера.
rep	read	clock	clock	Текущее время репитера.
rep	read	stats-radio	stats-radio	Радиостатистика в USB-консоли репитера.
rep	read	stats-packets	stats-packets	Статистика пакетов в USB-консоли.
rep	read	stats-core	stats-core	Счётчики ядра сети в USB-консоли.
rep	read	power	power	Показания питания, если доступны.
rep	read	sensor list	sensor list	Список датчиков.
rep	read	powersaving stats	powersaving stats	Последняя статистика энергосбережения.
comp	read	get time.status	get time.status	Состояние синхронизации времени.
comp	read	get time.sync	get time.sync	Настройка синхронизации времени.
comp	read	get tz.offset	get tz.offset	Смещение локального времени.
comp	read	get wifi.ip	get wifi.ip	IP-адрес на плате с Wi-Fi.
comp	read	get screen	get screen	Режим экрана, если он есть.
comp	read	get led	get led	Состояние светодиода, если он есть.
comp	read	get rtpath	get rtpath	Настройка прямых путей.
both	action	time sync	time sync	Запрашивает синхронизацию часов.
both	action	fw check	fw check	Запрашивает проверку обновлений по сети.
both	action	fw update	fw update	Запрашивает получение доступного обновления.
both	action	fw install	fw install	Устанавливает подготовленное обновление, если поддерживается.
both	action	fw rollback	fw rollback	Откатывает прошивку, если плата и сборка это поддерживают.
both	action	set name	set name <имя>	Изменяет имя ноды.
both	action	set radio	set radio <МГц>,<кГц>,<SF>,<CR>	Меняет настройки LoRa; нода может потерять связь с сетью.
both	action	reboot	reboot	Перезагружает плату.
rep	action	fw wifi	fw wifi	Открывает страницу обновления и выдаёт одноразовый код на платах с веб-OTA.
rep	action	fw ble	fw ble	Открывает окно Bluetooth OTA на поддерживаемой плате.
rep	action	advert	advert	Отправляет объявление в сеть.
rep	action	advert.zerohop	advert.zerohop	Отправляет объявление только соседям в пределах одного перехода.
rep	action	discover.neighbors	discover.neighbors	Отправляет сетевой запрос обнаружения соседей.
rep	action	clear stats	clear stats	Сбрасывает счётчики статистики.
comp	action	set time.sync	set time.sync <режим>	Меняет режим синхронизации часов.
'@
# CONSOLE_CATALOG_END
) -split '\r?\n' | ForEach-Object {
    $parts = $_ -split "`t",5
    if ($parts.Length -eq 5) {
        $label = switch ($parts[0]) { 'both' {'Обе роли'} 'rep' {'Репитер'} default {'Компаньон'} }
        if ($parts[1] -eq 'action') { $label += ' · Действие' }
        [pscustomobject]@{ Role=$parts[0]; Kind=$parts[1]; Base=$parts[2]; Syntax=$parts[3];
            Description=$parts[4]; Label="$($parts[3])  [$label]" }
    }
}

function Get-UsbConsoleHints([string]$InputText,[string]$Role) {
    $prefix = ($InputText.Trim().ToLowerInvariant() -replace '\s+', ' ')
    if (!$prefix -or $prefix.Length -gt 80) { return }
    if ($InputText -match '\s$') { $prefix += ' ' }
    $result = @($script:UsbConsoleCommands | Where-Object {
        ($Role -eq 'both' -or $_.Role -in @('both',$Role)) -and $_.Base.StartsWith($prefix,[StringComparison]::Ordinal)
    } | Select-Object -First 8)
    if ($result.Count -eq 1 -and $result[0].Base -ceq $prefix) { return }
    $result
}

function Select-AutoUsbConsolePort($present,[string]$known) {
    $serial = @($present | Where-Object { $_ -match '^COM[0-9]+$' } | Select-Object -Unique)
    if ($known -and $known -in $serial) { return $known }
    if ($serial.Count -eq 1) { return $serial[0] }
    return ''
}

function Show-UsbConsole([switch]$TestLayout) {
    if (!$TestLayout -and ($method.SelectedIndex -ne 0 -or (Uses-Uf2Drive))) { return }
    if (!$TestLayout -and $state.Process) {
        if ($state.Mode -notin @('Info','UsbDiscovery')) { return }
        # The handoff can interrupt only read-only detection, never a firmware write.
        $timer.Stop()
        try {
            if (!$state.Process.HasExited) { $state.Process.Kill() }
            if (!$state.Process.WaitForExit(700)) { throw 'Порт ещё занят проверкой.' }
        } catch {
            $timer.Start()
            Show-Notice 'Проверка ещё держит порт. Дождитесь её завершения.'
            return
        }
        $state.Process.Dispose()
        $state.Process = $null
        $state.PendingUpdate = $null
        $state.Output = $state.Errors = $null
        Set-OperationProgress ''
        Set-Controls
    }
    $portWasRunning = $portTimer.Enabled
    $portTimer.Stop()
    $deviceTimer.Stop()
    $dialog = New-LibraryDialog 'USB-консоль' 740 465
    $rx = New-Object Windows.Forms.Timer
    $rx.Interval = 80
    $session = @{ Port=$null; History=(New-Object 'System.Collections.Generic.List[string]'); Index=0 }
    try {
        $dialog.FormBorderStyle = 'Sizable'
        $dialog.MinimumSize = [Drawing.Size]::new(700,460)
        $choosePort = Add-Control ComboBox '' 18 55 232 28 $dialog
        $choosePort.DropDownStyle = 'DropDownList'
        $choosePort.Width = 270
        $stateLabel = Add-Control Label '' 300 58 422 24 $dialog
        $stateLabel.Anchor = 'Top,Left,Right'
        $output = Add-Control TextBox '' 18 89 704 235 $dialog
        $output.Anchor = 'Top,Bottom,Left,Right'
        $output.Multiline = $true
        $output.ReadOnly = $true
        $output.ScrollBars = 'Both'
        $output.WordWrap = $false
        $command = Add-Control TextBox '' 18 334 546 29 $dialog
        $command.Anchor = 'Bottom,Left,Right'
        $command.MaxLength = 512
        $send = Add-Control Button 'Отправить' 574 330 148 34 $dialog 'Primary'
        $send.Anchor = 'Bottom,Right'
        $command.Enabled = $send.Enabled = $false
        $clear = Add-Control Button 'Очистить' 18 409 110 33 $dialog 'Quiet'
        $clear.Anchor = 'Bottom,Left'
        $copy = Add-Control Button 'Скопировать' 138 409 128 33 $dialog 'Quiet'
        $copy.Anchor = 'Bottom,Left'
        $close = Add-Control Button 'Закрыть' 594 409 128 33 $dialog 'Quiet'
        $close.Anchor = 'Bottom,Right'
        $close.DialogResult = 'Cancel'
        $dialog.CancelButton = $close
        $dialog.AcceptButton = $send
        $role = Add-Control ComboBox '' 276 409 148 31 $dialog
        $role.Anchor = 'Bottom,Left'
        $role.DropDownStyle = 'DropDownList'
        $role.Items.AddRange([object[]]@('Все роли','Репитер','Компаньон'))
        $role.SelectedIndex = 0
        $helpButton = Add-Control Button 'Команды…' 436 409 130 33 $dialog 'Quiet'
        $helpButton.Anchor = 'Bottom,Left'
        $suggestions = Add-Control ListBox '' 18 204 546 126 $dialog
        $suggestions.Anchor = 'Bottom,Left,Right'
        $suggestions.IntegralHeight = $false
        $suggestions.Visible = $false
        $suggestions.BringToFront()
        $roleKey = { @('both','rep','comp')[$role.SelectedIndex] }
        $matching = @{ Rows = @(); Filling = $false }
        $refreshHints = {
            $matching.Rows = @()
            $suggestions.Items.Clear()
            if ($command.Enabled -and !$matching.Filling) {
                $matching.Rows = @(Get-UsbConsoleHints $command.Text (& $roleKey))
                foreach ($row in $matching.Rows) { [void]$suggestions.Items.Add($row.Label) }
            }
            $suggestions.Visible = $matching.Rows.Count -gt 0
            if ($suggestions.Visible) { $suggestions.SelectedIndex = 0 }
        }
        $chooseHint = {
            $index = $suggestions.SelectedIndex
            if ($index -lt 0 -or $index -ge $matching.Rows.Count) { return }
            $row = $matching.Rows[$index]
            $matching.Filling = $true
            try {
                $command.Text = $row.Base
                if ($row.Syntax -ne $row.Base) { $command.Text += ' ' }
                $command.Select($command.TextLength,0)
                $command.Focus()
            } finally { $matching.Filling = $false; $suggestions.Visible = $false }
        }
        $command.Add_TextChanged($refreshHints)
        $role.Add_SelectedIndexChanged($refreshHints)
        $suggestions.Add_MouseClick($chooseHint)
        $helpButton.Add_Click({
            $guide = New-LibraryDialog 'Команды MeshCore RS' 680 520
            try {
                $guide.FormBorderStyle = 'Sizable'
                $guide.MinimumSize = [Drawing.Size]::new(560,400)
                $notice = Add-Control Label 'Роль указана у каждой команды. Набор зависит от версии и платы.' 18 52 640 25 $guide
                $notice.Anchor = 'Top,Left,Right'
                $guideText = Add-Control TextBox '' 18 82 640 380 $guide
                $guideText.Multiline = $guideText.ReadOnly = $true
                $guideText.ScrollBars = 'Vertical'
                $guideText.Anchor = 'Top,Bottom,Left,Right'
                $wanted = & $roleKey
                $guideText.Text = (($script:UsbConsoleCommands | Where-Object {
                    $wanted -eq 'both' -or $_.Role -in @('both',$wanted)
                } | ForEach-Object { $_.Label + [Environment]::NewLine + $_.Description }) -join ([Environment]::NewLine * 2))
                $guideClose = Add-Control Button 'Закрыть' 530 472 128 33 $guide 'Quiet'
                $guideClose.Anchor = 'Bottom,Right'
                $guideClose.DialogResult = 'Cancel'
                $guide.CancelButton = $guideClose
                $null = $guide.ShowDialog($dialog)
            } finally { $guide.Dispose() }
        })

        $testPorts = if ($TestLayout) { @('COM7','COM9') } else { @([IO.Ports.SerialPort]::GetPortNames() | Sort-Object) }
        $selectedPort = Select-AutoUsbConsolePort $testPorts (Get-Target)
        $portHints = @{}
        foreach ($port in $testPorts) {
            $label = @($address.Items | Where-Object { (Get-PortNumber ([string]$_)) -eq $port } | Select-Object -First 1)
            $portHints[$port] = if ($label.Count) { [string]$label[0] } else { '' }
            $idx = $choosePort.Items.Add([string]$port)
            if ($port -eq $selectedPort) { $choosePort.SelectedIndex = $idx }
        }
        if ($choosePort.SelectedIndex -lt 0) {
            $stateLabel.Text = if ($choosePort.Items.Count) { 'Выберите порт.' } else { 'USB-порт не найден.' }
        }
        $append = {
            param([string]$chunk)
            if (!$chunk) { return }
            if ($chunk.Length -gt 48000) { $chunk = $chunk.Substring($chunk.Length - 48000) }
            if (($output.TextLength + $chunk.Length) -gt 64000) {
                $carry = $output.Text
                $output.Text = $carry.Substring([Math]::Max(0,$carry.Length - 16000))
            }
            $output.AppendText($chunk)
            $output.SelectionStart = $output.TextLength
            $output.ScrollToCaret()
        }
        $disconnect = {
            $rx.Stop()
            $port = $session.Port
            $session.Port = $null
            if ($port) {
                try { $port.RtsEnable = $false; $port.DtrEnable = $false } catch {}
                try { $port.Dispose() } catch {}
            }
            $command.Clear()
            $suggestions.Hide()
            $command.Enabled = $send.Enabled = $false
            $choosePort.Enabled = $true
            $choosePort.SelectedIndex = -1
            $choosePort.Show()
            $stateLabel.Text = 'Выберите порт заново.'
        }
        $rx.Add_Tick({
            if (!$session.Port) { return }
            try {
                if ($session.Port.BytesToRead -gt 0) {
                    $chunk = $session.Port.ReadExisting() -replace '[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]', ''
                    & $append ($chunk -replace '\r?\n',"`r`n")
                }
            } catch {
                & $disconnect
                $stateLabel.Text = 'Порт отключён или недоступен. Подключитесь снова.'
            }
        })
        $openSelected = {
            if ($session.Port -or $choosePort.SelectedIndex -lt 0) { return }
            $name = Get-PortNumber ([string]$choosePort.SelectedItem)
            if ($name -notmatch '^COM[0-9]+$' -or $name -notin @([IO.Ports.SerialPort]::GetPortNames())) {
                $stateLabel.Text = 'Порт не найден. Проверьте подключение.'
                return
            }
            $port = New-Object IO.Ports.SerialPort
            try {
                $port.PortName = $name
                $port.BaudRate = 115200
                $port.Encoding = [Text.Encoding]::UTF8
                $port.Parity = 'None'
                $port.StopBits = 'One'
                $port.DataBits = 8
                $port.Handshake = 'None'
                $port.ReadTimeout = 150
                $port.WriteTimeout = 500
                $port.RtsEnable = $false
                $port.DtrEnable = [string]$portHints[$name] -match 'JTAG|TinyUSB|Nordic|nRF52|Adafruit'
                $port.Open()
                $session.Port = $port
                $stateLabel.Text = ''
                $choosePort.Enabled = $false
                $choosePort.Hide()
                $command.Enabled = $send.Enabled = $true
                $command.Focus()
                $rx.Start()
            } catch {
                $port.Dispose()
                $choosePort.SelectedIndex = -1
                $stateLabel.Text = 'Порт занят или недоступен. Выберите его заново.'
            }
        }
        $choosePort.Add_SelectionChangeCommitted({ & $openSelected })
        if (!$TestLayout) { $dialog.Add_Shown({ & $openSelected }) }
        $send.Add_Click({
            if (!$session.Port) { return }
            if ($suggestions.Visible -and $command.Focused) { & $chooseHint; return }
            $text = $command.Text.Trim()
            if (!$text) { return }
            try {
                $wire = Get-UsbConsoleLine $text 'CRLF'
            } catch {
                $stateLabel.Text = $_.Exception.Message
                return
            }
            try {
                $session.Port.Write($wire)
                # Retain only known harmless/read-only shortcuts in in-memory recall.
                if ($text -cmatch '^(ver|mcrs|board|get name|get radio|get wifi\.status|stats-radio|neighbors)$') {
                    if ($session.History.Count -ge 30) { $session.History.RemoveAt(0) }
                    $session.History.Add($text)
                }
                $session.Index = $session.History.Count
                $command.Clear()
            } catch {
                & $disconnect
                $stateLabel.Text = 'Не удалось отправить команду. Подключите порт снова.'
            }
        })
        $command.Add_KeyDown({
            param($sender,$eventArgs)
            if ($suggestions.Visible) {
                if ($eventArgs.KeyCode -in @('Enter','Tab')) {
                    $eventArgs.SuppressKeyPress = $true
                    & $chooseHint
                    return
                }
                if ($eventArgs.KeyCode -eq 'Escape') {
                    $eventArgs.SuppressKeyPress = $true
                    $suggestions.Hide()
                    return
                }
                if ($eventArgs.KeyCode -in @('Up','Down')) {
                    $eventArgs.SuppressKeyPress = $true
                    $move = if ($eventArgs.KeyCode -eq 'Up') { -1 } else { 1 }
                    $suggestions.SelectedIndex = [Math]::Max(0,[Math]::Min($suggestions.Items.Count-1,$suggestions.SelectedIndex+$move))
                    return
                }
            }
            if ($eventArgs.KeyCode -notin @('Up','Down') -or !$session.History.Count) { return }
            $eventArgs.SuppressKeyPress = $true
            $next = $session.Index + $(if ($eventArgs.KeyCode -eq 'Up') { -1 } else { 1 })
            $session.Index = [Math]::Max(0,[Math]::Min($session.History.Count,$next))
            $command.Text = if ($session.Index -lt $session.History.Count) { $session.History[$session.Index] } else { '' }
            $command.SelectionStart = $command.TextLength
        })
        $x = 18
        foreach ($tip in @('ver','mcrs','board','get name','get radio','neighbors','stats-radio')) {
            $shortcut = Add-Control Button $tip $x 373 94 27 $dialog 'Quiet'
            $shortcut.Anchor = 'Bottom,Left'
            $shortcut.Add_Click({ param($sender,$eventArgs) $command.Text = $sender.Text; $command.Focus() })
            $x += 100
        }
        $clear.Add_Click({ $output.Clear() })
        $copy.Add_Click({ if ($output.Text) { try { [Windows.Forms.Clipboard]::SetText($output.Text) } catch {} } })
        if ($TestLayout) {
            if ($choosePort.Items.Count -ne 2 -or $send.Enabled -or $session.Port) {
                throw 'USB console must open without touching serial hardware.'
            }
            if ((Get-UsbConsoleLine ' ver ' 'LF') -cne "ver`n" -or (Get-UsbConsoleLine 'board' 'CRLF') -cne "board`r`n") {
                throw 'Incorrect serial console command framing.'
            }
            if (@(Get-UsbConsoleHints 'get time.' 'rep').Count -ne 0 -or
                @(Get-UsbConsoleHints 'get time.' 'comp').Count -ne 2 -or
                @(Get-UsbConsoleHints 'fw wi' 'rep')[0].Base -ne 'fw wifi') {
                throw 'USB commands catalog role/prefix mismatch.'
            }
            return
        }
        $null = $dialog.ShowDialog($form)
    } finally {
        if ($disconnect) { & $disconnect }
        $rx.Dispose()
        $dialog.Dispose()
        if ($portWasRunning) { $portTimer.Start() }
        Set-Controls
    }
}

function Show-ManualUsb {
    if ($state.Process -or $method.SelectedIndex -ne 0 -or (Uses-Uf2Drive)) { return }
    $target = Get-Target
    $path = $firmware.Text
    if ($target -notmatch '^COM[0-9]+$' -or ![IO.File]::Exists($path) -or [IO.Path]::GetExtension($path) -ne '.mcfw') {
        Show-Notice 'Выберите USB-порт и полный .mcfw из GitHub, офлайн-библиотеки или с диска. Дельта не подходит.'
        return
    }
    $models = @('Heltec V4','Heltec V3','Seeed XIAO ESP32-C6','Heltec Wireless Paper','LilyGO T3-S3')
    $ids = @(1,2,3,6,8)
    $slugs = @('heltec-v4','heltec-v3','xiao-c6','heltec-paper','t3s3')
    $roles = @('Репитер','Компаньон')
    $dialog = New-LibraryDialog 'Модель не определилась / выбрать вручную' 610 225
    try {
        $null = Add-Control Label 'Сверьте маркировку платы и выберите текущую роль.' 18 55 570 22 $dialog
        $plate = Add-Control ComboBox '' 18 90 300 32 $dialog
        $plate.DropDownStyle = 'DropDownList'
        $plate.Items.AddRange([object[]]$models)
        $kind = Add-Control ComboBox '' 330 90 260 32 $dialog
        $kind.DropDownStyle = 'DropDownList'
        $kind.Items.AddRange([object[]]$roles)
        $next = Add-Control Button 'Продолжить' 448 160 142 35 $dialog
        $next.Enabled = $false
        $next.DialogResult = 'OK'
        $guard = { $next.Enabled = $plate.SelectedIndex -ge 0 -and $kind.SelectedIndex -ge 0 }
        $plate.Add_SelectedIndexChanged($guard)
        $kind.Add_SelectedIndexChanged($guard)
        $cancel = Add-Control Button 'Отмена' 312 160 125 35 $dialog 'Quiet'
        $cancel.DialogResult = 'Cancel'
        $dialog.CancelButton = $cancel
        if ($dialog.ShowDialog($form) -ne 'OK' -or $plate.SelectedIndex -lt 0 -or $kind.SelectedIndex -lt 0) { return }
        $modelIndex = $plate.SelectedIndex
        $roleId = $kind.SelectedIndex + 1
        $label = "$($models[$modelIndex]) · $($roles[$roleId-1])"
    } finally { $dialog.Dispose() }
    $header = New-Object byte[] 7
    try {
        $stream = [IO.File]::OpenRead($path)
        try { $count = $stream.Read($header,0,7) } finally { $stream.Dispose() }
    } catch { Show-Notice 'Не удалось прочитать .mcfw.'; return }
    if ($count -ne 7 -or [Text.Encoding]::ASCII.GetString($header,0,4) -cne 'MCFW' -or
        $header[4] -ne 1 -or $header[5] -ne $ids[$modelIndex] -or $header[6] -ne $roleId) {
        Show-Notice 'Модель или роль в .mcfw не совпадают с ручным выбором.'
        return
    }
    $message = "Записать $([IO.Path]::GetFileName($path)) на $target?" + $newline + $label + $newline + $newline +
        'Загрузчик проверит чип, разметку и активный слот. Запись только в свободный слот, без стирания данных. Сверьте маркировку и не меняйте текущую роль.'
    if ((Confirm-Flash $message -Warning) -and !$state.Process -and $method.SelectedIndex -eq 0 -and
        (Get-Target) -eq $target -and $firmware.Text -eq $path) {
        Start-Engine 'USBFlash' 'usb_flash.py' @('--port',$target,'--manual-board',$slugs[$modelIndex],'--manual-role',"$roleId",$path)
    }
}

function Select-EspBackupRole {
    $dialog = New-LibraryDialog 'Роль прошивки MeshCore-RS' 415 131
    try {
        $companion = Add-Control Button 'Компаньон' 18 55 182 38 $dialog
        $companion.DialogResult = 'Yes'
        $repeater = Add-Control Button 'Репитер' 215 55 182 38 $dialog
        $repeater.DialogResult = 'No'
        switch ($dialog.ShowDialog($form)) {
            'Yes' { return 'companion' }
            'No' { return 'repeater' }
        }
    } finally { $dialog.Dispose() }
}

function Get-BackupNamePart($value, [int]$limit) {
    $part = ([string]$value -replace '[<>:"/\\|?*\x00-\x1f\x7f]', '_').Trim(' ','.')
    if ($part.Length -gt $limit) {
        $part = $part.Substring(0,$limit).TrimEnd(' ','.')
        if ($part.Length -and [char]::IsHighSurrogate($part[$part.Length-1])) {
            $part = $part.Substring(0,$part.Length-1)
        }
    }
    return $part
}

function Get-EspBackupSuggestedName($device,[string]$scope) {
    $name = Get-BackupNamePart $device.node_name 50
    if (!$name) { $name = Get-BackupNamePart $device.model 50 }
    if (!$name) { $name = 'esp' }
    $version = Get-BackupNamePart $device.version 30
    $build = if ($device.build) { 'build' + $device.build } else { '' }
    if (!$scope) { $scope = 'full' }
    return (@($name,$version,$build,$scope,(Get-Date -Format 'yyyyMMdd-HHmmss')) | Where-Object { $_ }) -join '-'
}

function Show-EspBackup([switch]$Restore,[switch]$Full,[ValidateSet('','settings-only','key-only')][string]$Separate = '') {
    if ($state.Process -or $method.SelectedIndex -ne 0 -or (Uses-Uf2Drive)) { return }
    $target = Get-Target
    if (!$target) { Show-Notice 'Сначала выберите USB-порт ESP.'; return }
    $device = if ($state.DeviceKey -eq (Get-ContextKey)) { $state.Device } else { $null }
    if ((Get-DetectedCatalogBoard $device) -in @(4,5,7,9,10)) {
        Show-Notice 'Эта плата на nRF52. Резервные копии в этом разделе доступны только для ESP.'
        return
    }
    $isKey = $Separate -eq 'key-only'
    $roleOption = ''
    if ($Separate) {
        if ($device -and !$device.text_only -and $device.role -in @(1,2)) {
            $roleOption = if ($device.role -eq 1) { 'repeater' } else { 'companion' }
        } elseif (!$Restore) {
            $roleOption = Select-EspBackupRole
            if (!$roleOption) { return }
        }
    }
    $folder = Join-Path (Get-WindowsDownloads) 'ota-app\Backups'
    if ($Restore) {
        $picker = New-Object Windows.Forms.OpenFileDialog
        try {
            $picker.Filter = 'Копия MeshCore OTA (*.mcobak)|*.mcobak'
            if ([IO.Directory]::Exists($folder)) { $picker.InitialDirectory = $folder }
            if ($picker.ShowDialog($form) -ne 'OK') { return }
            $file = $picker.FileName
        } finally { $picker.Dispose() }
    }
    $record = if ($isKey) { 'ключ ноды' } else { 'настройки без ключа' }
    $title = if ($Separate) { $(if ($Restore) { "Перенести $record" } else { "Сохранить $record" }) }
        elseif ($Restore -and !$Full) { 'Перенести ключ и настройки' } elseif ($Restore) { 'Восстановить ESP полностью' } else { 'Сохранить полную копию ESP' }
    $dialog = New-LibraryDialog $title 565 $(if ($Restore) { 258 } else { 314 })
    try {
        $text = if ($Separate -and $Restore) {
            if ($isKey) { "На $target будет заменён только ключ ноды. Прошивка и настройки не меняются. Нужна точно такая же активная прошивка. Отключите исходную ноду." }
            else { "На $target будут заменены настройки MeshCore-RS. Ключ, NVS и сопряжения не меняются. Нужна точно такая же активная прошивка." }
        } elseif ($Separate) {
            $roleTitle = if ($roleOption -eq 'repeater') { 'репитер' } else { 'компаньон' }
            if ($isKey) { "Будет сохранён только ключ MeshCore-RS ($roleTitle) с порта $target. Он хранится без пароля. Не пересылайте и не публикуйте этот файл." }
            else { "Будут сохранены настройки MeshCore-RS ($roleTitle) с порта $target, без ключа, NVS, сопряжений и часов." }
        } elseif ($Restore -and !$Full) {
            "На $target будут заменены ключ и данные: nvs, meshcore, companion. Прошивка не меняется. Нужна точно такая же активная прошивка. Отключите исходную ноду."
        } elseif ($Restore) {
            "Память платы на порту $target будет перезаписана целиком, включая настройки и ключ ноды. Отключите исходную ноду. Сверьте модель и ревизию по маркировке."
        } else {
            "Будет считана основная флеш-память платы на порту $target. Нода перезапустится в загрузчик. Копия без пароля может содержать секретные данные."
        }
        $null = Add-Control Label $text 16 53 531 64 $dialog
        $null = Add-Control Label 'Модель и ревизия по маркировке платы' 16 119 531 25 $dialog
        $board = Add-Control TextBox $(if (!$Restore -and $device) { [string]$device.model } else { '' }) 16 144 531 27 $dialog
        $board.MaxLength = 100
        $buttonTop = 199
        if (!$Restore) {
            $null = Add-Control Label 'Имя файла копии (можно дополнить)' 16 178 531 23 $dialog
            $backupName = Add-Control TextBox (Get-EspBackupSuggestedName $device $Separate) 16 203 531 27 $dialog
            $backupName.MaxLength = 135
            $buttonTop = 255
        }
        $ok = Add-Control Button $(if ($Separate -and $Restore) { 'Подтвердить перенос' } elseif ($Restore -and !$Full) { 'Записать настройки' } elseif ($Restore) { 'Перезаписать плату' } else { 'Сохранить копию' }) 331 $buttonTop 216 37 $dialog
        $ok.DialogResult = 'OK'
        $ok.Enabled = $board.Text.Trim().Length -ge 3
        $board.Add_TextChanged({ $ok.Enabled = $board.Text.Trim().Length -ge 3 })
        $cancel = Add-Control Button 'Отмена' 198 $buttonTop 123 37 $dialog 'Quiet'
        $cancel.DialogResult = 'Cancel'
        $dialog.CancelButton = $cancel
        if (!$Restore -and $ok.Enabled) {
            $dialog.ActiveControl = $backupName
            $backupName.SelectionStart = $backupName.Text.Length
        }
        if ($dialog.ShowDialog($form) -ne 'OK' -or !$ok.Enabled) { return }
        $label = $board.Text.Trim()
        if (!$Restore) {
            $stem = Get-BackupNamePart ($backupName.Text -replace '(?i)\.mcobak$', '') 135
            if (!$stem) { $stem = Get-EspBackupSuggestedName $device $Separate }
            if ($stem -match '^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(\.|$)') { $stem = '_' + $stem }
        }
    } finally { $dialog.Dispose() }
    if (!$Restore) {
        $picker = New-Object Windows.Forms.SaveFileDialog
        try {
            $picker.Filter = 'Копия MeshCore OTA (*.mcobak)|*.mcobak'
            $picker.DefaultExt = 'mcobak'
            $picker.FileName = $stem + '.mcobak'
            try { $null = [IO.Directory]::CreateDirectory($folder) } catch { Show-Notice 'Не удалось создать папку копий в «Загрузках». Выберите другое расположение.' }
            if ([IO.Directory]::Exists($folder)) { $picker.InitialDirectory = $folder }
            if ($picker.ShowDialog($form) -ne 'OK') { return }
            $file = $picker.FileName
        } finally { $picker.Dispose() }
    }
    if ($state.Process -or $method.SelectedIndex -ne 0 -or (Uses-Uf2Drive) -or $target -cne (Get-Target)) {
        Show-Notice 'USB-порт изменился. Начните заново.'
        return
    }
    if ($Restore) {
        $scope = if ($Separate) { $Separate } elseif ($Full) { 'full' } else { 'settings' }
        $op = switch ($scope) { 'full' {'EspRestore'} 'settings-only' {'EspRestoreSettingsOnly'} 'key-only' {'EspRestoreKeyOnly'} default {'EspRestoreSettings'} }
        $arguments = @('restore',$file,'--port',$target,'--board',$label,'--scope',$scope,'--confirm-replace-flash')
        if ($roleOption) { $arguments += @('--role',$roleOption) }
        Start-Engine $op 'esp_backup.py' $arguments
    } else {
        $arguments = @('save',$file,'--port',$target,'--board',$label)
        if ($Separate) { $arguments += @('--scope',$Separate,'--role',$roleOption) }
        Start-Engine 'EspBackup' 'esp_backup.py' $arguments
    }
}

function Show-UsbRecovery([switch]$TestLayout, [string]$CapturePath) {
    if (!$TestLayout -and ($state.Process -or $method.SelectedIndex -ne 0 -or (Uses-Uf2Drive))) { return }
    $dialog = New-Object Windows.Forms.Form
    try {
        $dialog.Text = 'Резервная копия / восстановление'
        $dialog.Icon = $form.Icon
        $dialog.Font = $form.Font
        $dialog.StartPosition = 'CenterParent'
        $dialog.AutoScaleDimensions = [Drawing.SizeF]::new(96,96)
        $dialog.AutoScaleMode = 'Dpi'
        $dialog.BackColor = $palette.Surface
        $dialog.FormBorderStyle = 'FixedDialog'
        $dialog.ClientSize = [Drawing.Size]::new(500,409)
        $dialog.MinimizeBox = $false
        $dialog.MaximizeBox = $false

        $saveHeading = Add-Control Label 'Сохранение' 16 12 468 22 $dialog
        $saveHeading.Font = $buttonFont
        $key = Add-Control Button 'Сохранить ключ' 16 39 229 38 $dialog 'Primary'
        $key.Tag = 'key-only'
        $settings = Add-Control Button 'Сохранить настройки' 255 39 229 38 $dialog 'Primary'
        $settings.Tag = 'settings-only'
        $both = Add-Control Button 'Сохранить полную копию' 16 85 468 36 $dialog
        $both.Tag = 'full-backup'
        $restoreHeading = Add-Control Label 'Восстановление' 16 132 468 22 $dialog
        $restoreHeading.Font = $buttonFont
        $restoreKey = Add-Control Button 'Восстановить ключ' 16 157 229 38 $dialog
        $restoreKey.Tag = 'restore-key'
        $restoreSettings = Add-Control Button 'Восстановить настройки' 255 157 229 38 $dialog
        $restoreSettings.Tag = 'restore-settings'
        $restoreFull = Add-Control Button 'Восстановить полную копию' 16 203 468 36 $dialog 'Quiet'
        $restoreFull.Tag = 'restore-full'
        $serviceHeading = Add-Control Label 'Прошивка и выбор платы' 16 250 468 22 $dialog
        $serviceHeading.Font = $buttonFont
        $firmwareRestore = Add-Control Button 'Восстановить прошивку без полной очистки' 16 275 468 36 $dialog 'Quiet'
        $firmwareRestore.Tag = 'restore-firmware'
        $manual = Add-Control Button 'Модель не определилась / выбрать вручную…' 16 317 468 36 $dialog 'Quiet'
        $manual.Tag = 'manual'
        foreach ($action in @($key,$settings,$both,$restoreKey,$restoreSettings,$restoreFull,$firmwareRestore,$manual)) {
            $action.Add_Click({
                param($sender, $eventArgs)
                $owner = $sender.FindForm()
                $owner.Tag = $sender.Tag
                $owner.DialogResult = 'OK'
            })
        }
        $close = Add-Control Button 'Отмена' 360 363 124 35 $dialog 'Quiet'
        $close.DialogResult = 'Cancel'
        $dialog.ActiveControl = $close
        $dialog.CancelButton = $close
        if ($TestLayout) {
            if ($key.Text -cne 'Сохранить ключ' -or $settings.Text -cne 'Сохранить настройки' -or
                $key.Tag -cne 'key-only' -or $settings.Tag -cne 'settings-only' -or
                $key.Top -ne $settings.Top -or $key.Right -ge $settings.Left -or
                $settings.Right -gt $dialog.ClientSize.Width -or $saveHeading.Bottom -ge $key.Top -or
                $both.Bottom -ge $restoreHeading.Top -or $restoreHeading.Bottom -ge $restoreKey.Top -or
                $restoreKey.Text -cne 'Восстановить ключ' -or $restoreSettings.Text -cne 'Восстановить настройки' -or
                $restoreFull.Text -cne 'Восстановить полную копию' -or $both.Text -cne 'Сохранить полную копию' -or
                $restoreKey.Tag -cne 'restore-key' -or $restoreSettings.Tag -cne 'restore-settings' -or
                $restoreKey.Top -ne $restoreSettings.Top -or $restoreKey.Right -ge $restoreSettings.Left -or
                $restoreSettings.Right -gt $dialog.ClientSize.Width -or $restoreSettings.Bottom -ge $restoreFull.Top -or
                $restoreFull.Bottom -ge $serviceHeading.Top -or $serviceHeading.Bottom -ge $firmwareRestore.Top -or
                $manual.Bottom -ge $close.Top) {
                throw 'Backup modes must be independent first-level buttons.'
            }
            if ($CapturePath) {
                $dialog.Show()
                [Windows.Forms.Application]::DoEvents()
                $image = [Drawing.Bitmap]::new($dialog.Width, $dialog.Height)
                try {
                    $dialog.DrawToBitmap($image, [Drawing.Rectangle]::new(0,0,$image.Width,$image.Height))
                    $image.Save([IO.Path]::GetFullPath($CapturePath), [Drawing.Imaging.ImageFormat]::Png)
                } finally { $image.Dispose(); $dialog.Hide() }
            }
            return
        }
        if ($dialog.ShowDialog($form) -ne 'OK') { return }
        switch ($dialog.Tag) {
            'key-only' { Show-EspBackup -Separate 'key-only' }
            'settings-only' { Show-EspBackup -Separate 'settings-only' }
            'full-backup' { Show-EspBackup }
            'restore-key' { Show-EspBackup -Restore -Separate 'key-only' }
            'restore-settings' { Show-EspBackup -Restore -Separate 'settings-only' }
            'restore-full' { Show-EspBackup -Restore -Full }
            'restore-firmware' { Start-Ota 'USBFlash' }
            'manual' { Show-ManualUsb }
        }
    } finally { $dialog.Dispose() }
}

$usbConsole.Add_Click({ Show-UsbConsole })
$usbFlash.Add_Click({ Show-UsbRecovery })
$find.Add_Click({ if ($method.SelectedIndex -eq 2) { Start-Ota 'WifiDiscover' } else { Start-Ota 'List' } })
$info.Add_Click({ if (Test-WifiWeb) { Start-Ota 'WifiWebFind' } else { Start-Ota 'Info' } })
$eraseFlash.Add_CheckedChanged({
    if ($eraseFlash.Checked) { $update.Text = if (Can-ResetEspAppData) { 'Прошить со сбросом данных' } else { 'Прошить с очисткой' } }
    elseif ($update.Text -in @('Прошить с очисткой','Прошить со сбросом данных')) { $update.Text = 'Обновить прошивку' }
})
$update.Add_Click({ Start-Ota 'Update' })
$catalog.Add_Click({ Start-Ota 'Catalog' })
$exportDfu.Add_Click({ Start-Ota 'Export' })
$resetDfu.Add_Click({ Request-DfuReset })
$diskButton.Add_Click({ Select-Uf2Disk })
$form.Add_FormClosing({
    param($sender,$eventArgs)
    if ($state.Process) {
        $eventArgs.Cancel = $true
        Show-Notice 'Дождитесь завершения текущей операции.'
    }
})

function Start-ProgressFixture([string]$mode, [string[]]$lines) {
    $fixture = [Diagnostics.ProcessStartInfo]::new($exe)
    $fixture.Arguments = '-X utf8 -u -c ' + (Quote-Argument ($lines -join "`n"))
    $fixture.UseShellExecute = $false
    $fixture.CreateNoWindow = $true
    $fixture.RedirectStandardInput = $true
    $fixture.RedirectStandardOutput = $true
    $fixture.RedirectStandardError = $true
    $fixture.StandardOutputEncoding = [Text.Encoding]::UTF8
    $fixture.StandardErrorEncoding = [Text.Encoding]::UTF8
    Start-EngineProcess $mode $fixture
}

function Wait-ProgressFixture([scriptblock]$condition, [string]$failure) {
    $wait = [Diagnostics.Stopwatch]::StartNew()
    do {
        Receive-EngineOutput
        if (& $condition) { return }
        [Threading.Thread]::Sleep(15)
    } while ($wait.Elapsed.TotalSeconds -lt 8)
    throw $failure
}

function Test-OperationProgress {
    $testDir = Join-Path ([IO.Path]::GetTempPath()) ('ota-download-fixture-' + [Guid]::NewGuid().ToString('N'))
    $testPath = Join-Path $testDir 'smoke.uf2'
    try {
        $null = [IO.Directory]::CreateDirectory($testDir)
        [IO.File]::WriteAllBytes($testPath,[byte[]]@(1,2))
        $state.PendingDownload = @{ Key=(Get-ContextKey); Asset=@{ name='smoke.uf2'; format='.uf2'; source='cm4ker/meshcore-rs'; board=7; role=2 } }
        $testJsonPath = ConvertTo-Json $testPath -Compress
        Start-ProgressFixture 'Download' @('import json',
            'print("OTA_PROGRESS 0 100"); input()',
            'print("OTA_PROGRESS 25 100"); input()',
            'print("OTA_PROGRESS 100 100"); input()',
            ('print(json.dumps({"path": '+$testJsonPath+'}))'))
        if ($state.ProgressPercent -ne -1 -or $progressFill.Width -ne 0) { throw 'Unknown transfer must start with an empty track' }
        Wait-ProgressFixture { $state.ProgressPercent -eq 0 } 'No progress after the start of download'
        $state.Process.StandardInput.WriteLine('continue')
        Wait-ProgressFixture { $progressValue.Text -eq '25%' } 'No progress after receiving a quarter of the download'
        if ($progressFill.Width -ne [Math]::Round($track.ClientSize.Width / 4) -or $state.JournalOpen) { throw 'Progress fill must reflect the amount transferred with the journal closed' }
        $state.Process.StandardInput.WriteLine('continue')
        Wait-ProgressFixture { $state.ProgressPercent -eq 99 } 'Unverified transfer reached 100% or stopped updating'
        $state.Process.StandardInput.WriteLine('continue')
        Wait-ProgressFixture { !$state.Process } 'Transfer did not finish'
        if ($progressValue.Text -ne '100%' -or $firmware.Text -ne $testPath -or $log.Text -match 'OTA_PROGRESS') { throw 'Successful download or progress filtering failed' }

        Start-ProgressFixture 'DfuWrite' @('import sys', 'print("OTA_PROGRESS 100 100")', 'print("bad write", file=sys.stderr)', 'sys.exit(1)')
        Wait-ProgressFixture { !$state.Process } 'Failed flash did not finish'
        if ($state.ProgressPercent -ne 99 -or $progressValue.ForeColor -ne $palette.Error -or $log.Text -notmatch 'bad write' -or $log.Text -match 'OTA_PROGRESS') { throw 'Failure must retain the reported position and show the error' }

        Start-ProgressFixture 'Info' @('import json', 'print("OTA_PROGRESS 100 100")', 'print(json.dumps({"summary": "Test device"}))')
        if ($state.ProgressPercent -ne -1) { throw 'Checking a device inherited previous write progress' }
        Wait-ProgressFixture { !$state.Process } 'Device info did not finish'
        if ($state.Device.summary -ne 'Test device' -or $state.ProgressTitle -or $log.Text -match 'OTA_PROGRESS') { throw 'Info must preserve its data and clear the progress area' }

        Start-ProgressFixture 'Info' @('import sys', 'print("Bluetooth. Не удалось включить уведомления от платы.", file=sys.stderr)', 'print("Введите PIN с экрана платы.", file=sys.stderr)', 'sys.exit(1)')
        Wait-ProgressFixture { !$state.Process } 'Bluetooth error did not finish'
        if ($status.Text -notlike 'Bluetooth. *уведомления*' -or $log.Text -notlike '*Введите PIN*') {
            throw 'The Bluetooth failure and its instruction must be shown.'
        }

        Start-ProgressFixture 'Update' @('import sys', 'print("OTA_PROGRESS 100 100")', 'print("OTA_VERIFY_STATUS unknown")', 'sys.exit(1)')
        Wait-ProgressFixture { !$state.Process } 'Unverified update did not finish'
        if ($state.Verification -ne 'unknown' -or $firmware.Text -ne $testPath -or
            $status.Text -notlike 'Результат не подтверждён*' -or $log.Text -like '*OTA_VERIFY_STATUS*') {
            throw 'An unverified reboot must not be reported as a failed write or discard the selected file.'
        }

        $method.SelectedIndex = 1
        Start-ProgressFixture 'BleScan' @('import json',
            'print(json.dumps({"kind":"dfu","name":"loader fixture","address":"02:00:00:12:34:56","board":"heltec-t114"})); input()')
        Wait-ProgressFixture { $address.Items.Count -eq 1 } 'Device discovery did not stream a result before scan exit'
        $address.SelectedIndex = 0
        Select-BleTarget
        Wait-ProgressFixture { !$state.Process } 'Selected device did not interrupt the read-only discovery'
        if ($method.SelectedIndex -ne 3 -or (Get-Board) -ne 'heltec-t114' -or !$state.BleDevices[(Get-Target)] -or
            $state.ProgressTitle) { throw 'Combined discovery must retain and route the selected loader.' }
        $resetAddress = Get-Target
        Set-Firmware ''
        if (!$resetDfu.Enabled) { throw 'DFU reset must be available without any firmware file.' }
        $state.BleDevices[$resetAddress].kind = 'ambiguous'
        Set-Controls
        if ($resetDfu.Enabled) { throw 'An ambiguous device cannot be reset.' }
        $state.BleDevices[$resetAddress].kind = 'dfu'
        Set-Firmware $testPath
        Start-ProgressFixture 'DfuReset' @('print("DFU_RESET_STATUS still_connected")')
        Wait-ProgressFixture { !$state.Process } 'DFU reset check did not finish'
        if ((Get-Target) -ne $resetAddress -or $status.Text -notlike '*отключение Bluetooth не подтверждено*' -or
            $log.Text -like '*DFU_RESET_STATUS*') { throw 'Reset must correctly display a missing disconnect.' }
        Start-ProgressFixture 'DfuReset' @('input()', 'print("DFU_RESET_STATUS disconnected")')
        if ($resetDfu.Enabled -or $state.ProgressPercent -ne -1) { throw 'DFU reset is not a firmware transfer and cannot start twice.' }
        $state.Process.StandardInput.WriteLine('continue')
        Wait-ProgressFixture { !$state.Process } 'DFU reset did not finish'
        if ($resetDfu.Enabled -or $firmware.Text -ne $testPath -or
            $status.Text -notlike '*запуск прошивки не проверен*') {
            throw 'Reset must require rediscovery, preserve the file, and not claim verified application startup.'
        }

    } finally {
        if ([IO.Directory]::Exists($testDir)) { [IO.Directory]::Delete($testDir,$true) }
        if ($state.Process) {
            $timer.Stop()
            if (!$state.Process.HasExited) { $state.Process.Kill() }
            $state.Process.Dispose()
            $state.Process = $null
        }
    }
}

try {
    if ($BackupPreviewPath) {
        Show-UsbRecovery -TestLayout -CapturePath $BackupPreviewPath
        return
    }
    if ($SmokeTest -or $PreviewPath) {
        if ($transportButtons.Count -ne 3 -or $form.Icon -eq $null) { throw 'Windows UI failed to initialize' }
        foreach ($action in @($help,$info,$usbConsole,$usbFlash,$catalog,$offline,$clearFile,$journalToggle)) {
            if ($action.FlatAppearance.BorderSize -lt 1 -or $action.FlatAppearance.BorderColor -eq $action.BackColor) {
                throw 'An action lost its distinct button outline.'
            }
        }
        if ($usbFlash.Parent -ne $connection -or $usbFlash.Bottom -gt $connection.ClientSize.Height -or $eraseFlash.Checked) { throw 'Backup controls must fit the USB device card; erase defaults off.' }
        $releaseItems = @(@{ tag='r1'; prerelease=$false }, @{ tag='t2'; prerelease=$true })
        if (@(Get-CatalogChannel $releaseItems $false).tag -ne 'r1' -or
            @(Get-CatalogChannel $releaseItems $true).tag -ne 't2') { throw 'Catalog release channels are not separate.' }
        $deltaLabel = Get-AssetDetails @{ format = '.mcfd'; base = 192; build = 194; size = 24576 }
        if ($deltaLabel -notlike '*r192 → r194*') { throw 'Firmware delta must identify both builds.' }
        $firmware.Text = 'test.bin'
        $method.SelectedIndex = 2
        $address.Text = '192.168.1.50'
        if ($firmware.Text -or '.bin' -in @(Get-Formats) -or (Get-Target) -ne '192.168.1.50:5000') { throw 'TCP firmware selection failed' }
        $method.SelectedIndex = 1
        $state.Mode = 'BleScan'
        Receive-EngineLine 'Output' '{"kind":"dfu","name":"HT-n5262-OTA","address":"02:00:00:12:34:56","board":"heltec-t114"}'
        Finish-Engine 0
        if ($method.SelectedIndex -ne 3 -or $update.Text -ne 'Установить UF2 по Bluetooth' -or '.uf2' -notin @(Get-Formats) -or
            (Get-Board) -ne 'heltec-t114' -or (Get-Target) -ne '02:00:00:12:34:56') { throw 'DFU routing and selection failed' }
        $clientSize = $form.ClientSize
        Switch-Journal
        if (!$state.JournalOpen -or $journalToggle.Text -ne 'Свернуть') { throw 'Journal expansion failed' }
        $logHeight = $log.Height
        Resize-Journal 490
        if ($log.Height -le $logHeight -or $viewport.Height -lt 65 -or $form.ClientSize -ne $clientSize) {
            throw 'The journal must grow within the current window.'
        }
        Switch-Journal
        if ($state.JournalOpen -or $journalToggle.Text -ne 'Развернуть' -or $form.ClientSize -ne $clientSize) { throw 'Journal collapse failed' }
        Resize-Journal 300
        Resize-Journal 66
        if ($state.JournalOpen -or $log.Visible -or $drawerRow.Height -gt [Math]::Round(66 * (Get-UiDpi $form) / 96)) {
            throw 'Dragging down must collapse the journal.'
        }
        $form.ClientSize = [Drawing.Size]::new(668, 470)
        Set-OperationProgress 'Обновление прошивки' 25
        $shell.PerformLayout()
        $connection.PerformLayout()
        if ($address.Right -gt $connection.ClientSize.Width -or $info.Left -lt $help.Right -or $fileField.Right -gt $clearFile.Left -or
            $progressArea.Right -gt $journal.ClientSize.Width -or $progressFill.Width -ne [Math]::Round($track.ClientSize.Width / 4)) {
            throw 'Windows controls overlap at minimum width.'
        }
        $form.ClientSize = $clientSize
        if ($SmokeTest -and !(Test-Path -LiteralPath $exe -PathType Leaf)) { throw 'Missing Windows engine' }
        if ($SmokeTest) {
            Show-Library @{source='cm4ker/omcasm'; files=@(); total=0} -TestLayout
            Show-UsbConsole -TestLayout
            Show-UsbRecovery -TestLayout
            $usbFixture = ConvertFrom-Json '{"source":"cm4ker/meshcore-rs","boards":{"1":"Heltec V4","2":"Seeed"},"versions":[{"prerelease":false,"assets":[{"board":1,"role":1,"name":"rep.mcfw","format":".mcfw"},{"board":1,"role":2,"name":"comp.mcfw","format":".mcfw"},{"board":1,"role":1,"name":"rep.mcfd","format":".mcfd"}]},{"prerelease":true,"assets":[{"board":1,"role":1,"name":"test.mcfw","format":".mcfw"}]}]}'
            Show-UsbCatalog $usbFixture -TestLayout
            $previousMode = $method.SelectedIndex
            $method.SelectedIndex = 0
            Set-Firmware ''
            if ($update.Enabled -or $update.BackColor -ne $palette.Disabled -or
                $update.FlatAppearance.BorderColor -ne $palette.Stroke) { throw 'USB update must look disabled without firmware.' }
            Set-Firmware 'test.mcfd'
            if (!$update.Enabled -or $update.BackColor -ne $palette.Accent) { throw 'A selected USB delta should enable and highlight Update.' }
            Set-Firmware ''
            if ($update.Enabled) { throw 'Clearing firmware must disable Update.' }
            $method.SelectedIndex = 2
            Set-Firmware ''
            $wifiProfile.SelectedIndex = 1
            Set-WifiProfile
            if (!$info.Enabled -or $info.Text -ne 'Найти страницу' -or $update.Enabled -or $targetLabel.Text -notlike '*ссылка*' -or
                $wifiProfile.Right -gt $webCodeLabel.Left -or $webCodeLabel.Right -gt $webCode.Left -or
                $webCode.Right -gt $connection.ClientSize.Width -or $webCode.UseSystemPasswordChar -or $webCode.PasswordChar -ne [char]0 -or
                $webBoard.Bottom -gt $deviceDetails.Top -or (Get-WifiWebBoard)) {
                throw 'Wi-Fi web mode must start with an empty endpoint and a visible code field, without overlapping controls.'
            }
            $address.Text = 'http://192.168.1.50/update'
            if (!$info.Enabled -or $info.Text -ne 'Найти страницу' -or $update.Enabled -or
                @(Get-Formats).Count -ne 1 -or (Get-Formats) -ne '.mcfw' -or !$catalog.Enabled -or !$offline.Enabled) { throw 'Web check and catalogs must work without explicit board selection.' }
            $webBoard.SelectedIndex = 2
            Set-Controls
            if (!$catalog.Enabled -or (Get-WifiWebBoard) -ne 2) { throw 'Catalog must allow the selected non-V4 board.' }
            $firmware.Text = 'smoke.mcfw'
            Set-Controls
            if ($update.Enabled) { throw 'Wi-Fi write must require a code.' }
            $webCode.Text = '123456'
            if (!$update.Enabled) { throw 'Wi-Fi write controls not shown together.' }
            $state.Mode = 'WifiWebCheck'
            $state.WifiCheckKey = Get-ContextKey
            Finish-Engine 0
            if ($deviceDetails.Text -notlike '*Модель и версия не проверены*' -or $state.Device -or $state.PendingUpdate) {
                throw 'Availability must not become device identity or a pending flash.'
            }
            $wifiProfile.SelectedIndex = 0
            Set-WifiProfile
            $address.Text = '192.168.1.50'
            if ($info.Text -ne 'Проверить устройство' -or $find.Text -ne 'Найти компаньона' -or $webCode.Text -or (Get-Target) -ne '192.168.1.50:5000' -or '.mcfd' -notin @(Get-Formats)) {
                throw 'Wi-Fi companion is not a TCP device check.'
            }
            $method.SelectedIndex = $previousMode
            Test-OperationProgress
        }
        if ($PreviewPath) {
            $method.SelectedIndex = 0
            Set-Firmware ''
            $state.Device = $null
            $state.DeviceKey = ''
            Set-Controls
            Set-OperationProgress '' -1
            $status.Text = 'Подключите устройство, чтобы начать.'
            $form.StartPosition = 'Manual'
            $form.Location = [Drawing.Point]::new(-20000, -20000)
            $form.ShowInTaskbar = $false
            $form.Opacity = 0
            $form.Show()
            [Windows.Forms.Application]::DoEvents()
            $image = [Drawing.Bitmap]::new($form.Width, $form.Height)
            try {
                $form.DrawToBitmap($image, [Drawing.Rectangle]::new(0, 0, $image.Width, $image.Height))
                $image.Save([IO.Path]::GetFullPath($PreviewPath), [Drawing.Imaging.ImageFormat]::Png)
            } finally {
                $image.Dispose()
                $form.Hide()
            }
        }
        Write-Output 'Windows UI smoke passed'
    } elseif (-not (Test-Path -LiteralPath $exe -PathType Leaf)) {
        Show-Notice 'Поместите engine\python.exe в папку рядом с интерфейсом.'
    } else {
        $form.Add_Shown({
            if ($MeshCorePortableMark) { $MeshCorePortableMark.Invoke('window-shown') }
            if ($MeshCorePortableMeasure) { $form.Close(); return }
            $portLabels.Shown = $true
            $portTimer.Start()
        })
        $null = $form.ShowDialog()
    }
} finally {
    $portTimer.Dispose()
    $deviceTimer.Dispose()
    $tips.Dispose()
    $timer.Dispose()
    $brandIcon.Image.Dispose()
    $form.Dispose()
    foreach ($font in @($uiFont, $sectionFont, $buttonFont, $smallFont, $titleFont, $logFont)) { $font.Dispose() }
    Stop-PortLabels
}
