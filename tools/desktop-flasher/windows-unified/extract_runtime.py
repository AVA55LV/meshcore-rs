"""Extract and pin the published Windows bootstrap's modern runtime (RCDATA 202)."""
from pathlib import Path
import sys
import zipfile
import pefile

published, output = map(Path, sys.argv[1:])
pe = pefile.PE(str(published), fast_load=True)
pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_RESOURCE"]])
matches = [
    language.data.struct
    for category in pe.DIRECTORY_ENTRY_RESOURCE.entries if category.id == 10
    for item in category.directory.entries if item.id == 202
    for language in item.directory.entries
]
assert len(matches) == 1, "Expected exactly one pinned modern runtime"
entry = matches[0]
output.write_bytes(pe.get_data(entry.OffsetToData, entry.Size))
with zipfile.ZipFile(output) as runtime:
    assert runtime.testzip() is None
    assert {"engine/python.exe", "engine/python311.dll", "engine/firmware_library.py"} <= set(runtime.namelist())
