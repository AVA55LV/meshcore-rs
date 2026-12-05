"""Update a single, identified existing draft, never create or publish a release."""
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import subprocess
from urllib.parse import urlencode
from urllib.request import Request, urlopen

REPO = "AVA55LV/meshcore-rs"
TAG = "ota-app-v1.4.1"
DRAFT_ID = 470165945
DRAFT_URL = "https://github.com/" + REPO + "/releases/tag/untagged-45659c92332ff0a233b8"
ORIGINAL_TARGETS = ("ee86b0a28b2d66621b990842db5fc14be2ea5c38", "d263a08cf6321ac4ff859a7431905628bc2c8307", "f7b7aee4204c1591f7952ccf3324bfe6ca3ada50", "53c2e02c3d58df9adb81a341782f866186b2a183")
NOTE = "- В Wi-Fi-режиме «Репитер» все шесть цифр одноразового кода видны при вводе; код не сохраняется в журнале." + "\n- При установке ESP со стиранием можно выбрать полный образ из GitHub, офлайн-библиотеки или с диска; выбор файла не запускает запись. Кнопка обновления неактивна без подходящего файла." + "\n- В USB-каталоге и офлайн-библиотеке можно выбрать роль. В справке есть проверка опубликованной версии OTA-приложения." + "\n- В списке USB отдельно показано имя интерфейса Espressif, COM-порт не дублируется. Модель платы подтверждается после проверки, а не по USB-идентификатору." + "\n- Программа показывает USB-порты и автоматически выбирает единственную ответившую USB-ноду. Если ответили несколько, устройство выбирается вручную."
NAMES = {
    "ota-app-1.4.1-Android.apk",
    "ota-app-1.4.1-Windows-x86-x64.exe",
    "ota-app-1.4.1-macOS-Apple-Silicon.zip",
    "ota-app-1.4.1-Linux-PC-x86_64.tar.gz",
    "ota-app-1.4.1-Linux-Raspberry-Pi-ARM64.tar.gz",
    "ota-app-1.4.1-Linux-Raspberry-Pi-ARMv7-32bit.tar.gz",
    "SHA256SUMS.txt",
}
API = "https://api.github.com/repos/" + REPO

def api(method, url, fields=None, binary=None):
    data = binary if binary is not None else (json.dumps(fields).encode() if fields is not None else None)
    headers = {
        "Authorization": "Bearer " + os.environ["GH_TOKEN"],
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "Content-Type": "application/octet-stream" if binary is not None else "application/json",
    }
    with urlopen(Request(url, data, headers, method=method), timeout=180) as response:
        return json.load(response) if response.status != 204 else None

