"""Keep verified GitHub releases available without a network connection."""

import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile

from firmware_catalog import (API, API_ROOT, MESHCORE_RS, OMCASM, SOURCES, omcasm_uf2_name, OMCASM_UF2_BOARDS, omcasm_bin_identity,
                              BOARDS, ROLES, ROLE_LABELS, UF2_BOARDS, MAX_SIZE, EXTERNAL_SOURCES,
                              BUILD_NUMBER, DELTA_BASE, asset_url, build_number, download_data,
                              fetch, releases_api, update_issue, validate_firmware)
from meshcore_ota import cli_progress


BOARD_LABELS = {
    1: "Heltec V4", 2: "Heltec V3", 3: "Seeed XIAO ESP32-C6", 4: "LilyGO T-Echo",
    5: "Pro Micro (FakeTec)", 6: "Heltec Wireless Paper", 7: "Heltec T114",
    8: "LilyGO T3-S3", 9: "Heltec T096", 10: "Heltec Mesh Pocket",
}
FORMATS = (".mcfw", ".mcfd", ".uf2")
FILENAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,254}")
RELEASE_TAG = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9._-]{0,94}[A-Za-z0-9])?")
IDENTITY = re.compile(r"^(" + "|".join(map(re.escape, BOARDS.values())) + r")-(repeater|companion)(?=[.-])")
BOARD_IDS = {slug: board for board, slug in BOARDS.items()}
ROLE_IDS = {name: role for role, name in ROLES.items()}
def downloads_dir():
    """OS Downloads; on freedesktop honor the configured directory without a shell."""
    home = Path.home()
    if sys.platform.startswith("linux"):
        try:
            result = subprocess.run(["xdg-user-dir", "DOWNLOAD"], check=True, capture_output=True,
                                    text=True, timeout=2).stdout.strip()
            path = Path(result)
            if path.is_absolute() and path != home:
                return path
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
        try:
            config = Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config") / "user-dirs.dirs"
            for line in config.read_text(encoding="utf-8").splitlines():
                match = re.fullmatch(r'XDG_DOWNLOAD_DIR="((?:[^"\\]|\\["\\$])*)"', line.strip())
                if match:
                    raw = match[1]
                    if raw.startswith("$HOME/"):
                        raw = str(home) + raw[5:]
                    path = Path(re.sub(r'\\(["\\$])', r"\1", raw))
                    if path.is_absolute() and path != home:
                        return path
                    break
        except (OSError, ValueError):
            pass
    return home / "Downloads"


def default_directory():
    base = downloads_dir().resolve()
    return owned_path(base / "ota-app" / "Firmware", base)


def legacy_directory():
    return Path.home() / ".ota-app" / "firmware"


def new_root(directory):
    return Path(directory if directory is not None else default_directory()).expanduser().resolve()


def legacy_root(directory, legacy):
    root = legacy_directory() if directory is None and legacy is None else legacy
    return Path(root).expanduser().resolve() if root is not None else None


