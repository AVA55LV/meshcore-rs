"""Atomically prepare the verified OTA 1.5.0 draft without publishing."""
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import zipfile
from urllib.request import HTTPRedirectHandler, Request, build_opener

REPO = "AVA55LV/meshcore-rs"
RID = 470165945
BASE = f"/repos/{REPO}"
RELEASE = f"{BASE}/releases/{RID}"
NEW_TAG = "ota-app-v1.5.0"
KNOWN_OLD_TARGETS = {"c205d4f7de571bb87ce686eae8adb357f6d1944d", "959bb0a421d8ba4f5496f597c55cea9a0fe69ae4"}
CERT = "57b53ec2a76a707a2b05da02efd2d90f859827b444035d9965b3191c1d02d018"
ANDROID_INNER = "ota-app-1.5.0-Android.apk"
ANDROID = "meshcore-ota-1.5.0-Android.apk"
WINDOWS_INNER = "ota-app-1.5.0-Windows-x86-x64.exe"
WINDOWS = "meshcore-ota-1.5.0-Windows-x86-x64.exe"
DESKTOP = {
    "downloads-windows-unified": (WINDOWS_INNER, WINDOWS),
    "downloads-desktop-universal2": ("MeshCore-macOS-Apple-Silicon.zip", "meshcore-ota-1.5.0-macOS-Apple-Silicon.zip"),
    "downloads-desktop-x86_64": ("MeshCore-Linux-PC-x86_64.tar.gz", "meshcore-ota-1.5.0-Linux-PC-x86_64.tar.gz"),
    "downloads-desktop-aarch64": ("MeshCore-Linux-Raspberry-Pi-ARM64.tar.gz", "meshcore-ota-1.5.0-Linux-Raspberry-Pi-ARM64.tar.gz"),
    "downloads-desktop-armv7l": ("MeshCore-Linux-Raspberry-Pi-ARMv7-32bit.tar.gz", "meshcore-ota-1.5.0-Linux-Raspberry-Pi-ARMv7-32bit.tar.gz"),
}
NEW_FILES = {spec[1] for spec in DESKTOP.values()} | {ANDROID, "SHA256SUMS.txt"}


def gh(path, method="GET", body=None, raw=False, file=None):
    cmd = ["gh","api","--method",method,path]
    if body is not None:
        cmd += ["--input","-"]
    if file is not None:
        assert method == "POST" and path.startswith(f"https://uploads.github.com{RELEASE}/assets?name=")
        token = os.environ["GH_TOKEN"]
        if not re.fullmatch(r"[a-zA-Z0-9._~+/-]+=*", token):
            raise RuntimeError("Unexpected token format")
        payload = file.read_bytes()
        req = Request(path, data=payload, method="POST",
                      headers={"Authorization":"Bearer "+token,
                               "Content-Type":"application/octet-stream"})
        class NoRedirect(HTTPRedirectHandler):
            def redirect_request(self, *args, **kwargs):
                return None
        with build_opener(NoRedirect).open(req, timeout=120) as response:
            return json.load(response)
    result = subprocess.check_output(cmd,input=None if body is None else json.dumps(body).encode())
    return result if raw else (json.loads(result) if result else None)


def digest(content):
    return "sha256:"+hashlib.sha256(content).hexdigest()


def assets(release):
    by_name = {asset["name"]:asset for asset in release["assets"]}
    assert len(by_name) == len(release["assets"])
    return by_name


def asset_key(asset):
    return asset["id"],asset["size"],asset["state"],asset["digest"]


def load_release(desktop_sha):
    release = gh(RELEASE)
    assert release["id"] == RID and release["draft"] is True and not release.get("immutable",False)
    tag,target,name = release["tag_name"],release["target_commitish"],release["name"]
    assert name == "MeshCore OTA 1.5.0"
    assert tag == NEW_TAG or bool(re.fullmatch(r"untagged-[0-9a-f]{20}",tag))
    assert target in KNOWN_OLD_TARGETS|{desktop_sha}, (tag,target,name)
    assert release["url"] == "https://api.github.com"+RELEASE
    return release


def verified_run(run_id, expected_sha, branch, expected_jobs, entries, out):
    run = gh(f"{BASE}/actions/runs/{run_id}")
    assert run["id"] == run_id and run["head_sha"] == expected_sha and run["head_branch"] == branch
    assert run["status"] == "completed" and run["conclusion"] == "success"
    jobs = gh(f"{BASE}/actions/runs/{run_id}/jobs?per_page=50")["jobs"]
    assert len(jobs) == expected_jobs and all(job["conclusion"] == "success" for job in jobs), [(j["name"],j["conclusion"]) for j in jobs]
    entries_by_name = {a["name"]:a for a in gh(f"{BASE}/actions/runs/{run_id}/artifacts?per_page=50")["artifacts"]}
    for key,(inner,final) in entries.items():
        artifact = entries_by_name[key]
        assert not artifact["expired"] and re.fullmatch(r"sha256:[0-9a-f]{64}",artifact["digest"]), key
        raw = gh(f"{BASE}/actions/artifacts/{artifact['id']}/zip",raw=True)
        assert digest(raw) == artifact["digest"], key
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            assert inner in z.namelist() and 1000 < z.getinfo(inner).file_size < 200_000_000, key
            content = z.read(inner)
            if final == WINDOWS:
                receipt = z.read("verified.sha256").decode("utf-8-sig").strip()
                assert receipt == digest(content).split(":")[1]
            (out/final).write_bytes(content)


