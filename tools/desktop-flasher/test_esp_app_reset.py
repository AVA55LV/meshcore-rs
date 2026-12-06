"""Scoped app-only reset: written bytes, layout rejection and write/verify ordering."""
from contextlib import contextmanager
import hashlib
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import usb_flash as usb


class ScopedResetTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.image=Path(self.temp.name)/"heltec-v4-companion.bin"
        self.image.write_bytes(b"fixture")
        self.table=(usb.FACTORY_IMAGES/"heltec-v4.bin").read_bytes()[0x8000:0x9000]
        self.parts=usb.layout(self.table,"heltec-v4")
        self.args=SimpleNamespace(port="COMfixture", image=self.image,new_node=False,check=False,reset_app_data=True)

    def test_exact_supported_layouts_and_unsupported_rejection(self):
        for board,(chip,_) in usb.CHIPS.items():
            raw=(usb.FACTORY_IMAGES/(board+".bin")).read_bytes()[0x8000:0x9000]
            cap=max(p[2]+p[3] for p in usb.layout(raw,board).values())
            self.assertEqual([x[0] for x in usb.plan_app_data_reset(raw,chip,cap)],
                             ["nvs","meshcore","companion"])
            with self.assertRaises(ValueError):
                usb.plan_app_data_reset(raw,chip,cap-1)
        wrong=bytearray(self.table)
        wrong[12]^=1
        with self.assertRaises(ValueError):
            usb.plan_app_data_reset(wrong,"ESP32-S3",16<<20)
        with self.assertRaises(ValueError):
            usb.plan_app_data_reset(self.table,"ESP32-C6",16<<20)

    def simulate(self,*,reset=True,invalid=False,fail_write=False,fail_verify=False):
        self.args.reset_app_data=reset
        events=[]
        class Stub:
            def read_flash(_, at, count):
                if at==0x8000:
                    return b"\xff"*count if invalid else self.table
                self.assertEqual((at,count),(0xe000,8192))
                return b"\xff"*count
            def erase_region(_,at,count):events.append(("erase",at,count))
            def flash_md5sum(_,at,count):
                events.append(("verify",at,count))
                return hashlib.md5((b"x" if fail_verify else b"\xff")*count).hexdigest()
        @contextmanager
        def connect(*args):yield Stub()
        def write(_,chip,address,path,**kwargs):
            events.append(("write",address,path.read_bytes()))
            if fail_write:raise ValueError("fixture write failed")
        with patch.object(usb,"connect_stub",side_effect=connect), \
             patch.object(usb.esptool,"detect_flash_size",return_value="16MB"), \
             patch.object(usb,"write_verified",side_effect=write), \
             patch.object(usb,"inspect_app_bin",return_value=("ESP32-S3",9)):
            if invalid or fail_write or fail_verify:
                with self.assertRaises(ValueError):usb.install_app_bin(self.args,b"fixture")
            else:usb.install_app_bin(self.args,b"fixture")
        return events

    def test_no_write_on_unrecognized_table_no_erase_on_failed_app(self):
        self.assertEqual(self.simulate(invalid=True),[])
        self.assertEqual(self.simulate(fail_write=True),[("write",0x10000,b"fixture")])
        self.assertEqual(self.simulate(fail_verify=True),
            [("write",0x10000,b"fixture"),("erase",0x9000,0x5000),("verify",0x9000,0x5000)])

    def test_exact_reset_ranges_and_default_path(self):
        self.assertEqual(self.simulate(reset=False),[("write",0x10000,b"fixture")])
        want=[("write",0x10000,b"fixture")]
        for n in usb.RESET_APP_DATA_PARTITIONS:
            addr,size=self.parts[n][2:]
            want.extend((("erase",addr,size),("verify",addr,size)))
        self.assertEqual(self.simulate(),want)
