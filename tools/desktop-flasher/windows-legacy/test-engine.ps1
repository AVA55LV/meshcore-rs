$ErrorActionPreference = 'Stop'
$root = Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'ota-app/engine-cache'
$cache = @(Get-ChildItem -LiteralPath $root -Directory -Filter 'legacy-v1-*')
if ($cache.Count -ne 1) { throw 'Unexpected Legacy cache count' }
$env:PYTHONUTF8='1'
$engine = Join-Path $cache[0].FullName 'engine'
$py = Join-Path $engine 'python.exe'
& $py -X utf8 --version
if ($LASTEXITCODE) { exit $LASTEXITCODE }
foreach ($script in @('ota_app.py','nrf_flash.py','usb_flash.py')) {
    & $py -X utf8 (Join-Path $engine $script) --help
    if ($LASTEXITCODE) { exit $LASTEXITCODE }
}
& $py -X utf8 (Join-Path $engine 'ota_app.py') --list
if ($LASTEXITCODE) { exit $LASTEXITCODE }
$fixture=(Resolve-Path 'tools/desktop-flasher/windows-audit/check_transports.py').Path
& $py -X utf8 -c "import runpy,sys,unittest,importlib.util; assert sys.version_info[:2]==(3,8); assert importlib.util.find_spec('bleak') is None; suite=unittest.defaultTestLoader.loadTestsFromModule(type(sys)('fixture')); f=sys.argv[1]; sys.argv=['check_transports']; mod=type(sys)('fixture'); mod.__dict__.update(runpy.run_path(f)); suite=unittest.defaultTestLoader.loadTestsFromModule(mod); assert suite.countTestCases()==3; print('Legacy transport fixtures:',suite.countTestCases()); sys.exit(not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful())" $fixture
if ($LASTEXITCODE) { exit $LASTEXITCODE }
