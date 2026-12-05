"""Tk integration checks for adapter-free discovery and confirmation UX."""
import asyncio
import time
import tkinter as tk
import unittest
from unittest.mock import patch

import app


def make_esp_bin(path, *, full=False):
    data = bytearray(36)
    data[0] = 0xe9
    data[12:14] = b"\x09\x00"
    data[32:] = bytes.fromhex("3254cdab")
    if full:
        image = bytearray(0x10000) + data
        image[0] = 0xe9
        image[12:14] = b"\x09\x00"
        image[0x8000:0x8002] = b"\xaa\x50"
        data = image
    path.write_bytes(data)
    return str(path)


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

    def test_console_auto_connects_only_selected_or_unique_usb_port(self):
        import queue
        from threading import Event

        def fake(path, baud, dtr):
            from types import SimpleNamespace
            return SimpleNamespace(events=queue.Queue(), stop=Event(), start=lambda: None)

        self.ui.port_search = None
        self.ui.labels = {"Board": "/dev/mock"}
        with patch("usb_text_console.TextSerial", side_effect=fake) as serial:
            self.ui.open_usb_console()
            self.root.update_idletasks()
            serial.assert_called_once_with("/dev/mock", 115200, False)
            self.ui.console_window.destroy()
            self.ui.console_window = None
        self.ui.address.set("")
        self.ui.labels = {"Board 1": "/dev/mock", "Board 2": "/dev/mock2"}
        with patch("usb_text_console.TextSerial", side_effect=fake) as serial:
            self.ui.open_usb_console()
            self.root.update_idletasks()
            serial.assert_not_called()
            self.ui.console_window.destroy()
            self.ui.console_window = None

    def test_download_only_autofills_compatible_action(self):
        self.ui.pick_mode(app.TCP)
        source = app.firmware_catalog.MESHCORE_RS

        def attach(path, **asset):
            self.ui.attach_download(path, asset, self.ui.download_context())

        attach("selected.mcfw", board=7, role=2, source=source)
        self.assertEqual(self.ui.file.get(), "selected.mcfw")
        attach("incompatible.uf2", board=7, role=2, source=source)
        attach("archive.zip", source="meshcore-dev/MeshCore")
        attach("wrong.mcfw", board=7, role=1, source=source, issue="mismatch")
        self.assertEqual(self.ui.file.get(), "selected.mcfw")
        original = self.ui.download_context()
        self.ui.file.set("manual.mcfw")
        self.ui.attach_download("late.mcfw", dict(board=7, role=2, source=source), original)
        self.assertEqual(self.ui.file.get(), "manual.mcfw")

    def test_external_download_bound_to_verified_board_role_and_live_port(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from types import SimpleNamespace
        self.ui.pick_mode(app.USB)
        self.ui.labels = {"Fixture": "/dev/mock"}
        self.ui.address.set("Fixture")
        asset = dict(source="meshcore-dev/MeshCore", role=2, model="Heltec V3")
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        file = make_esp_bin(Path(folder.name) / "heltec_v3_fixture.bin")

        def attach(context=None, present=True, **changes):
            self.ui.attach_download(file, dict(asset, **changes),
                                    context or self.ui.download_context(), present)

        attach()
        self.assertEqual(self.ui.file.get(), file)  # ESP ROM port, no running MeshCore needed.
        self.ui.file.set("")
        self.ui.checked = app.USB, "/dev/mock", dict(board=7, role=2, model="Heltec V3", summary="Heltec V3")
        attach(role=1)
        attach(model="Heltec V3 OLED")
        self.assertEqual(self.ui.file.get(), "")
        original = self.ui.download_context()
        port = SimpleNamespace(device="/dev/mock", vid=1, pid=2, serial_number="node-A")
        other = SimpleNamespace(device="/dev/mock", vid=1, pid=2, serial_number="node-B")
        with patch("app.list_ports.comports", side_effect=[[port], [], [other], [port]]):
            before = self.ui.download_usb_identity(original)
            attach(original, self.ui.download_target_present(original, before))
            attach(original, self.ui.download_target_present(original, before))
            self.assertEqual(self.ui.file.get(), "")
            attach(original, self.ui.download_target_present(original, before))
        self.assertEqual(self.ui.file.get(), file)
        self.ui.file.set("")
        self.ui.address.set("/dev/other")
        self.ui.address.set("Fixture")
        attach(original)
        self.assertIsNone(self.ui.selected_device())
        self.assertEqual(self.ui.file.get(), "")

    def test_bin_selection_and_erase_use_the_physical_usb_loader(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        self.ui.pick_mode(app.USB)
        self.ui.address.set("/dev/mock")
        asset = dict(source="YaziAranea/MeshCore", role=2, model="Heltec V4.3")
        with TemporaryDirectory() as folder, patch.object(self.ui, "launch") as launch, \
                patch("app.messagebox.askyesno", return_value=True), patch.object(self.ui, "notice") as notice:
            root = Path(folder)
            smartui = make_esp_bin(root / "Heltec_V4.3_UI_0.22-update.bin")
            renamed = make_esp_bin(root / "renamed.bin", full=True)
            unknown = str(root / "another.bin")
            Path(unknown).write_bytes(b"not an ESP image")
            fake = str(root / "heltec_v3-invalid-merged.bin")
            Path(fake).write_bytes(b"not an ESP image")

            self.ui.checked = app.USB, "/dev/mock", dict(board=1, role=2, model="Heltec V4", summary="Heltec V4")
            self.ui.attach_download(smartui, asset, self.ui.download_context())
            self.assertEqual(self.ui.file.get(), "")
            self.ui.checked = app.USB, "/dev/mock", dict(board=1, role=2, model="Heltec V4.3 OLED", summary="Heltec V4.3 OLED")
            self.ui.attach_download(smartui, asset, self.ui.download_context())
            self.assertEqual(self.ui.file.get(), smartui)
            self.assertIn("disabled", self.ui.erase_toggle.state())
            self.ui.start("update")
            launch.assert_called_once_with("usb", app.USB, "/dev/mock", smartui, None)
            launch.reset_mock()

            no_runtime = make_esp_bin(root / "unbranded-esp.bin")
            self.ui.checked = None
            self.ui.attach_download(no_runtime, dict(source=app.firmware_catalog.OMCASM, board=1, role=2,
                                                     kind="esp-app"), self.ui.download_context())
            self.assertEqual(self.ui.file.get(), no_runtime)
            self.ui.start("update")
            launch.assert_called_once_with("usb", app.USB, "/dev/mock", no_runtime, None)
            launch.reset_mock()
            self.ui.checked = app.USB, "/dev/mock", dict(board=1, role=2, model="Heltec V4.3 OLED", summary="Heltec V4.3 OLED")
            self.ui.attach_download(renamed, asset, self.ui.download_context())
            self.assertEqual(self.ui.file.get(), renamed)
            self.assertNotIn("disabled", self.ui.erase_toggle.state())
            self.ui.erase_flash.set(True)
            self.ui.start("update")
            launch.assert_called_once_with("new", app.USB, "/dev/mock", renamed, None)
            launch.reset_mock()

            self.ui.attach_download(unknown, asset, self.ui.download_context())
            self.assertEqual(self.ui.file.get(), unknown)
            self.assertIn("не подтверждён", self.ui.file_hint.cget("text"))
            for file in (unknown, fake):
                self.ui.file.set(file)
                self.assertIn("disabled", self.ui.erase_toggle.state())
                self.assertIn("disabled", self.ui.buttons["update"].state())
                self.ui.start("usb")
                launch.assert_not_called()
            self.assertEqual(notice.call_count, 2)

            self.ui.pick_mode(app.BLE)
            self.assertNotIn(".bin", app.file_formats(app.BLE))
            self.ui.file.set(smartui)
            self.ui.start("update")
            launch.assert_not_called()

    def test_four_catalog_sources_in_every_mode_without_device(self):
        expected = tuple(app.firmware_catalog.GITHUB_SOURCE_LABELS.items())
        self.assertEqual(len(expected), 4)
        for transport, web in ((app.USB, False), (app.TCP, False), (app.TCP, True), (app.BLE, False)):
            self.ui.pick_mode(transport)
            if transport == app.TCP:
                self.ui.pick_wifi_role(app.WIFI_REPEATER if web else app.WIFI_COMPANION)
            self.ui.address.set("")
            with patch.object(app.tk.Menu, "tk_popup"), patch.object(self.ui, "launch") as launch:
                for widget, open_menu, operation in ((self.ui.github,self.ui.select_catalog_source,"catalog-usb-index"),
                                                     (self.ui.offline,self.ui.open_library,"library")):
                    open_menu()
                    menu = self.ui._source_menus[widget]
                    self.assertEqual(tuple(menu.entrycget(i, "label") for i in range(len(expected))),
                                     tuple(label for _, label in expected))
                    for i, (source, _) in enumerate(expected):
                        menu.invoke(i)
                        op, method, value, _ = launch.call_args.args
                        self.assertEqual((op, method), (operation, transport))
                        self.assertEqual(value if widget == self.ui.github else value["source"], source)
                        if widget == self.ui.offline:
                            self.assertTrue(value["browse_all"])

    def test_omcasm_test_only_assets_browse_and_download_without_board(self):
        self.ui.pick_mode(app.BLE)
        repo = app.firmware_catalog.OMCASM
        raw = dict(source=repo, name="t096-raw.bin", tag="r10", board=9, role=2, format=".bin",
                   kind="nrf-bin", export_only=True)
        esp = dict(source=repo, name="esp.bin", tag="r10", board=1, role=1, format=".bin", kind="esp-app")
        data = dict(source=repo, boards={1:"Heltec V4", 9:"Heltec T096"}, roles=(1,2),
                    versions=[dict(prerelease=True, assets=[raw, esp])])
        dialog = self.ui.show_usb_catalog(data)
        def walk(parent):
            for widget in parent.winfo_children():
                yield widget
                yield from walk(widget)
        files = next(widget for widget in walk(dialog) if isinstance(widget, tk.Listbox))
        self.assertEqual(files.size(), 2)
        self.assertIn("только скачивание", files.get(0))
        action = next(widget for widget in walk(dialog) if isinstance(widget, app.ttk.Button) and
                      widget.cget("text") == "Скачать")
        with patch.object(self.ui, "launch") as launch:
            action.invoke()
            launch.assert_called_once_with("download", app.BLE, raw, "")
        self.ui.pick_mode(app.USB)
        self.ui.address.set("/dev/mock")
        self.ui.attach_download(raw["name"], raw, self.ui.download_context())
        self.assertEqual(self.ui.file.get(), "")
        self.ui.show_library(dict(source=repo, total=1, device="", files=[dict(raw, enabled=True,
                             label=raw["name"], issue="")]))
        dialog = self.root.grab_current()
        choose = next(widget for widget in walk(dialog) if isinstance(widget, app.ttk.Button) and
                      widget.cget("text") == "Выбрать")
        self.assertIn("disabled", choose.state())

    def test_catalog_recommendation_is_opt_out_and_external_ids_are_local(self):
        dev = dict(board=2, role=2, model="Heltec V3", summary="Heltec V3")
        ext = dict(external=True, roles=[2], boards={1:"Heltec V3 OLED",3:"Heltec V3"})
        self.assertEqual(app.exact_catalog_board(ext, dev), 3)
        self.assertEqual(app.exact_catalog_board(ext, dict(dev, model="Heltec V4")), 0)
        data = dict(device=dev, assets=[
            dict(board=2,role=1,issue="",tag="wrong",format=".mcfw",size=5),
            dict(board=2,role=2,issue="",tag="right",format=".mcfw",size=5),
        ])
        self.ui.show_catalog(data)
        dialog = self.root.grab_current()
        def widgets():
            queue = [dialog]
            while queue:
                widget = queue.pop()
                yield widget
                queue.extend(widget.winfo_children())
        choice = next(w for w in widgets() if isinstance(w, app.ttk.Checkbutton) and w.cget("text") == "Рекомендации")
        self.assertIn("selected", choice.state())
        self.assertIn("right", [w.cget("text") for w in widgets() if isinstance(w, app.ttk.Label)])
        self.assertNotIn("wrong", [w.cget("text") for w in widgets() if isinstance(w, app.ttk.Label)])
        choice.invoke()
        self.assertNotIn("selected", choice.state())
        tree = next(w for w in widgets() if isinstance(w, app.ttk.Treeview))
        self.assertEqual(len(tree.get_children()), 2)
        self.assertTrue(tree.winfo_manager())

    def test_recovery_window_groups_exactly_three_actions_per_scope(self):
        save = ("Сохранить ключ", "Сохранить настройки", "Сохранить полную копию")
        restore = ("Восстановить ключ", "Восстановить настройки", "Восстановить полную копию")
        scopes = ("key-only", "settings-only", "full")

        def descendants(parent):
            for child in parent.winfo_children():
                yield child
                yield from descendants(child)

        def open_window():
            self.ui.open_recovery()
            return self.root.grab_current()

        def label(parent, title):
            return next(widget for widget in descendants(parent)
                        if isinstance(widget, app.ttk.Label) and widget.cget("text") == title)

        def buttons(parent):
            return {widget.cget("text"): widget for widget in descendants(parent)
                    if isinstance(widget, app.ttk.Button)}

        window = open_window()
        for heading, names in (("Сохранение", save), ("Восстановление", restore)):
            self.assertEqual(tuple(buttons(label(window, heading).master)), names)
        extras = ("Восстановить прошивку без полной очистки", "Выбрать модель вручную…")
        self.assertEqual(label(window, "Обслуживание прошивки").cget("text"), "Обслуживание прошивки")
        self.assertEqual(set(buttons(window)), set(save + restore + extras + ("Закрыть",)))
        window.destroy()

        with patch.object(self.ui, "open_esp_backup") as backup:
            for restoring, names in ((False, save), (True, restore)):
                for name, scope in zip(names, scopes):
                    window = open_window()
                    buttons(window)[name].invoke()
                    backup.assert_called_once_with(restoring, scope=scope)
                    self.assertFalse(window.winfo_exists())
                    backup.reset_mock()

    def test_selective_backup_hands_role_and_scope_to_backend(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        self.ui.port_search = None
        self.ui.labels = {"Board": "/dev/mock"}
        self.ui.address.set("Board")
        with TemporaryDirectory() as folder, patch.object(app.firmware_library,"downloads_dir",return_value=Path(folder)), \
                patch("app.filedialog.asksaveasfilename",return_value="test.mcobak"), \
                patch("tkinter.simpledialog.askstring",return_value="Heltec V4.3"), \
                patch("app.messagebox.askyesnocancel",return_value=True), \
                patch("app.messagebox.askokcancel",return_value=True), patch.object(self.ui,"launch") as launch:
            self.ui.open_esp_backup(False,scope="key-only")
            launch.assert_called_once_with("esp-backup-key-only",app.USB,"/dev/mock","test.mcobak",("Heltec V4.3","companion"))
        meta=dict(board="Heltec",chip="ESP32",size=5,sha256="fixture")
        with patch("esp_backup.backup",return_value=meta) as backup:
            self.ui.worker("esp-backup-settings-only",app.USB,"/dev/mock","test.mcobak",("Heltec","repeater"),None)
            self.assertEqual(backup.call_args.kwargs["scope"],"settings-only")
            self.assertEqual(backup.call_args.kwargs["role"],"repeater")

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
