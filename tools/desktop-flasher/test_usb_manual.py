import hashlib
import pathlib
import struct
import tempfile
import unittest
import zlib
from argparse import Namespace
from contextlib import contextmanager
from unittest.mock import patch
import usb_flash as flash


def record(sequence, state, chip=9):
    prefix = struct.pack("<I", sequence)
    return (prefix+b"\xff"*20+struct.pack("<II",state,zlib.crc32(prefix,0xffffffff))).ljust(4096,b"\xff")


class ManualUsb(unittest.TestCase):
    def test_only_exact_mcfw_model_role(self):
        image = b"MCFW\x01\x01\x01"
        flash.require_manual_target("rep.mcfw",image,"heltec-v4",1)
        for args in [("rep.mcfd",image,"heltec-v4",1),("rep.mcfw",image,"heltec-v3",1),
                     ("rep.mcfw",image,"heltec-v4",2)]:
            with self.assertRaises(ValueError):
                flash.require_manual_target(*args)

    def test_refuse_trial_or_empty_boot_records(self):
        valid = record(3,2) + record(2,2)
        self.assertEqual(flash.manual_slot(valid),(0,1,4))
        for bad in (b"\xff"*8192,record(3,1)+record(2,2),record(3,0)+record(2,2)):
            with self.assertRaises(ValueError):
                flash.manual_slot(bad)

    def test_writes_inactive_slot_and_activates_last(self):
        image = bytearray(b"\xff"*96)
        image[0],image[12],image[13],image[23]=0xe9,9,0,1
        image[32:36]=flash.ESP_APP_DESCRIPTOR
        image=bytes(image)
        hdr=bytearray(54)
        hdr[:7]=b"MCFW\x01\x01\x01"
        hdr[12:16]=len(image).to_bytes(4,"little")
        hdr[16:48]=hashlib.sha256(image).digest()
        parts={"ota_0":(0,16,0x10000,0x10000),"ota_1":(0,17,0x20000,0x10000),"otadata":(1,0,0xe000,8192)}
        order=[]
        class Stub:
            def read_flash(self, offset, size):
                order.append(("read",offset,size))
                return record(3,2)+record(2,2) if offset==0xe000 else image[:size]
        @contextmanager
        def rom(port,chip):
            self.assertEqual((port,chip),("COM7","ESP32-S3"))
            yield Stub()
        def verify(stub,chip,offset,path,progress=None):
            order.append(("write-verify",offset,path.read_bytes()))
        def select(stub,chip,offset,sector,seq,directory):
            order.append(("select",offset,sector,seq))
        with tempfile.TemporaryDirectory() as td, patch.multiple(flash,connect_stub=rom,
                layout=lambda *_: parts,validate_esp_image=lambda *_:len(image),
                write_verified=verify,select_boot_slot=select), patch.object(flash.esptool,"detect_flash_size",return_value="8MB"):
            p=pathlib.Path(td)/"test.mcfw";p.write_bytes(hdr+image)
            args=Namespace(port="COM7",image=p,manual_board="heltec-v4",manual_role=1,check=True)
            flash.install(args)
            self.assertFalse(any(x[0] in ("write-verify","select") for x in order))
            args.check=False
            flash.install(args)
            self.assertEqual(order[-2:],[("write-verify",0x20000,image),("select",0xe000,1,4)])
            with patch.object(flash,"write_verified",side_effect=ValueError("cable dropped")), patch.object(flash,"select_boot_slot") as select_slot:
                with self.assertRaisesRegex(ValueError,"cable dropped"):
                    flash.install(args)
                select_slot.assert_not_called()
