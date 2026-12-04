param([string]$PathToScript = (Join-Path $PSScriptRoot 'MeshCore.ps1'))
$ErrorActionPreference='Stop'
$tokens=$null; $errors=$null
$ast=[System.Management.Automation.Language.Parser]::ParseFile($PathToScript,[ref]$tokens,[ref]$errors)
if ($errors.Count) { throw ($errors | Out-String) }
foreach ($name in 'Get-Target','Get-BleObservation','Get-SelectedDfuResetTarget','Commit-BleRow','Select-BleTarget') {
    $def=$ast.Find({param($n) $n -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $n.Name -eq $name},$true)
    . ([ScriptBlock]::Create($def.Extent.Text))
}
function Set-Controls {}
function Queue-DeviceCheck { $state.Checks++ }
$mac='02:00:00:12:34:56'
$runtime='02:00:00:12:34:55'
$state=@{BleDevices=@{$mac=@{kind='dfu';address=$mac};$runtime=@{kind='meshcore';address=$runtime}}; ActiveBleKey=''; BleTextEdited=$false; Process=$null; Checks=0}
$method=@{SelectedIndex=1}
$address=@{Text="old MeshCore ($runtime)";SelectedItem="HT-n5262-OTA ($mac)";SelectedIndex=1}
$model=@{SelectedIndex=0}
Commit-BleRow
if ((Get-Target) -ne $mac -or $state.ActiveBleKey -ne $mac -or $method.SelectedIndex -ne 3 -or !(Get-SelectedDfuResetTarget) -or $state.Checks) {
    throw 'Stale displayed text must not hide a committed DFU target or probe it as runtime.'
}
$state.BleTextEdited=$true
$address.Text=$runtime
if ((Get-Target) -ne $runtime -or (Get-SelectedDfuResetTarget)) { throw 'Edited text cannot retain a stale DFU selection.' }
$proc=[pscustomobject]@{HasExited=$false;Calls=0}
$proc | Add-Member ScriptMethod Kill { $this.Calls++ }
$state.Process=$proc
$state.Mode='BleScan'
$method.SelectedIndex=1
Commit-BleRow
Commit-BleRow
if ($state.ScanSelection -ne $mac -or $proc.Calls -ne 1 -or $method.SelectedIndex -ne 1) {
    throw 'Selection should stop scan once, wait for exit, and preserve the selected address.'
}
$state.Process=$null
Select-BleTarget
if ($method.SelectedIndex -ne 3 -or !(Get-SelectedDfuResetTarget)) { throw 'DFU must become active after scan exits.' }
$state.BleDevices[$mac].kind='ambiguous'
if (Get-SelectedDfuResetTarget) { throw 'Ambiguous row cannot be used for reset.' }
'Windows BLE selection functions: stale Text, edited address, stop-once, and confirmed DFU PASS.'