def open_folder(source, directory=None):
    root = new_root(directory)
    folder = library_dir(root, source)
    owned_path(folder, root)
    folder.mkdir(parents=True, exist_ok=True)
    command = ["open" if sys.platform == "darwin" else "xdg-open", str(folder)]
    try:
        # Keep lookup/file managers away from the calling GUI thread.
        if sys.platform == "win32":
            os.startfile(str(folder))
        else:
            subprocess.run(command, check=True, timeout=8, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError(f"Не удалось открыть папку. Путь: {folder}") from exc
    return folder


def owned_path(path, root):
    if path == root or not path.is_relative_to(root) or path.resolve() != path:
        raise ValueError("Недопустимый путь в библиотеке прошивок.")
    return path


def identify_name(name, source=MESHCORE_RS):
    if source == OMCASM:
        raw = omcasm_bin_identity(name)
        if raw:
            return dict(raw,name=name,format=".bin",base=0)
        for board in OMCASM_UF2_BOARDS:
            for role in ROLES:
                if name == omcasm_uf2_name(board, role):
                    return dict(name=name, board=board, role=role, format=".uf2", base=0)
    match = IDENTITY.match(name)
    if not match or not FILENAME.fullmatch(name):
        return None
    board, role = BOARD_IDS[match[1]], ROLE_IDS[match[2]]
    extension = Path(name).suffix.casefold()
    if extension not in FORMATS:
        return None
    if extension == ".uf2" and (board not in UF2_BOARDS or name != f"{match[1]}-{match[2]}.uf2"):
        return None
    base = build_number(DELTA_BASE, name)
    if extension == ".mcfd" and not base:
        return None
    return dict(name=name, board=board, role=role, format=extension, base=base)


def build_index(releases, source=MESHCORE_RS):
    versions = []
    for release in releases:
        tag = release["tag_name"]
        if release.get("draft") or not RELEASE_TAG.fullmatch(tag):
            continue
        prerelease = bool(release.get("prerelease"))
        build = build_number(BUILD_NUMBER, tag)
        assets = []
        for metadata in release["assets"]:
            asset = identify_name(metadata["name"], source)
            if not asset or not 0 < metadata["size"] <= MAX_SIZE or (asset["format"] not in (".uf2",".bin") and not build):
                continue
            asset.update(tag=tag, build=build, prerelease=prerelease, size=metadata["size"], source=source,
                         url=metadata["browser_download_url"], digest=metadata.get("digest") or "")
            try:
                asset_url(asset)
            except ValueError:
                continue
            assets.append(asset)
        if assets:
            versions.append(dict(tag=tag, build=build, prerelease=prerelease, assets=assets))
    return sorted(versions, key=lambda r: (r["prerelease"], -r["build"]))


def usb_console_board(model):
    return {"Heltec V4":1,"Heltec V4 OLED":1,"Heltec V4.3 OLED":1,"Heltec V3":2,
            "Seeed XIAO ESP32-C6":3,"XIAO ESP32-C6":3,"Heltec Wireless Paper":6,
            "LilyGO T3-S3":8,"LilyGo T3-S3":8}.get(model,0)


def usb_catalog_files(data,board,role,testing):
    if role and role not in data.get("roles",(1,2)):
        return []
    formats=(".bin",".uf2",".zip") if data.get("external") else (
        (".mcfw",".mcfd",".uf2",".bin") if data.get("source")==OMCASM else (".mcfw",".uf2"))
    return [asset for release in data["versions"] if bool(release["prerelease"]) == bool(testing)
            for asset in release["assets"] if (not role or asset["role"] == role) and
            asset["format"] in formats and (not board or asset["board"] == board)]


def write_atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as file:
        temp = Path(file.name)
        try:
            file.write(data)
            file.close()
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)


