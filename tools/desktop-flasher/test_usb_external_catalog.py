import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import firmware_library as library


def package(source, tag, name, data=b'firmware'):
    return dict(name=name, size=len(data), digest="sha256:"+hashlib.sha256(data).hexdigest(),
                browser_download_url=f"https://github.com/{source}/releases/download/{tag}/{name}")


class ExternalCatalog(unittest.TestCase):
    def test_smartui_bin_remains_separate_from_meshcore_ota(self):
        source="YaziAranea/MeshCore"
        tag="smartui-0.22"
        data=b'firmware'
        a=package(source,tag,"Heltec_V4.3_UI_0.22-merged.bin",data)
        manifest=package(source,tag,"SmartUI_Developer_Kit_0.22.zip",data)
        spoofed=dict(a,browser_download_url=a["browser_download_url"].replace(source,"untrusted/MeshCore"))
        index=library.external_index([dict(tag_name=tag,assets=[spoofed,manifest,a])],source)
        self.assertEqual(len(index["boards"]),1)
        self.assertEqual(library.usb_catalog_files(index,0,1,False),[])
        asset,=library.usb_catalog_files(index,0,2,False)
        self.assertEqual(asset["name"],a["name"])
        with tempfile.TemporaryDirectory() as d,patch.object(library,"fetch",return_value=data):
            p=library.store_external(asset,source,Path(d))
            self.assertEqual(p.read_bytes(),data)
            self.assertIn("yaziaranea-smartui",p.parts)
            p.write_bytes(b"Changed")
            with self.assertRaises(ValueError):
                library.store_external(asset,source,Path(d))
            self.assertEqual(p.read_bytes(),b"Changed")

    def test_official_variants_and_roles_are_distinct(self):
        source="meshcore-dev/MeshCore";tag="repeater-v1.19.0"
        names=["heltec_v4_repeater-v1.19.0-a292187-merged.bin",
               "heltec_v4_r8_repeater-v1.19.0-a292187-merged.bin",
               "heltec_v4_room_server-v1.19.0-a292187-merged.bin"]
        index=library.external_index([dict(tag_name=tag,assets=[package(source,tag,n) for n in names])],source)
        self.assertEqual(set(index["boards"].values()),{"heltec v4","heltec v4 r8"})
        self.assertEqual([x["name"] for x in library.usb_catalog_files(index,0,1,False)],names[:2])
        self.assertEqual([x["name"] for x in library.usb_catalog_files(index,0,3,False)],names[2:])

    def test_main_catalog_retains_names_formats_and_asset_urls(self):
        source=library.MESHCORE_RS;tag="release-r123"
        name="heltec-v4-repeater-0.9.0-r123.mcfw"
        releases=[dict(tag_name=tag,assets=[package(source,tag,name)])]
        import json
        with patch.object(library,"fetch",return_value=json.dumps(releases).encode()):
            asset,=library.usb_catalog_files(library.github_catalog_index(source),1,1,False)
            self.assertEqual(asset["name"],name)
            self.assertEqual(asset["format"],".mcfw")
            self.assertEqual(asset["url"],releases[0]["assets"][0]["browser_download_url"])
