"""Publish the exact CI-verified 1.4.0 OTA assets into the existing release."""
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import urllib.parse
import zipfile

REPO = "AVA55LV/meshcore-rs"
RELEASE_ID = 468743761
TAG = "ota-app-v1.4.0"
RELEASE = f"repos/{REPO}/releases/{RELEASE_ID}"
CERT = "57b53ec2a76a707a2b05da02efd2d90f859827b444035d9965b3191c1d02d018"
ANDROID = "ota-app-1.4.0-Android.apk"
WINDOWS = "ota-app-1.4.0-Windows-x86-x64.exe"
MANIFEST = "SHA256SUMS.txt"
PLATFORMS = {
    "x86_64": "Linux-PC-x86_64.tar.gz",
    "aarch64": "Linux-Raspberry-Pi-ARM64.tar.gz",
    "armv7l": "Linux-Raspberry-Pi-ARMv7-32bit.tar.gz",
    "universal2": "macOS-Apple-Silicon.zip",
}
OLD = {
    ANDROID: (831685308, "0a97570ad2689da55d108cc39eca844f7b4bc7085c1cde44e625d62e2f0a75ee"),
    WINDOWS: (833162912, "658be3b5eb0dd8f341728af34564f2e1d0ed5eabd1d6399669abcb3cb8431cc2"),
    "ota-app-1.4.0-Linux-PC-x86_64.tar.gz": (833063678, "55e3ee7488c3b74b7a2064af0acdbb4aa348a10650df49c315d376f1e1eeb8bc"),
    "ota-app-1.4.0-Linux-Raspberry-Pi-ARM64.tar.gz": (833063966, "9402d458fefc83214cfe3b88c73220132a5c19a8c901a7bee4e2d93427e3cad5"),
    "ota-app-1.4.0-Linux-Raspberry-Pi-ARMv7-32bit.tar.gz": (833064134, "a249164d05d94c4f1b8b56c4c3a52d21746f50c216fe9aca34c0dbd5e9098eb7"),
    "ota-app-1.4.0-macOS-Apple-Silicon.zip": (833294781, "63d799e593619879a3acce727e2473526a24f6d64aca0d0d41222ce87d2b23aa"),
    MANIFEST: (833294898, "3ef4c497c22a147cab8bec9ef5a9aac185c552e2be794fc9fe3a76170df167b2"),
}
WORK = Path(os.environ["RUNNER_TEMP"]) / "publish-ota-wifi"
WORK.mkdir()
RUN = os.environ["GITHUB_RUN_ID"]


def gh(*args, payload=None):
    cmd = ["gh", "api", *args]
    if payload is not None:
        cmd += ["--input", "-"]
    return subprocess.check_output(cmd, input=None if payload is None else json.dumps(payload).encode(),
                                   timeout=150)


def api(path, method="GET", payload=None):
    raw = gh("-X", method, path, payload=payload)
    return json.loads(raw) if raw else None


