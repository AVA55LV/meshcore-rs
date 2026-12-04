"""Additional Windows regressions: no actual programming, RF or user data."""
import asyncio
import binascii
import hashlib
import pathlib
import struct
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import nrf_flash
import ota_app
import serial
import usb_flash

class LoopbackTest(unittest.IsolatedAsyncioTestCase):
    async def test_tcp_fragmented_response_and_ui_protocol(self):
        async def handler(r,w):
            try:
                assert await r.readexactly(6)==b'<\x03\x00abc'
                for part in (b'>',b'\x03',b'\x00x',b'yz'):
                    w.write(part)
                    await w.drain()
                    await asyncio.sleep(.01)
            finally:
                w.close()
                await w.wait_closed()
        srv=await asyncio.start_server(handler,'127.0.0.1',0)
        async with srv:
            link=await ota_app.TcpLink.open('127.0.0.1:'+str(srv.sockets[0].getsockname()[1]))
            try:
                await link.send(b'abc')
                self.assertEqual(await asyncio.wait_for(link.frames.get(),2),b'xyz')
            finally:
                await link.close()

    def test_serial_loop_and_esp_backend(self):
        self.assertIn("heltec-v4",usb_flash.CHIPS)
        with serial.serial_for_url("loop://",115200,timeout=1,write_timeout=1) as port:
            self.assertEqual(port.write(b'meshcore\0'),9)
            self.assertEqual(port.read(9),b'meshcore\0')

class UsbUf2FileTest(unittest.TestCase):
    def test_uf2_accepted_for_matching_fake_drive_and_exported(self):
        with tempfile.TemporaryDirectory() as location:
            root=pathlib.Path(location).resolve()
            target=root/'drive'; target.mkdir()
            (target/'INFO_UF2.TXT').write_text('UF2 Bootloader 2.6.1\nModel: Heltec T096\nSoftDevice: S140 6.1.1\n')
            raw=struct.pack('<II',0x20040000,nrf_flash.APP_START+9)+b'\x00\xbf\x00\xbf'
            trailer=b'MCRS-NRF'+struct.pack('<III',len(raw),nrf_flash.APP_START,0x52840)+bytes(12)+hashlib.sha256(raw).digest()
            payload=raw+trailer
            block=struct.pack('<8I',0x0A324655,0x9E5D5157,0x2000,nrf_flash.APP_START,len(payload),0,1,0xADA52840)
            block+=payload.ljust(476,b'\0')+struct.pack('<I',0x0AB16F30)
            source=root/'heltec-t096-companion.uf2'; source.write_bytes(block)
            with self.assertRaises(ValueError): nrf_flash.inspect_uf2_drive(target)
            with patch('nrf_flash.os.path.ismount', side_effect=lambda path: pathlib.Path(path)==target):
                with self.assertRaises(ValueError):
                    nrf_flash.write_uf2(source,target,'heltec-t114')
                self.assertFalse((target/'UPDATE.UF2').exists())
                progress=[]
                nrf_flash.write_uf2(source,target,'heltec-t096',log=lambda msg: None,progress=lambda a,b: progress.append((a,b)))
                self.assertEqual(progress,[(0,512),(512,512)])
                with self.assertRaises(OSError):
                    nrf_flash.write_uf2(source,target,'heltec-t096')
            self.assertEqual((target/'UPDATE.UF2').read_bytes(),block)
            out=root/'firmware.zip'
            nrf_flash.export_dfu_zip(source,out)
            with zipfile.ZipFile(out) as z:
                self.assertEqual(z.read('firmware.bin'),payload)
                self.assertEqual(struct.unpack_from('<H',z.read('firmware.dat'),12)[0],binascii.crc_hqx(payload,0xFFFF))
