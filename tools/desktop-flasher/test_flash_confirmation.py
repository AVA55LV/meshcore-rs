"""Non-hardware regression checks for the desktop firmware-write entry point."""
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import app


class FirmwareConfirmationTest(unittest.TestCase):
    def make_ui(self, method, file, *, disk=False):
        return SimpleNamespace(
            busy=False, method=SimpleNamespace(get=lambda: method),
            file=SimpleNamespace(get=lambda: file), disk=("drive", None) if disk else None,
            root=object(), board=SimpleNamespace(get=lambda: "Heltec T114"),
            address=SimpleNamespace(get=lambda: "chosen board"), target=lambda: "192.0.2.1:5000",
            selected_device=lambda: {}, firmware_fit=lambda: ("", ""), notice=Mock(), launch=Mock(),
        )

    def test_write_paths_require_explicit_confirmation(self):
        for method, operation, firmware, disk in (
            (app.BLE, "update", "image.mcfd", False),
            (app.TCP, "update", "image.mcfw", False),
            (app.USB, "update", "image.mcfw", False),
            (app.DFU, "update", "image.uf2", False),
            (app.USB, "update", "image.uf2", True),
            (app.USB, "usb", "image-merged.bin", False),
            (app.USB, "new", "image-merged.bin", False),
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
