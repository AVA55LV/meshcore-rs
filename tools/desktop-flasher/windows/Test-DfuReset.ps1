# Test the production PowerShell reset functions without WinForms, firmware, or Bluetooth.
$ErrorActionPreference = 'Stop'
$tokens = $null
$errors = $null
$tree = [System.Management.Automation.Language.Parser]::ParseFile(
    (Join-Path $PSScriptRoot 'MeshCore.ps1'), [ref]$tokens, [ref]$errors)
if ($errors.Count) { throw ($errors | Out-String) }
foreach ($name in @('Get-Target','Get-BleObservation','Get-SelectedDfuResetTarget','Request-DfuReset','Receive-EngineLine','Finish-Engine')) {
    $def = $tree.Find({
        param($node)
        $node -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -eq $name
    }, $true)
    if (!$def) { throw "Missing $name" }
    . ([ScriptBlock]::Create($def.Extent.Text))
}

$mac = '02:00:00:12:34:56'
$entry = @{ kind='dfu'; name="Loader`nName"; address=$mac }
$state = @{ Process=$null; ActiveBleKey=$mac; BleDevices=@{ $mac=$entry }; Calls=0; Prompts=0; Notices=0 }
$address = @{ Text="Loader ($mac)"; SelectedItem="Loader ($mac)"; SelectedIndex=0 }
$method = @{ SelectedIndex=3 }
$test = @{ Answer=$true; Switch=$false; Sent=$null }
function Show-Notice($message) { $state.Notices++ }
function Confirm-DfuReset($name,$key) {
    $state.Prompts++
    if ($name -cne 'Loader Name' -or $key -cne $mac) { throw 'Prompt must identify the exact device.' }
    if ($test.Switch) { $state.ActiveBleKey = '02:00:00:12:34:57' }
    return $test.Answer
}
function Start-Engine($mode,$scriptName,$arguments) {
    $state.Calls++
    $test.Sent = @($mode,$scriptName) + @($arguments)
}
function Assert-Equal($actual,$expected,$case) {
    if ($actual -cne $expected) { throw "${case}: expected <$expected>, got <$actual>" }
}

Request-DfuReset
Assert-Equal $state.Calls 1 'Confirmed reset'
Assert-Equal ($test.Sent -join '|') "DfuReset|nrf_flash.py|dfu-reset|$mac" 'Standalone engine arguments'
$test.Answer=$false
Request-DfuReset
Assert-Equal $state.Calls 1 'Declined reset'
$test.Answer=$true
$test.Switch=$true
Request-DfuReset
Assert-Equal $state.Calls 1 'Target changed during confirmation'
$test.Switch=$false
$state.ActiveBleKey=$mac
$entry.kind='meshcore'
Request-DfuReset
$entry.kind='ambiguous'
Request-DfuReset
$entry.kind='dfu'
$address.SelectedIndex=-1
Request-DfuReset
$address.SelectedIndex=0
$method.SelectedIndex=1
Request-DfuReset
$method.SelectedIndex=3
$state.Process=$true
Request-DfuReset
Assert-Equal $state.Prompts 3 'Invalid and busy states must not ask for confirmation'
Assert-Equal $state.Calls 1 'Invalid and busy states must not start reset'
Assert-Equal $state.Notices 4 'Invalid states require selecting a loader'
$status = @{ Text='' }
$tips = [pscustomobject]@{}
$tips | Add-Member ScriptMethod SetToolTip { param($control,$message) }
$state.Mode = 'DfuReset'
$state.Cleared = 0
function Clear-DfuResetSelection { $state.Cleared++ }
Receive-EngineLine 'Output' 'DFU_RESET_STATUS still_connected'
Finish-Engine 0
Assert-Equal ($status.Text -like '*отключение Bluetooth не подтверждено*') $true 'Acknowledged without disconnect'
Assert-Equal $state.Cleared 0 'Connected loader is not removed'
Receive-EngineLine 'Output' 'DFU_RESET_STATUS unconfirmed'
Finish-Engine 1
Assert-Equal ($status.Text -like '*до подтверждения*') $true 'Disconnect without acknowledgement'
Assert-Equal $state.Cleared 1 'Stale loader after unacknowledged disconnect'
Receive-EngineLine 'Output' 'DFU_RESET_STATUS disconnected'
Finish-Engine 0
Assert-Equal ($status.Text -like '*запуск прошивки не проверен*') $true 'Disconnect is not verified application startup'
Assert-Equal $state.Cleared 2 'Stale loader after acknowledged disconnect'
'PowerShell DFU reset dispatch, guards and outcomes passed.'
