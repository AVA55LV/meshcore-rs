"""Pack only USB/Wi-Fi/update parts. No BLE or ESP secure-boot key tools."""
from pathlib import Path
import hashlib
import sys
import zipfile

base, source, target, embed, wheels = map(Path, sys.argv[1:])
assert hashlib.sha256(embed.read_bytes()).hexdigest()=="760dc79bcb434ee80b1001a30bb6f798287881851bac6d8137867894d40ef1fc"
expected=('pyserial-', 'pyserial_asyncio_fast-', 'bitstring-', 'bitarray-', 'ecdsa-', 'intelhex-',
          'PyYAML-', 'reedsolo-', 'six-', 'esptool-')
checked={}
def append(path,data):
    name=path.replace(chr(92),'/')
    p=Path(name)
    assert not p.is_absolute() and '..' not in p.parts and ':' not in name
    assert name.casefold() not in checked, name
    checked[name.casefold()]=hashlib.sha256(data).hexdigest()
    info=zipfile.ZipInfo(name,(2020,1,1,0,0,0))
    info.compress_type=zipfile.ZIP_DEFLATED
    out.writestr(info,data)

target.mkdir(parents=True,exist_ok=True)
bundle=target/'bundle.zip'
with zipfile.ZipFile(bundle,'w') as out:
    with zipfile.ZipFile(embed) as z:
        for original in z.namelist():
            if not original.endswith('/'):
                append('engine/'+original,z.read(original))
    for prefix in expected:
        (wheel,)=wheels.glob(prefix+'*.whl')
        with zipfile.ZipFile(wheel) as z:
            for original in z.namelist():
                if original.endswith('/') or '.data/' in original or original.startswith(('espsecure/','espefuse/')):
                    continue
                append('engine/'+original,z.read(original))
    for path in (p for p in (source/'engine').glob('*.py') if not p.name.startswith('test_')):
        append('engine/'+path.name,path.read_bytes())
    for path in base.glob('*.csv'):
        append('engine/'+path.name,path.read_bytes())
    for path in (base.parent/'android-flasher/assets/esp-factory').iterdir():
        if path.is_file():
            append('engine/esp-factory/'+path.name,path.read_bytes())
    for name in ('ommesh.ico','ommesh.png'):
        append(name,(base/name).read_bytes())
sha=hashlib.sha256(bundle.read_bytes()).hexdigest()
(target/'BundleIdentity.cs').write_text('internal static class BundleIdentity { internal const string Sha256 = "'+sha+'"; }\n')
print(f'size={bundle.stat().st_size} and sha256={sha}, {len(checked)} files')