def main(folder):
    assert os.environ["GITHUB_REPOSITORY"] == REPO
    assert os.environ["GITHUB_REF"] == "refs/heads/ota-app-downloads-141"
    sha = os.environ["GITHUB_SHA"]
    assert re.fullmatch(r"[a-f0-9]{40}", sha)
    assert {x.name for x in folder.iterdir()} == NAMES
    digests = {name: "sha256:" + hashlib.file_digest((folder / name).open("rb"), "sha256").hexdigest()
               for name in NAMES}
    # Use the same authenticated GitHub CLI discovery as the original draft job.
    pages = json.loads(subprocess.check_output([
        "gh", "api", "--paginate", "--slurp", f"repos/{REPO}/releases?per_page=100"
    ], text=True))
    releases = [row for page in pages for row in page]
    hits = [row for row in releases if row.get("html_url") == DRAFT_URL]
    if len(hits) != 1:
        raise RuntimeError("The exact existing OTA 1.4.1 draft was not found. No release changed.")
    if hits[0]["draft"] is not True:
        raise RuntimeError("The identified release is no longer a draft. No release changed.")
    rid = int(hits[0]["id"])
    if rid != DRAFT_ID:
        raise RuntimeError("The draft URL does not resolve to the original release ID.")
    release_api = API + f"/releases/{rid}"
    upload_api = "https://uploads.github.com/repos/" + REPO + f"/releases/{rid}/assets"

    def read():
        obj = api("GET", release_api)
        assert obj["id"] == rid and obj["tag_name"] in (TAG, DRAFT_URL.rsplit("/", 1)[-1]) and obj["draft"] is True
        assert obj["html_url"] == DRAFT_URL
        assert obj["target_commitish"] in (*ORIGINAL_TARGETS, sha)
        return obj

    def index():
        assets = read()["assets"]
        assert len({a["name"] for a in assets}) == len(assets)
        return {a["name"]: a for a in assets}

    def rename(asset, name):
        read()
        ans = api("PATCH", API + "/releases/assets/" + str(asset["id"]), {"name": name})
        assert ans["id"] == asset["id"] and ans["name"] == name

    def delete(asset):
        read()
        api("DELETE", API + "/releases/assets/" + str(asset["id"]))

    def identical(asset, digest):
        return asset["state"] == "uploaded" and asset["digest"] == digest

    first = index()
    canonical = {n: first[n] for n in NAMES if n in first}
    # A previous authorized attempt replaced the canonical set but was
    # interrupted after GitHub normalized its draft tag. Its named backups
    # are kept intact until the final exact receipt has been checked.
    stranded_names = {"prev-d263a08cf632-" + n for n in NAMES}
    stranded = set(first) - NAMES
    if set(canonical) != NAMES or stranded not in (set(), stranded_names):
        raise RuntimeError("Unexpected draft assets; refuse to change anything.")
    if not all(a["state"] == "uploaded" and re.fullmatch(r"sha256:[a-f0-9]{64}", a.get("digest") or "")
               for a in first.values()):
        raise RuntimeError("Existing canonical or backup assets are not fully verifiable.")
    if all(identical(first[n], digests[n]) for n in NAMES) and read()["target_commitish"] == sha:
        for n in sorted(stranded):
            delete(first[n])
        assert set(index()) == NAMES
        print(DRAFT_URL)
        return
    prefix = "next-" + sha[:12] + "-"
    backup = "prev-" + sha[:12] + "-"
    staged = {}
    try:
        # Keep the original set intact until all seven new uploads have verified digests.
        for n in sorted(NAMES):
            read()
            asset = api("POST", upload_api + "?" + urlencode({"name": prefix + n}),
                        binary=(folder / n).read_bytes())
            assert asset["name"] == prefix + n and identical(asset, digests[n])
            staged[n] = asset
        assert set(index()) == NAMES | stranded | {prefix + n for n in NAMES}
        for n in sorted(NAMES):
            rename(first[n], backup + n)
        for n in sorted(NAMES):
            rename(staged[n], n)
        current = index()
        assert all(identical(current[n], digests[n]) for n in NAMES)
        before = read()
        body = before["body"] or ""
        notes = [n for n in NOTE.splitlines() if n not in body.splitlines()]
        if notes:
            body = body.rstrip() + "\n\n" + "\n".join(notes) + "\n"
        api("PATCH", release_api, {"target_commitish": sha, "tag_name": TAG, "body": body})
        assert read()["target_commitish"] == sha
    except Exception:
        # Restore canonical old names if a rename was interrupted. If the
        # draft was published externally during the run, read() blocks all writes.
        try:
            existing = index()
            for n in sorted(NAMES):
                a = existing.get(n)
                parked = existing.get(backup + n)
                if parked and a and a["id"] != first[n]["id"]:
                    rename(a, prefix + n)
                if parked:
                    rename(parked, n)
            for name, a in index().items():
                if name.startswith(prefix):
                    delete(a)
        except Exception as rollback_error:
            print("Draft restoration was interrupted:", rollback_error, file=sys.stderr)
        raise
    for n in sorted(NAMES | stranded):
        delete(first[n])
    receipt = index()
    assert set(receipt) == NAMES and all(identical(receipt[n], digests[n]) for n in NAMES)
    assert read()["target_commitish"] == sha
    for n in sorted(NAMES):
        print(digests[n], n)
    print(DRAFT_URL)

if __name__ == "__main__":
    main(Path(sys.argv[1]))
