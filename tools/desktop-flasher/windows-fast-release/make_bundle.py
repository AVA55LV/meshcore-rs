from pathlib import Path
import hashlib, sys, zipfile

engine, assets, out = map(Path, sys.argv[1:])
out.mkdir(parents=True, exist_ok=True)
bundle = out / "bundle.zip"
updates = {name: (assets / name).read_bytes() for name in (
    "esp_backup.py", "ota_app.py", "firmware_catalog.py", "firmware_library.py", "wifi_ota_page.py", "wifi_discovery.py")}
with zipfile.ZipFile(engine) as src, zipfile.ZipFile(bundle, "w", zipfile.ZIP_DEFLATED, compresslevel=5) as z:
    assert src.testzip() is None
    names = set()
    for old in src.namelist():
        name = old.replace(chr(92), "/")
        if name.endswith("/") or name.startswith("fonts/"):
            continue
        path = Path(name)
        assert not path.is_absolute() and ".." not in path.parts and ":" not in name
        assert name.casefold() not in names
        names.add(name.casefold())
        if name not in updates:
            z.writestr("engine/" + name, src.read(old))
    for name, content in updates.items():
        z.writestr("engine/" + name, content)
    for name in ("ommesh.ico", "ommesh.png"):
        z.writestr(name, (assets / name).read_bytes())
sha = hashlib.sha256(bundle.read_bytes()).hexdigest()
(out / "BundleIdentity.cs").write_text('internal static class BundleIdentity { internal const string Sha256 = "' + sha + '"; }\n')
print(sha, bundle.stat().st_size)
