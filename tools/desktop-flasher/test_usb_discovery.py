import asyncio
import struct
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import ota_app

class ReadOnlyUsbDiscovery(unittest.TestCase):
    def test_scans_known_usb_only_and_returns_all_answering_ports(self):
        requests = {}
        closed = set()
        class Link:
            def __init__(self, path): self.path = path
            async def request(self, data, timeout=None):
                requests.setdefault(self.path, []).append(data)
                if self.path == 'COM8': raise RuntimeError('busy port')
                if data == bytes((22,3)):
                    return bytes(19)+b'Heltec V4'+bytes(31)+b'1.18.0'+bytes(14)
                if data == bytes((1,3,0,0,0,0,0,0)):
                    self_check.assertLessEqual(timeout, 0.4)
                    if self.path == 'COM9':
                        raise ota_app.DeviceNoReply(1)
                    return bytes(57)+"Омск/Нода".encode()+b"\0ignored"
                self_check.assertEqual(data,bytes((0xf5,)))
                return bytes((1,))+struct.pack('<I',512)+b'\0'+struct.pack('<I8sBBIB',128,b'abcdef12',1,2,136,1)
            async def close(self): closed.add(self.path)
        self_check=self
        def port(name, vid, pid): return SimpleNamespace(device=name,vid=vid,pid=pid)
        ports = [port('COM1',None,None), port('COM7',0x303a,0x1001),
                 port('COM8',0x10c4,0xea60),port('COM9',0x239a,0x8029),
                 port('COM7',0x303a,0x1001),port('COM10',0x8087,0x1234)]
        async def open_port(name, vid):
            self.assertIn(name,('COM7','COM8','COM9'))
            return Link(name)
        with patch.object(ota_app.SerialLink,'open',side_effect=open_port):
            nodes = asyncio.run(ota_app.usb_nodes(ports))
        self.assertEqual([x['port'] for x in nodes],['COM7','COM9'])
        self.assertEqual(closed,{'COM7','COM8','COM9'})
        self.assertEqual(requests['COM7'],[bytes((22,3)),bytes((0xf5,)),bytes((1,3,0,0,0,0,0,0))])
        self.assertEqual(nodes[0]['device']['role'],2)

        self.assertEqual(nodes[0]['device']['node_name'],"Омск/Нода")
        self.assertNotIn('node_name', nodes[1]['device'])
        stem=ota_app.firmware_catalog.backup_file_stem(nodes[0]['device'],"full","20261206-141500")
        self.assertEqual(stem,"Омск_Нода-1.18.0-build136-full-20261206-141500")
        self.assertEqual(ota_app.firmware_catalog.backup_file_stem({},"key-only","stamp"),"esp-key-only-stamp")
        self.assertEqual(ota_app.read_self_name(b"short"),"")