def sha(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def release():
    current = api(RELEASE)
    assert current["id"] == RELEASE_ID and current["tag_name"] == TAG
    assert current["draft"] is False and current["prerelease"] is False and current.get("immutable") is False
    return current


def asset_map(current=None):
    current = current or release()
    return {entry["name"]: entry for entry in current["assets"]}


def verify_run(run_id, commit, branch, workflow, minimum_jobs, *, cancelled_mac=False):
    path = f"repos/{REPO}/actions/runs/{run_id}"
    info = api(path)
    assert info["id"] == run_id and info["head_sha"] == commit and info["head_branch"] == branch
    assert info["status"] == "completed"
    assert info["conclusion"] in (("success", "cancelled", "failure") if cancelled_mac else ("success",))
    assert info["path"].split("@")[0] == workflow and info["event"] == "push"
    jobs = api(path + "/jobs?per_page=80")["jobs"]
    deviations = [(job["name"], job["conclusion"]) for job in jobs if job["conclusion"] != "success"]
    assert len(jobs) >= minimum_jobs and (
        not deviations or (cancelled_mac and deviations == [("verify_mac_arm", "cancelled")])
    ), jobs
    if cancelled_mac:
        assert sum(job["name"] == "verify_mac_arm" for job in jobs) == 1
        assert (info["conclusion"] == "success") == (not deviations)
    return {a["name"]: a for a in api(path + "/artifacts?per_page=80")["artifacts"]}


def fetch_zip(meta):
    assert not meta["expired"] and re.fullmatch(r"sha256:[0-9a-f]{64}", meta.get("digest") or "")
    blob = gh("-H", "Accept: application/vnd.github+json", f"repos/{REPO}/actions/artifacts/{meta['id']}/zip")
    assert hashlib.sha256(blob).hexdigest() == meta["digest"][7:]
    return zipfile.ZipFile(io.BytesIO(blob))


def extract(z, entry, output):
    info = z.getinfo(entry)
    assert 20_000 < info.file_size < 180_000_000
    with z.open(info) as a, output.open("wb") as b:
        for chunk in iter(lambda: a.read(1024*1024), b""):
            b.write(chunk)


def rename(asset_id, name):
    changed = api(f"repos/{REPO}/releases/assets/{asset_id}", "PATCH", {"name": name})
    assert changed["id"] == asset_id and changed["name"] == name


def remove(asset_id):
    api(f"repos/{REPO}/releases/assets/{asset_id}", "DELETE")


def verify_download(asset, path):
    with path.open("wb") as file:
        subprocess.run(["gh","api","-H","Accept: application/octet-stream",
                        f"repos/{REPO}/releases/assets/{asset['id']}"],
                       stdout=file, timeout=160, check=True)
    assert asset["size"] == path.stat().st_size and asset["digest"] == "sha256:"+sha(path)
    subprocess.run(["curl","-fLsS","--retry","3","--max-time","120",
                    asset["browser_download_url"]+"?ota_verify="+RUN,"-o",str(path)],
                   timeout=170,check=True)
    assert asset["size"] == path.stat().st_size and asset["digest"] == "sha256:"+sha(path)
    path.unlink()


initial = release()
before = asset_map(initial)
assert set(before) == set(OLD)
for name,(ident,digest) in OLD.items():
    assert before[name]["id"] == ident and before[name]["digest"] == "sha256:"+digest

dr = verify_run(int(os.environ["DESKTOP_RUN"]),os.environ["DESKTOP_COMMIT"],"ota-app-wifi-native",
                ".github/workflows/ota-wifi-native-desktop.yml",7,cancelled_mac=True)
mr = verify_run(int(os.environ["MAC_RUN"]),os.environ["MAC_COMMIT"],"ota-app-wifi-native",
                ".github/workflows/ota-wifi-native-mac26.yml",1)
assert dr["wifi-desktop-universal2"]["id"] == 15883540022
assert dr["wifi-desktop-universal2"]["digest"] == "sha256:ed7c8486938489d874cd318d4673455599f5ec5bd530480dd571f4d180145c55"
with fetch_zip(mr["mac-arm-exact-verification"]) as z:
    assert z.namelist() == ["mac-verified.sha256"]
    mac_receipt = z.read("mac-verified.sha256").decode("ascii").strip()
    assert re.fullmatch(r"[a-f0-9]{64}", mac_receipt)
ar = verify_run(int(os.environ["ANDROID_RUN"]),os.environ["ANDROID_COMMIT"],"ota-app",
                ".github/workflows/android-apk.yml",3)
with fetch_zip(ar["ota-app-1.4.0-Android-signed"]) as z:
    assert z.namelist()==[ANDROID]
    extract(z,ANDROID,WORK/ANDROID)
with fetch_zip(dr["wifi-windows-unified"]) as z:
    assert set(z.namelist()) == {WINDOWS,"verified.sha256"}
    extract(z,WINDOWS,WORK/WINDOWS)
    assert z.read("verified.sha256").decode("ascii").strip() == sha(WORK/WINDOWS)
for arch,suffix in PLATFORMS.items():
    with fetch_zip(dr["wifi-desktop-" + arch]) as z:
        assert z.namelist() == ["MeshCore-" + suffix]
        extract(z,"MeshCore-" + suffix,WORK/("ota-app-1.4.0-"+suffix))

assert sha(WORK/("ota-app-1.4.0-"+PLATFORMS["universal2"])) == mac_receipt

tools = Path(os.environ["ANDROID_HOME"]) / "build-tools/35.0.0"
cert = subprocess.check_output([tools/"apksigner","verify","--print-certs",WORK/ANDROID],text=True)
assert f"Signer #1 certificate SHA-256 digest: {CERT}" in cert
badging = subprocess.check_output([tools/"aapt2","dump","badging",WORK/ANDROID],text=True)
assert "package: name='ru.ommesh.otg' versionCode='29' versionName='1.4.0'" in badging
sums = {name:sha(WORK/name) for name in sorted(OLD) if name != MANIFEST}
assert all(sums[name] != OLD[name][1] for name in sums), "A supposedly rebuilt output is unchanged"
(WORK/MANIFEST).write_text("".join(f"{digest}  {name}\n" for name,digest in sums.items()),encoding="ascii")
sums[MANIFEST]=sha(WORK/MANIFEST)

# Stage all candidates before moving a single canonical filename. Every rename
# keeps the previous asset intact until the canonical downloads and notes pass.
stage, backup = {}, {}
names = sorted(name for name in OLD if name != MANIFEST)+[MANIFEST]
notes = ("\n\n### Wi-Fi OTA для Heltec V4 (репитер)\n\n"
    "После `fw wifi` вставьте локальную ссылку `http://…/update` в «Wi-Fi / TCP», "
    "выберите полный подписанный `.mcfw` из «Офлайн» или с диска и введите свежий код в программе. "
    "Браузер и интернет для передачи не нужны. Обычный TCP на порту 5000 не менялся. "
    "При обрыве запись не повторяется автоматически; проверьте версию платы перед новым запуском.\n\n"
    "Протокол, офлайн-выбор, отказ и обрыв проверены на имитации. "
    "Физический Heltec V4 в этой проверке не прошивался.\n")
assert "### Wi-Fi OTA для Heltec V4 (репитер)" not in initial["body"]
try:
    for name in names:
        staged = f"wifi-native-stage-{RUN}-{name}"
        temp = WORK/staged
        temp.hardlink_to(WORK/name)
        assert staged not in asset_map()
        subprocess.run(["gh","release","upload",TAG,str(temp), "--repo", REPO],
                       check=True,timeout=150)
        info = asset_map()[staged]
        stage[name] = info["id"]
        assert info["id"] not in [ident for ident,d in OLD.values()]
        assert info["state"] == "uploaded" and info["digest"] == "sha256:"+sums[name]
    now = asset_map()
    for name,(ident,digest) in OLD.items():
        assert now[name]["id"] == ident and now[name]["digest"] == "sha256:"+digest
    for name in names:
        recovery = f"wifi-native-backup-{RUN}-{name}"
        assert recovery not in now
        rename(OLD[name][0],recovery)
        backup[name] = recovery
        rename(stage[name],name)
    current = asset_map()
    for name in names:
        assert current[name]["id"] == stage[name] and current[name]["digest"] == "sha256:"+sums[name]
        verify_download(current[name],WORK/("verified-"+name))
    updated = api(RELEASE,"PATCH",{"body":initial["body"].rstrip()+notes})
    assert updated["body"] == initial["body"].rstrip()+notes
except BaseException:
    current = asset_map()
    for name in reversed(names):
        orig = OLD[name][0]
        if current.get(name,{}).get("id") != orig:
            if current.get(name,{}).get("id") == stage.get(name):
                rename(stage[name],f"wifi-native-failed-{RUN}-{name}")
            if name in backup or any(a["id"]==orig for a in current.values()):
                rename(orig,name)
    if release()["body"] != initial["body"]:
        api(RELEASE,"PATCH",{"body":initial["body"]})
    for item in asset_map().values():
        if item["name"].startswith((f"wifi-native-failed-{RUN}-",f"wifi-native-stage-{RUN}-")):
            remove(item["id"])
    raise
for name in names:
    remove(OLD[name][0])
final = release()
assert set(asset_map(final)) == set(OLD)
assert all(asset_map(final)[name]["digest"]=="sha256:"+digest for name,digest in sums.items())
assert final["body"].endswith(notes)
print(json.dumps({"release":final["html_url"],"assets":asset_map(final)},ensure_ascii=False))
