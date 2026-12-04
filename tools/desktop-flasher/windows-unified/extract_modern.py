"""Read the unmodified modern package from the published unified EXE."""
from pathlib import Path
import hashlib
import sys
import zipfile
from io import BytesIO

import pefile

src, dst = map(Path, sys.argv[1:])
assert hashlib.sha256(src.read_bytes()).hexdigest() == "33add602eed45d32e7aab03da15e173bc0fc8052d40b6315b8038fa694325c96"
pe = pefile.PE(str(src))
rcdata, = (r for r in pe.DIRECTORY_ENTRY_RESOURCE.entries if r.id == 10)
entry, = (e for e in rcdata.directory.entries if e.id == 202)
lang, = entry.directory.entries
data = lang.data.struct
raw = pe.get_data(data.OffsetToData, data.Size)
assert len(raw) == data.Size
with zipfile.ZipFile(BytesIO(raw)) as z:
    assert z.testzip() is None
    assert {"engine/python311.dll", "engine/ota_app.py", "engine/nrf_flash.py"}.issubset(z.namelist())
dst.write_bytes(raw)
