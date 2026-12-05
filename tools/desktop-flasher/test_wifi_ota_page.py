"""Wi-Fi OTA UI routing and loopback transport, with no hardware."""
from contextlib import contextmanager
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import socket
import struct
import json
import threading
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import app
import firmware_catalog
import firmware_library
import wifi_ota_page as ota

URL = "http://192.168.1.37/update"
CODE = "654321"


def fixture():
    image = b"\xe9" + bytes(32767)
    header = bytearray(150)
    header[:7] = b"MCFW\x01\x01\x01"
    struct.pack_into("<I", header, 12, len(image))
    header[16:48] = hashlib.sha256(image).digest()
    header[53] = 1
    return bytes(header)+image


@contextmanager
def repeater(state, status, reply, verified_page=True):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def respond(self, code, body):
            self.send_response(code)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            state.append(("GET", self.path))
            self.respond(200 if verified_page else 302, b"<h2>MeshCore repeater: lab</h2> POST /update?code=")

        def do_POST(self):
            if status == 403:
                state.append(("POST", self.path))
                self.respond(403, reply)
                # Model the device's graceful close after its early response.
                # A fixture that closes with unread data can emit RST on Windows.
                self.connection.shutdown(socket.SHUT_WR)
                self.connection.settimeout(1)
                try:
                    self.rfile.read(int(self.headers["Content-Length"]))
                except OSError:
                    pass
                return
            data = self.rfile.read(int(self.headers["Content-Length"]))
            state.append(("POST", self.path, self.headers["Content-Type"], data))
            if status:
                self.respond(status, reply)

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        worker=threading.Thread(target=server.serve_forever, kwargs=dict(poll_interval=.025), daemon=True)
        worker.start()
        try:
            yield server.server_port
        finally:
            server.shutdown()
            worker.join()


