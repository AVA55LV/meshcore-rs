"""Smoke-test the real Android screen on the CI emulator without flashing."""
import re
import subprocess
import time
import xml.etree.ElementTree as ET


def adb(*args):
    return subprocess.check_output(("adb",)+args, text=True, timeout=30)


def nodes():
    adb("shell", "uiautomator", "dump", "/sdcard/ota-wifi-test-ui.xml")
    return ET.fromstring(adb("exec-out", "cat", "/sdcard/ota-wifi-test-ui.xml")).iter("node")


def find(predicate, tries=8, scroll=False):
    for _ in range(tries):
        for node in nodes():
            if predicate(node):
                return node
        if scroll:
            size = re.findall(r"(\d+)x(\d+)", adb("shell", "wm", "size"))[-1]
            width,height = map(int,size)
            adb("shell","input","swipe",str(width//2),str(height*3//4),str(width//2),str(height//4),"450")
        time.sleep(.5)
    raise AssertionError("Expected Android OTA control not found")


def tap(node):
    x, y, x1, y1 = map(int, re.findall(r"\d+", node.get("bounds")))
    adb("shell", "input", "tap", str((x+x1)//2), str((y+y1)//2))


tap(find(lambda n: n.get("resource-id") == "ru.ommesh.otg:id/mode_tcp"))
tap(find(lambda n: n.get("resource-id") == "ru.ommesh.otg:id/host"))
adb("shell", "input", "text", "http://10.0.2.2/update")
adb("shell", "input", "keyevent", "4")
button = find(lambda n: n.get("resource-id") == "ru.ommesh.otg:id/update", scroll=True)
assert button.get("text") == "Прошить репитер по Wi-Fi", button.attrib
assert button.get("enabled") == "true", button.attrib
tap(button)
find(lambda n: ".mcfw" in n.get("text", "") and "Офлайн" in n.get("text", ""))
print("Android native Wi-Fi route opened file-selection guidance; no browser.")

# Back out of the guidance and use the exact offline dialog from the user flow.
adb("shell", "input", "keyevent", "4")
tap(find(lambda n: n.get("resource-id") == "ru.ommesh.otg:id/offline", scroll=True))
tap(find(lambda n: n.get("text") == "MeshCore-RS"))
find(lambda n: "MeshCore-RS · офлайн" in n.get("text", ""))
open_folder = find(lambda n: n.get("text", "").casefold() == "открыть папку")
assert open_folder.get("clickable") == "true", open_folder.attrib
assert open_folder.get("enabled") == "true", open_folder.attrib
tap(open_folder)
find(lambda n: "documentsui" in n.get("package", "").lower() or
               "documentsui" in n.get("resource-id", "").lower())
print("Android offline source picker has an enabled folder button that opens DocumentsUI.")
