param([string[]]$Paths = @(
    "$PSScriptRoot/windows/MeshCore.ps1",
    "$PSScriptRoot/windows-fast-release/MeshCore.ps1"
))
$ErrorActionPreference = 'Stop'
foreach ($path in $Paths) {
    $tokens = $errors = $null
    $ast = [System.Management.Automation.Language.Parser]::ParseFile($path, [ref]$tokens, [ref]$errors)
    if ($errors.Count -ne 0) { throw "$path : $($errors | Out-String)" }
    $functions = $ast.FindAll({
        param($node)
        $node -is [System.Management.Automation.Language.FunctionDefinitionAst] -and
            $node.Name -in @('Test-WifiWeb','Get-WifiOtaPage','Test-WifiCode','Get-WifiWebBoard','Test-WifiCatalogAsset',
                'Get-WifiDiscoveryRows','Get-Target','Get-ContextKey','Start-Ota','Queue-DeviceCheck','Finish-Engine',
                'Test-FullEspBin','Test-EspAppBin','Get-SelectedCatalogEspBin','Can-EraseEspFlash','Can-ResetEspAppData')
    }, $false)
    if ($functions.Count -ne 16) { throw "Missing Wi-Fi routing functions in $path" }
    foreach ($fn in $functions) { . ([scriptblock]::Create($fn.Extent.Text)) }
    $method = @{ SelectedIndex = 2 }
    $wifiProfile = @{ SelectedIndex = 0 }
    $address = @{ Text = '' }
    $status = @{ Text = '' }
    $state = @{ Process = $null; PendingUpdate = $null; WifiModeChosen = $false }
    $deviceTimer = [pscustomobject]@{}
    $deviceTimer | Add-Member ScriptMethod Stop {}
    $tips = [pscustomobject]@{}
    $tips | Add-Member ScriptMethod SetToolTip { param($control,$message) }
    $webCode = [pscustomobject]@{ Text = '' }
    $webCode | Add-Member ScriptMethod Clear { $this.Text = '' }
    $webBoard = @{ SelectedIndex = 0; Text = 'Выберите модель ESP-репитера' }
    $webBoards = [ordered]@{'none'=0; 'Heltec V4'=1; 'Heltec V3'=2; 'Seeed XIAO ESP32-C6'=3; 'Heltec Wireless Paper'=6; 'LilyGO T3-S3'=8}
    $firmware = @{ Text = 'example.mcfw' }
    $script:sent = $null
    $script:sentCode = ''
    $script:notice = ''
    $script:confirmCount = 0
    $script:changeAfterConfirm = $null
    $script:confirmAnswer = $true
    $newline = [Environment]::NewLine
    function Get-FirmwareExtension { return [IO.Path]::GetExtension($firmware.Text).ToLowerInvariant() }
    function Uses-Uf2Drive { return $false }
    function Get-PortNumber([string]$text) { return $text }
    function Get-Formats { '.mcfw'; '.mcfd'; '.bin'; '.uf2' }
    function Set-Controls { }
    function Select-WifiCompanion($rows) {
        if ($rows.Count -ne 2 -or $rows[0].Label -cne 'Fixture · 192.168.10.2:5012' -or
            $rows[1].Endpoint -cne '169.254.4.99:5000') { throw 'Discovery allowed ambiguous or foreign inputs' }
        return $rows[0].Endpoint
    }
    function Select-FirmwareSource { return 'cm4ker/meshcore-rs' }
    function Start-Library([string]$mode,[string[]]$arguments) {
        $script:sent = @($mode,$state.LibrarySource) + $arguments
        $script:sentCode = ''
    }
    function Confirm-Flash([string]$message,[switch]$Warning) {
        $script:confirmCount++
        $script:lastQuestion=$message
        if ($message -like '*654321*' -or !$Warning -or
            ($method.SelectedIndex -eq 0 -and $message -notlike '*через загрузчик ESP*') -or
            ($method.SelectedIndex -ne 0 -and $message -notlike "*$($webBoard.Text) (репитер)*")) { throw 'Code leaked to confirmation or wrong model/role' }
        if ($script:changeAfterConfirm) { & $script:changeAfterConfirm }
        return $script:confirmAnswer
    }
    function Start-Engine([string]$mode,[string]$script,[string[]]$argsList,[string]$uploadCode) {
        $script:sent = @($mode,$script) + $argsList
        $script:sentCode = $uploadCode
        if (($argsList -join '|') -like '*654321*') { throw 'Code leaked in arguments' }
    }
    function Show-Notice([string]$message) { $script:notice = $message }
    foreach ($transport in @(0,1,2,3)) {
        $method.SelectedIndex = $transport
        $script:sent = $null
        Start-Ota 'Catalog'
        if (($script:sent -join '|') -cne 'UsbCatalogIndex|cm4ker/meshcore-rs|github-catalog' -or
            $script:sentCode -or $script:confirmCount) { throw 'Catalog required a target or attempted a write' }
    }
    $method.SelectedIndex = 2
    $webBoard.SelectedIndex = 2
    $webBoard.Text = 'Heltec V3'
    $wifiProfile.SelectedIndex = 1
    $state.WifiModeChosen = $true
    $address.Text = ''
    Start-Ota 'Catalog'
    if (($script:sent -join '|') -cne 'UsbCatalogIndex|cm4ker/meshcore-rs|github-catalog' -or $script:sentCode) {
        throw 'Web-repeater mode must use the same offline-safe catalog browser'
    }
    foreach ($bad in @(
        @{board=1;role=1;format='.mcfw';source='cm4ker/meshcore-rs'},
        @{board=2;role=2;format='.mcfw';source='cm4ker/meshcore-rs'},
        @{board=2;role=1;format='.mcfd';source='cm4ker/meshcore-rs'},
        @{board=2;role=1;format='.mcfw';source='cm4ker/omcasm'})) {
        if (Test-WifiCatalogAsset $bad 'cm4ker/meshcore-rs' 2) { throw 'Wrong catalog row escaped the selected board/source/role/format filter' }
    }
    if (!(Test-WifiCatalogAsset @{board=2;role=1;format='.mcfw';source='cm4ker/meshcore-rs'} 'cm4ker/meshcore-rs' 2)) {
        throw 'Valid non-V4 catalog row was not selectable'
    }
    $state.WifiModeChosen = $false
    foreach ($url in @('http://192.168.1.37/update','http://192.168.4.1/','http://10.2.3.4/update','http://172.31.0.1/update')) {
        $address.Text = $url
        $urlNormalized = if ($url.EndsWith('/')) { $url + 'update' } else { $url }
        $webBoard.SelectedIndex = 0
        $script:sent = $null
        Queue-DeviceCheck
        if ($script:sent) { throw 'Upload launched without user action' }
        $confirmedBefore = $script:confirmCount
        foreach ($mode in @('WifiWebCheck','Info')) {
            $firmware.Text = ''
            $webCode.Text = ''
            $script:sent = $null
            Start-Ota $mode
            if (($script:sent -join '|') -cne "WifiWebCheck|wifi_ota_page.py|--check|$urlNormalized" -or
                $script:sentCode -or $script:confirmCount -ne $confirmedBefore -or $state.PendingUpdate) { throw "Unsafe check route: $url" }
        }
        $webBoard.SelectedIndex = 2
        $firmware.Text = 'example.mcfw'
        $webCode.Text = '654321'
        Start-Ota 'Update'
        if (($script:sent -join '|') -cne "WifiWeb|wifi_ota_page.py|--board|2|$urlNormalized|example.mcfw" -or
            $script:sentCode -cne '654321' -or $webCode.Text -or $script:confirmCount -ne $confirmedBefore + 1) { throw "Rejected $url" }
    }
    foreach ($url in @('http://8.8.8.8/update','http://172.32.0.1/update','http://10.0.0.256/update',
        'http://192.168.01.37/update','http://192.168.1.37/update?code=123456',
        'http://192.168.1.37@other.test/update','http://192.168.1.37:5000/update','https://192.168.1.37/update')) {
        $script:sent = $null
        $script:notice = ''
        $address.Text = $url
        Start-Ota 'Info'
        if ($script:sent -or !$script:notice -or (Get-Target)) { throw "Unexpected route for $url" }
    }
    $state.WifiModeChosen = $true
    $wifiProfile.SelectedIndex = 0
    $address.Text = '192.168.1.37'
    Start-Ota 'Info'
    if (($script:sent -join '|') -cne 'Info|ota_app.py|--tcp|192.168.1.37:5000|--device-json' -or $script:sentCode) {
        throw 'Companion verification did not use TCP device info'
    }
    $address.Text = 'http://192.168.1.37/update'
    $script:sent = $null
    $script:notice = ''
    Start-Ota 'Info'
    if ($script:sent -or !$script:notice -or (Test-WifiWeb) -or (Get-Target)) { throw 'Explicit TCP routed a URL' }
    $address.Text = ''
    Start-Ota 'WifiDiscover'
    if (($script:sent -join '|') -cne 'WifiDiscover|ota_app.py|--discover-wifi' -or $script:sentCode) {
        throw 'Companion discovery must not connect to a device or write'
    }
    $state.Mode = 'WifiDiscover'
    $state.Text = '{"devices":[{"name":"Fixture","host":"192.168.10.2","port":5012},{"name":"dup","host":"192.168.10.2","port":5012},{"name":"link local","host":"169.254.4.99","port":5000},{"name":"external","host":"1.1.1.1","port":5000},{"name":"invalid port","host":"192.168.2.1","port":65536},{"name":"invalid host","host":"192.168.255.256","port":5000}]}'
    Finish-Engine 0
    if ($address.Text -cne '192.168.10.2:5012' -or $state.Device -or $state.PendingUpdate -or
        ($script:sent -join '|') -cne 'WifiDiscover|ota_app.py|--discover-wifi') { throw 'Child selection has side effects beyond address' }
    $wifiProfile.SelectedIndex = 1
    $address.Text = ''
    $script:sent = $null
    Start-Ota 'WifiWebCheck'
    if ($script:sent) { throw 'Empty generic check must not try the fallback URL' }
    Start-Ota 'WifiWebFind'
    if (($script:sent -join '|') -cne 'WifiWebCheck|wifi_ota_page.py|--check|http://192.168.4.1/update' -or $script:sentCode) {
        throw 'Explicit web search must try only the default endpoint without code'
    }
    $state.Mode = 'WifiWebCheck'
    Finish-Engine 2
    if ($address.Text -or $state.WifiCheckResult -ne 'unavailable') { throw 'Unreachable fallback was used as the address' }
    Start-Ota 'WifiWebFind'
    Finish-Engine 0
    if ($address.Text -cne 'http://192.168.4.1/update' -or $state.WifiCheckResult -ne 'available' -or $state.Device) {
        throw 'Reachable fallback did not fill URL or claimed device identity'
    }
    $address.Text = ''
    Start-Ota 'WifiWebFind'
    $address.Text = 'http://10.2.3.4/update'
    Finish-Engine 0
    if ($address.Text -cne 'http://10.2.3.4/update') { throw 'Stale search overwrote user address' }
    $wifiProfile.SelectedIndex = 1
    $address.Text = '192.168.1.37'
    $script:sent = $null
    $script:notice = ''
    Start-Ota 'WifiWebCheck'
    if ($script:sent -or !$script:notice -or !(Test-WifiWeb)) { throw 'Explicit Web accepted a bare TCP address' }
    $address.Text = 'http://192.168.1.37/update'
    $firmware.Text = 'wrong.mcfd'
    $script:notice = ''
    Start-Ota 'Update'
    if ($script:sent -or !$script:notice) { throw 'Web accepted a delta' }
    $firmware.Text = 'example.mcfw'
    $script:notice = ''
    Start-Ota 'Update'
    if ($script:sent -or !$script:notice) { throw 'Web upload accepted empty code' }
    foreach ($change in @(
        { $webBoard.SelectedIndex = 1 }, { $address.Text = 'http://192.168.1.38/update' },
        { $firmware.Text = 'changed.mcfw' }, { $webCode.Text = '333333' }, { $wifiProfile.SelectedIndex = 0 })) {
        $script:sent = $null
        $script:notice = ''
        $webBoard.SelectedIndex = 2
        $wifiProfile.SelectedIndex = 1
        $address.Text = 'http://192.168.1.37/update'
        $firmware.Text = 'example.mcfw'
        $webCode.Text = '654321'
        $script:changeAfterConfirm = $change
        Start-Ota 'Update'
        if ($script:sent -or !$script:notice) { throw 'Changed context started an upload' }
    }
    $wifiProfile.SelectedIndex = 1
    $script:confirmAnswer = $false
    $script:changeAfterConfirm = $null
    Start-Ota 'Update'
    if ($script:sent) { throw 'Cancelled confirmation started an upload' }
    Start-Ota 'WifiWebCheck'
    $state.Mode = 'WifiWebCheck'
    $state.Device = $null
    Finish-Engine 0
    if ($state.Device -or $state.PendingUpdate -or $state.WifiCheckResult -ne 'available' -or
        $status.Text -notlike '*Модель и версия не проверены*') { throw 'Web availability was reported as device verification' }
    Finish-Engine 2
    if ($state.WifiCheckResult -ne 'unavailable') { throw 'Failed Web availability did not clear the success result' }
    $method.SelectedIndex = 0
    $address.Text = 'COM7'
    $eraseFlash = @{Checked=$false}
    $tempBin = Join-Path ([IO.Path]::GetTempPath()) ([Guid]::NewGuid().ToString('N') + '.bin')
    try {
        $app = New-Object byte[] 36
        $app[0] = 0xe9; $app[12] = 9
        [Array]::Copy([BitConverter]::GetBytes([uint32]0xabcd5432L),0,$app,32,4)
        [IO.File]::WriteAllBytes($tempBin,$app)
        $firmware.Text = $tempBin
        $script:sent = $null
        Start-Ota 'Update'
        if ($script:sent) { throw 'Cancel on the ESP image dispatched a write.' }
        $script:confirmAnswer = $true
        Start-Ota 'Update'
        if (($script:sent -join '|') -cne "USBFlash|usb_flash.py|--port|COM7|$tempBin") {
            throw 'The regular button must dispatch a structurally valid raw ESP BIN to the USB loader, without prior OTA discovery.'
        }
        $script:sent = $null
        $eraseFlash.Checked = $true
        $script:confirmAnswer = $false
        Start-Ota 'Update'
        if ($script:sent -or $eraseFlash.Checked -or $script:lastQuestion -notlike '*удалены ключ ноды*') {
            throw 'App-only reset requires explicit confirmation of key loss.'
        }
        $eraseFlash.Checked = $true
        $script:confirmAnswer = $true
        Start-Ota 'Update'
        if (($script:sent -join '|') -cne "USBFlash|usb_flash.py|--port|COM7|$tempBin|--reset-app-data" -or $eraseFlash.Checked) {
            throw 'App-only reset must use the scoped flag and clear the checkbox.'
        }
        $full = New-Object byte[] 65572
        $full[0] = 0xe9; $full[0x8000] = 0xaa; $full[0x8001] = 0x50
        [Array]::Copy($app,0,$full,0x10000,$app.Length)
        [IO.File]::WriteAllBytes($tempBin,$full)
        $eraseFlash.Checked = $true
        Start-Ota 'Update'
        if (($script:sent -join '|') -cne "NewNode|usb_flash.py|--port|COM7|$tempBin|--new-node") {
            throw 'Only the structurally full image may dispatch explicit erase.'
        }
        $script:sent = $null
        $script:changeAfterConfirm = {$address.Text = 'COM8'}
        Start-Ota 'Update'
        if ($script:sent) { throw 'Changed COM port dispatched a write.' }
    } finally { Remove-Item -LiteralPath $tempBin -ErrorAction SilentlyContinue }
    "Verified: $path"
}
