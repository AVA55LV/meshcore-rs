"""SmartUI ROM route. Synthetic bytes, no actual device or serial port."""
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import usb_flash as usb


class SmartUiTest(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.path = Path(tmp) / usb.SMARTUI_V43_APP
        self.image = b"\xe9" + bytes(11) + b"\x09\x00" + bytes(18) + usb.ESP_APP_DESCRIPTOR + bytes(128)
        self.path.write_bytes(self.image)
        self.args = SimpleNamespace(port="fixture", image=self.path, check=False, new_node=False)
        self.table, self.boot, self.meta = b"T"*4096, b"B"*0x8000, b"O"*8192
        self.parts = {"app0": (0, 16, usb.APP_ADDRESS, 0x640000), "otadata": (1, 0, 0xe000, 8192)}
        self.connected = 0
        self.stub = Mock()
        self.blocks = {(0x8000,4096):self.table, (0,0x8000):self.boot, (0xe000,8192):self.meta,
                       (0x10000,36):self.image[:36]}
        self.stub.read_flash.side_effect = lambda a,n: self.blocks[a,n]
        @contextmanager
        def connection(port, chip):
            self.connected += 1
            self.assertEqual((port,chip), ("fixture","ESP32-S3"))
            yield self.stub
        for name,value in (("APP",self.image),("TABLE",self.table),("BOOT",self.boot),("INIT",self.meta)):
            self.enterContext(patch.object(usb,f"SMARTUI_V43_{name}_SHA",sha256(value).hexdigest()))
        self.enterContext(patch.object(usb,"connect_stub",side_effect=connection))
        self.enterContext(patch.object(usb.esptool,"detect_flash_size",return_value="16MB"))
        self.enterContext(patch.object(usb,"partition_entries",return_value=self.parts))
        self.enterContext(patch.object(usb,"validate_esp_image",return_value=len(self.image)))
        self.write = self.enterContext(patch.object(usb,"write_verified"))
        self.slot_write = self.enterContext(patch.object(usb,"select_boot_slot"))
        self.live = self.enterContext(patch.object(usb,"identify"))

    def test_selects_esp_route_and_writes_only_app(self):
        def check(stub, chip, offset, path, **kwargs):
            self.assertEqual((stub,chip,offset,path.read_bytes()),
                             (self.stub,"ESP32-S3",0x10000,self.image))
        self.write.side_effect = check
        usb.install(self.args)
        self.write.assert_called_once()
        self.slot_write.assert_not_called()
        self.stub.erase_flash.assert_not_called()
        self.live.assert_not_called()

    def test_check_does_not_write(self):
        self.args.check = True
        usb.install(self.args)
        self.write.assert_not_called()

    def test_rejects_mismatched_partition_before_write(self):
        self.blocks[0x8000,4096] = b"R"*4096
        with self.assertRaisesRegex(ValueError, "Разметка"):
            usb.install(self.args)
        self.write.assert_not_called()
        self.assertEqual(self.stub.read_flash.call_count,1)
        self.live.assert_not_called()

    def test_rejects_other_boot_loader_or_active_slot(self):
        self.blocks[0,0x8000] = b"R"*0x8000
        with self.assertRaisesRegex(ValueError, "Загрузчик"):
            usb.install(self.args)
        self.blocks[0,0x8000] = self.boot
        self.blocks[0xe000,8192] = b"R"*8192
        with patch.object(usb,"manual_slot",return_value=(1,0,2)), self.assertRaisesRegex(ValueError,"другой раздел"):
            usb.install(self.args)
        self.write.assert_not_called()

    def test_app_only_cannot_erase_or_use_untrusted_bytes(self):
        self.args.new_node = True
        with self.assertRaisesRegex(ValueError, "merged"):
            usb.install(self.args)
        self.args.new_node = False
        self.path.write_bytes(b"not the verified file")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            usb.install(self.args)
        self.assertEqual(self.connected,0)
        self.write.assert_not_called()

    def test_generic_full_bin_goes_to_verified_merged_path_with_erase(self):
        full = self.path.with_name("custom.bin")
        image = bytearray(0x10000+36)
        image[0] = image[0x10000] = 0xe9
        image[0x8000:0x8002] = b"\xaa\x50"
        image[0x10020:0x10024] = usb.ESP_APP_DESCRIPTOR
        full.write_bytes(image)
        self.args.image, self.args.new_node = full, True
        with patch.object(usb,"install_full_image") as install:
            usb.install(self.args)
        install.assert_called_once_with(self.args,bytes(image),erase=True,progress=None)
        self.live.assert_not_called()
