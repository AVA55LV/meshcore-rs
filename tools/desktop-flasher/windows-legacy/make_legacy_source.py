"""Generate a separate Windows 7 SP1 / 8.x non-BLE candidate from pinned sources."""
import sys
import ast
from pathlib import Path
import shutil
import re

base, single, target = map(Path, sys.argv[1:4])
paired_gatt = sys.argv[4:] == ["--paired-gatt"]
if sys.argv[4:] and not paired_gatt:
    raise SystemExit("Unknown option")
target.mkdir(parents=True, exist_ok=True)
engine=target/'engine'
engine.mkdir(exist_ok=True)
names='usb_flash.py ota_app.py meshcore_ota.py firmware_catalog.py firmware_library.py nrf_flash.py ble_scan.py desktop_connections.py win_gatt.py'.split()
for name in names:
    text=(base/name).read_text(encoding="utf-8-sig")
    body=ast.parse(text).body
    pos=body[0].end_lineno if ast.get_docstring(ast.parse(text)) else 0
    lines=text.splitlines(keepends=True)
    lines.insert(pos,"from __future__ import annotations\n")
    (engine/name).write_text("".join(lines),encoding="utf-8")
def replace(p, a, b, count=1):
    s=p.read_text(encoding="utf-8-sig")
    assert s.count(a)==count,(p,s.count(a),a)
    p.write_text(s.replace(a,b),encoding="utf-8-sig" if p.suffix=='.ps1' else "utf-8")
(engine/'legacy_compat.py').write_text('''"""Compatibility for the separate Wi-Fi/USB legacy runtime."""
import asyncio
import contextvars
from functools import partial

async def to_thread(function, /, *args, **kwargs):
    context = contextvars.copy_context()
    return await asyncio.get_running_loop().run_in_executor(
        None, partial(context.run, function, *args, **kwargs))
''')
p=engine/'ota_app.py'
replace(p,'import firmware_catalog\n','import firmware_catalog\nfrom legacy_compat import to_thread\n')
replace(p,'asyncio.to_thread(','to_thread(',3)
# Preserve containment validation even on Python 3.8, including resolved links.
p=engine/'firmware_library.py'
replace(p,'''    if not file.is_relative_to(root) or file == root:
        raise ValueError("Сохранённый файл повреждён или удалён. Скачайте его заново.")
    source = OMCASM if file.relative_to(root).parts[0] in ("library-omcasm", "omcasm") else MESHCORE_RS''','''    try:
        parts = file.relative_to(root).parts
    except ValueError:
        parts = ()
    if not parts:
        raise ValueError("Сохранённый файл повреждён или удалён. Скачайте его заново.")
    source = OMCASM if parts[0] in ("library-omcasm", "omcasm") else MESHCORE_RS''')
# Disable unsupported Bluetooth in the selectable legacy UI. Keep "export DFU
# ZIP" available when using local UF2; that conversion does not need a radio.
for name in ('PortableLauncher.cs','CachedEngine.cs','MeshCore.ps1'):
    shutil.copyfile(single/name,target/name)
p=target/'MeshCore.ps1'
replace(p,"$form.Text = 'ota-app 1.4.1 · MeshCore'","$form.Text = 'ota-app · MeshCore Legacy (Windows 7 / 8.x)'")
if not paired_gatt:
    replace(p,'''        $tile.Tag.Fill = if ($active)''','''        if ($tile.Tag.Mode -eq 1) {
            $tile.Enabled = $false
            $tile.AccessibleDescription = 'Bluetooth LE недоступен в Legacy. Используйте USB или Wi-Fi.'
        }
        $tile.Tag.Fill = if ($active)''')
    replace(p,'''        if ($sender.Tag.Mode -eq 1 -and $method.SelectedIndex -eq 3) { return }''','''        if ($sender.Tag.Mode -eq 1) { return }''')
    replace(p,'''    $transport = $method.SelectedIndex
    if ($mode -eq 'List')''','''    $transport = $method.SelectedIndex
    if ($transport -in @(1,3)) {
        Show-Notice 'Bluetooth LE недоступен в Legacy. Используйте USB или Wi-Fi.'
        return
    }
    if ($mode -eq 'List')''')
    replace(p,"$status = Add-Control Label 'Готово к работе'", "$status = Add-Control Label 'Legacy: USB и Wi-Fi, без Bluetooth LE'")
p=target/'PortableLauncher.cs'
replace(p,'[assembly: AssemblyInformationalVersion("1.4.1")]','[assembly: AssemblyInformationalVersion("1.4.1-legacy-test")]')
p=target/'CachedEngine.cs'
replace(p,'"engine/python311.dll"','"engine/python38.dll"')
replace(p,'"engine/python311.zip"','"engine/python38.zip"')
replace(p,'"v1-" + BundleIdentity','"legacy-v1-" + BundleIdentity')
# CLI rejection is independent of the disabled GUI button. No scan or GATT
# method is selected on the legacy build, even when called by hand.
if not paired_gatt:
    p=engine/'ota_app.py'
    replace(p,'''    try:
        await list_ble_devices()
    except Exception as e:  # no adapter, or Bluetooth off
        log(f"no BLE: {e or type(e).__name__}")''','''    log("Bluetooth LE недоступен в Legacy. Используйте USB или Wi-Fi.")''')
    replace(p,'''    if args.list:
        return await list_devices()''','''    if args.ble or args.scan_ble or args.scan_ble_combined:
        ap.error("Bluetooth LE недоступен в Legacy. Используйте USB или Wi-Fi.")
    if args.list:
        return await list_devices()''')
    p=engine/'nrf_flash.py'
    replace(p,'''    args = parser.parse_args()
    progress = cli_progress()''','''    args = parser.parse_args()
    if args.command in ("scan", "dfu", "dfu-reset"):
        parser.error("Bluetooth LE недоступен в Legacy. При наличии USB-загрузчика используйте UF2.")
    progress = cli_progress()''')
# PowerShell 3/4 do not expose type::new() constructors. Use the existing
# New-Object binder in the legacy UI. Work from right to left so a nested
# constructor is converted before its containing invocation.
p=target/'MeshCore.ps1'
s=p.read_text(encoding="utf-8-sig")
while True:
    matches=list(re.finditer(r"\[([A-Za-z0-9._]+)\]::new\(",s))
    if not matches:
        break
    hit=matches[-1]
    depth=1
    quote=None
    at=hit.end()
    start=at
    args=[]
    bracket=0
    while depth:
        c=s[at]
        if quote:
            if c==quote:
                quote=None
            elif c=='`' and quote=='"':
                at+=1
        elif c in ("'",'"'):
            quote=c
        elif c=='(':
            depth+=1
        elif c==')':
            depth-=1
        elif c in ('[','{'):
            bracket+=1
        elif c in (']','}'):
            bracket-=1
        elif c==',' and depth==1 and bracket==0:
            args.append(s[start:at].strip())
            start=at+1
        at+=1
    last=s[start:at-1].strip()
    if last:
        args.append(last)
    type_name=hit.group(1)
    if not type_name.startswith("System."):
        type_name="System."+type_name
    make="(New-Object '"+type_name+"'"
    if args:
        make+=" -ArgumentList "+", ".join("("+arg+")" for arg in args)
    s=s[:hit.start()]+make+")"+s[at:]
p.write_text(s,encoding="utf-8-sig")
