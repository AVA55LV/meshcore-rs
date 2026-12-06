"""Non-hardware regression checks for the desktop firmware-write entry point."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import app


class FirmwareConfirmationTest(unittest.TestCase):
    def full_bin(self, name):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / name
        payload = bytearray(0x10000 + 36)
        payload[0] = payload[0x10000] = 0xe9
        payload[12:14] = payload[0x1000c:0x1000e] = b"\x09\x00"
        payload[0x8000:0x8002] = b"\xaa\x50"
        payload[0x10020:0x10024] = bytes.fromhex("3254cdab")
        path.write_bytes(payload)
        return str(path)

    def make_ui(self, method, file, *, disk=False):
        return SimpleNamespace(
            busy=False, method=SimpleNamespace(get=lambda: method),
            file=SimpleNamespace(get=lambda: file), disk=("drive", None) if disk else None,
            root=object(), board=SimpleNamespace(get=lambda: "Heltec T114"),
            address=SimpleNamespace(get=lambda: "chosen board"), target=lambda: "192.0.2.1:5000",
            erase_flash=Mock(get=Mock(return_value=False)), controls=Mock(),
            selected_device=lambda: {}, firmware_fit=lambda: ("", ""), notice=Mock(), launch=Mock(),
        )

    def test_write_paths_require_explicit_confirmation(self):
        full = self.full_bin("image-merged.bin")
        for method, operation, firmware, disk in (
            (app.BLE, "update", "image.mcfd", False),
            (app.TCP, "update", "image.mcfw", False),
            (app.USB, "update", "image.mcfw", False),
            (app.DFU, "update", "image.uf2", False),
            (app.USB, "update", "image.uf2", True),
            (app.USB, "usb", full, False),
            (app.USB, "new", full, False),
        ):
            with self.subTest(method=method, operation=operation, disk=disk):
                gui = self.make_ui(method, firmware, disk=disk)
                with patch("app.messagebox.askyesno", return_value=False) as confirm:
                    app.Flasher.start(gui, operation)
                gui.launch.assert_not_called()
                gui.notice.assert_not_called()
                self.assertIn("на свой страх и риск", confirm.call_args.args[1])
                self.assertEqual("no", confirm.call_args.kwargs["default"])
                with patch("app.messagebox.askyesno", return_value=True):
                    app.Flasher.start(gui, operation)
                gui.launch.assert_called_once()

    def test_export_is_not_a_firmware_write(self):
        gui = self.make_ui(app.DFU, "image.uf2")
        with patch("app.messagebox.askyesno") as confirm, patch("app.filedialog.asksaveasfilename", return_value="out.zip"):
            app.Flasher.start(gui, "export")
        confirm.assert_not_called()
        gui.launch.assert_called_once()

    def test_erase_checkbox_routes_only_full_usb_and_defaults_to_no(self):
        gui = self.make_ui(app.USB, self.full_bin("renamed-image.bin"))
        with patch("app.messagebox.askyesno", return_value=True):
            app.Flasher.start(gui, "update")
        self.assertEqual(gui.launch.call_args.args[0], "usb")
        gui.launch.reset_mock()
        gui.erase_flash.get.return_value = True
        with patch("app.messagebox.askyesno", return_value=False) as confirm:
            app.Flasher.start(gui, "update")
        self.assertIn("Вся флеш-память будет очищена", confirm.call_args.args[1])
        gui.erase_flash.set.assert_called_once_with(False)
        gui.launch.assert_not_called()
        incompatible = self.make_ui(app.USB, "board.mcfd")
        incompatible.erase_flash.get.return_value = True
        with patch("app.messagebox.askyesno") as confirm:
            app.Flasher.start(incompatible, "update")
        confirm.assert_not_called()
        incompatible.launch.assert_not_called()

    def test_app_bin_reset_is_separate_and_confirms_key_loss(self):
        ui=self.make_ui(app.USB,"heltec-v4-companion.bin")
        with patch("app.usb_bin_kind",return_value="application"), patch("app.messagebox.askyesno",return_value=True):
            app.Flasher.start(ui,"update")
            self.assertEqual(ui.launch.call_args.args[0],"usb")
        ui.launch.reset_mock()
        ui.erase_flash.get.return_value=True
        with patch("app.usb_bin_kind",return_value="application"), patch("app.messagebox.askyesno",return_value=False) as confirm:
            app.Flasher.start(ui,"update")
            ui.launch.assert_not_called()
            self.assertIn("ключ ноды",confirm.call_args.args[1])
            self.assertIn("Загрузчик и таблица разделов сохраняются",confirm.call_args.args[1])
            self.assertNotIn("Вся флеш-память",confirm.call_args.args[1])
        with patch("app.usb_bin_kind",return_value="application"), patch("app.messagebox.askyesno",return_value=True):
            app.Flasher.start(ui,"update")
            self.assertEqual(ui.launch.call_args.args[0],"usb-reset-data")
