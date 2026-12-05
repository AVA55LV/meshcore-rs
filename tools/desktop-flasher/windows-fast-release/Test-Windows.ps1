param([Parameter(Mandatory=$true)][string]$Launcher)
$ErrorActionPreference = 'Stop'
$root = Join-Path ([IO.Path]::GetTempPath()) ('OTA Package Проверка ' + [Guid]::NewGuid().ToString('N'))
$log = Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'ota-app\startup.log'
function Invoke-Launcher([string]$name,[int]$seconds) {
    $old = if (Test-Path -LiteralPath $log) { @(Get-Content -LiteralPath $log).Count } else { 0 }
    $p = Start-Process -FilePath $exe -ArgumentList $name -PassThru
    try {
        if (!$p.WaitForExit($seconds*1000)) { $p.Kill(); $p.WaitForExit(); throw "Timeout: $name" }
        $lines = @(Get-Content -LiteralPath $log | Select-Object -Skip $old)
        $lines | Write-Host
        if ($p.ExitCode -ne 0) { throw "Launcher returned $($p.ExitCode): $name" }
        return $lines
    } finally { $p.Dispose() }
}
try {
    New-Item -ItemType Directory -Path $root | Out-Null
    $exe = Join-Path $root 'MeshCore.exe'
    Copy-Item -LiteralPath $Launcher -Destination $exe
    $baseline = @(Invoke-Launcher '--verify-package' 15)
    if (!($baseline -match 'package-ok$')) { throw 'Embedded bundle failed verification.' }
    $first = @(Invoke-Launcher '--startup-check' 40)
    if (!($first -match 'window-shown$') -or !($first -match 'cache-ready$')) { throw 'Cold startup did not initialize engine and show window.' }
    $warm = @(Invoke-Launcher '--startup-check' 25)
    if (!($warm -match 'window-shown$') -or !($warm -match 'cache-hit$') -or ($warm -match 'cache-miss$')) { throw 'Warm startup did not reuse engine.' }
    $smoke = @(Invoke-Launcher '--smoke-test' 70)
    if (!($smoke -match 'smoke-ok$')) { throw 'Transport/UI fixture did not finish.' }
} finally {
    if (Test-Path -LiteralPath $root) { Remove-Item -LiteralPath $root -Recurse -Force }
}