def main():
    d_run, d_sha, a_run, a_sha, notes, apk_tools = sys.argv[1:]
    assert all(re.fullmatch(r"[a-f0-9]{40}",s) for s in (d_sha,a_sha))
    assert os.environ["GITHUB_REPOSITORY"] == REPO
    d_run,a_run=int(d_run),int(a_run)
    out = Path("verified-ota-150")
    out.mkdir()
    verified_run(d_run,d_sha,"meshcore-esp-backup",7,DESKTOP,out)
    verified_run(a_run,a_sha,"ota-app",3,{"ota-app-1.5.0-Android-signed":(ANDROID_INNER,ANDROID)},out)
    apk = out/ANDROID
    badging = subprocess.check_output([str(Path(apk_tools)/"aapt2"),"dump","badging",str(apk)],text=True)
    assert "package: name='ru.ommesh.otg' versionCode='31' versionName='1.5.0'" in badging
    assert "application-label:'MeshCore OTA'" in badging
    signer = subprocess.check_output([str(Path(apk_tools)/"apksigner"),"verify","--print-certs",str(apk)],text=True)
    assert re.findall(r"^Signer #[0-9]+ certificate SHA-256 digest: ([0-9a-f]{64})$",signer,re.M) == [CERT]
    approved = {name: (len((out/name).read_bytes()), digest((out/name).read_bytes())) for name in sorted(NEW_FILES-{"SHA256SUMS.txt"})}
    checkfile=out/"SHA256SUMS.txt"
    checkfile.write_text("".join(f"{h[7:]}  {name}\n" for name,(_,h) in approved.items()),encoding="ascii")
    approved[checkfile.name]=(checkfile.stat().st_size,digest(checkfile.read_bytes()))

    def match(entry,name):
        return entry["state"] == "uploaded" and (entry["size"],entry["digest"]) == approved[name]

    current=load_release(d_sha)
    original=assets(current)
    stage_names={name:name+".clean-switch-pending" for name in NEW_FILES}
    previous_names={name:name+".clean-switch-previous" for name in NEW_FILES}

    def rename(entry,name):
        guarded=load_release(d_sha)
        assert any(e["id"]==entry["id"] for e in guarded["assets"])
        r=gh(f"{BASE}/releases/assets/{entry['id']}","PATCH",{"name":name})
        assert r["name"]==name and asset_key(r)==asset_key(entry)

    if current["target_commitish"] in KNOWN_OLD_TARGETS:
        assert NEW_FILES <= set(original) <= NEW_FILES|set(stage_names.values())
        assert all(original[n]["state"]=="uploaded" for n in NEW_FILES)
        for key in sorted(NEW_FILES):
            name=stage_names[key]
            if name in original:
                assert match(original[name],key)
                continue
            entry=gh(f"https://uploads.github.com{RELEASE}/assets?name={name}","POST",file=out/key)
            assert entry["name"]==name and match(entry,key),name
        now=assets(load_release(d_sha))
        assert set(now) == NEW_FILES | set(stage_names.values())
        assert all(asset_key(now[n])==asset_key(original[n]) for n in NEW_FILES)
        assert all(match(now[stage_names[n]],n) for n in NEW_FILES)
        # Keep all old files until every replacement and the draft are verified.
        try:
            for n in sorted(NEW_FILES):
                rename(now[n],previous_names[n])
                rename(now[stage_names[n]],n)
            staged=assets(load_release(d_sha))
            assert all(match(staged[k],k) for k in NEW_FILES)
            changed=gh(RELEASE,"PATCH",{"tag_name":NEW_TAG,"target_commitish":d_sha,
                "name":"MeshCore OTA 1.5.0","body": Path(notes).read_text(),"draft":True,"prerelease":False})
            assert changed["id"]==RID and changed["draft"] is True and changed["target_commitish"]==d_sha
        except BaseException:
            observed=load_release(d_sha)
            if observed["target_commitish"] in KNOWN_OLD_TARGETS:
                for n in sorted(NEW_FILES):
                    current_names=assets(load_release(d_sha))
                    if current_names.get(n,{}).get("id")==now[stage_names[n]]["id"]:
                        rename(current_names[n],stage_names[n])
                        current_names=assets(load_release(d_sha))
                    if previous_names[n] in current_names:
                        assert current_names[previous_names[n]]["id"]==now[n]["id"]
                        rename(current_names[previous_names[n]],n)
            raise

    confirmed=load_release(d_sha)
    assert confirmed["target_commitish"] == d_sha and confirmed["body"] == Path(notes).read_text()
    verified=assets(confirmed)
    old_backups=set(previous_names.values())
    assert NEW_FILES <= set(verified) <= NEW_FILES|old_backups
    assert all(match(verified[k],k) for k in NEW_FILES)
    for name in sorted(old_backups & set(verified)):
        latest=load_release(d_sha)
        check=assets(latest)
        assert latest["target_commitish"]==d_sha and all(match(check[k],k) for k in NEW_FILES)
        if name in check:
            assert asset_key(check[name])==asset_key(verified[name]),name
            gh(f"{BASE}/releases/assets/{check[name]['id']}","DELETE")
    final=load_release(d_sha)
    new=assets(final)
    assert set(new)==NEW_FILES and all(match(new[k],k) for k in NEW_FILES)
    print("VERIFIED CLEAN SWITCH DRAFT: six 1.5.0 packages and SHA256SUMS; still private")
    print(json.dumps({"id":RID,"url":final["html_url"],"draft":final["draft"],"assets":{k:new[k]["digest"] for k in sorted(new)}}))


if __name__=="__main__":
    main()
