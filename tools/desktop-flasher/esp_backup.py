"""Local ESP flash snapshots and selective MeshCore RS key/settings archives."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import struct
import zlib
import tempfile
import zipfile

CHUNK = 64 * 1024
MAX_CAPACITY = 256 * 1024 * 1024
FORMAT = "meshcore-esp-backup-1"
MEMBER = "flash.bin"
# All device discovery/security checks still happen at the ROM default.
BACKUP_BAUDS = (921600, 460800, 115200)


class FastReadLinkError(OSError):
    """Retry a read-only backup from scratch, never a restore or a disk error."""


def transport_errors():
    from esptool.util import FatalError
    from serial import SerialException
    return FatalError, SerialException, OSError


class BackupReader:
    def __init__(self, stub):
        self.stub = stub

    def read_flash(self, address, length):
        try:
            data = self.stub.read_flash(address, length)
        except transport_errors() as exc:
            raise FastReadLinkError("Ошибка связи при быстром чтении ESP.") from exc
        if len(data) != length:
            raise FastReadLinkError("Неполный ответ при быстром чтении ESP.")
        return data


def run_backup_attempt(operation, progress):
    for index, baud in enumerate(BACKUP_BAUDS):
        try:
            return operation(baud)
        except FastReadLinkError:
            if index == len(BACKUP_BAUDS) - 1:
                raise
            print(f"Связь на {baud} бод нестабильна. Повтор с начала на {BACKUP_BAUDS[index + 1]} бод.",
                  flush=True)
            if progress:
                progress(0, 100)
    raise AssertionError("Empty backup speed list")


def capacity_ok(size):
    return type(size) is int and 256 * 1024 <= size <= MAX_CAPACITY and not size & (size - 1)


def model_label(value):
    value = " ".join(value.split())
    if not 3 <= len(value) <= 100 or any(ord(c) < 32 for c in value):
        raise ValueError("Укажите модель и ревизию платы по маркировке.")
    return value


def assert_reader_allowed(rom):
    if rom.secure_download_mode or rom.get_secure_boot_enabled():
        raise ValueError("Защита ESP включена. Операция не начата.")
    if rom.CHIP_NAME != "ESP8266" and rom.get_flash_encryption_enabled():
        raise ValueError("Флеш-память шифруется аппаратно. Операция не начата.")


@contextmanager
def session(port, expected_chip=None, expected_size=None, *, read_baud=115200):
    import esptool
    from esptool.util import flash_size_bytes
    rom = esptool.detect_chip(port, connect_attempts=3)
    reset = True
    try:
        assert_reader_allowed(rom)
        if expected_chip is not None and rom.CHIP_NAME != expected_chip:
            raise ValueError("Чип выбранной платы не совпадает с чипом исходной платы.")
        stub = rom.run_stub()  # Standard esptool stub runs in RAM.
        detected = esptool.detect_flash_size(stub)
        size = flash_size_bytes(detected) if detected else None
        if not capacity_ok(size):
            raise ValueError("Не удалось надёжно определить полный размер флеш-памяти.")
        if expected_size is not None and size != expected_size:
            raise ValueError("Объём флеш-памяти не совпадает. Запись не начата.")
        stub.flash_set_parameters(size)  # Size parameters in RAM.
        if expected_chip is None and read_baud != 115200:
            try:
                stub.change_baud(read_baud)
            except transport_errors() as exc:
                raise FastReadLinkError("Не удалось переключить скорость USB-загрузчика.") from exc
            print(f"Чтение флеш-памяти ESP: {read_baud} бод.", flush=True)
            reader = BackupReader(stub)
        else:
            reader = stub
        # Never change speed or retry a restore; it may already have written data.
        reset = expected_chip is None
        yield reader, rom.CHIP_NAME, size
        reset = True
    finally:
        if reset:
            try:
                rom.hard_reset()
            except Exception:
                pass  # The backup/verification result does not promise a successful boot.
        rom._port.close()


def validate_manifest(archive):
    members = {e.filename: e for e in archive.infolist()}
    if len(archive.infolist()) != 2 or set(members) != {"manifest.json", MEMBER}:
        raise ValueError("Архив не похож на полную копию MeshCore OTA.")
    meta_info = members["manifest.json"]
    if not 2 <= meta_info.file_size <= 4096 or any(e.flag_bits & 1 for e in members.values()):
        raise ValueError("Некорректное описание резервной копии.")
    m = json.loads(archive.read("manifest.json").decode("utf-8"))
    item = members[MEMBER]
    if (not isinstance(m, dict) or m.get("format") != FORMAT or not capacity_ok(m.get("size"))
            or m.get("scope") != "default-spi-flash"
            or not re.fullmatch(r"ESP[0-9A-Za-z-]{2,30}", m.get("chip", ""))
            or not re.fullmatch(r"[a-f0-9]{64}", m.get("sha256", ""))
            or not isinstance(m.get("board"), str) or model_label(m["board"]) != m["board"]
            or item.file_size != m["size"] or item.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
            or not 0 < item.compress_size <= MAX_CAPACITY + CHUNK):
        raise ValueError("Некорректные данные о плате или содержимом флеш-памяти.")
    return m


def verified_image(path, output=None):
    """Check CRC/size/SHA-256; optional stream into a private staging file for restore."""
    with zipfile.ZipFile(path, "r") as archive:
        manifest = validate_manifest(archive)
        digest = hashlib.sha256()
        size = 0
        with archive.open(MEMBER) as source:
            while True:
                block = source.read(CHUNK)
                if not block:
                    break
                size += len(block)
                digest.update(block)
                if output is not None:
                    output.write(block)
        if size != manifest["size"] or digest.hexdigest() != manifest["sha256"]:
            raise ValueError("Резервная копия повреждена: SHA-256 не совпадает.")
        return manifest


def backup(port, destination, board, *, scope="full", role=None, progress=None):
    board = model_label(board)
    destination = Path(destination)
    if destination.suffix.lower() != ".mcobak":
        raise ValueError("Используйте расширение .mcobak.")
    if os.path.lexists(destination):
        raise FileExistsError("Файл уже существует. Выберите новое имя.")
    if scope in SELECTIVE_SCOPES:
        return run_backup_attempt(
            lambda baud: save_selective(port, destination, board, scope, role, progress, read_baud=baud),
            progress)
    if scope != "full":
        raise ValueError("Неизвестный режим копирования.")
    return run_backup_attempt(lambda baud: backup_full(port, destination, board, progress, baud), progress)


def backup_full(port, destination, board, progress, read_baud):
    fd, filename = tempfile.mkstemp(prefix=".meshcore-ota-", suffix=".partial", dir=destination.parent)
    partial = Path(filename)
    try:
        with os.fdopen(fd, "w+b") as output:
            with session(port, read_baud=read_baud) as (stub, chip, size), zipfile.ZipFile(output, "w", allowZip64=False) as archive:
                digest = hashlib.sha256()
                with archive.open(MEMBER, "w") as member:
                    for offset in range(0, size, CHUNK):
                        length = min(CHUNK, size - offset)
                        block = stub.read_flash(offset, length)
                        if len(block) != length:
                            raise ValueError("Не удалось полностью считать флеш-память.")
                        digest.update(block)
                        member.write(block)
                        if progress:
                            progress(offset + length, size)
                manifest = {"format": FORMAT, "chip": chip, "board": board, "size": size,
                            "scope": "default-spi-flash", "sha256": digest.hexdigest(),
                            "created_utc": datetime.now(timezone.utc).isoformat()}
                archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False).encode("utf-8"))
            output.flush()
            os.fsync(output.fileno())
        checked = verified_image(partial)
        if os.name == "nt":
            os.rename(partial, destination)
        else:
            os.link(partial, destination)  # No overwrite; data is visible only after verification.
        return checked
    finally:
        partial.unlink(missing_ok=True)


SETTINGS_NAMES = ("nvs", "meshcore", "companion")


def exact_read(stream, address, size):
    stream.seek(address)
    data = stream.read(size)
    if len(data) != size:
        raise ValueError("Раздел не помещается в проверенный образ.")
    return data


def settings_plan(source, stub, chip, capacity):
    """Match the shipped MeshCore-RS map, and prove the same active firmware."""
    from usb_flash import CHIPS, PARTITION_TABLE, SECTOR_SIZE, layout, manual_slot, validate_esp_image

    error = "Ключ и настройки переносятся только между платами с одинаковой известной разметкой MeshCore RS."
    table = exact_read(source, PARTITION_TABLE, SECTOR_SIZE)
    if table != stub.read_flash(PARTITION_TABLE, SECTOR_SIZE):
        raise ValueError(error)
    parts = None
    for board, (compatible, identifier) in CHIPS.items():
        if compatible == chip:
            try:
                parts = layout(table, board)
                break
            except ValueError:
                continue
    if not parts or not all(n in parts for n in (*SETTINGS_NAMES, "otadata", "ota_0", "ota_1")):
        raise ValueError(error)
    end = PARTITION_TABLE + SECTOR_SIZE
    for _, _, address, length in sorted(parts.values(), key=lambda part: part[2]):
        if not (address >= end and address % SECTOR_SIZE == 0 and length > 0
                and length % SECTOR_SIZE == 0 and address + length <= capacity):
            raise ValueError(error)
        end = address + length
    _, _, ota_addr, ota_len = parts["otadata"]
    if ota_len != 2 * SECTOR_SIZE:
        raise ValueError(error)
    old_slot, _, _ = manual_slot(exact_read(source, ota_addr, ota_len))
    new_slot, _, _ = manual_slot(stub.read_flash(ota_addr, ota_len))
    _, _, old_addr, old_size = parts[f"ota_{old_slot}"]
    _, _, new_addr, new_size = parts[f"ota_{new_slot}"]
    old_img = exact_read(source, old_addr, old_size)
    # Compare only the actual validated image, not unused bytes at the end of the app slot.
    image_size = validate_esp_image(old_img, chip, identifier)
    if not 36 < image_size <= min(old_size, new_size):
        raise ValueError("Активный образ прошивки из копии не подтверждён.")
    expected = hashlib.md5(old_img[:image_size]).hexdigest()
    if stub.flash_md5sum(new_addr, image_size).lower() != expected:
        raise ValueError("Ключ и настройки требуют той же активной прошивки, что и у исходной платы.")
    return [(name, parts[name][2], parts[name][3]) for name in SETTINGS_NAMES]


SELECTIVE_FORMAT = "meshcore-esp-backup-2"
RECORD_MEMBER = "records.bin"
SELECTIVE_FIELDS = {"repeater": (1, 2, 5, 8), "companion": (1, 2)}
SELECTIVE_SCOPES = ("key-only", "settings-only")
SECTOR = 4096
MAX_RECORD_BYTES = len(SELECTIVE_FIELDS["repeater"]) * (SECTOR - 16 + 3)


def decode_records(raw, scope, role):
    expected = (0,) if scope == "key-only" else SELECTIVE_FIELDS[role]
    result = {}
    offset = 0
    while offset < len(raw):
        if len(raw) - offset < 3:
            raise ValueError("Повреждён заголовок записи в копии.")
        field, length = struct.unpack_from("<BH", raw, offset)
        offset += 3
        if (field not in expected or (result and field <= max(result)) or length > SECTOR - 16
                or offset + length > len(raw) or (field == 0 and length != 96)
                or (field == 1 and not length)):
            raise ValueError("Копия содержит повреждённые или лишние записи.")
        result[field] = raw[offset:offset + length]
        offset += length
    if expected[0] not in result:
        raise ValueError("В копии нет обязательной записи для выбранного режима.")
    return result


def checked_selective(path):
    with zipfile.ZipFile(path, "r") as archive:
        members = {e.filename: e for e in archive.infolist()}
        if (len(archive.infolist()) != 2 or set(members) != {"manifest.json", RECORD_MEMBER}
                or not 2 <= members["manifest.json"].file_size <= 4096
                or not 3 <= members[RECORD_MEMBER].file_size <= MAX_RECORD_BYTES
                or any(e.flag_bits & 1 or e.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                       for e in members.values())):
            raise ValueError("Ожидается отдельная копия ключа или настроек ESP.")
        meta = json.loads(archive.read("manifest.json").decode("utf-8"))
        raw = archive.read(RECORD_MEMBER)
    if (not isinstance(meta, dict) or meta.get("format") != SELECTIVE_FORMAT
            or meta.get("scope") not in SELECTIVE_SCOPES or not isinstance(meta.get("role"), str)
            or meta["role"] not in SELECTIVE_FIELDS or not capacity_ok(meta.get("size"))
            or meta.get("chip") not in ("ESP32-S3", "ESP32-C6")
            or not isinstance(meta.get("board"), str) or model_label(meta["board"]) != meta["board"]
            or not all(isinstance(meta.get(k), str) and re.fullmatch(r"[a-f0-9]{64}", meta[k])
                       for k in ("sha256", "table_sha256", "app_sha256"))
            or hashlib.sha256(raw).hexdigest() != meta["sha256"]):
        raise ValueError("Отдельная копия повреждена или её формат не поддерживается.")
    return meta, decode_records(raw, meta["scope"], meta["role"])


def read_exact_flash(stub, address, length):
    data = stub.read_flash(address, length)
    if len(data) != length:
        raise ValueError("Не удалось полностью считать данные ESP.")
    return data


def selective_layout(stub, chip, capacity, role, progress):
    from usb_flash import CHIPS, PARTITION_TABLE, ESP_APP_DESCRIPTOR, layout, manual_slot, validate_esp_image
    table = read_exact_flash(stub, PARTITION_TABLE, SECTOR)
    parts = None
    for board, (compatible, identifier) in CHIPS.items():
        if compatible == chip:
            try:
                parts = layout(table, board)
                break
            except ValueError:
                continue
    if not parts:
        raise ValueError("Разметка не совпадает с поддерживаемой MeshCore RS.")
    end = PARTITION_TABLE + SECTOR
    for _, _, address, length in sorted(parts.values(), key=lambda part: part[2]):
        if not (address >= end and address % SECTOR == 0 and length > 0
                and length % SECTOR == 0 and address + length <= capacity):
            raise ValueError("Разделы пересекаются или выходят за границы флеш-памяти.")
        end = address + length
    _, _, ota_addr, ota_len = parts["otadata"]
    if ota_len != 2 * SECTOR:
        raise ValueError("Разметка активного слота не совпадает с MeshCore RS.")
    slot = manual_slot(read_exact_flash(stub, ota_addr, ota_len))[0]
    _, _, app_addr, app_len = parts[f"ota_{slot}"]
    header = read_exact_flash(stub, app_addr, 36)
    if (header[0] != 0xe9 or not 1 <= header[1] <= 16
            or int.from_bytes(header[12:14], "little") != identifier
            or header[32:36] != ESP_APP_DESCRIPTOR or header[23] != 1):
        raise ValueError("Активная прошивка ESP не подтверждена.")
    # Walk only segment headers to bound the actual image. Read it again as
    # one exact byte range and retain existing image checksum and SHA checks.
    cursor = 24
    for index in range(header[1]):
        if cursor + 8 > app_len:
            raise ValueError("Сегмент выходит за границы активного раздела.")
        segment = header[24:32] if index == 0 else read_exact_flash(stub, app_addr + cursor, 8)
        length = struct.unpack_from("<I", segment, 4)[0]
        if (index == 0 and length < 4) or length % 4 or length > app_len - cursor - 8:
            raise ValueError("Некорректная длина сегмента активной прошивки.")
        cursor += 8 + length
    # esp image checksum is the last byte of the next 16-byte block,
    # followed by its appended SHA-256 digest.
    image_len = (cursor | 15) + 1 + 32
    if not 36 < image_len <= app_len:
        raise ValueError("Активная прошивка ESP повреждена.")
    image = bytearray()
    for off in range(0, image_len, CHUNK):
        image += read_exact_flash(stub, app_addr + off, min(CHUNK, image_len - off))
        if progress:
            progress(len(image), image_len)
    if (bytes(image[:36]) != header or validate_esp_image(image, chip, identifier) != image_len):
        raise ValueError("Активная прошивка ESP повреждена.")
    base, size = parts["meshcore" if role == "repeater" else "companion"][2:]
    if 4 * SECTOR > size:
        raise ValueError("Раздел настроек выбранной роли слишком мал.")
    return base, size // (2 * SECTOR), hashlib.sha256(table).hexdigest(), hashlib.sha256(memoryview(image)[:image_len]).hexdigest()


def latest_blob(stub, base, field):
    address = base + field * 2 * SECTOR
    candidates = []
    nonempty = False
    for index in range(2):
        data = read_exact_flash(stub, address + index * SECTOR, SECTOR)
        magic, seq, length, crc = struct.unpack_from("<4sIII", data)
        nonempty |= data != b"\xff" * SECTOR
        if magic != b"MCRS" or length > SECTOR - 16:
            continue
        payload = data[16:16 + length]
        if zlib.crc32(payload) == crc:
            candidates.append((seq, payload, index))
    if not candidates:
        if nonempty:
            raise ValueError("Запись в журнале ESP повреждена или её формат не поддерживается.")
        return None, address
    current = max(candidates, key=lambda record: record[0])
    return current, address + (1 - current[2]) * SECTOR



def require_role_identity(stub, base):
    current, _ = latest_blob(stub, base, 0)
    if current is None or len(current[1]) != 96:
        raise ValueError("Не найдена подтверждённая запись ключа выбранной роли. Проверьте роль ноды.")
    return current[1]


def save_selective(port, destination, board, scope, role, progress, *, read_baud=115200):
    if role not in SELECTIVE_FIELDS:
        raise ValueError("Для отдельной копии выберите роль ноды.")
    with session(port, read_baud=read_baud) as (stub, chip, capacity):
        base, pairs, table_hash, app_hash = selective_layout(stub, chip, capacity, role, progress)
        identity = require_role_identity(stub, base)
        records = {0: identity} if scope == "key-only" else {}
        if scope == "settings-only":
            for field in SELECTIVE_FIELDS[role]:
                if field >= pairs:
                    continue
                current, _ = latest_blob(stub, base, field)
                if current is not None:
                    records[field] = current[1]
        raw = b"".join(struct.pack("<BH", field, len(body)) + body for field, body in records.items())
        decode_records(raw, scope, role)
    meta = {"format": SELECTIVE_FORMAT, "scope": scope, "role": role, "chip": chip, "board": board,
            "size": capacity, "sha256": hashlib.sha256(raw).hexdigest(), "table_sha256": table_hash,
            "app_sha256": app_hash, "created_utc": datetime.now(timezone.utc).isoformat()}
    fd, filename = tempfile.mkstemp(prefix=".meshcore-ota-", suffix=".partial", dir=destination.parent)
    partial = Path(filename)
    try:
        with os.fdopen(fd, "w+b") as output:
            with zipfile.ZipFile(output, "w", allowZip64=False) as archive:
                archive.writestr(RECORD_MEMBER, raw)
                archive.writestr("manifest.json", json.dumps(meta, ensure_ascii=False).encode("utf-8"))
            output.flush()
            os.fsync(output.fileno())
        checked_selective(partial)
        if os.name == "nt":
            os.rename(partial, destination)
        else:
            os.link(partial, destination)
        return meta
    finally:
        partial.unlink(missing_ok=True)


def restore_selective(port, path, board, scope, role, progress):
    from usb_flash import write_verified
    meta, records = checked_selective(path)
    if meta["board"].casefold() != board.casefold() or meta["scope"] != scope:
        raise ValueError("Модель/ревизия или тип копии не совпадают.")
    if role is not None and meta["role"] != role:
        raise ValueError("Роль в копии не совпадает с определённой ролью ноды.")
    with session(port, meta["chip"], meta["size"]) as (stub, chip, capacity):
        base, pairs, table_hash, app_hash = selective_layout(stub, chip, capacity, meta["role"], progress)
        if table_hash != meta["table_sha256"] or app_hash != meta["app_sha256"]:
            raise ValueError("Нужны та же разметка и та же активная сборка. Запись не начата.")
        require_role_identity(stub, base)
        with tempfile.TemporaryDirectory(prefix="meshcore-esp-records-") as directory:
            plan = []
            for field, data in records.items():
                if field >= pairs:
                    raise ValueError("Запись не помещается в поддерживаемую разметку.")
                current, address = latest_blob(stub, base, field)
                sequence = current[0] if current is not None else 0
                if sequence == 0xffffffff:
                    raise ValueError("Счётчик записей исчерпан. Запись не начата.")
                sector = struct.pack("<4sIII", b"MCRS", sequence + 1, len(data), zlib.crc32(data)) + data
                stage = Path(directory) / str(field)
                stage.write_bytes(sector.ljust(SECTOR, b"\xff"))
                plan.append((address, stage))
            for index, (address, stage) in enumerate(plan, 1):
                write_verified(stub, chip, address, stage)
                if progress:
                    progress(index, len(plan))
    return meta


def restore(port, source, target_board, *, acknowledge_replacement=False, scope="full", role=None, progress=None):
    from usb_flash import write_verified
    if scope not in ("full", "settings", *SELECTIVE_SCOPES):
        raise ValueError("Неизвестный режим восстановления.")
    if not acknowledge_replacement:
        raise ValueError("Восстановление требует отдельного подтверждения записи на USB-плату.")
    target_board = model_label(target_board)
    if scope in SELECTIVE_SCOPES:
        return restore_selective(port, source, target_board, scope, role, progress)
    with tempfile.TemporaryDirectory(prefix="meshcore-esp-restore-") as directory:
        root = Path(directory)
        image = root / MEMBER
        with image.open("xb") as staged:
            manifest = verified_image(source, staged)
        if target_board.casefold() != manifest["board"].casefold():
            raise ValueError("Модель/ревизия не совпадает. Копия предназначена для " + manifest["board"])
        # The recorded label is manually verified; the chip and size are detected again.
        with session(port, manifest["chip"], manifest["size"]) as (stub, chip, capacity):
            if scope == "full":
                write_verified(stub, chip, 0, image, progress=progress)
            else:
                with image.open("rb") as raw:
                    selections = settings_plan(raw, stub, chip, capacity)
                    # Stage and check all ranges before the first write.
                    staged_parts = []
                    for name, address, length in selections:
                        p = root / (name + ".bin")
                        p.write_bytes(exact_read(raw, address, length))
                        staged_parts.append((p, address, length))
                done = 0
                total = sum(length for _, _, length in staged_parts)
                for p, address, length in staged_parts:
                    write_verified(stub, chip, address, p)
                    done += length
                    if progress:
                        progress(done, total)
                print("Перенесены разделы nvs, meshcore, companion; прошивка и выбор загрузочного слота не менялись.")
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("save", "check", "restore"))
    parser.add_argument("file", type=Path)
    parser.add_argument("--port")
    parser.add_argument("--board")
    parser.add_argument("--confirm-replace-flash", action="store_true")
    parser.add_argument("--scope", choices=("settings", "full", *SELECTIVE_SCOPES))
    parser.add_argument("--role", choices=tuple(SELECTIVE_FIELDS))
    args = parser.parse_args()
    if args.action != "check" and not (args.port and args.board):
        parser.error("--port and --board are required for save and restore")
    try:
        from meshcore_ota import cli_progress
        if args.action == "save":
            meta = backup(args.port, args.file, args.board, scope=args.scope or "full", role=args.role, progress=cli_progress())
        elif args.action == "restore":
            meta = restore(args.port, args.file, args.board,
                           acknowledge_replacement=args.confirm_replace_flash, scope=args.scope or "settings", role=args.role, progress=cli_progress())
        else:
            meta = (checked_selective(args.file)[0] if args.scope in SELECTIVE_SCOPES
                    else verified_image(args.file))
            if args.scope in SELECTIVE_SCOPES and meta["scope"] != args.scope:
                raise ValueError("Тип копии не совпадает.")
        print(f"{meta['board']} · {meta['chip']} · {meta['size']} байт · SHA-256 {meta['sha256']}")
        return 0
    except Exception as exc:
        print(f"Операция не подтверждена: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
