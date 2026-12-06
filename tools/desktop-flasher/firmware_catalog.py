"""Select and download board-specific firmware from MeshCore-RS GitHub releases."""

import hashlib
import json
import os
from pathlib import Path
import re
import struct
import tempfile
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from meshcore_ota import BOARDS, ROLES


MESHCORE_RS = "cm4ker/meshcore-rs"
OMCASM = "cm4ker/omcasm"  # Stable library/source identifier, not a network destination.
OMCASM_REPO = "cm4ker/ommesh-fw"
SOURCES = (MESHCORE_RS, OMCASM)
API_ROOT = "https://api.github.com/repos/"
API = API_ROOT + MESHCORE_RS + "/releases?per_page=20"
SOURCE_LABELS = {MESHCORE_RS: "MeshCore-RS", OMCASM: "OMCASM"}
EXTERNAL_SOURCES = {"YaziAranea/MeshCore": "MeshCore · YaziAranea",
                    "meshcore-dev/MeshCore": "MeshCore · meshcore-dev (официальный)"}
GITHUB_SOURCE_LABELS = {**SOURCE_LABELS, **EXTERNAL_SOURCES}
RELEASE_TAG = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9._-]{0,94}[A-Za-z0-9])?")
OMCASM_UF2_BOARDS = {4: "t-echo", 5: "promicro", 7: "t114", 9: "t096", 10: "mesh-pocket"}
OMCASM_ESP_CHIPS = {1:9, 2:9, 3:13, 6:9, 8:9}
MAX_SIZE = 8 * 1024 * 1024
MAX_ENVELOPE = 54 + 31 + 8 * 96
UF2_BOARDS = {4, 5, 7, 9}
ROLE_LABELS = {1: "Репитер", 2: "Компаньон"}
BUILD_NUMBER = re.compile(r"-r([0-9]{1,10})$")
DELTA_BASE = re.compile(r"\.from-r([0-9]{1,10})\.mcfd$")


# ESP repeater profiles using the shared MeshCore-RS /update service.
WEB_REPEATER_BOARDS = {1:"Heltec V4", 2:"Heltec V3", 3:"Seeed XIAO ESP32-C6",
                       6:"Heltec Wireless Paper", 8:"LilyGO T3-S3"}


def web_repeater_target(board):
    if board not in WEB_REPEATER_BOARDS:
        raise ValueError("Выберите модель ESP-репитера с поддержкой веб-обновления.")
    return dict(board=board, role=1, web_repeater=True,
                summary=f"{WEB_REPEATER_BOARDS[board]} · Репитер · Модель выбрана вручную")


def factory_target(board, role):
    if board not in WEB_REPEATER_BOARDS or role not in ROLES:
        raise ValueError("Выберите модель ESP и роль прошивки.")
    return dict(board=board, role=role, factory=True,
                summary=f"{WEB_REPEATER_BOARDS[board]} · {ROLE_LABELS[role]} · Установка по USB")


def device_summary(model, version, capacity, running):
    size = int.from_bytes(running[:4], "little") if len(running) >= 12 else 0
    base_hash = running[4:12].hex() if len(running) >= 12 else ""
    board, role, build, roots = struct.unpack_from("<BBIB", running, 12) if len(running) >= 19 else (0, 0, 0, None)
    parts = [model or BOARDS.get(board, "MeshCore")]
    if version:
        parts.append(version)
    if build:
        parts.append(f"Сборка №{build}")
    if role in ROLE_LABELS:
        parts.append(ROLE_LABELS[role])
    if capacity:
        parts.append(f"слот {capacity // 1024} КиБ")
    return dict(model=model, version=version, board=board, role=role, build=build, capacity=capacity,
                running_size=size, base_hash=base_hash, roots=roots, summary=" · ".join(parts))


