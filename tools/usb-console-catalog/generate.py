"""Generate embedded copy of command catalog in all offline applications."""
from pathlib import Path
import re, json, sys

root = Path(__file__).resolve().parents[1]
src = Path(__file__).with_name("meshcore-rs-console.tsv")
rows = [line.split("\t") for line in src.read_text(encoding="utf-8").splitlines() if line and not line.startswith("#")]
assert all(len(row) == 5 and row[1] in {"read", "action"} and row[0] in {"both", "rep", "comp"} for row in rows)
assert len({r[2] for r in rows}) == len(rows)
for r in rows:
    assert re.fullmatch(r"[a-z0-9. -]+", r[2]) and r[3].startswith(r[2])
    if r[1] == "read":
        assert r[2] == r[3]

tsv = "\n".join("\t".join(r) for r in rows)
payload = {
    "py": "COMMAND_TSV = " + repr(tsv),
    "ps1": "@'\n" + tsv + "\n'@",
    "java": "static final String DATA =\n        " +
            " +\n        ".join(json.dumps("\t".join(r) + "\n", ensure_ascii=False) for r in rows) + ";",
}
targets = [("desktop-flasher/usb_text_console.py", "py"), ("desktop-flasher/windows/MeshCore.ps1", "ps1"),
           ("desktop-flasher/windows-fast-release/MeshCore.ps1", "ps1"), ("android-flasher/src/UsbConsoleCommands.java", "java")]
for name, lang in targets:
    f = root / name
    a = f.read_bytes().decode("utf-8").replace("\r\n", "\n")
    b = re.sub(r"(?<=CONSOLE_CATALOG_BEGIN\n).*?(?=\n[^\n]*CONSOLE_CATALOG_END)",
               lambda _: payload[lang], a, count=1, flags=re.S)
    assert a != b or payload[lang] in a, name
    if "--check" in sys.argv:
        assert a == b, name
    else:
        f.write_bytes(b.encode("utf-8"))
