"""Smoke-test the real Android screen on the CI emulator without flashing."""
import os
import re
import shutil
import socket
import sys
import subprocess
import time
import xml.etree.ElementTree as ET


def adb(*args):
    return subprocess.check_output(("adb",)+args, text=True, timeout=30)


def nodes():
    adb("shell", "uiautomator", "dump", "/sdcard/ota-wifi-test-ui.xml")
    return ET.fromstring(adb("exec-out", "cat", "/sdcard/ota-wifi-test-ui.xml")).iter("node")


def find(predicate, tries=8, scroll=False, description="requested text"):
    elements=[]
    width,height=map(int,re.findall(r"(\d+)x(\d+)",adb("shell","wm","size"))[-1])
    for step in range(tries):
        elements=list(nodes())
        for node in elements:
            if predicate(node):
                return node
        if scroll:
            # Search upwards first from the last position, then downwards.
            # Only the scroll content should move; leave the journal handle alone.
            a,b=(height*3//8,height*5//8) if step<3 else (height*5//8,height*3//8)
            adb("shell","input","swipe",str(width*4//5),str(a),str(width*4//5),str(b),"330")
        time.sleep(.5)
    diagnostic="\n".join(str({key:n.get(key) for key in ("resource-id","text","bounds","enabled")})
                         for n in elements if n.get("text") or n.get("resource-id"))
    screenshot=os.path.join(os.environ.get("RUNNER_TEMP","/tmp"),"ota-wifi-ui-failure.png")
    with open(screenshot,"wb") as target:
        subprocess.run(["adb","exec-out","screencap","-p"],check=False,stdout=target,timeout=10)
    raise AssertionError(f"Android UI did not expose {description}; screenshot {screenshot}\n{diagnostic}")


def tap(node):
    x, y, x1, y1 = map(int, re.findall(r"\d+", node.get("bounds")))
    adb("shell", "input", "tap", str((x+x1)//2), str((y+y1)//2))


def live_http_fixture():
    # The Android emulator exposes the host loopback at 10.0.2.2.
    # Only the firmware's standard port is used; nothing listens externally.
    with socket.socket() as server:
        server.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
        server.bind(("127.0.0.1",80))
        server.listen(1)
        server.settimeout(35)
        print("ready",flush=True)
        client,_=server.accept()
        with client:
            client.settimeout(5)
            request=b""
            while b"\r\n\r\n" not in request and len(request)<2048:
                block=client.recv(2048)
                if not block: break
                request+=block
            assert request.startswith(b"GET /update HTTP/1.1\r\n"),request
            assert b"?" not in request and b"Content-Length" not in request
            assert request.endswith(b"\r\n\r\n") and request.count(b"\r\n\r\n")==1
            body=b"<h2>MeshCore repeater: lab</h2> /update?code="
            client.sendall(b"HTTP/1.1 200 OK\r\nConnection: close\r\nContent-Length: "
                           +str(len(body)).encode()+b"\r\n\r\n"+body)
        server.settimeout(2)
        try:
            extra,_=server.accept()
        except TimeoutError:
            pass
        else:
            extra.close()
            raise AssertionError("Page-check made a second HTTP request.")
        print("one GET, no upload",flush=True)


if "--probe-fixture" in sys.argv:
    live_http_fixture()
    raise SystemExit(0)

app_id="ru.ommesh.otg:id/"
def control(name,scroll=True):
    return find(lambda n:n.get("resource-id")==app_id+name,scroll=scroll,description=name)

# Both dialogs must be available from all three transports before a node is connected.
def sources(button, heading):
    tap(control(button))
    find(lambda n:n.get("text")==heading,description=heading)
    labels={n.get("text","") for n in nodes()}
    assert {"MeshCore-RS","OMCASM","MeshCore · YaziAranea","MeshCore · meshcore-dev (официальный)"} <= labels,labels
    adb("shell","input","keyevent","4")
for mode in ("mode_usb","mode_tcp","mode_ble","mode_usb"):
    tap(control(mode))
    if mode=="mode_tcp":
        tap(control("wifi_companion"))
    sources("releases","Источник прошивок")
    sources("offline","Офлайн-библиотека")
print("USB, Wi-Fi and Bluetooth expose the same four online and offline sources without a node.")

assert control("update").get("enabled")=="false"
erase=control("erase_before_flash")
assert erase.get("checked")=="false" and erase.get("enabled")=="false",erase.attrib
assert control("releases").get("text")=="Из GitHub"
assert control("offline").get("text")=="Офлайн"
backup=control("usb_recovery")
assert backup.get("text")=="Резервная копия / восстановление",backup.attrib
tap(backup)
backup_menu=[
    "Сохранение","Сохранить ключ","Сохранить настройки","Сохранить полную копию",
    "Восстановление","Восстановить ключ","Восстановить настройки","Восстановить полную копию",
]
find(lambda n:n.get("text")==backup_menu[-1],description="direct full USB archive restore")
captured=[n.get("text","") for n in nodes()]
assert [x for x in captured if x in backup_menu]==backup_menu,captured
assert not any("ключи вместе" in x or "без полной очистки" in x or "модель вручную" in x for x in captured),captured
tap(find(lambda n:n.get("text","").casefold()=="инструменты прошивки",description="separate USB firmware tools"))
find(lambda n:"Восстановить прошивку без полной очистки" in n.get("text",""),description="firmware recovery outside backup groups")
find(lambda n:"Выбрать модель вручную" in n.get("text",""),description="manual model outside backup groups")
adb("shell","input","keyevent","4")
tap(control("mode_tcp"))
tap(control("wifi_companion"))
assert control("info").get("text") == "Проверить устройство"
companion_scan=control("scan")
assert companion_scan.get("text")=="Найти компаньона",companion_scan.attrib
tap(companion_scan)
find(lambda n:n.get("text") in ("Поиск компаньона","Прошивка","Объявления MeshCore") and
        n.get("resource-id") in ("android:id/alertTitle",""),description="companion DNS-SD dialog or result")
tap(find(lambda n:n.get("text","").casefold() in ("отмена","закрыть") and
            n.get("resource-id","").startswith("android:id/button"),description="close the discovery dialog"))
tap(control("wifi_repeater"))
assert control("info").get("text") == "Проверить веб-страницу"
tap(control("host"))
adb("shell", "input", "text", "http://10.0.2.2/")
adb("shell", "input", "keyevent", "4")
model=control("wifi_repeater_model")
assert "Выберите модель репитера" in adb("exec-out","cat","/sdcard/ota-wifi-test-ui.xml")
code=control("wifi_repeater_code")
assert code.get("password")=="false",code.attrib
tap(code)
adb("shell","input","text","054321")
adb("shell","input","keyevent","4")
assert control("wifi_repeater_code").get("text")=="054321"

# Hosted Ubuntu runners allow passwordless sudo to bind port 80. If the
# runner reserves low ports for the current UID, sudo is unnecessary.
command=[sys.executable,__file__,"--probe-fixture"]
sudo=shutil.which("sudo")
if sudo:command=[sudo,"-n",*command]
probe=subprocess.Popen(command,stdout=subprocess.PIPE,text=True)
try:
    assert probe.stdout.readline().strip()=="ready","Local HTTP fixture failed to bind"
    scan=control("scan")
    assert scan.get("text")=="Найти страницу",scan.attrib
    tap(scan)
    find(lambda n:"не сообщает модель и версию" in n.get("text",""),description="read-only repeater probe result")
    result,_=probe.communicate(timeout=10)
    assert probe.returncode==0 and "one GET, no upload" in result,result
finally:
    if probe.poll() is None:probe.terminate()

adb("shell","input","keyevent","4")
# Choose an explicitly supported alternative board. No file attached:
# updating is impossible even with a reachable page and a code.
width,height=map(int,re.findall(r"(\d+)x(\d+)",adb("shell","wm","size"))[-1])
adb("shell","input","swipe",str(width//2),str(height//3),str(width//2),str(height*3//4),"450")
tap(control("wifi_repeater_model",scroll=True))
tap(find(lambda n:n.get("text")=="Heltec V3"))
assert control("wifi_repeater_code").get("text") in ("", "Шесть цифр из команды fw wifi")
tap(control("releases",scroll=True))
find(lambda n:n.get("text")=="Источник прошивок")
find(lambda n:n.get("text")=="OMCASM")
adb("shell","input","keyevent","4")  # Do not fetch a live catalog in the smoke test.
button=control("update",scroll=True)
assert button.get("text")=="Прошить репитер по Wi-Fi",button.attrib
assert button.get("enabled")=="false",button.attrib
print("Android native repeater view: visible code, explicit model, one GET, GitHub chooser and no upload.")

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

print("ESP backup menu exposed all six direct actions in order; no device write attempted.")