def backup_file_stem(device, scope, stamp):
    """Portable suggested filename; never reuse it as a board/revision label."""
    clean = lambda v, n: re.sub(r'[<>:"/\\|?*\x00-\x1f\x7f]', "_", str(v or ""))[:n].strip(" .")
    name = clean(device.get("node_name"), 50) or clean(device.get("model"), 50) or "esp"
    version = clean(device.get("version"), 30)
    build = device.get("build")
    return "-".join(x for x in (name, version, f"build{build}" if build else "",
                    scope if scope in ("key-only", "settings-only") else "full", stamp) if x)


def uf2_target(board_slug, role_name):
    board = next((n for n in UF2_BOARDS if BOARDS[n] == board_slug), 0)
    role = next((n for n, name in ROLES.items() if name == role_name), 0)
    if not board or not role:
        raise ValueError("Выберите поддерживаемую модель платы и роль UF2.")
    return dict(device_summary(board_slug, "", 0, b""), board=board, role=role, uf2=True)


class HttpsRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urlsplit(newurl)
        if target.scheme != "https" or target.netloc not in (
            "github.com", "api.github.com", "objects.githubusercontent.com", "release-assets.githubusercontent.com"
        ):
            raise ValueError("GitHub перенаправил загрузку на неожиданный адрес.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url, *, progress=None, size=None, limit=MAX_SIZE):
    if size is not None and not 0 < size <= limit:
        raise ValueError("Недопустимый размер файла.")
    request = Request(url, headers={"User-Agent": "ota-app-desktop", "Accept": "application/vnd.github+json" if url.startswith(API_ROOT) else "application/octet-stream"})
    try:
        with build_opener(HttpsRedirect()).open(request, timeout=25) as response:
            if progress and size:
                progress(0, size)
                body = bytearray()
                while len(body) <= size:
                    chunk = response.read(min(32 * 1024, size + 1 - len(body)))
                    if not chunk:
                        break
                    body.extend(chunk)
                    if len(body) <= size:
                        progress(len(body), size)
                body = bytes(body)
            else:
                body = response.read(limit + 1)
    except HTTPError as exc:
        if exc.code in (403, 429):
            raise ValueError("GitHub ограничил запросы. Попробуйте позже.") from exc
        raise ValueError(f"GitHub вернул ошибку HTTP {exc.code}.") from exc
    except URLError as exc:
        raise ValueError(f"Не удалось подключиться к GitHub: {exc.reason}") from exc
    if len(body) > limit:
        raise ValueError("Файл превышает допустимый размер.")
    return body


APP_VERSION = "1.5.0"
APP_RELEASES = "https://github.com/AVA55LV/meshcore-rs/releases"
APP_API = "https://api.github.com/repos/AVA55LV/meshcore-rs/releases?per_page=100"
_APP_VERSION = re.compile(r"(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})")


def select_app_version(releases, installed=APP_VERSION):
    def version(raw):
        match = _APP_VERSION.fullmatch(raw) if isinstance(raw, str) else None
        return tuple(map(int, match.groups())) if match else None

    actual = version(installed)
    if actual is None or not isinstance(releases, list):
        raise ValueError("Не удалось определить версию приложения.")
    choices = []
    for row in releases:
        if not isinstance(row, dict) or row.get("draft") is not False or row.get("prerelease") is not False:
            continue
        tag = row.get("tag_name")
        if isinstance(tag, str) and tag.startswith("ota-app-v"):
            v = version(tag[len("ota-app-v"):])
            if v is not None:
                choices.append((v, tag))
    if not choices:
        raise ValueError("Опубликованных версий ota-app в ответе GitHub не найдено.")
    newest, tag = max(choices)
    return dict(installed=installed, published=tag[len("ota-app-v"):],
                relation="newer" if newest > actual else "installed_newer" if newest < actual else "current",
                url=f"{APP_RELEASES}/tag/{tag}")


def check_app_version():
    return select_app_version(json.loads(fetch(APP_API)))


def app_version_message(data):
    start = f"Установлено: {data['installed']} · Опубликовано: {data['published']}.\n"
    return start + {"newer":"Доступна новая версия.", "current":"Установлена последняя опубликованная версия.",
                    "installed_newer":"Установленная сборка новее опубликованной."}[data["relation"]]


def build_number(pattern, text):
    match = pattern.search(text)
    number = int(match[1]) if match else 0
    return number if number <= 0xFFFFFFFF else 0


def uses_in_place_delta(board, build):
    return board in (7, 9, 10) or (board == 5 and build >= 142)


def ota_size_check(device, image_size, delta=False, payload_size=0):
    """Return a blocking issue and a warning for the reported OTA layout."""
    capacity = device["capacity"]
    if not capacity:
        return "На плате нет слота обновления.", ""
    if uses_in_place_delta(device["board"], device["build"]):
        if not delta:
            return "Для обновления этой платы нужна дельта .mcfd для установленной сборки.", ""
        if payload_size > capacity:
            return "", (f"Данные дельты занимают {payload_size} Б, рабочая область — {capacity} Б. "
                        "Размер плана записи проверит плата.")
        return "", ""
    if image_size > capacity:
        return f"Образ больше слота обновления. Образ — {image_size} Б, слот — {capacity} Б.", ""
    return "", ""


def ota_file_fit(path, device):
    path = Path(path)
    with path.open("rb") as stream:
        prefix = stream.read(MAX_ENVELOPE)
        total = os.fstat(stream.fileno()).st_size
    delta = path.suffix.casefold() == ".mcfd"
    payload_size = 0
    if prefix.startswith(b"MCFW"):
        if len(prefix) < 54 or prefix[4] != 1 or prefix[52] > 31:
            raise ValueError("Повреждён заголовок выпуска.")
        count = 53 + prefix[52]
        if count >= len(prefix) or prefix[count] > 8:
            raise ValueError("Повреждён конверт выпуска.")
        offset = count + 1 + 96 * prefix[count]
        image_size = int.from_bytes(prefix[12:16], "little")
        payload_size = total - offset - (36 if delta else 0)
        if image_size <= 0 or payload_size < (2 if delta else 1) or not delta and payload_size != image_size:
            raise ValueError("Неполный файл прошивки.")
    elif path.suffix.casefold() in (".mcfw", ".mcfd") or not total:
        raise ValueError("Файл не содержит образ прошивки.")
    else:
        image_size = total
    return ota_size_check(device, image_size, delta, payload_size)


def update_issue(device, asset):
    if device.get("uf2"):
        return ""
    if not device["capacity"]:
        return "На плате нет слота обновления"
    if device.get("tcp") and not device["roots"]:
        return "Для Wi-Fi / TCP нужен доверенный ключ выпуска"
    current, release, board = device["build"], asset["build"], device["board"]
    if not current or not release:
        return "Номер сборки неизвестен"
    if release == current:
        return "Эта сборка уже на плате"
    if release < current:
        return "Старее установленной сборки"
    if asset["format"] == ".mcfd":
        if not device["running_size"] or device["base_hash"] in ("", "0000000000000000"):
            return "Плата не сообщила данные исходной прошивки"
    elif uses_in_place_delta(board, current):
        return "Для обновления этой платы нужна дельта .mcfd"
    elif asset["size"] - MAX_ENVELOPE > device["capacity"]:
        return "Образ больше слота обновления"
    return ""


def parse(releases, device, source=MESHCORE_RS):
    board, role = device["board"], device["role"]
    if board not in BOARDS or role not in ROLES:
        raise ValueError("Плата не сообщила поддерживаемую модель или роль прошивки.")
    web = device.get("web_repeater", False)
    full_only = web or device.get("factory", False)
    if web and (board not in WEB_REPEATER_BOARDS or role != 1):
        raise ValueError("Неподдерживаемая модель веб-репитера.")
    assets = []
    newest = 0
    unknown_build = False
    for release in releases:
        tag = release["tag_name"]
        if release.get("draft") or not RELEASE_TAG.fullmatch(tag):
            continue
        for metadata in release["assets"]:
            name = metadata["name"]
            extension = Path(name).suffix.casefold()
            size = metadata["size"]
            base = build_number(DELTA_BASE, name)
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,254}", name) or not 0 < size <= MAX_SIZE:
                continue
            asset = dict(name=name, url=metadata["browser_download_url"], digest=metadata.get("digest") or "",
                         tag=tag, size=size, build=build_number(BUILD_NUMBER, tag), board=board, role=role,
                         base=base, prerelease=bool(release.get("prerelease")), format=extension, source=source)
            try:
                asset_url(asset)
            except ValueError:
                continue
            if full_only:
                if extension != ".mcfw" or not asset["build"]:
                    continue
            elif not device.get("uf2"):
                newest = max(newest, asset["build"])
                unknown_build |= not asset["build"]
                if extension == ".uf2" or extension == ".mcfd" and base != device["build"]:
                    continue
            elif extension != ".uf2":
                continue
            asset["issue"] = "" if full_only else update_issue(device, asset)
            assets.append(asset)
    assets.sort(key=lambda asset: (-asset["build"], asset["format"] != ".mcfd"))
    compatible = [i for i, asset in enumerate(assets) if not asset["issue"]]
    recommended = None if full_only else next((i for i in compatible if not assets[i]["prerelease"]), compatible[0] if compatible else None)
    return dict(device=device, assets=assets, recommended=recommended,
                latest_installed=not full_only and not device.get("uf2") and newest > 0
                and newest == device["build"] and not unknown_build)


