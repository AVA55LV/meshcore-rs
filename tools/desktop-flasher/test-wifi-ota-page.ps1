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
            $node.Name -in @('Test-WifiWeb','Get-WifiOtaPage','Get-Target','Start-Ota','Queue-DeviceCheck')
    }, $false)
    if ($functions.Count -ne 5) { throw "Missing Wi-Fi routing functions in $path" }
    foreach ($fn in $functions) { . ([scriptblock]::Create($fn.Extent.Text)) }
    $method = @{ SelectedIndex = 2 }
    $address = @{ Text = '' }
    $state = @{ Process = $null }
    $deviceTimer = [pscustomobject]@{}
    $deviceTimer | Add-Member ScriptMethod Stop {}
    $firmware = @{ Text = 'example.mcfw' }
    $script:sent = $null
    $script:notice = ''
    function Get-FirmwareExtension { return '.mcfw' }
    function Read-WifiOtaCode([string]$uri,[string]$file) { return '654321' }
    function Start-Engine([string]$mode,[string]$script,[string[]]$argsList,[string]$uploadCode) {
        $script:sent = @($mode,$script,$argsList[0],$argsList[1],$uploadCode)
    }
    function Show-Notice([string]$message) { $script:notice = $message }
    foreach ($url in @('http://192.168.1.37/update','http://192.168.4.1/update','http://10.2.3.4/update','http://172.31.0.1/update')) {
        $address.Text = $url
        $script:sent = $null
        Queue-DeviceCheck
        Start-Ota 'Catalog'
        if ($script:sent) { throw 'Upload launched without user action' }
        Start-Ota 'Update'
        if (($script:sent -join '|') -cne "WifiWeb|wifi_ota_page.py|$url|example.mcfw|654321") { throw "Rejected $url" }
    }
    foreach ($url in @('http://8.8.8.8/update','http://172.32.0.1/update','http://10.0.0.256/update',
        'http://192.168.01.37/update','http://192.168.1.37/update?code=123456',
        'http://192.168.1.37@other.test/update','http://192.168.1.37:5000/update','https://192.168.1.37/update')) {
        $script:sent = $null
        $script:notice = ''
        $address.Text = $url
        Start-Ota 'Info'
        if ($script:sent -or !$script:notice) { throw "Unexpected route for $url" }
    }
    $address.Text = '192.168.1.37'
    if ((Test-WifiWeb) -or (Get-Target) -cne '192.168.1.37:5000') { throw 'Ordinary TCP changed' }
    "Verified: $path"
}
