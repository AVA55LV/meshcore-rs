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
        self.stub.change_baud.assert_called_once_with(921600)
        self.stub.flash_begin.assert_not_called()
        self.stub.erase_flash.assert_not_called()
        self.rom._port.close.assert_called_once()

    def test_retries_a_dropped_fast_read_with_a_fresh_archive(self):
        baud = 115200
        attempts = []
        reads = []
        def switch(speed):
            nonlocal baud
            baud = speed
            attempts.append(speed)
            if speed == 460800:
                raise IOError("fixture rejected rate")
        def open_rom(*args, **kwargs):
            nonlocal baud
            baud = 115200
            return self.rom
        def read(off, length):
            reads.append((baud, off))
            if baud == 921600:
                if off == 0:
                    return b"X" * length
                raise IOError("fixture serial drop")
            return self.image[off:off+length]
        self.detect.side_effect = open_rom
        self.stub.change_baud.side_effect = switch
        self.stub.read_flash.side_effect = read
        progress = Mock()
        result = eb.backup("source", self.file, self.label, progress=progress)
        self.assertEqual(attempts, [921600, 460800])
        self.assertIn((115200, 0), reads)
        self.assertEqual(result["sha256"], hashlib.sha256(self.image).hexdigest())
        with zipfile.ZipFile(self.file) as archive:
            self.assertEqual(archive.read("flash.bin"), self.image)
        self.assertEqual(self.detect.call_count, 3)
        self.assertEqual(self.rom._port.close.call_count, 3)
        self.assertEqual(list(self.file.parent.iterdir()), [self.file])
        self.stub.erase_flash.assert_not_called()
        self.stub.flash_begin.assert_not_called()

    def test_selective_fingerprint_reads_image_not_partition_tail(self):
        parts, base, length = self.selective_fixture()
        start, app_capacity = parts["ota_0"]
        meta = eb.backup("source", self.file, self.label, scope="key-only", role="repeater")
        self.assertEqual(meta["app_sha256"], hashlib.sha256(self.image[start:start+length]).hexdigest())
        reads = [call.args for call in self.stub.read_flash.call_args_list]
        active = [(off,n) for off,n in reads if start<=off<start+app_capacity]
        self.assertEqual(sum(n for _,n in active), length+36+8)
        self.assertTrue(all(off+n<=start+length for off,n in active))

    def test_selective_bad_bound_is_not_retried_or_published(self):
        parts, _, _ = self.selective_fixture()
        struct.pack_into("<I",self.image,parts["ota_0"][0]+28,0xfffffffc)
        with self.assertRaisesRegex(ValueError,"длина сегмента"):
            eb.backup("source",self.file,self.label,scope="key-only",role="repeater")
        self.detect.assert_called_once()
        self.assertFalse(self.file.exists())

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

    @staticmethod
    def journal(data, sequence=1):
        header = struct.pack("<4sIII", b"MCRS", sequence, len(data), zlib.crc32(data))
        return (header + data).ljust(eb.SECTOR, b"\xff")

    def selective_fixture(self, role="repeater"):
        parts, length = self.settings_fixture()
        raw = bytearray(self.image)
        start = parts["ota_0"][0]
        # Real ESP32-S3 header, two segments, alignment checksum and digest.
        head = bytearray(24)
        head[0], head[1], head[12], head[23] = 0xe9, 2, 9, 1
        one = bytes.fromhex("3254cdab") + bytes(60)
        two = bytes(16)
        body = head + struct.pack("<II", 0x3c000020, len(one)) + one
        body += struct.pack("<II", 0x3fc90000, len(two)) + two
        checksum = 0xef
        for value in one + two:
            checksum ^= value
        body += bytes(15-(len(body) % 16)) + bytes([checksum])
        body += hashlib.sha256(body).digest()
        length = len(body)
        raw[start:start+length] = body
        base, size = parts["meshcore" if role == "repeater" else "companion"]
        raw[base:base + size] = b"\xff" * size
        raw[base:base+eb.SECTOR] = self.journal(b"synthetic identity without actual key".ljust(96, b"K"), 6)
        raw[base+eb.SECTOR:base+2*eb.SECTOR] = self.journal(bytes(range(96)), 5)
        raw[base+2*eb.SECTOR:base+3*eb.SECTOR] = self.journal(b"name=Test configuration", 3)
        raw[base+4*eb.SECTOR:base+5*eb.SECTOR] = self.journal(b"", 2)
        self.image = raw
        return parts, base, length

    def test_selective_archives_exclude_other_areas_and_select_latest_record(self):
        parts, base, length = self.selective_fixture()
        key_file = self.file.with_name("key.mcobak")
        with patch("usb_flash.validate_esp_image", return_value=length):
            eb.backup("source", self.file, self.label, scope="settings-only", role="repeater")
            self.stub.read_flash.reset_mock()
            eb.backup("source", key_file, self.label, scope="key-only", role="repeater")
        settings, entries = eb.checked_selective(self.file)
        self.assertEqual(settings["format"], eb.SELECTIVE_FORMAT)
        self.assertEqual(entries, {1: b"name=Test configuration", 2: b""})
        self.assertEqual(eb.checked_selective(key_file)[1], {0: self.image[base+16:base+112]})
        for address, _ in (call.args for call in self.stub.read_flash.call_args_list):
            self.assertFalse(any(off <= address < off + size for off,size in
                                (parts["nvs"], parts["companion"])))

    def test_selective_restore_writes_only_inactive_blob_sectors(self):
        _, base, length = self.selective_fixture("companion")
        with patch("usb_flash.validate_esp_image", return_value=length):
            eb.backup("source", self.file, self.label, scope="settings-only", role="companion")
            old = bytes(self.image[base:base+2*eb.SECTOR])
            def write(stub, chip, address, path):
                sector = path.read_bytes()
                self.assertEqual(len(sector), eb.SECTOR)
                self.image[address:address+eb.SECTOR] = sector
            with patch("usb_flash.write_verified", side_effect=write) as writer:
                eb.restore("target", self.file, self.label, scope="settings-only", acknowledge_replacement=True)
            self.assertEqual([call.args[2] for call in writer.call_args_list],
                             [base+3*eb.SECTOR, base+5*eb.SECTOR])
            self.assertEqual(bytes(self.image[base:base+2*eb.SECTOR]), old)
            self.assertEqual(eb.latest_blob(self.stub, base, 1)[0], (4, b"name=Test configuration", 1))

    def test_selective_restore_refuses_wrong_scope_hash_and_exhausted_sequence_before_write(self):
        parts, base, length = self.selective_fixture()
        with patch("usb_flash.validate_esp_image", return_value=length), patch("usb_flash.write_verified") as write:
            eb.backup("source", self.file, self.label, scope="settings-only", role="repeater")
            with self.assertRaisesRegex(ValueError, "тип копии"):
                eb.restore("target", self.file, self.label, scope="key-only", acknowledge_replacement=True)
            self.image[parts["ota_0"][0]+80] ^= 0x11
            with self.assertRaisesRegex(ValueError, "та же активная сборка"):
                eb.restore("target", self.file, self.label, scope="settings-only", acknowledge_replacement=True)
            self.image[parts["ota_0"][0]+80] ^= 0x11
            self.image[base+4*eb.SECTOR:base+5*eb.SECTOR] = self.journal(b"", 0xffffffff)
            with self.assertRaisesRegex(ValueError, "Счётчик"):
                eb.restore("target", self.file, self.label, scope="settings-only", acknowledge_replacement=True)
            write.assert_not_called()

    def test_selective_malformed_record_never_exposes_unrelated_data(self):
        _, base, length = self.selective_fixture()
        self.image[base+2*eb.SECTOR+16] ^= 0x01
        with patch("usb_flash.validate_esp_image", return_value=length):
            with self.assertRaisesRegex(ValueError, "журнале ESP"):
                eb.backup("source", self.file, self.label, scope="settings-only", role="repeater")
        self.assertFalse(self.file.exists())
        for data in (struct.pack("<BH", 0, 96) + bytes(96), struct.pack("<BH", 1, 200) + b"x",
                     b"\x01\x01\x00x\x01\x01\x00y"):
            with self.subTest(data=data[:4]), self.assertRaises(ValueError):
                eb.decode_records(data, "settings-only", "repeater")


if __name__ == "__main__":
    unittest.main()
