"""Capture untouched emulator pixels from the current Android OTA APK."""
from pathlib import Path
import re
import subprocess
import time
import xml.etree.ElementTree as ET


def request(*cmd):
    return subprocess.check_output(("adb",)+cmd, timeout=30)


def nodes():
    request("shell", "uiautomator", "dump", "/sdcard/wifi-preview.xml")
    return ET.fromstring(request("exec-out", "cat", "/sdcard/wifi-preview.xml")).iter("node")


def control(name, checked=False):
    for _ in range(10):
        for node in nodes():
            if node.get("resource-id") == "ru.ommesh.otg:id/" + name and (not checked or node.get("checked")=="true"):
                return node
        time.sleep(.5)
    raise RuntimeError(f"Android UI did not expose {name}")


def tap(node):
    x,y,x1,y1=map(int,re.findall(r'[0-9]+',node.attrib["bounds"]))
    request("shell","input","tap",str((x+x1)//2),str((y+y1)//2))


path=Path("screenshots")
path.mkdir(exist_ok=True)
tap(control("mode_tcp"))
tap(control("wifi_companion"))
control("wifi_companion", checked=True)
time.sleep(.4)
(path/"OTA-Android-Wi-Fi-Companion.png").write_bytes(request("exec-out","screencap","-p"))
tap(control("wifi_repeater"))
assert control("wifi_repeater_code").attrib["password"]=="true"
control("wifi_repeater", checked=True)
time.sleep(.4)
(path/"OTA-Android-Wi-Fi-Repeater.png").write_bytes(request("exec-out","screencap","-p"))
