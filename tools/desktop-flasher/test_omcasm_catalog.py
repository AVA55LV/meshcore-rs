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
        fetch.assert_called_once_with("https://api.github.com/repos/cm4ker/omcasm/releases?per_page=20")
        self.assertEqual([], result["assets"])
        self.assertIsNone(result["recommended"])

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
