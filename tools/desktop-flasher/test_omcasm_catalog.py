import hashlib
import json
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import firmware_catalog as catalog
import firmware_library as library


def asset(name="t114-companion.uf2", repo=catalog.OMCASM, tag="v1", size=512):
    return dict(name=name, browser_download_url=f"https://github.com/{repo}/releases/download/{tag}/{name}",
                size=size)


def release(*assets, tag="v1", draft=False):
    return dict(tag_name=tag, draft=draft, assets=assets)


def sample_uf2(family=0xADA52840, address=0x26000):
    block = bytearray(512)
    struct.pack_into("<8I", block, 0, 0x0A324655, 0x9E5D5157, 0x2000, address, 12, 0, 1, family)
    struct.pack_into("<III", block, 32, 0x20040000, 0x26009, 0)
    struct.pack_into("<I", block, 508, 0x0AB16F30)
    return bytes(block)


class OmcasmCatalogTest(unittest.TestCase):
    def setUp(self):
        self.target = catalog.uf2_target("heltec-t114", "companion")

    def test_selects_only_documented_uf2_board_role_and_source(self):
        releases = [
            release(asset(repo=catalog.MESHCORE_RS), asset("t114-repeater.uf2"),
                    asset("t096-companion.uf2"), asset("t114-companion.mcfw"),
                    asset("t114-companion.uf2", tag="v9"),
                    asset("t114-companion.uf2")),
            release(asset(), draft=True),
        ]
        result = catalog.parse_omcasm(releases, self.target)
        self.assertEqual(["t114-companion.uf2"], [item["name"] for item in result["assets"]])
        self.assertEqual(0, result["recommended"])
        self.assertEqual(catalog.OMCASM, result["assets"][0]["source"])
        self.assertEqual([], catalog.parse_omcasm([release(asset())], dict(self.target, uf2=False))["assets"])
        self.assertIsNone(catalog.omcasm_uf2_name(9, 1))

    def test_empty_live_source_uses_omcasm_not_meshcore(self):
        with patch.object(catalog, "fetch", return_value=b"[]") as fetch:
            result = catalog.catalog(self.target, catalog.OMCASM)
        fetch.assert_called_once_with("https://api.github.com/repos/cm4ker/ommesh-fw/releases?per_page=20")
        self.assertEqual([], result["assets"])
        self.assertIsNone(result["recommended"])

    def test_renamed_repo_keeps_catalog_and_library_identity(self):
        tag = "latest-test"
        name = "heltec-v4-companion.bin"
        revised = asset(name, repo=catalog.OMCASM_REPO, tag=tag, size=194864)
        revised["digest"] = "sha256:" + "a" * 64
        old = asset(name, tag=tag, size=194864)
        old["digest"] = revised["digest"]
        different = asset(name, repo="someone/ommesh-fw", tag=tag, size=194864)
        different["digest"] = revised["digest"]
        listing = [dict(release(revised, different, tag=tag), prerelease=True)]
        with patch.object(library, "fetch", return_value=json.dumps(listing).encode()) as fetch:
            data = library.github_catalog_index(catalog.OMCASM)
        fetch.assert_called_once_with("https://api.github.com/repos/cm4ker/ommesh-fw/releases?per_page=20")
        selected, = library.usb_catalog_files(data, 1, 0, True)
        self.assertEqual(selected["source"], catalog.OMCASM)
        self.assertEqual(selected["name"], name)
        previous, = library.build_index([release(old, tag=tag)], catalog.OMCASM)[0]["assets"]
        self.assertEqual(catalog.asset_url(previous), revised["browser_download_url"])
        self.assertEqual(library.library_dir("/tmp", catalog.OMCASM).name, "library-omcasm")

    def test_esp_bin_selection_independent_of_running_board_role(self):
        from app import Flasher, USB, BLE
        from types import SimpleNamespace
        from unittest.mock import Mock
        # The same library records feed the Windows and Tk selectors.
        esp = dict(source=catalog.OMCASM, name="heltec-v4-repeater.bin", board=1, role=1,
                   format=".bin", kind="esp-app", build=0, base=0, prerelease=True, tag="latest-test",
                   digest="sha256:" + "a" * 64, path="/test/image.bin")
        with tempfile.TemporaryDirectory() as directory, patch.object(library, "records", return_value=[esp]):
            for probe in (None, dict(board=1, role=2, summary="V4 companion"),
                          dict(board=2, role=1, summary="V3 repeater")):
                entry, = library.saved(dict(usb=True, formats=(".bin",), source=catalog.OMCASM,
                                            device=probe, board=2, role=2), directory, legacy=directory)["files"]
                self.assertTrue(entry["enabled"])
                self.assertFalse(entry["export_only"])
            exported, = library.saved(dict(usb=False, formats=(".uf2",), source=catalog.OMCASM),
                                       directory, legacy=directory)["files"]
            self.assertTrue(exported["export_only"])

        current = ("same selection",)
        ui = SimpleNamespace(download_context=lambda: current, method=SimpleNamespace(get=lambda: USB),
                             is_wifi_web=lambda: False, disk=None, file=Mock())
        with patch("app.usb_bin_kind", return_value="application"):
            Flasher.attach_download(ui, esp["name"], esp, current)
            ui.file.set.assert_called_once_with(esp["name"])
            ui.file.reset_mock()
            Flasher.attach_download(ui, esp["name"], esp, ("changed port",))
            Flasher.attach_download(ui, esp["name"], esp, current, False)
            Flasher.attach_download(ui, esp["name"], dict(esp, kind="nrf-bin", export_only=True), current)
            ui.method.get = lambda: BLE
            Flasher.attach_download(ui, esp["name"], esp, current)
            ui.file.set.assert_not_called()
        ui.method.get = lambda: USB
        with patch("app.usb_bin_kind", return_value=""):
            Flasher.attach_download(ui, esp["name"], esp, current)
            ui.file.set.assert_not_called()

    def test_standard_ota_catalog_for_running_board(self):
        tag = "v1-r12"
        device = dict(self.target, uf2=False, build=10, capacity=8192, running_size=4096,
                      base_hash="0123456789abcdef")
        delta = "heltec-t114-companion-r12.from-r10.mcfd"
        files = [asset(delta, tag=tag), asset("heltec-t114-companion-r12.from-r11.mcfd", tag=tag),
                 asset("heltec-t114-companion.uf2", tag=tag), asset(delta, repo=catalog.MESHCORE_RS, tag=tag)]
        result = catalog.parse_omcasm([release(*files, tag=tag)], device)
        self.assertEqual([delta], [item["name"] for item in result["assets"]])
        self.assertEqual(0, result["recommended"])
        self.assertEqual(catalog.OMCASM, result["assets"][0]["source"])

    def test_offline_lists_only_selected_repository(self):
        short, standard = "t114-companion.uf2", "heltec-t114-companion.uf2"
        om_index = [release(asset(short), asset(standard, repo=catalog.MESHCORE_RS))]
        rs_index = [release(asset(standard, repo=catalog.MESHCORE_RS))]
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(library, "fetch", return_value=json.dumps(om_index).encode()):
                library.index(directory, source=catalog.OMCASM)
            with patch.object(library, "fetch", return_value=json.dumps(rs_index).encode()):
                library.index(directory)
            with patch.object(catalog, "fetch", return_value=sample_uf2()):
                library.sync("v1", 7, 2, directory, source=catalog.OMCASM)
                library.sync("v1", 7, 2, directory)
            context = {"board": 7, "formats": [".uf2"]}
            rs, = library.saved(context, directory)["files"]
            om, = library.saved(dict(context, source=catalog.OMCASM), directory)["files"]
            self.assertEqual(standard, rs["name"])
            self.assertEqual(short, om["name"])
            self.assertIn("library-omcasm", Path(om["path"]).parts)
            self.assertEqual(Path(om["path"]), library.verify(om["path"], om["digest"], directory))

    def test_download_checks_uf2_and_separates_sources(self):
        selected, = catalog.parse_omcasm([release(asset())], self.target)["assets"]
        data = sample_uf2()
        selected["digest"] = "sha256:" + hashlib.sha256(data).hexdigest()
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(catalog, "fetch", return_value=data):
                output = catalog.download(selected, directory)
            self.assertEqual("omcasm", output.relative_to(Path(directory).resolve()).parts[0])
            self.assertEqual(data, output.read_bytes())
        with self.assertRaises(ValueError):
            catalog.validate_firmware(selected, sample_uf2(family=0xDEADBEEF))
        with self.assertRaises(ValueError):
            catalog.validate_firmware(selected, sample_uf2(address=0))
        with self.assertRaises(ValueError):
            catalog.asset_url(dict(selected, url=selected["url"].replace(catalog.OMCASM, catalog.MESHCORE_RS)))
        with self.assertRaises(ValueError):
            catalog.asset_url(dict(selected, source="untrusted/firmware"))


if __name__ == "__main__":
    unittest.main()
