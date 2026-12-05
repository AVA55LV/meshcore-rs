"""Portable full ESP SPI flash snapshots (no password, no device-ID binding)."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import zipfile

CHUNK = 64 * 1024
MAX_CAPACITY = 256 * 1024 * 1024
FORMAT = "meshcore-esp-backup-1"
MEMBER = "flash.bin"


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
def session(port, expected_chip=None, expected_size=None):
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
        # If a restore fails after validation, leave the target ready for manual recovery.
        reset = expected_chip is None
        yield stub, rom.CHIP_NAME, size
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


def backup(port, destination, board, *, progress=None):
    board = model_label(board)
    destination = Path(destination)
    if destination.suffix.lower() != ".mcobak":
        raise ValueError("Используйте расширение .mcobak.")
    if os.path.lexists(destination):
        raise FileExistsError("Файл уже существует. Выберите новое имя.")
    fd, filename = tempfile.mkstemp(prefix=".meshcore-ota-", suffix=".partial", dir=destination.parent)
    partial = Path(filename)
    try:
        with os.fdopen(fd, "w+b") as output:
            with session(port) as (stub, chip, size), zipfile.ZipFile(output, "w", allowZip64=False) as archive:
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


def restore(port, source, target_board, *, acknowledge_replacement=False, scope="full", progress=None):
    from usb_flash import write_verified
    if scope not in ("full", "settings"):
        raise ValueError("Неизвестный режим восстановления.")
    if not acknowledge_replacement:
        raise ValueError("Восстановление требует отдельного подтверждения записи на USB-плату.")
    target_board = model_label(target_board)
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
    parser.add_argument("--scope", choices=("settings", "full"), default="settings")
    args = parser.parse_args()
    if args.action != "check" and not (args.port and args.board):
        parser.error("--port and --board are required for save and restore")
    try:
        from meshcore_ota import cli_progress
        if args.action == "save":
            meta = backup(args.port, args.file, args.board, progress=cli_progress())
        elif args.action == "restore":
            meta = restore(args.port, args.file, args.board,
                           acknowledge_replacement=args.confirm_replace_flash, scope=args.scope, progress=cli_progress())
        else:
            meta = verified_image(args.file)
        print(f"{meta['board']} · {meta['chip']} · {meta['size']} байт · SHA-256 {meta['sha256']}")
        return 0
    except Exception as exc:
        print(f"Операция не подтверждена: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
