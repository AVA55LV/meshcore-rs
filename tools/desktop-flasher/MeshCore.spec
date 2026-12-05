from pathlib import Path
import sys
import os
from PyInstaller.utils.hooks import collect_all, collect_submodules

root=Path(SPECPATH)
data=[(str(p),".") for p in root.glob("*.csv")]+[(str(root/"ommesh.png"),".")]
data.append((str(root.parent / "android-flasher" / "assets" / "esp-factory"), "esp-factory"))
fonts=root.parent / "android-flasher" / "assets" / "fonts"
data.extend((str(fonts / name),"fonts") for name in ("NotoSans-Regular.ttf", "NotoSans-Bold.ttf", "NotoSans-LICENSE.txt"))
esp_data,esp_bins,esp_imports=collect_all("esptool")
hidden=esp_imports+collect_submodules("bleak.backends")+["firmware_catalog","nrf_flash"]
a=Analysis([str(root/"app.py")],pathex=[str(root)],binaries=esp_bins,datas=data+esp_data,
           hiddenimports=hidden,excludes=["pytest","IPython"])
pyz=PYZ(a.pure)
mac=sys.platform=="darwin"
# Release archives can unpack native dependencies once instead of paying
# PyInstaller ONEFILE's full temp unpack and scanner overhead every launch.
onedir=os.getenv("OTA_ONEDIR","0")=="1"
common={"name":"MeshCore","console":not mac,"icon":str(root/"ommesh.ico") if mac else None}
if mac:
    common["target_arch"]=os.getenv("OTA_MAC_TARGET_ARCH") or None
if onedir:
    exe=EXE(pyz,a.scripts,[],exclude_binaries=True,**common)
    output=COLLECT(exe,a.binaries,a.datas,name="MeshCore",strip=False,upx=False)
else:
    output=EXE(pyz,a.scripts,a.binaries,a.datas,[],**common)
if mac:
    app=BUNDLE(output,name="MeshCore.app",icon=str(root/"ommesh.ico"),
               bundle_identifier="ru.ommesh.meshcoreflasher", version="1.5.0",
               info_plist={"CFBundleDisplayName":"MeshCore OTA",
                           "NSBluetoothAlwaysUsageDescription":"Поиск и обновление устройств MeshCore.",
                           "NSBluetoothPeripheralUsageDescription":"Подключение к MeshCore по Bluetooth."})