def omcasm_uf2_name(board, role):
    slug = OMCASM_UF2_BOARDS.get(board)
    if not slug or role not in ROLES or board in (9,10) and role != 2:
        return None
    return f"{slug}-{ROLES[role]}.uf2"


def omcasm_bin_identity(name):
    for board, slug in OMCASM_UF2_BOARDS.items():
        if board in (4,5) and name == f"{slug}-installer.bin":
            return dict(board=board, role=0, kind="installer", export_only=True)
        for role in ROLES:
            uf2 = omcasm_uf2_name(board, role)
            if uf2 and name == uf2[:-4]+".bin":
                return dict(board=board, role=role, kind="nrf-bin", export_only=True)
    for board in OMCASM_ESP_CHIPS:
        for role in ROLES:
            if name == f"{BOARDS[board]}-{ROLES[role]}.bin":
                return dict(board=board, role=role, kind="esp-app", export_only=False)
    return None


def parse_omcasm(releases, device):
    return dict(parse(releases, device, OMCASM), source=OMCASM)


def releases_api(source):
    return API if source == MESHCORE_RS else API_ROOT + OMCASM_REPO + "/releases?per_page=20"


def catalog(device, source=MESHCORE_RS):
    if device["board"] not in BOARDS or device["role"] not in ROLES:
        raise ValueError("Плата не сообщила поддерживаемую модель или роль прошивки.")
    if source not in SOURCES:
        raise ValueError("Неизвестный источник прошивок.")
    return dict(parse(json.loads(fetch(releases_api(source))), device, source), source=source)