class WifiOtaPageTest(unittest.TestCase):
    def gui(self, text):
        return SimpleNamespace(busy=False, method=SimpleNamespace(get=lambda: app.TCP), root=object(),
            file=SimpleNamespace(get=lambda: "r1-repeater.mcfw"), web_board_id=lambda: 1,
            web_code=SimpleNamespace(get=lambda: CODE, set=Mock()),
            address=SimpleNamespace(get=lambda: text), notice=Mock(), launch=Mock())

    def test_factory_catalog_filters_model_role_and_full_images_without_device(self):
        tag = "v1.19.0-r300"
        names = ["heltec-v4-companion-r300.mcfw", "heltec-v4-repeater-r300.mcfw",
                 "heltec-v4-companion-r300.from-r299.mcfd", "heltec-v3-companion-r300.mcfw"]
        release = {"tag_name": tag, "assets": [
            {"name": n, "size": 500, "browser_download_url":
                f"https://github.com/cm4ker/meshcore-rs/releases/download/{tag}/{n}"} for n in names]}
        target = firmware_catalog.factory_target(1, 2)
        catalog = firmware_catalog.parse([release], target)
        self.assertEqual([x["name"] for x in catalog["assets"]], names[:1])
        self.assertFalse(catalog["latest_installed"])
        self.assertFalse(firmware_catalog.parse([release], target, firmware_catalog.OMCASM)["assets"])
        with self.assertRaises(ValueError):
            firmware_catalog.factory_target(7, 2)

    def test_find_only_checks_one_web_page_or_browses_advertisements(self):
        ui=self.gui("")
        ui.wifi_choice=app.WIFI_REPEATER
        ui.web_code.get=lambda: self.fail("discovery must not read the code")
        ui.file.get=lambda: self.fail("discovery must not read a firmware file")
        app.Flasher.start(ui,"scan")
        ui.launch.assert_called_once_with("wifi-web-find",app.TCP,"http://192.168.4.1/update","")
        ui.launch.reset_mock()
        ui.address.get=lambda: URL
        app.Flasher.start(ui,"scan")
        ui.launch.assert_called_once_with("wifi-web-find",app.TCP,URL,URL)
        ui.launch.reset_mock()
        ui.wifi_choice=app.WIFI_COMPANION
        app.Flasher.start(ui,"scan")
        ui.launch.assert_called_once_with("wifi-discover",app.TCP,"","")

    def test_explicit_upload_preserves_local_selection(self):
        ui=self.gui(URL)
        ui.wifi_choice=app.WIFI_REPEATER
        with patch("app.messagebox.askyesno", return_value=True) as confirm:
            app.Flasher.start(ui, "update")
        ui.launch.assert_called_once_with("wifi-web", app.TCP, (URL,CODE,1), "r1-repeater.mcfw")
        self.assertEqual(confirm.call_args.kwargs["default"], "no")
        ui.web_code.set.assert_called_once_with("")
        self.assertNotIn(CODE, confirm.call_args.args[1])
        self.assertIn("на свой страх и риск", confirm.call_args.args[1])
        ui.notice.assert_not_called()

    def test_web_check_is_get_only_and_has_no_code_or_selected_file(self):
        ui=self.gui(URL)
        ui.wifi_choice=app.WIFI_REPEATER
        ui.file.get=lambda: self.fail("checking a page must not read the file")
        with patch("app.messagebox.askyesno") as dialog:
            app.Flasher.start(ui, "info")
        dialog.assert_not_called()
        ui.launch.assert_called_once_with("wifi-web-check", app.TCP, URL, "")
        records=[]
        with repeater(records, 200, b"") as port:
            self.assertEqual(ota._check_at("127.0.0.1",port), ota.AVAILABLE)
        self.assertEqual(records,[("GET","/update")])
        self.assertIn("не подтверждены", ota.AVAILABLE)

    def test_explicit_companion_never_uses_the_web_route(self):
        ui=self.gui(URL)
        ui.wifi_choice=app.WIFI_COMPANION
        app.Flasher.start(ui, "info")
        ui.launch.assert_not_called()
        ui.notice.assert_called_once()
        ui=self.gui("192.168.1.37")
        ui.wifi_choice=app.WIFI_REPEATER
        app.Flasher.start(ui, "info")
        ui.launch.assert_not_called()
        ui.notice.assert_called_once()

    def test_https_query_userinfo_and_invalid_hosts_never_launch_anything(self):
        for value in (URL + "?code="+CODE, URL+"#fragment", "https://10.0.0.1/update",
                      "http://10.0.0.256/update", "http://192.168.1.37@bad.test/update",
                      "http://192.168.001.37/update", "http://8.8.8.8/update",
                      "http://172.32.0.1/update", "http://192.168.1.37:5000/update"):
            with self.subTest(value=value), patch("app.messagebox.askyesno") as dialog:
                ui = self.gui(value)
                app.Flasher.start(ui, "update")
                dialog.assert_not_called()
                ui.launch.assert_not_called()
                ui.notice.assert_called_once()

    def test_no_upload_on_probe_queue_catalog_or_cancel(self):
        ui = self.gui(URL)
        ui.is_wifi_web = lambda: app.Flasher.is_wifi_web(ui)
        with patch("app.messagebox.askyesno", return_value=False) as dialog:
            app.Flasher.queue_device_check(ui)
            dialog.assert_not_called()
            app.Flasher.start(ui, "update")
            dialog.assert_called_once()
        ui.launch.assert_not_called()

    def test_rejects_delta_and_invalid_code(self):
        ui = self.gui(URL)
        ui.web_code.get=lambda: "000000"
        with patch("app.messagebox.askyesno") as dialog:
            app.Flasher.start(ui, "update")
            dialog.assert_not_called()
        ui.notice.assert_called_once()
        ui.launch.assert_not_called()
        ui.file.get=lambda: "delta.mcfd"
        with patch("app.messagebox.askyesno") as dialog:
            app.Flasher.start(ui, "update")
        dialog.assert_not_called()

    def test_normal_tcp_not_rerouted_and_all_local_ranges_accepted(self):
        for tcp in ("192.168.1.37", "192.168.1.37:5000", "mesh.local", "[fd00::1]:5000"):
            self.assertFalse(ota.looks_like_web(tcp))
            self.assertIsNone(ota.validated(tcp))
        for url in (URL, "http://192.168.4.1/update", "http://10.2.3.4/update", "http://172.31.255.8/update"):
            self.assertEqual(ota.validated(" " + url + " "), url)

    def test_external_network_not_needed_for_cached_repeater_image(self):
        data = fixture()
        with TemporaryDirectory() as folder:
            root = Path(folder)
            cached = root / "release-r5"
            cached.mkdir()
            image = cached / "heltec-v4-repeater-r5.mcfw"
            image.write_bytes(data)
            wrong_role = bytearray(data)
            wrong_role[6] = 2
            (cached / "heltec-v4-companion-r5.mcfw").write_bytes(wrong_role)
            records = []
            native = ota._upload_at
            with patch("firmware_catalog.fetch", side_effect=AssertionError("Internet request")), repeater(
                    records, 200, b"OK: image verified, rebooting into it") as port:
                files = firmware_library.saved(dict(board=1, role=1, formats=(".mcfw",)), root)["files"]
                self.assertEqual([x["name"] for x in files], [image.name])
                retrieved = firmware_library.verify(files[0]["path"], files[0]["digest"], root)
                with patch.object(ota, "_upload_at",
                                  side_effect=lambda host, _, code, candidate, progress, *, board:
                                      native("127.0.0.1", port, code, candidate, progress, board=board)):
                    self.assertEqual(ota.upload(URL, CODE, retrieved, board=1), ota.ACCEPTED)
            self.assertEqual(records[1][3], data)

    def test_all_esp_models_only_exact_release_and_repeater_are_eligible(self):
        for board, label in firmware_catalog.WEB_REPEATER_BOARDS.items():
            repo=firmware_catalog.OMCASM
            other=2 if board==1 else 1
            base=firmware_catalog.BOARDS[board]
            names=[f"{base}-repeater.mcfw", f"{base}-companion.mcfw",
                   f"{base}-repeater.from-r1.mcfd", f"{firmware_catalog.BOARDS[other]}-repeater.mcfw"]
            rel=[dict(tag_name="build-r12",assets=[dict(name=n,size=32768,
                   browser_download_url=f"https://github.com/{repo}/releases/download/build-r12/{n}") for n in names])]
            with patch.object(firmware_catalog,"fetch",return_value=json.dumps(rel).encode()):
                cat=firmware_catalog.catalog(firmware_catalog.web_repeater_target(board),repo)
            self.assertEqual([(a["name"],a["board"],a["role"],a["source"]) for a in cat["assets"]],
                             [(names[0],board,1,repo)])
            self.assertIsNone(cat["recommended"])
            self.assertFalse(cat["latest_installed"])
            records=[]
            data=bytearray(fixture())
            data[5]=board
            with repeater(records,200,b"OK: image verified, rebooting into it") as port:
                with self.assertRaises(ota.UploadError):
                    ota._upload_at("127.0.0.1",port,CODE,data,board=other)
                self.assertEqual(records,[])
                self.assertEqual(ota._upload_at("127.0.0.1",port,CODE,data,board=board),ota.ACCEPTED)
            self.assertEqual(records[-1][-1],data)
        with self.assertRaises(ValueError):
            firmware_catalog.web_repeater_target(9)
        self.assertEqual(ota.validated("http://192.168.4.1/"),"http://192.168.4.1/update")

    def test_github_and_offline_routes_have_a_manually_selected_board(self):
        ui=self.gui(URL)
        ui.web_board_id=lambda: 2
        app.Flasher.start(ui,"catalog",catalog_source=firmware_catalog.OMCASM)
        ui.launch.assert_called_once_with("catalog-web",app.TCP,2,firmware_catalog.OMCASM)
        ui.is_wifi_web=lambda: True
        self.assertEqual(app.Flasher.library_context(ui),dict(formats=(".mcfw",),device=None,usb=False,board=2,role=1))
        ui.web_board_id=lambda: 0
        ui.launch.reset_mock()
        app.Flasher.start(ui,"catalog")
        ui.notice.assert_called_once()
        ui.launch.assert_not_called()

    def test_exact_native_post_and_no_retry_or_code_in_error(self):
        data = fixture()
        for status, body, expected in (
                (200, b"OK: image verified, rebooting into it\n", ota.ACCEPTED),
                (403, b"wrong or missing code\n", "Код не принят"),
                (413, b"too large", "больше слота"),
                (400, b"release refused: fixture", "доверенный ключ"),
                (0, b"", "перед повтором"),
        ):
            records = []
            with self.subTest(status=status), repeater(records,status,body) as port:
                if status == 200:
                    self.assertEqual(ota._upload_at("127.0.0.1",port,CODE,data,board=1),expected)
                else:
                    with self.assertRaises(ota.UploadError) as fault:
                        ota._upload_at("127.0.0.1",port,CODE,data,board=1)
                    self.assertIn(expected,str(fault.exception))
                    self.assertNotIn(CODE,str(fault.exception))
            self.assertEqual(records[0],("GET","/update"))
            self.assertEqual(len(records),2)
            self.assertEqual(records[1][:2],("POST","/update?code="+CODE))
            if status != 403:
                self.assertEqual(records[1][2:],("application/octet-stream",data))

    def test_no_post_to_unverified_page_or_if_file_invalid(self):
        records=[]
        with repeater(records, 200, b"", verified_page=False) as port:
            with self.assertRaises(ota.UploadError):
                ota._upload_at("127.0.0.1",port,CODE,fixture(),board=1)
            for index in (5,6,16,53,151):
                data=bytearray(fixture()); data[index]^=1
                with self.assertRaises(ota.UploadError):
                    ota._upload_at("127.0.0.1",port,CODE,data,board=1)
        self.assertEqual(records,[("GET","/update")])
