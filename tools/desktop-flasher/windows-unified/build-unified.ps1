$ErrorActionPreference='Stop'
$src='tools/desktop-flasher/windows-unified'
$legacy='tools/desktop-flasher/windows-legacy'
$fast='tools/desktop-flasher/windows-fast-release'
$base='tools/desktop-flasher'
$work='unified-out'
New-Item -ItemType Directory -Path $work | Out-Null
$workAbs=(Resolve-Path $work).Path
$srcAbs=(Resolve-Path $src).Path
$asset=Join-Path $workAbs 'published.exe'
Invoke-WebRequest 'https://github.com/AVA55LV/meshcore-rs/releases/download/ota-app-v1.4.0/ota-app-1.4.0-Windows-x86-x64.exe' -OutFile $asset
if ((Get-FileHash $asset -Algorithm SHA256).Hash.ToLowerInvariant() -ne '93991ea1d9049c3d768a69e2f1af5a6fdc7c4735c677f478f90aea18df2efbca') { throw 'Wrong modern asset source.' }
python -m pip install pefile==2024.8.26
if ($LASTEXITCODE) { exit $LASTEXITCODE }
python "$src/extract_runtime.py" $asset "$work/modern.zip"
if ($LASTEXITCODE) { exit $LASTEXITCODE }
if ((Get-FileHash "$work/modern.zip" -Algorithm SHA256).Hash.ToLowerInvariant() -ne '5fe84fbe5db13844cd012e707b0aa97735b3a1308ecc05bd2d51fdca3593ecf0') { throw 'Wrong modern runtime source.' }
$embed="$work/python38-win32.zip"
Invoke-WebRequest 'https://www.python.org/ftp/python/3.8.10/python-3.8.10-embed-win32.zip' -OutFile $embed
if ((Get-FileHash $embed -Algorithm SHA256).Hash.ToLowerInvariant() -ne '760dc79bcb434ee80b1001a30bb6f798287881851bac6d8137867894d40ef1fc') { throw 'Wrong legacy runtime source.' }
python -m pip download --only-binary=:all: --no-deps --platform win32 --python-version 3.8 --implementation cp --abi cp38 --dest "$work/wh" pyserial==3.5 pyserial-asyncio-fast==0.14 bitstring==4.2.3 bitarray==2.9.3 ecdsa==0.19.1 intelhex==2.3.0 PyYAML==6.0.2 reedsolo==1.7.0 six==1.17.0
if ($LASTEXITCODE) { exit $LASTEXITCODE }
python -m pip wheel --no-deps --wheel-dir "$work/wh" esptool==4.8.1
if ($LASTEXITCODE) { exit $LASTEXITCODE }
python "$legacy/make_legacy_source.py" $base $fast "$work/legacy"
if ($LASTEXITCODE) { exit $LASTEXITCODE }
python "$legacy/package_legacy.py" $base "$work/legacy" "$work/packed" $embed "$work/wh"
if ($LASTEXITCODE) { exit $LASTEXITCODE }
Copy-Item -LiteralPath "$work/packed/bundle.zip" -Destination "$work/legacy.zip"
python "$src/make_unified_host.py" $fast "$work/legacy" "$work/modern.zip" "$work/legacy.zip" "$work/managed"
if ($LASTEXITCODE) { exit $LASTEXITCODE }
Copy-Item -LiteralPath "$work/managed/modern-with-wifi.zip" -Destination "$work/modern.zip" -Force
$g=(Resolve-Path "$work/managed").Path
$ui=Join-Path $g 'MeshCore.ps1'
$uiLegacy=Join-Path $g 'MeshCore.Legacy.ps1'
& "$base/windows/Test-OfflineDownloads.ps1" -UiFiles @($ui,$uiLegacy)
& "$base/test-wifi-ota-page.ps1" -Paths @($ui,$uiLegacy)
$a=Join-Path $g 'Launcher.cs'
$b=Join-Path $g 'CachedEngine.cs'
$c=Join-Path $g 'BundleIdentity.cs'
$plat=Join-Path $srcAbs 'Platform.cs'
$hostExe=Join-Path $workAbs 'Host.exe'
& "$env:WINDIR\Microsoft.NET\Framework\v4.0.30319\csc.exe" /nologo /target:winexe /platform:x86 /optimize+ /unsafe /codepage:65001 "/reference:System.Windows.Forms.dll,System.Drawing.dll,System.IO.Compression.dll" "/out:$hostExe" "/resource:$ui,MeshCore.ps1" "/resource:$uiLegacy,MeshCore.Legacy.ps1" $a $b $c $plat
if ($LASTEXITCODE) { exit $LASTEXITCODE }
$vswhere="${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe"
$vs=(& $vswhere -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath | Select-Object -First 1)
if (!$vs) { throw 'MSVC not available' }
$vc=Join-Path $vs 'VC\Auxiliary\Build\vcvars32.bat'
Copy-Item "$base/ommesh.ico" "$work/ommesh.ico"
@'
201 RCDATA "Host.exe"
202 RCDATA "modern.zip"
203 RCDATA "legacy.zip"
1 ICON "ommesh.ico"
1 VERSIONINFO
FILEVERSION 1,5,0,0
PRODUCTVERSION 1,5,0,0
FILEFLAGSMASK 0x3fL
FILEFLAGS 0
FILEOS 0x40004L
FILETYPE 0x1L
FILESUBTYPE 0
BEGIN
    BLOCK "StringFileInfo"
    BEGIN
        BLOCK "040904b0"
        BEGIN
            VALUE "FileDescription", "MeshCore OTA"
            VALUE "FileVersion", "1.5.0.0"
            VALUE "OriginalFilename", "ota-app-1.5.0-Windows-x86-x64.exe"
            VALUE "ProductName", "MeshCore OTA"
            VALUE "ProductVersion", "1.5.0"
        END
    END
    BLOCK "VarFileInfo"
    BEGIN
        VALUE "Translation", 0x0409, 1200
    END
END
'@ | Set-Content -Encoding ascii "$work/Engine.rc"
$srcNative=Join-Path $srcAbs 'Bootstrap.c'
@"
@echo off
call "$vc"
if errorlevel 1 exit /b 1
rc /nologo /fo Engine.res Engine.rc
if errorlevel 1 exit /b 1
cl /nologo /O1 /Oi- /GS- /Zl /utf-8 /c "$srcNative"
if errorlevel 1 exit /b 1
link /nologo /MACHINE:X86 /ENTRY:BootstrapEntry@0 /SUBSYSTEM:WINDOWS,6.01 /NODEFAULTLIB /OUT:ota-app-1.5.0-Windows-x86-x64.exe Bootstrap.obj Engine.res kernel32.lib user32.lib advapi32.lib
exit /b %errorlevel%
"@ | Set-Content -Encoding ascii "$work/build-native.cmd"
Push-Location $workAbs
try { cmd.exe /d /c build-native.cmd; if ($LASTEXITCODE) { exit $LASTEXITCODE } }
finally { Pop-Location }
$exe=Join-Path $workAbs 'ota-app-1.5.0-Windows-x86-x64.exe'
powershell.exe -NoProfile -STA -ExecutionPolicy Bypass -File "$src/Test-Unified.ps1" $exe
if ($LASTEXITCODE) { exit $LASTEXITCODE }
(Get-FileHash $exe -Algorithm SHA256).Hash.ToLowerInvariant() | Set-Content -Encoding ascii "$work/verified.sha256"
