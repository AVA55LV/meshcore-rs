$ErrorActionPreference = 'Stop'
foreach ($name in @('windows/MeshCore.ps1','windows-fast-release/MeshCore.ps1')) {
    $path = Join-Path $PSScriptRoot $name
    $errors = $tokens = $null
    $ast = [System.Management.Automation.Language.Parser]::ParseFile($path,[ref]$tokens,[ref]$errors)
    if ($errors) { throw ($errors | Out-String) }
    $functions = $ast.FindAll({
        param($node)
        $node -is [System.Management.Automation.Language.FunctionDefinitionAst] -and
            $node.Name -in @('Get-DetectedCatalogBoard','Get-ExactExternalModel','Test-DownloadedAsset','Complete-FirmwareDownload','Select-AutoUsbConsolePort','Get-FirmwareFit','Can-EraseEspFlash','Test-FullEspBin','Test-EspAppBin','Can-ResetEspAppData')
    },$true)
    if ($functions.Count -ne 10) { throw 'Required selection logic missing' }
    foreach ($fn in $functions) { . ([scriptblock]::Create($fn.Extent.Text)) }
    if ((Select-AutoUsbConsolePort @('COM7','COM9') 'COM9') -ne 'COM9' -or
        (Select-AutoUsbConsolePort @('COM7') '') -ne 'COM7' -or
        (Select-AutoUsbConsolePort @('COM7','COM9') 'COM2') -or
        (Select-AutoUsbConsolePort @() 'COM7')) { throw 'Incorrect serial console auto-selection' }
    $method = @{SelectedIndex=0}
    $state = @{ DeviceKey='selected'; Device=@{board=1; model='Heltec V4.3 OLED';role=2;build=115}; PendingDownload=$null }
    $status = @{Text=''}
    $log = [pscustomobject]@{}
    $log | Add-Member ScriptMethod AppendText { param($text) }
    $root = Join-Path ([IO.Path]::GetTempPath()) ([Guid]::NewGuid().ToString('N'))
    $null = [IO.Directory]::CreateDirectory($root)
    try {
        $external = @{ name='Heltec_V4.3_UI_0.22-merged.bin'; model='Heltec V4.3'; role=2; source='YaziAranea/MeshCore';format='.bin'}
        $appOnly = @{ name='Heltec_V4.3_UI_0.22-update.bin'; model='Heltec V4.3'; role=2; source='YaziAranea/MeshCore';format='.bin'}
        $signed = @{ name='heltec-v4-companion-r123.mcfw'; role=2; board=1;source='cm4ker/omcasm';format='.mcfw'}
        $delta = @{ name='heltec-v4-companion-r123.from-r115.mcfd'; role=2; board=1;source='cm4ker/meshcore-rs';format='.mcfd';base=115}
        foreach ($asset in @($external,$appOnly,$signed,$delta)) { [IO.File]::WriteAllBytes((Join-Path $root $asset.name),[byte[]]@(1,2)) }
        $webContext = $false
        $webBoard = 1
        function Uses-Uf2Drive { return $false }
        function Get-Formats { if ($webContext) { '.mcfw' } else { '.mcfw'; '.mcfd'; '.bin'; '.uf2' } }
        function Test-WifiWeb { return $webContext }
        function Get-WifiWebBoard { return $webBoard }
        function Test-WifiCatalogAsset($asset,$source,$board) { return $asset.board -eq $board -and $asset.role -eq 1 -and $asset.format -ceq '.mcfw' }
        function Get-ContextKey { return 'selected' }
        $portPresent = $true
        function Test-DownloadSerialPresent { return $portPresent }
        function Set-Firmware($path) { $script:Attached = $path }
        $script:Attached = ''
        foreach ($asset in @($external,$appOnly,$signed,$delta)) {
            $saved = Join-Path $root $asset.name
            $isExternal = $asset -eq $external -or $asset -eq $appOnly
            if (!(Test-DownloadedAsset $asset $saved $state.Device $isExternal)) { throw "Exact asset refused: $($asset.name)" }
            if (Test-DownloadedAsset $asset $saved @{board=1;model='Heltec V4.3';role=1;build=115} $isExternal) { throw 'Role mismatch accepted' }
            $state.PendingDownload = @{Key='selected';Asset=$asset}
            Complete-FirmwareDownload @{path=$saved} $isExternal
            if ($script:Attached -cne $saved -or $state.PendingDownload) { throw 'Verified download did not attach once' }
        }
        $firmware = @{Text=(Join-Path $root $appOnly.name)}
        function Get-FirmwareExtension { [IO.Path]::GetExtension($firmware.Text) }
        if ((Get-FirmwareFit).Blocked -or (Get-FirmwareFit).Text -notlike '*загрузчик*') { throw 'Known BIN must indicate checked ESP route' }
        $firmware.Text = Join-Path $root 'Другой-update.bin'
        if (!(Get-FirmwareFit).Blocked) { throw 'Unapproved BIN schema must not open USB flashing' }
        $firmware.Text = Join-Path $root $external.name
        if (Can-EraseEspFlash) { throw 'Filename alone must not permit full erase' }
        $firmware.Text = Join-Path $root 'custom.bin'
        $image = New-Object byte[] 65572
        $image[0] = 0xe9
        $image[0x8000] = 0xaa; $image[0x8001] = 0x50
        $image[0x10000] = 0xe9
        [Array]::Copy([BitConverter]::GetBytes([uint32]0xabcd5432L),0,$image,0x10020,4)
        [IO.File]::WriteAllBytes($firmware.Text,$image)
        if (!(Can-EraseEspFlash)) { throw 'Content-confirmed full custom BIN must allow erase' }
        $firmware.Text = Join-Path $root $appOnly.name
        if ((Can-EraseEspFlash) -or (Can-ResetEspAppData)) { throw 'SmartUI app must not allow reset or full erase' }
        $state.PendingDownload = @{Key='selected';Asset=$appOnly}
        Complete-FirmwareDownload @{path=$firmware.Text} $true
        if ($script:Attached -cne $firmware.Text -or $status.Text -notlike '*через ESP*') { throw 'App-only BIN selection and block not surfaced' }
        $unsupported = @{name='Heltec_V4.3_other.bin';model='Heltec V4.3';role=2;source='meshcore-dev/MeshCore';format='.bin'}
        $original = $firmware.Text
        $firmware.Text = Join-Path $root $unsupported.name
        [IO.File]::WriteAllBytes($firmware.Text,[byte[]]@(1,2))
        if (!(Test-DownloadedAsset $unsupported $firmware.Text $state.Device $true) -or !(Get-FirmwareFit).Blocked) {
            throw 'Unknown BIN may be selected but must not be flashable'
        }
        $esp = @{name='omcasm-esp-app.bin';source='cm4ker/omcasm';format='.bin';board=1;role=2;kind='esp-app';export_only=$false}
        $nrf = @{name='omcasm-nrf.bin';source='cm4ker/omcasm';format='.bin';board=9;role=2;kind='nrf-bin';export_only=$true}
        $installer = @{name='omcasm-installer.bin';source='cm4ker/omcasm';format='.bin';board=9;role=0;kind='installer';export_only=$true}
        $appHeader = New-Object byte[] 36
        $appHeader[0] = 0xe9; $appHeader[12] = 9
        [Array]::Copy([BitConverter]::GetBytes([uint32]0xabcd5432L),0,$appHeader,32,4)
        foreach ($asset in @($esp,$nrf,$installer)) { [IO.File]::WriteAllBytes((Join-Path $root $asset.name),$appHeader) }
        $firmware.Text = Join-Path $root $esp.name
        if (!(Test-DownloadedAsset $esp $firmware.Text $null $false) -or (Get-FirmwareFit).Blocked -or (Can-EraseEspFlash) -or !(Can-ResetEspAppData)) {
            throw 'USB must select a valid ESP app and only allow scoped reset'
        }
        foreach ($asset in @($nrf,$installer)) {
            if (Test-DownloadedAsset $asset (Join-Path $root $asset.name) $null $false) {
                throw 'OMCASM export-only BIN was attached'
            }
        }
        $method.SelectedIndex = 1
        if (Test-DownloadedAsset $esp $firmware.Text $null $false) { throw 'USB-only BIN attached to BLE' }
        $method.SelectedIndex = 2
        if (Test-DownloadedAsset $esp $firmware.Text $null $false) { throw 'USB-only BIN attached to TCP' }
        $method.SelectedIndex = 0
        $firmware.Text = $original
        if (Test-DownloadedAsset $external (Join-Path $root $external.name) @{board=1;model='Heltec V4 R8';role=2} $true) { throw 'External variant mismatch accepted' }
        if (Test-DownloadedAsset $delta (Join-Path $root $delta.name) @{board=1;role=2;build=116} $false) { throw 'Wrong delta base accepted' }
        $script:Attached = 'original'
        $state.PendingDownload = @{Key='old-context';Asset=$signed}
        Complete-FirmwareDownload @{path=(Join-Path $root $signed.name)} $false
        if ($script:Attached -ne 'original') { throw 'Stale download replaced current selection' }
        $portPresent = $false
        $state.PendingDownload = @{Key='selected';Asset=$external}
        Complete-FirmwareDownload @{path=(Join-Path $root $external.name)} $true
        if ($script:Attached -ne 'original') { throw 'Disconnected USB download replaced current selection' }
        $webContext = $true
        if (Test-DownloadedAsset $signed (Join-Path $root $signed.name) $state.Device $false) { throw 'Companion image attached via web repeater' }
    } finally { [IO.Directory]::Delete($root,$true) }
    Write-Output "Firmware selection passed: $name"
}
