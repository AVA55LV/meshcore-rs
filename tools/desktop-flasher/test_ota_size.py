import struct
import tempfile
import unittest
from pathlib import Path

from firmware_catalog import ota_file_fit


class OtaSizeTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.device = {"board": 2, "build": 215, "capacity": 224 * 1024}

    def release(self, size, delta=False, payload=None):
        envelope = bytearray(54)
        envelope[:5] = b"MCFW\x01"
        struct.pack_into("<I", envelope, 12, size)
        path = self.root / ("test.mcfd" if delta else "test.mcfw")
        base = bytes(36) if delta else b""
        path.write_bytes(envelope + base + bytes(size if payload is None else payload))
        return path

    def test_signed_envelope_does_not_count_towards_slot(self):
        capacity = self.device["capacity"]
        self.assertEqual(ota_file_fit(self.release(capacity), self.device), ("", ""))
        issue, _ = ota_file_fit(self.release(capacity + 1), self.device)
        self.assertIn(str(capacity + 1), issue)

    def test_raw_image_measures_whole_file(self):
        path = self.root / "test.bin"
        path.write_bytes(bytes(self.device["capacity"] + 1))
        self.assertIn("Образ больше слота", ota_file_fit(path, self.device)[0])

    def test_normal_delta_checks_reconstructed_size(self):
        self.assertIn("Образ больше слота", ota_file_fit(self.release(300 * 1024, True, 128), self.device)[0])

    def test_in_place_delta_uses_reported_slot_as_plan_space(self):
        self.device["board"] = 9
        self.assertEqual(ota_file_fit(self.release(300 * 1024, True, 128), self.device), ("", ""))
        issue, warning = ota_file_fit(self.release(300 * 1024, True, 240 * 1024), self.device)
        self.assertFalse(issue)
        self.assertIn("Размер плана записи", warning)
        self.assertIn(".mcfd", ota_file_fit(self.release(300 * 1024), self.device)[0])

    def test_truncated_full_image_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Неполный файл"):
            ota_file_fit(self.release(256, payload=255), self.device)
