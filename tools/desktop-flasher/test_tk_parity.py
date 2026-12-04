"""Tk integration checks for adapter-free discovery and confirmation UX."""
import asyncio
import time
import tkinter as tk
import unittest
from unittest.mock import patch

import app


class TkParityTest(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"Tk display unavailable: {exc}")
        def close():
            for timer in self.root.tk.splitlist(self.root.tk.call("after", "info")):
                self.root.after_cancel(timer)
            self.root.destroy()
        self.addCleanup(close)
        with patch("app.list_ports.comports", return_value=[]):
            self.ui = app.Flasher(self.root)

    def test_discovery_checks_working_device_before_scan_timeout(self):
        seen = []

        async def scan_bluetooth(callback, timeout, stop_event):
            callback(dict(kind="meshcore", name="MeshCore", address="fixture", board=None))
            cutoff = time.monotonic() + 2
            while not stop_event.is_set() and time.monotonic() < cutoff:
                await asyncio.sleep(.01)
            seen.append(stop_event.is_set())

        before = time.monotonic()
        with patch("app.scan_bluetooth", scan_bluetooth), patch.object(self.ui, "launch") as launch:
            self.ui.pick_mode(app.BLE)
            self.ui.start("scan")
            while not launch.called and time.monotonic() - before < 1.5:
                self.root.update()
                time.sleep(.01)
        self.assertEqual(seen, [True], "automatic check must release the adapter promptly")
        launch.assert_called_once_with("info", app.BLE, "fixture", "", None)

    def test_conflicting_loader_is_not_selectable(self):
        self.ui.pick_mode(app.BLE)
        identity = dict(name="T114 OTA", address="loader")
        self.ui.bluetooth_record(dict(identity, kind="dfu", board="heltec-t114"))
        self.assertEqual((self.ui.method.get(), self.ui.target()), (app.DFU, "loader"))
        self.ui.file.set("board.uf2")
        self.assertEqual(str(self.ui.buttons["export"].cget("state")), "normal")
        self.ui.bluetooth_record(dict(identity, kind="ambiguous", board=None))
        self.assertEqual(self.ui.target(), "")
        self.assertEqual(self.ui.file.get(), "")
        self.assertFalse(self.ui.buttons["export"].winfo_manager())

    def test_offline_set_defaults_to_identified_board_and_role(self):
        data = {"source": app.firmware_catalog.MESHCORE_RS, "boards": {9: "Heltec T096", 7: "Heltec T114"},
                "versions": [{"tag": "release-r5", "prerelease": False,
                              "assets": [{"board": 7, "role": 2, "size": 20}]}]}
        with patch.object(self.ui, "selected_device", return_value={"board": 7, "role": 2}):
            self.ui.show_library_index(data)
        dialog = self.root.grab_current()
        self.assertIsInstance(dialog, tk.Toplevel)
        widgets = dialog.winfo_children()[:]
        values = []
        while widgets:
            child = widgets.pop()
            widgets.extend(child.winfo_children())
            if isinstance(child, app.ttk.Combobox):
                values.append(child.get())
        self.assertIn("Heltec T114", values)
        self.assertIn("Компаньон", values)
        self.assertNotIn("Все платы", values)
        self.assertNotIn("Обе роли", values)

    def test_offline_ready_action_only_checks_and_selects_file(self):
        from tkinter import ttk
        from firmware_catalog import MESHCORE_RS

        ready = {"name": "board.mcfd", "path": "board.mcfd", "digest": "fixture",
                 "label": "Дельта · r192 → r194", "format": ".mcfd", "tag": "r194",
                 "issue": "", "enabled": True}
        data = {"source": MESHCORE_RS, "device": "Heltec T096 · r192",
                "files": [ready], "total": 1, "readiness": "ready", "ready": ready}
        with patch.object(self.ui, "launch") as launch:
            self.ui.show_library(data)
            pending = [self.root.grab_current()]
            while pending:
                widget = pending.pop()
                if isinstance(widget, ttk.Button) and widget.cget("text") == "Выбрать проверенную":
                    widget.invoke()
                    break
                pending.extend(widget.winfo_children())
            else:
                self.fail("Verified offline file button is missing")
        launch.assert_called_once_with("library-check", self.ui.method.get(), ready, "")

    def test_unconfirmed_write_keeps_file_and_does_not_retry(self):
        self.ui.file.set("board.mcfd")
        self.ui.busy = True
        self.ui.events.put(("unconfirmed", "update"))
        with patch.object(self.ui, "launch") as launch:
            self.ui.poll()
        self.assertFalse(self.ui.busy)
        self.assertEqual(self.ui.file.get(), "board.mcfd")
        self.assertIn("не повторяйте прошивку", self.ui.status.get())
        launch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
