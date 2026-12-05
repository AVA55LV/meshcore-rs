param([Parameter(Mandatory=$true)][string]$Launcher)
$ErrorActionPreference='Stop'
$entry=[Diagnostics.FileVersionInfo]::GetVersionInfo((Resolve-Path -LiteralPath $Launcher).Path)
if ($entry.FileVersion -ne '1.5.0.0' -or $entry.ProductVersion -ne '1.5.0') { throw 'Incorrect launcher version' }
$root=Join-Path ([IO.Path]::GetTempPath()) ('OTA Package Проверка ' + [Guid]::NewGuid().ToString('N'))
$log=Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'ota-app\startup.log'
function Invoke-Launcher([string]$flags,[int]$seconds) {
    $old=if (Test-Path -LiteralPath $log) { @(Get-Content -LiteralPath $log).Count } else { 0 }
    $p=Start-Process -FilePath $exe -ArgumentList $flags -PassThru
    try {
        if (!$p.WaitForExit($seconds*1000)) { $p.Kill(); $p.WaitForExit(); throw "Timeout: $flags" }
        $lines=@(Get-Content -LiteralPath $log | Select-Object -Skip $old)
        $lines | Write-Host
        if ($p.ExitCode -ne 0) { throw "Launcher returned $($p.ExitCode): $flags" }
        return $lines
    } finally { $p.Dispose() }
}
try {
    New-Item -ItemType Directory -Path $root | Out-Null
    $exe=Join-Path $root 'MeshCore.exe'
    Copy-Item -LiteralPath $Launcher -Destination $exe
    $base=Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'ota-app/engine-cache'
    foreach ($mode in @('modern','legacy')) {
        $modeFlag=if ($mode -eq 'legacy') { ' --legacy-check' } else { '' }
        $verify=@(Invoke-Launcher "--verify-package$modeFlag" 15)
        if (!($verify -match "mode=$mode$") -or !($verify -match 'package-ok$')) { throw "Wrong resource for $mode" }
        $first=@(Invoke-Launcher "--startup-check$modeFlag" 50)
        if (!($first -match "mode=$mode$") -or !($first -match 'cache-ready$') -or !($first -match 'window-shown$')) { throw "Cold startup failed: $mode" }
        $warm=@(Invoke-Launcher "--startup-check$modeFlag" 30)
        if (!($warm -match 'cache-hit$') -or !($warm -match 'window-shown$') -or ($warm -match 'cache-miss$')) { throw "Warm cache not reused: $mode" }
        if (!(@(Invoke-Launcher "--smoke-test$modeFlag" 70) -match 'smoke-ok$')) { throw "UI smoke failed: $mode" }
        $cache=@(Get-ChildItem -LiteralPath $base -Directory -Filter "unified-$mode-v1-*")
        if ($cache.Count -ne 1) { throw "Unexpected cache: $mode" }
        $engine=Join-Path $cache[0].FullName 'engine'
        $py=Join-Path $engine 'python.exe'
        & $py -X utf8 -c "from wifi_discovery import discover; assert callable(discover)"
        if ($LASTEXITCODE) { exit $LASTEXITCODE }
        foreach ($script in @('ota_app.py','nrf_flash.py','usb_flash.py','wifi_ota_page.py')) {
            & $py -X utf8 (Join-Path $engine $script) --help | Out-Null
            if ($LASTEXITCODE) { exit $LASTEXITCODE }
        }
        $fixture=(Resolve-Path 'tools/desktop-flasher/windows-audit/check_transports.py').Path
        & $py -X utf8 -c "import runpy,sys,unittest,importlib.util; mode=sys.argv[2]; assert sys.version_info[:2]==((3,8) if mode=='legacy' else (3,11)); assert bool(importlib.util.find_spec('bleak'))==(mode=='modern'); f=sys.argv[1]; sys.argv=['check_transports']; mod=type(sys)('fixture'); mod.__dict__.update(runpy.run_path(f)); suite=unittest.defaultTestLoader.loadTestsFromModule(mod); assert suite.countTestCases()==3; print('Transport fixtures:',mode,suite.countTestCases()); sys.exit(not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful())" $fixture $mode
        if ($LASTEXITCODE) { exit $LASTEXITCODE }
    }
} finally {
    if (Test-Path -LiteralPath $root) { Remove-Item -LiteralPath $root -Recurse -Force }
}
