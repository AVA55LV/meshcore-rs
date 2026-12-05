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

    def test_offline_picker_opens_selected_source_folder(self):
        from threading import Event
        opened = Event()
        source = app.firmware_catalog.OMCASM
        self.ui.show_library(dict(source=source, total=0, files=[], device=""))
        dialog = self.root.grab_current()
        widgets = dialog.winfo_children()[:]
        buttons = []
        while widgets:
            child = widgets.pop()
            widgets.extend(child.winfo_children())
            if isinstance(child, app.ttk.Button) and child.cget("text") == "Открыть папку":
                buttons.append(child)
        self.assertEqual(len(buttons), 1)
        with patch.object(app.firmware_library, "open_folder", side_effect=lambda repo: opened.set()) as folder:
            buttons[0].invoke()
            self.assertTrue(opened.wait(2))
            folder.assert_called_once_with(source)

    def test_update_requires_file_and_disables_again_when_cleared(self):
        self.ui.pick_mode(app.USB)
        self.assertIn("disabled",self.ui.buttons["update"].state())
        self.ui.file.set("board.mcfd")
        self.assertNotIn("disabled",self.ui.buttons["update"].state())
        self.ui.file.set("")
        self.assertIn("disabled",self.ui.buttons["update"].state())

    def test_device_firmware_and_journal_actions_have_button_surfaces(self):
        self.ui.pick_mode(app.USB)
        style = self.ui.appearance.style
        # Tk 8.6 may return a Tcl_Obj for indexed options such as relief;
        # compare native semantic values consistently on all CI systems.
        def option(name, key, state=()):
            return str(style.lookup(name, key, state))
        for action in (self.ui.info, self.ui.usb_console, self.ui.disk_button, self.ui.clear,
                       self.ui.github, self.ui.offline, self.ui.toggle, self.ui.buttons["recovery"]):
            name = action.cget("style")
            self.assertGreaterEqual(int(option(name, "borderwidth")), 1)
            self.assertNotEqual(option(name, "bordercolor"), option(name, "background"))
            self.assertEqual(option(name, "relief"), "solid")
            self.assertEqual(option(name, "relief", ("pressed", "active")), "sunken")
            self.assertEqual(option(name, "bordercolor", ("disabled", "pressed")), app.BORDER)
        name = self.ui.buttons["update"].cget("style")
        self.assertEqual(option(name, "background", ("disabled",)), app.DISABLED)
        self.assertEqual(option(name, "background"), app.ACCENT)
        self.assertIsInstance(self.ui.details_label, app.ttk.Label)
        name = "Catalog.TRadiobutton"
        self.assertEqual(option(name, "relief"), "solid")
        self.assertEqual(option(name, "foreground", ("selected",)), app.PANEL)
        self.assertEqual(option(name, "background", ("pressed", "selected")), app.BRAND)
        self.assertEqual(option(name, "relief", ("disabled", "pressed")), "solid")

    def test_wifi_role_switch_uses_read_only_web_check(self):
        self.ui.pick_mode(app.TCP)
        self.root.update()
        self.assertTrue(self.ui.wifi_modes.winfo_manager())
        self.assertEqual(self.ui.info.cget("text"),"Проверить устройство")
        self.ui.wifi_mode_buttons[1].invoke()
        self.assertEqual(self.ui.info.cget("text"),"Проверить веб-страницу")
        self.assertIn(".mcfw",self.ui.formats.get())
        self.assertTrue(self.ui.web_form.winfo_manager())
        self.assertEqual(self.ui.web_board.get(),"")
        self.assertEqual(self.ui.web_code_entry.cget("show"),"")
        self.assertEqual(str(self.ui.github.cget("state")),"normal")
        self.assertNotIn(".mcfd",self.ui.formats.get())
        url="http://192.168.1.37/update"
        self.ui.address.set(url)
        self.ui.web_code_entry.insert(0,"054321")
        self.assertEqual(self.ui.web_code_entry.get(),"054321")
        with patch.object(self.ui,"launch") as launch:
            self.ui.info.invoke()
        launch.assert_called_once_with("wifi-web-check", app.TCP, url, "")
        self.ui.wifi_mode_buttons[0].invoke()
        self.assertEqual(self.ui.web_code.get(),"")
        self.assertEqual(self.ui.info.cget("text"),"Проверить устройство")
        self.assertIn(".mcfd",self.ui.formats.get())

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