def write_json(path, data):
    write_atomic(path, json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def library_dir(directory, source):
    if source in EXTERNAL_FOLDERS:
        return Path(directory) / EXTERNAL_FOLDERS[source]
    if source not in SOURCES:
        raise ValueError("Неизвестный источник прошивок.")
    return Path(directory) / ("library-omcasm" if source == OMCASM else "library")


def index(directory=None, *, source=MESHCORE_RS):
    directory = new_root(directory)
    catalog_path = owned_path(library_dir(directory, source) / "catalog.json", directory)
    catalog = github_catalog_index(source)
    versions = catalog["versions"]
    if not versions:
        raise ValueError("В выпусках GitHub не найдено файлов для офлайн-набора.")
    write_json(catalog_path, versions)
    brief = [
        {**version, "assets": [{k: a[k] for k in ("board", "role", "size")} for a in version["assets"]]}
        for version in versions
    ]
    return dict(versions=brief, boards=catalog["boards"], source=source, roles=catalog.get("roles",(1,2)))


UPSTREAM_ASSET = re.compile(r"^(.+?)_(companion_radio_(?:ble|usb|wifi)|repeater|room_server)-v[0-9][A-Za-z0-9._-]*[.](?:uf2|bin|zip)$", re.I)
SMARTUI_ASSET = re.compile(r"^(.+?)_UI_[0-9]+[.][0-9]+(?:[.][0-9]+)?(?:-(?:merged|update))?[.](?:uf2|bin)$", re.I)
EXTERNAL_MAX_SIZE = 16 * 1024 * 1024
EXTERNAL_FOLDERS = {"YaziAranea/MeshCore": "yaziaranea-smartui", "meshcore-dev/MeshCore": "meshcore-official"}


def external_identity(source, filename):
    if not isinstance(filename,str) or not FILENAME.fullmatch(filename):
        return None
    if source == "YaziAranea/MeshCore":
        match = SMARTUI_ASSET.fullmatch(filename)
        if not match:
            return None
        return match[1].replace("_"," "), 2
    if source == "meshcore-dev/MeshCore":
        match = UPSTREAM_ASSET.fullmatch(filename)
        if not match:
            return None
        role = {"repeater":1,"room_server":3}.get(match[2].casefold(),2)
        return match[1].replace("_"," "), role
    return None


def external_asset(asset, source):
    filename = asset["name"]
    identity = external_identity(source, filename)
    if (source not in EXTERNAL_SOURCES or asset.get("source") != source or not identity or
            not RELEASE_TAG.fullmatch(asset["tag"]) or
            asset.get("url") != f"https://github.com/{source}/releases/download/{asset['tag']}/{filename}" or
            not isinstance(asset.get("size"),int) or not 0 < asset["size"] <= EXTERNAL_MAX_SIZE or
            not re.fullmatch(r"sha256:[0-9a-f]{64}",asset.get("digest",""))):
        raise ValueError("Нет проверяемого файла из выбранного репозитория.")
    return identity


def external_index(releases, source):
    versions, models = [], set()
    for release in releases:
        if release.get("draft") or not RELEASE_TAG.fullmatch(release.get("tag_name","")):
            continue
        tag, test = release["tag_name"], bool(release.get("prerelease"))
        assets = []
        for remote in release.get("assets",()):
            asset = dict(source=source,name=remote.get("name",""),tag=tag,url=remote.get("browser_download_url",""),
                         size=remote.get("size",0),digest=remote.get("digest") or "",prerelease=test)
            try:
                model,role = external_asset(asset,source)
            except ValueError:
                continue
            models.add(model)
            assets.append(dict(asset,model=model,role=role,format=Path(asset["name"]).suffix.casefold()))
        if assets:
            versions.append(dict(tag=tag,prerelease=test,assets=assets))
    index_by_model = {name:i+1 for i,name in enumerate(sorted(models,key=str.casefold))}
    for release in versions:
        for asset in release["assets"]:
            asset["board"] = index_by_model[asset["model"]]
    return dict(versions=versions,boards={i:n for n,i in index_by_model.items()},source=source,
                external=True,roles=([2] if source=="YaziAranea/MeshCore" else [2,1,3]))


def github_catalog_index(source=MESHCORE_RS):
    if source in EXTERNAL_SOURCES:
        return external_index(json.loads(fetch(API_ROOT+source+"/releases?per_page=10")),source)
    if source not in SOURCES:
        raise ValueError("Неизвестный источник GitHub.")
    return dict(versions=build_index(json.loads(fetch(releases_api(source))),source),boards=BOARD_LABELS,source=source)


def store_external(asset, source, directory=None, *, progress=None):
    external_asset(asset,source)
    data = fetch(asset["url"],progress=progress,size=asset["size"],limit=EXTERNAL_MAX_SIZE)
    if len(data)!=asset["size"] or asset["digest"] != "sha256:"+hashlib.sha256(data).hexdigest():
        raise ValueError("Размер или SHA-256 скачанного файла не совпадает с GitHub.")
    root=new_root(directory)
    dest=owned_path(root / EXTERNAL_FOLDERS[source] / ("release-"+asset["tag"]) / asset["name"],root)
    try:
        if dest.is_symlink() or (dest.exists() and (dest.stat().st_size != len(data) or dest.read_bytes()!=data)):
            raise ValueError("В папке уже есть другой файл с таким именем. Существующий файл не заменён.")
        if not dest.exists():
            write_new(dest,data)
    except FileExistsError as e:
        raise ValueError("Файл появился в папке во время загрузки. Существующий файл не заменён.") from e
    record=dict(asset, build=0, base=0, format=Path(asset["name"]).suffix.casefold())
    model,role=external_asset(record,source)
    record.update(model=model,role=role,export_only=True)
    write_json(owned_path(dest.with_name(dest.name+".json"),root),record)
    return dest


def external_record(path, source):
    if not path.is_file() or path.is_symlink() or path.stat().st_size>8192:
        return None
    record=json.loads(path.read_bytes())
    if not isinstance(record,dict):
        return None
    model,role=external_asset(record,source)
    file=path.with_suffix("")
    if file.name!=record["name"] or path.parent.name!="release-"+record["tag"] or not file.is_file() or file.is_symlink() or file.stat().st_size!=record["size"]:
        return None
    return dict(record,model=model,role=role,board=0,build=0,base=0,export_only=True,
        format=file.suffix.casefold(),path=str(file.resolve()))


def paths(asset, directory):
    source = asset.get("source", MESHCORE_RS)
    if not RELEASE_TAG.fullmatch(asset["tag"]) or not identify_name(asset["name"], source):
        raise ValueError("Неверное имя сохранённой прошивки.")
    folder = library_dir(directory, source) / ("release-" + asset["tag"])
    return folder / asset["name"], folder / (asset["name"] + ".json")


def make_record(asset, data):
    record = {k: asset[k] for k in ("name", "board", "role", "format", "base", "tag", "build", "prerelease", "size")}
    record["source"] = asset.get("source", MESHCORE_RS)
    record["digest"] = "sha256:" + hashlib.sha256(data).hexdigest()
    if record["source"]==OMCASM and record["format"]==".bin":
        record.update(omcasm_bin_identity(record["name"]))
    if record["format"] in (".mcfw",".mcfd"):
        record["image_size"] = int.from_bytes(data[12:16], "little")
    if record["format"] == ".mcfd":
        count = 53 + data[52]
        offset = count + 1 + 96 * data[count]
        record["base_size"] = int.from_bytes(data[offset:offset+4], "little")
        record["base_hash"] = data[offset+4:offset+12].hex()
    return record


def read_record(path, source=MESHCORE_RS):
    if not path.is_file() or path.is_symlink() or path.stat().st_size > 8192:
        return None
    record = json.loads(path.read_bytes())
    if not isinstance(record, dict):
        return None
    firmware = path.with_suffix("")
    identity = identify_name(firmware.name, source)
    if (record.get("source", MESHCORE_RS) != source or not identity or any(record.get(k) != v for k, v in identity.items()) or not firmware.is_file() or
            firmware.is_symlink() or not 0 < firmware.stat().st_size == record.get("size") <= MAX_SIZE or
            not isinstance(record.get("build"), int) or not isinstance(record.get("tag"), str) or
            not RELEASE_TAG.fullmatch(record["tag"]) or path.parent.name != "release-" + record["tag"] or
            not isinstance(record.get("digest"), str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", record["digest"])):
        return None
    return dict(record, path=str(firmware.resolve()))


def write_new(path, data):
    """Exclusive creation, including on hosts with redirected removable Downloads."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as file:
        try:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        except OSError:
            try:
                file.close()
                path.unlink()
            except OSError:
                pass
            raise


def verify(path, digest, directory=None, *, legacy=None, source=None):
    root = new_root(directory)
    legacy = legacy_root(directory, legacy)
    if not isinstance(digest, str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
        raise ValueError("Неверная контрольная сумма сохранённой прошивки.")
    try:
        file = Path(path).expanduser()
        for candidate in (root, legacy):
            if candidate is not None and file.is_relative_to(candidate) and file != candidate:
                owned_path(file, candidate)
                parts = file.relative_to(candidate).parts
                if len(parts) not in (2, 3) or not parts[-2].startswith("release-"):
                    break
                origin = next((s for s,folder in EXTERNAL_FOLDERS.items() if parts[0]==folder),
                              OMCASM if parts[0] in ("library-omcasm", "omcasm") else MESHCORE_RS)
                if source is not None and source != origin:
                    break
                record_path = file.with_name(file.name + ".json")
                if origin in EXTERNAL_FOLDERS:
                    record=external_record(record_path,origin)
                elif parts[0] in ("library", "library-omcasm"):
                    record = read_record(record_path, origin)
                else:
                    record = legacy_record(file, origin)
                if record and record["digest"] == digest and record["path"] == str(file):
                    data = file.read_bytes()
                    if "sha256:" + hashlib.sha256(data).hexdigest() == digest:
                        if origin not in EXTERNAL_FOLDERS:
                            validate_firmware(record, data)
                        return file
                break
    except (OSError, ValueError):
        pass
    raise ValueError("Сохранённый файл повреждён или удалён. Скачайте его заново.")


def store(asset, directory=None, *, progress=None):
    directory = new_root(directory)
    asset_url(asset)
    file, metadata = (owned_path(p, directory) for p in paths(asset, directory))
    saved = None
    try:
        saved = read_record(metadata, asset.get("source", MESHCORE_RS))
        if (saved and saved["size"] == asset["size"] and
                (not asset["digest"] or saved["digest"] == asset["digest"].lower())):
            verify(file, saved["digest"], directory)
            return file, False
    except (OSError, ValueError):
        pass
    data = download_data(asset, progress=progress)
    if saved:
        # Existing app-owned entry; repairs preserve the offline library workflow.
        write_atomic(file, data)
    elif file.is_file():
        if file.stat().st_size != len(data) or file.read_bytes() != data:
            raise ValueError(f"Файл уже есть в «Загрузках», но отличается: {file.name}. Переместите его и повторите.")
    else:
        write_new(file, data)
    write_json(metadata, make_record(asset, data))
    return file, True


def sync(tag, board, role, directory=None, *, source=MESHCORE_RS, progress=None):
    directory = new_root(directory)
    versions = json.loads(owned_path(library_dir(directory, source) / "catalog.json", directory).read_bytes())
    version = next((v for v in versions if v["tag"] == tag), None)
    plan = [a for a in version["assets"] if (not board or board == a["board"]) and (not role or role == a["role"])] if version else []
    if not plan:
        raise ValueError("Для этого выпуска и фильтра нет файлов.")
    if any(asset.get("source", MESHCORE_RS) != source for asset in plan):
        raise ValueError("Источник файла не соответствует офлайн-библиотеке.")
    total = sum(a["size"] for a in plan)
    done = downloaded = existing = 0
    if progress:
        progress(done, total)
    for asset in plan:
        def report(current, _total):
            progress(done + current, total)

        try:
            if source in EXTERNAL_FOLDERS:
                root=new_root(directory)
                destination=root/EXTERNAL_FOLDERS[source]/("release-"+tag)/asset["name"]
                try:
                    verify(destination,asset["digest"],directory,source=source)
                    fresh=False
                except ValueError:
                    store_external(asset, source, directory, progress=report if progress else None)
                    fresh=True
            else:
                _, fresh = store(asset, directory, progress=report if progress else None)
        except (OSError, ValueError) as exc:
            raise ValueError(f"В наборе сохранено {downloaded + existing} из {len(plan)} файлов. {asset['name']}. {exc}") from exc
        downloaded += int(fresh)
        existing += int(not fresh)
        done += asset["size"]
        if progress:
            progress(done, total)
    return dict(downloaded=downloaded, existing=existing)


def legacy_record(path, source=MESHCORE_RS):
    asset = identify_name(path.name, source)
    if not asset or asset["format"]==".bin" or not path.is_file() or path.is_symlink() or not 0 < path.stat().st_size <= MAX_SIZE:
        return None
    data = path.read_bytes()
    build = struct.unpack_from("<I", data, 8)[0] if asset["format"] != ".uf2" and len(data) >= 12 else 0
    asset.update(build=build, source=source, tag=f"r{build}" if build else "legacy-uf2", prerelease=False, size=len(data))
    validate_firmware(asset, data)
    return dict(make_record(asset, data), path=str(path.resolve()))


def records(directory, source=MESHCORE_RS):
    root = Path(directory).expanduser().resolve()
    if not root.is_dir():
        return
    source_folder = library_dir(root, source)
    if source_folder.resolve() != source_folder:
        return
    for folder in sorted(source_folder.glob("release-*")):
        if not folder.is_dir() or folder.is_symlink():
            continue
        for path in sorted(folder.glob("*.json")):
            try:
                record = external_record(path,source) if source in EXTERNAL_FOLDERS else read_record(path, source)
                if record:
                    yield record
            except (OSError, ValueError):
                continue
    if source in EXTERNAL_FOLDERS:
        return
    legacy_dir = root / "omcasm" if source == OMCASM else root
    if legacy_dir.resolve() != legacy_dir:
        return
    for folder in sorted(legacy_dir.glob("release-*")):
        if not folder.is_dir() or folder.is_symlink():
            continue
        for path in sorted(folder.iterdir()):
            try:
                record = legacy_record(path, source)
                if record:
                    yield record
            except (OSError, ValueError):
                continue


def migrate_record(asset, directory, source, old):
    """Copy, don't remove old files; never clobber a destination collision."""
    try:
        file, metadata = (owned_path(p, directory) for p in paths(asset, directory))
        old_file = verify(asset["path"], asset["digest"], old, source=source)
        data = old_file.read_bytes()
        if "sha256:" + hashlib.sha256(data).hexdigest() != asset["digest"]:
            return None
        if file.exists():
            if not file.is_file() or file.stat().st_size != len(data) or file.read_bytes() != data:
                return asset
        else:
            write_new(file, data)
        if not metadata.exists():
            payload = json.dumps(make_record(asset, data), ensure_ascii=False).encode("utf-8")
            write_new(metadata, payload)
        record = read_record(metadata, source)
        return record if record and record["digest"] == asset["digest"] else asset
    except (OSError, ValueError):
        # If copying is blocked or collides, the verified original remains usable.
        try:
            verify(asset["path"], asset["digest"], old, source=source)
            return asset
        except (OSError, ValueError):
            return None


def local_issue(device, asset):
    issue = update_issue(device, asset)
    if issue:
        return issue
    if asset["format"] == ".mcfd" and (asset["base"] != device["build"] or
            asset.get("base_hash") != device["base_hash"] or asset.get("base_size") != device["running_size"]):
        return "Дельта рассчитана на другую исходную прошивку"
    if asset["format"] == ".mcfw" and asset.get("image_size", asset["size"]) > device["capacity"]:
        return "Образ больше слота обновления"
    return ""


def file_label(asset):
    if asset.get("source") in EXTERNAL_FOLDERS or asset.get("source")==OMCASM:
        return f"{asset['tag']} · {asset['name']}"
    version = f"r{asset['build']}" if asset["build"] else asset["tag"]
    if asset["format"] == ".mcfd":
        kind = f"Дельта .mcfd · r{asset['base']} → {version}"
    elif asset["format"] == ".mcfw":
        kind = f"Полная .mcfw · {version}"
    else:
        kind = f"UF2 · {version}"
    recommendation = "Рекомендуем · " if asset["recommended"] else ""
    return f"{recommendation}{kind} · {asset['model']} · {asset['role_title']}"


def selectable_omcasm_esp_bin(asset, usb):
    """Select a catalog application BIN without using the running firmware identity."""
    return (usb and asset.get("source") == OMCASM and asset.get("format") == ".bin"
            and asset.get("kind") == "esp-app" and asset.get("board") in (1, 2, 3, 6, 8)
            and asset.get("role") in (1, 2) and not asset.get("export_only"))


def saved(context, directory=None, *, legacy=None):
    old = legacy_root(directory, legacy)
    directory = new_root(directory)
    formats = context.get("formats", FORMATS)
    device = context.get("device")
    if device and (device["board"] not in BOARDS or device["role"] not in ROLES):
        device = None
    board = device["board"] if device else context.get("board", 0)
    role = context.get("role", 0)
    all_files, selected = set(), {}
    source = context.get("source", MESHCORE_RS)
    def candidates():
        current = set()
        for asset in records(directory, source):
            current.add((asset["name"], asset["digest"], asset["build"]))
            yield asset
        if old is not None and old != directory:
            for asset in records(old, source):
                if source not in EXTERNAL_FOLDERS and (asset["name"], asset["digest"], asset["build"]) not in current:
                    migrated = migrate_record(asset, directory, source, old)
                    if migrated:
                        yield migrated

    for asset in candidates():
        key = asset["name"], asset["digest"], asset["build"]
        all_files.add(key)
        matches_board = not board or asset["board"]==board
        matches_role = not role or asset["role"]==role
        matches_role = matches_role and (not device or asset["format"]==".uf2" or asset["role"]==device["role"])
        fits = asset["format"] in formats and matches_board and matches_role
        if source==OMCASM and asset["format"]==".bin":
            fits = selectable_omcasm_esp_bin(asset, bool(context.get("usb")))
        archive = bool(asset.get("export_only") or not fits)
        if archive and not (source==OMCASM or source in EXTERNAL_FOLDERS or context.get("browse_all")):
            continue
        if key in selected:
            continue
        issue = local_issue(device, asset) if not archive and device and asset["format"] in (".mcfw",".mcfd") else ""
        usb_install = (context.get("usb") and asset["format"] == ".mcfw" and asset["board"] in (1, 2, 3, 6, 8))
        selected[key] = dict(asset, model=asset.get("model",BOARD_LABELS.get(asset["board"],"")),
                             role_title=ROLE_LABELS.get(asset["role"],"Сервер комнат" if asset["role"]==3 else "Установщик"),
                             issue=issue or ("Только скачивание / экспорт" if archive else ""),
                             export_only=archive, enabled=not archive and (not issue or bool(usb_install)), recommended=False)
    files = sorted(selected.values(), key=lambda a: (a["issue"] != "", a["prerelease"], -a["build"],
                                                     a["format"] != ".mcfd", a["model"], a["role"], -a["base"], a["name"].casefold()))
    candidate = next((a for a in files if not a["issue"] and a["format"] in (".mcfw",".mcfd")), None)
    if device and candidate:
        candidate["recommended"] = True
    for asset in files:
        asset["label"] = file_label(asset)
    return dict(files=files, total=len(all_files), device=device["summary"] if device else BOARD_LABELS.get(board, ""), source=source)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path)
    parser.add_argument("--legacy-directory", type=Path)
    parser.add_argument("--source", choices=(*SOURCES,*EXTERNAL_SOURCES), default=MESHCORE_RS)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("index")
    commands.add_parser("github-catalog")
    foreign=commands.add_parser("download-external")
    foreign.add_argument("asset")
    listing = commands.add_parser("list")
    listing.add_argument("context")
    batch = commands.add_parser("sync")
    batch.add_argument("tag")
    batch.add_argument("board", type=int)
    batch.add_argument("role", type=int)
    check = commands.add_parser("check")
    check.add_argument("path")
    check.add_argument("digest")
    args = parser.parse_args()
    try:
        if args.command == "github-catalog":
            result = github_catalog_index(args.source)
        elif args.command == "download-external":
            asset=json.loads(base64.b64decode(args.asset,validate=True))
            result=dict(path=str(store_external(asset,args.source,args.directory,progress=cli_progress())))
        elif args.command == "list":
            result = saved(dict(json.loads(base64.b64decode(args.context, validate=True)), source=args.source), args.directory, legacy=args.legacy_directory)
        elif args.command == "index":
            result = index(args.directory, source=args.source)
        elif args.command == "sync":
            result = sync(args.tag, args.board, args.role, args.directory, source=args.source, progress=cli_progress())
        else:
            result = dict(path=str(verify(args.path, args.digest, args.directory, legacy=args.legacy_directory, source=args.source)))
    except (KeyError, OSError, ValueError) as exc:
        sys.exit(str(exc))
    print(json.dumps(result, ensure_ascii=True))


if __name__ == "__main__":
    main()
