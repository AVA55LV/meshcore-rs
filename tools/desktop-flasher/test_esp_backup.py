import csv
import hashlib
import struct
import zlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
import zipfile

import esp_backup as eb


class EspBackupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.file = Path(self.temp.name) / "esp.mcobak"
        self.image = b"private-identity-and-settings!".ljust(256 * 1024, b"\xff")
        self.rom = Mock(CHIP_NAME="ESP32-S3", secure_download_mode=False)
        self.rom.get_secure_boot_enabled.return_value = False
        self.rom.get_flash_encryption_enabled.return_value = False
        self.stub = self.rom.run_stub.return_value
        self.stub.read_flash.side_effect = lambda off, length: self.image[off:off+length]
        self.detect = self.enterContext(patch("esptool.detect_chip", return_value=self.rom))
        self.capacity = self.enterContext(patch("esptool.detect_flash_size", return_value="256KB"))
        self.label = "Heltec V4.3 OLED"

    def test_backup_copies_every_byte_and_no_flash_write(self):
        result = eb.backup("source", self.file, self.label)
        self.assertEqual(result["board"], self.label)
        self.assertEqual(result["sha256"], hashlib.sha256(self.image).hexdigest())
        with zipfile.ZipFile(self.file) as archive:
            self.assertEqual(archive.read("flash.bin"), self.image)
        self.assertEqual(self.stub.read_flash.call_count, 4)
        self.stub.flash_begin.assert_not_called()
        self.stub.erase_flash.assert_not_called()
        self.rom._port.close.assert_called_once()

    def test_protected_devices_do_not_enter_stub(self):
        for attr in ("secure_download_mode", "get_secure_boot_enabled", "get_flash_encryption_enabled"):
            with self.subTest(attr=attr):
                old = getattr(self.rom, attr)
                if isinstance(old, Mock):
                    old.return_value = True
                else:
                    setattr(self.rom, attr, True)
                with self.assertRaises(ValueError):
                    eb.backup("source", self.file, self.label)
                self.rom.run_stub.assert_not_called()
                self.assertFalse(self.file.exists())
                if isinstance(old, Mock):
                    old.return_value = False
                else:
                    setattr(self.rom, attr, old)
        self.assertEqual(list(self.file.parent.iterdir()), [])

    def test_incomplete_or_unknown_read_never_publishes(self):
        self.stub.read_flash.side_effect = IOError("fixture connection dropped")
        with self.assertRaises(IOError):
            eb.backup("source", self.file, self.label)
        self.assertEqual(list(self.file.parent.iterdir()), [])
        self.capacity.return_value = None
        with self.assertRaises(ValueError):
            eb.backup("source", self.file, self.label)
        self.assertEqual(list(self.file.parent.iterdir()), [])

    def test_no_overwrite_of_existing_archive(self):
        self.file.write_bytes(b"existing")
        with self.assertRaises(FileExistsError):
            eb.backup("source", self.file, self.label)
        self.assertEqual(self.file.read_bytes(), b"existing")
        self.detect.assert_not_called()

    def test_transfer_between_two_different_ports_of_same_model(self):
        eb.backup("source", self.file, self.label)
        self.detect.reset_mock()
        with patch("usb_flash.write_verified") as write:
            write.side_effect = lambda stub, chip, offset, p, **kw: self.assertEqual(
                (stub, chip, offset, p.read_bytes()), (self.stub, "ESP32-S3", 0, self.image))
            result = eb.restore("destination", self.file, self.label, acknowledge_replacement=True)
            self.detect.assert_called_once_with("destination", connect_attempts=3)
            write.assert_called_once()
            self.assertEqual(result["board"], self.label)

    def test_restore_refuses_no_confirmation_other_model_chip_or_size(self):
        eb.backup("source", self.file, self.label)
        with patch("usb_flash.write_verified") as write:
            with self.assertRaises(ValueError):
                eb.restore("destination", self.file, self.label)
            self.detect.reset_mock()
            with self.assertRaises(ValueError):
                eb.restore("destination", self.file, "Heltec V3", acknowledge_replacement=True)
            self.detect.assert_not_called()
            self.rom.CHIP_NAME = "ESP32-C6"
            with self.assertRaises(ValueError):
                eb.restore("destination", self.file, self.label, acknowledge_replacement=True)
            self.rom.CHIP_NAME = "ESP32-S3"
            self.capacity.return_value = "1MB"
            with self.assertRaises(ValueError):
                eb.restore("destination", self.file, self.label, acknowledge_replacement=True)
            write.assert_not_called()

    def test_restore_refuses_archive_with_bad_hash_before_connecting(self):
        eb.backup("source", self.file, self.label)
        with zipfile.ZipFile(self.file) as archive:
            raw = archive.read("manifest.json")
        with zipfile.ZipFile(self.file, "w") as archive:
            archive.writestr("manifest.json", raw)
            archive.writestr("flash.bin", b"\xcc" * len(self.image))
        self.detect.reset_mock()
        with patch("usb_flash.write_verified") as write, self.assertRaises(ValueError):
            eb.restore("destination", self.file, self.label, acknowledge_replacement=True)
        self.detect.assert_not_called()
        write.assert_not_called()

    def settings_fixture(self):
        image = bytearray(b"\xff" * (4 * 1024 * 1024))
        table = bytearray()
        parts = {}
        for row in csv.reader(Path(__file__).with_name("t3s3.csv").read_text().splitlines()):
            if not row or row[0].startswith("#"):
                continue
            n, kind, sub, address, size = (v.strip() for v in row[:5])
            address, size = int(address, 0), int(size, 0)
            parts[n] = (address, size)
            table += struct.pack("<HBBII16sI", 0x50AA, {"app": 0, "data": 1}[kind],
                                 {"ota_0": 16, "ota_1": 17, "ota": 0, "nvs": 2, "undefined": 6}[sub],
                                 address, size, n.encode(), 0)
            if n in eb.SETTINGS_NAMES:
                image[address:address+size] = (n.encode()*size)[:size]
        table += b"\xeb\xeb" + b"\xff"*14 + hashlib.md5(table).digest()
        image[0x8000:0x9000] = table.ljust(4096, b"\xff")
        seq = struct.pack("<I", 1)
        ota = parts["otadata"][0]
        image[ota:ota+32] = seq + b"\xff"*20 + struct.pack("<II", 2, zlib.crc32(seq, 0xffffffff))
        app = b"same-app-on-both-boards" * 10
        start = parts["ota_0"][0]
        image[start:start+len(app)] = app
        self.image = bytes(image)
        self.capacity.return_value = "4MB"
        self.stub.flash_md5sum.return_value = hashlib.md5(app).hexdigest()
        return parts, len(app)

    def test_settings_only_writes_settings_and_never_touches_boot_flags_or_apps(self):
        parts, length = self.settings_fixture()
        eb.backup("source", self.file, self.label)
        writes = []
        def note(stub, chip, offset, p, **kwargs):
            writes.append((offset, p.read_bytes()))
        with patch("usb_flash.write_verified", side_effect=note), patch("usb_flash.validate_esp_image", return_value=length):
            eb.restore("destination", self.file, self.label, scope="settings", acknowledge_replacement=True)
        self.assertEqual(writes, [(off, self.image[off:off+n]) for off,n in
                                   (parts[name] for name in eb.SETTINGS_NAMES)])
        self.stub.flash_md5sum.assert_called_once_with(parts["ota_0"][0], length)

    def test_settings_rejects_different_active_firmware_and_foreign_map(self):
        _, length = self.settings_fixture()
        eb.backup("source", self.file, self.label)
        self.stub.flash_md5sum.return_value = "0"*32
        with patch("usb_flash.write_verified") as write, patch("usb_flash.validate_esp_image", return_value=length):
            with self.assertRaisesRegex(ValueError, "той же активной прошивки"):
                eb.restore("destination", self.file, self.label, scope="settings", acknowledge_replacement=True)
            self.stub.read_flash.side_effect = lambda off, n: b"\0"*n
            with self.assertRaisesRegex(ValueError, "одинаковой известной разметкой"):
                eb.restore("destination", self.file, self.label, scope="settings", acknowledge_replacement=True)
            write.assert_not_called()


if __name__ == "__main__":
    unittest.main()
