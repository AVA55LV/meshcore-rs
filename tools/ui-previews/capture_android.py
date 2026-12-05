"""Capture two screens from the emulator APK without attaching or updating a node."""
import re
import subprocess as sp
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path
out=Path(sys.argv[1])
def adb(*args, **kw):
    return sp.check_output(['adb',*args],timeout=30,**kw)
def capture(name):
    data=adb('exec-out','screencap','-p')
    assert data.startswith(b'\x89PNG\r\n\x1a\n') and len(data)>2000
    (out/name).write_bytes(data)
def xml():
    adb('shell','uiautomator','dump','/sdcard/ota-preview.xml')
    return ET.fromstring(adb('exec-out','cat','/sdcard/ota-preview.xml'))
def node(tree,name):
    return next((n for n in tree.iter('node') if n.get('resource-id') == 'ru.ommesh.otg:id/'+name),None)
def tap(n):
    assert n is not None
    x1,y1,x2,y2=map(int,re.findall(r'\d+',n.get('bounds')))
    adb('shell','input','tap',str((x1+x2)//2),str((y1+y2)//2))
adb('shell','wm','size','900x2000')
adb('shell','wm','density','250')
adb('shell','am','start','-W','-n','ru.ommesh.otg/.MainActivity')
time.sleep(2)
screen=xml()
assert node(screen,'mode_usb') is not None
erase=node(screen,'erase_before_flash')
if erase is not None:  # Older preview branches did not yet have backup.
    assert erase.get('checked')=='false'
    assert node(screen,'usb_recovery').get('text')=='Резервная копия / восстановление'
capture('android-usb.png')
tap(node(screen,'mode_tcp'))
time.sleep(1)
wifi=xml()
assert node(wifi,'mode_tcp').get('checked')=='true'
capture('android-wifi.png')
