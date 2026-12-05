$ErrorActionPreference = 'Stop'
foreach ($name in @('windows/MeshCore.ps1','windows-fast-release/MeshCore.ps1')) {
    $path = Join-Path $PSScriptRoot $name
    $errors = $tokens = $null
    $ast = [System.Management.Automation.Language.Parser]::ParseFile($path,[ref]$tokens,[ref]$errors)
    if ($errors) { throw ($errors | Out-String) }
    $functions = $ast.FindAll({
        param($node)
        $node -is [System.Management.Automation.Language.FunctionDefinitionAst] -and
            $node.Name -in @('Get-DetectedCatalogBoard','Get-ExactExternalModel','Test-DownloadedAsset','Complete-FirmwareDownload','Select-AutoUsbConsolePort')
    },$true)
    if ($functions.Count -ne 5) { throw 'Required selection logic missing' }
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
        $signed = @{ name='heltec-v4-companion-r123.mcfw'; role=2; board=1;source='cm4ker/omcasm';format='.mcfw'}
        $delta = @{ name='heltec-v4-companion-r123.from-r115.mcfd'; role=2; board=1;source='cm4ker/meshcore-rs';format='.mcfd';base=115}
        foreach ($asset in @($external,$signed,$delta)) { [IO.File]::WriteAllBytes((Join-Path $root $asset.name),[byte[]]@(1,2)) }
        $webContext = $false
        $webBoard = 1
        function Get-Formats { if ($webContext) { '.mcfw' } else { '.mcfw'; '.mcfd'; '.bin'; '.uf2' } }
        function Test-WifiWeb { return $webContext }
        function Get-WifiWebBoard { return $webBoard }
        function Test-WifiCatalogAsset($asset,$source,$board) { return $asset.board -eq $board -and $asset.role -eq 1 -and $asset.format -ceq '.mcfw' }
        function Get-ContextKey { return 'selected' }
        $portPresent = $true
        function Test-DownloadSerialPresent { return $portPresent }
        function Set-Firmware($path) { $script:Attached = $path }
        $script:Attached = ''
        foreach ($asset in @($external,$signed,$delta)) {
            $saved = Join-Path $root $asset.name
            $isExternal = $asset -eq $external
            if (!(Test-DownloadedAsset $asset $saved $state.Device $isExternal)) { throw "Exact asset refused: $($asset.name)" }
            if (Test-DownloadedAsset $asset $saved @{board=1;model='Heltec V4.3';role=1;build=115} $isExternal) { throw 'Role mismatch accepted' }
            $state.PendingDownload = @{Key='selected';Asset=$asset}
            Complete-FirmwareDownload @{path=$saved} $isExternal
            if ($script:Attached -cne $saved -or $state.PendingDownload) { throw 'Verified download did not attach once' }
        }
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