def asset_url(asset):
    name, board, role, tag = asset["name"], asset["board"], asset["role"], asset["tag"]
    source = asset.get("source", MESHCORE_RS)
    if source not in SOURCES:
        raise ValueError("Неизвестный источник прошивок.")
    prefix = f"{BOARDS.get(board, '')}-{ROLES.get(role, '')}"
    extension = Path(name).suffix.casefold()
    if extension == ".uf2":
        name_matches = board in UF2_BOARDS and name == prefix + ".uf2" or (
            source == OMCASM and name == omcasm_uf2_name(board, role))
    else:
        name_matches = name.startswith((prefix + "-", prefix + ".")) and (
            extension == ".mcfw" or extension == ".mcfd" and bool(build_number(DELTA_BASE, name)))
    raw = omcasm_bin_identity(name) if source == OMCASM and extension == ".bin" else None
    if raw:
        name_matches = (board,role)==(raw["board"],raw["role"]) and bool(
            re.fullmatch(r"sha256:[0-9a-f]{64}",asset.get("digest","")))
    canonical_repo = OMCASM_REPO if source == OMCASM else source
    suffix = f"/releases/download/{tag}/{name}"
    canonical_url = f"https://github.com/{canonical_repo}{suffix}"
    exact_urls = (canonical_url, f"https://github.com/{OMCASM}{suffix}") if source == OMCASM else (canonical_url,)
    if (board not in BOARDS or role not in ROLES and not raw or not name_matches or asset["format"] != extension or
            not RELEASE_TAG.fullmatch(tag) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,254}", name) or
            asset["url"] not in exact_urls):
        raise ValueError("Неверный файл или адрес выпуска.")
    # Compatibility metadata may still name the old repository; never fetch from it.
    return canonical_url


