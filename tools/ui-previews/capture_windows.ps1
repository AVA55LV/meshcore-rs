param([Parameter(Mandatory=$true)][string]$Out)
$ErrorActionPreference='Stop'
$root=(Resolve-Path tools/desktop-flasher).Path
$source=Join-Path $root 'windows\MeshCore.ps1'
$tmp=Join-Path $root 'windows\MeshCore.preview-wifi.ps1'
$ps51=Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
$encoding=[Text.UTF8Encoding]::new($true)
function Preview($script,$name) {
    $target=Join-Path $Out $name
    & $ps51 -NoProfile -STA -ExecutionPolicy Bypass -File $script -PreviewPath $target
    if ($LASTEXITCODE -ne 0 -or (Get-Item -LiteralPath $target).Length -lt 2000) { throw "Preview failed: $name" }
}
Preview $source 'windows-usb.png'
$s=[IO.File]::ReadAllText($source)
$old='        if ($PreviewPath) {'+[Environment]::NewLine
$s=$s.Replace("`r`n","`n")
$old="        if (`$PreviewPath) {`n            `$method.SelectedIndex = 0"
if (!$s.Contains($old) -or $s.Split([string[]]@($old),[StringSplitOptions]::None).Count -ne 2) { throw 'Preview fixture changed' }
$replacement=@'
        if ($PreviewPath) {
            $method.SelectedIndex = 2
            $wifiProfile.SelectedIndex = 1
            Set-WifiProfile
'@
try {
    [IO.File]::WriteAllText($tmp,$s.Replace($old,$replacement.TrimEnd()),$encoding)
    Preview $tmp 'windows-wifi-repeater.png'
} finally {
    if (Test-Path -LiteralPath $tmp) { Remove-Item -LiteralPath $tmp }
}
