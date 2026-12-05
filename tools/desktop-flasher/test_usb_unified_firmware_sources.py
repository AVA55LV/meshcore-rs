import hashlib
import pathlib
import struct
import tempfile
import unittest
from unittest.mock import patch
import zlib

import firmware_catalog as cat
import firmware_library as lib
import usb_flash


class UnifiedFirmwareSources(unittest.TestCase):
    def test_native_bin_metadata(self):
        names=("heltec-v4-repeater.bin","mesh-pocket-companion.uf2","t114-companion.bin","promicro-installer.bin")
        tag="latest-test"
        metadata=[dict(name=n,size=128,digest="sha256:"+"a"*64,
            browser_download_url=f"https://github.com/{cat.OMCASM}/releases/download/{tag}/{n}") for n in names]
        versions=lib.build_index([dict(tag_name=tag,prerelease=True,assets=metadata)],cat.OMCASM)
        d=dict(source=cat.OMCASM,versions=versions)
        assets=lib.usb_catalog_files(d,0,0,True)
        self.assertEqual([a["name"] for a in assets],list(names))
        self.assertFalse(assets[0]["export_only"])
        self.assertTrue(assets[2]["export_only"] and assets[3]["export_only"])
        self.assertEqual(len(lib.usb_catalog_files(d,1,1,True)),1)

    def test_external_cache_can_reopen_but_not_attach(self):
        source="meshcore-dev/MeshCore"
        name="Heltec_T114_companion_radio_ble-v1.19.0.zip"
        data=b"fixture"
        tag="v1.19.0"
        digest="sha256:"+hashlib.sha256(data).hexdigest()
        asset=dict(name=name,size=len(data),digest=digest,url=f"https://github.com/{source}/releases/download/{tag}/{name}",
                   source=source,tag=tag,prerelease=False,board=1,role=2)
        with tempfile.TemporaryDirectory() as root, patch.object(lib,"fetch",return_value=data):
            p=lib.store_external(asset, source, root)
            self.assertEqual(lib.verify(p,digest,root,source=source),p)
            with self.assertRaises(ValueError):
                lib.verify(p,digest,root,source=cat.OMCASM)
            for ctx in (dict(usb=True),dict(usb=False,formats=(".mcfw",))):
                files=lib.saved(dict(ctx,source=source,browse_all=True),root)["files"]
                self.assertEqual(p.name,files[0]["name"])
                self.assertTrue(files[0]["export_only"])
                self.assertFalse(files[0]["enabled"])

    def test_esp_app_slots(self):
        table={"meta":(1,0,0xe000,0x2000),"slot0":(0,16,0x10000,0x300000),
               "slot1":(0,17,0x310000,0x300000)}
        blank=b"\xff"*8192
        def records(seq,state=2):
            return struct.pack("<I20xII",seq,state,zlib.crc32(struct.pack("<I",seq),0xffffffff))+blank[32:]
        self.assertEqual(usb_flash.plan_app_bin(table,0x800000,0x40000,blank),(0x10000,None))
        self.assertEqual(usb_flash.plan_app_bin(table,0x800000,0x40000,records(1)),(0x310000,(0xe000,1,2)))
        self.assertEqual(usb_flash.plan_app_bin(table,0x800000,0x40000,records(2)),(0x10000,(0xe000,1,3)))
        with self.assertRaises(ValueError):
            usb_flash.plan_app_bin(table,0x800000,0x40000,records(1,1))
        with self.assertRaises(ValueError):
            usb_flash.plan_app_bin(table,0x400000,0x40000,blank)


if __name__=="__main__":
    unittest.main()