def validate_firmware(asset, data):
    extension = Path(asset["name"]).suffix.casefold()
    if extension == ".bin" and asset.get("source") == OMCASM:
        raw = omcasm_bin_identity(asset["name"])
        if not raw or (asset["board"],asset["role"])!=(raw["board"],raw["role"]) or not data:
            raise ValueError("Формат BIN не соответствует выпуску OMCASM.")
        if raw["kind"] == "esp-app":
            from usb_flash import inspect_app_bin
            if inspect_app_bin(data)[1] != OMCASM_ESP_CHIPS[raw["board"]]:
                raise ValueError("Чип BIN не соответствует выпуску OMCASM.")
        return
    if extension == ".uf2":
        allowed = OMCASM_UF2_BOARDS if asset.get("source")==OMCASM else UF2_BOARDS
        if asset["board"] not in allowed or not data or len(data) % 512:
            raise ValueError("Неверный формат UF2.")
        for offset in range(0, len(data), 512):
            if (struct.unpack_from("<II", data, offset) != (0x0A324655, 0x9E5D5157) or
                    struct.unpack_from("<I", data, offset + 508)[0] != 0x0AB16F30):
                raise ValueError("Повреждён блок UF2.")
        if asset.get("source") == OMCASM:
            from nrf_flash import validate_uf2
            validate_uf2(data)
        return
    if extension not in (".mcfw", ".mcfd") or len(data) < 54 or data[:5] != b"MCFW\x01" or data[52] > 31:
        raise ValueError("Неверный формат подписанной прошивки.")
    board, role, _, build, size = struct.unpack_from("<BBBII", data, 5)
    if (board, role, build) != (asset["board"], asset["role"], asset["build"]):
        raise ValueError("Сборка, модель платы или роль файла не соответствуют выпуску.")
    signature_count = 53 + data[52]
    if signature_count >= len(data) or not 0 < data[signature_count] <= 8:
        raise ValueError("Неверный конверт подписанной прошивки.")
    end = signature_count + 1 + 96 * data[signature_count]
    if extension == ".mcfd":
        if not size or len(data) < end + 38 or not int.from_bytes(data[end:end+4], "little"):
            raise ValueError("Неверная длина дельты MCFD.")
    elif not size or len(data) - end != size or hashlib.sha256(data[end:]).digest() != data[16:48]:
        raise ValueError("Размер или контрольная сумма образа не совпадает с манифестом.")


def download_data(asset, *, progress=None):
    url = asset_url(asset)
    if not 0 < asset["size"] <= MAX_SIZE:
        raise ValueError("Недопустимый размер файла выпуска.")
    data = fetch(url, progress=progress, size=asset["size"]) if progress else fetch(url)
    if len(data) != asset["size"]:
        raise ValueError("Файл загружен не полностью.")
    digest = asset["digest"]
    if digest and digest.lower() != "sha256:" + hashlib.sha256(data).hexdigest():
        raise ValueError("Контрольная сумма загрузки не совпадает.")
    validate_firmware(asset, data)
    return data


def download(asset, directory, *, progress=None):
    data = download_data(asset, progress=progress)
    directory = Path(directory).expanduser().resolve()
    if asset.get("source") == OMCASM:
        directory /= "omcasm"
    directory.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix="release-", dir=directory))
    path = folder / asset["name"]
    try:
        path.write_bytes(data)
    except OSError:
        path.unlink(missing_ok=True)
        folder.rmdir()
        raise
    return path
