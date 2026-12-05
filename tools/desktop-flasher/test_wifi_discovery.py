"""DNS-SD fixtures with no real LAN or access to a radio."""
import ipaddress
import socket
import struct
import unittest
from unittest.mock import patch
import wifi_discovery as wifi


def name(*labels):
    return b"".join(bytes((len(label),))+label for label in labels)+b"\x00"


def answer(owner, kind, value, ttl=120):
    return owner+struct.pack("!HHIH",kind,1,ttl,len(value))+value


def response(tx, rows):
    return struct.pack("!6H",tx,0x8400,0,len(rows),0,0)+b"".join(rows)


def announcement(tx, addr="192.168.4.20", base=None, ttl=120):
    srvname = name(*(base or wifi.SERVICE))
    z=b"\xc0\x0c"             # owner of first resource record, known PTR target suffix
    service_label = b"\x05Node1"+z
    host = name(b"node", b"local")
    txt = b"node-name=Mesh A"
    return response(tx, [
        answer(srvname,wifi.PTR,service_label,ttl),
        answer(service_label,wifi.SRV,struct.pack("!HHH",0,0,5007)+host),
        answer(service_label,wifi.TXT,bytes((len(txt),))+txt),
        answer(host,wifi.A,ipaddress.IPv4Address(addr).packed),
    ])


class BrowseTest(unittest.TestCase):
    def results(self, data, ids=(1234,)):
        r=wifi.Results()
        r.add(wifi.records(data,set(ids)))
        return r.devices()

    def test_reads_compressed_names_and_advertised_port(self):
        blob=announcement(1234)
        self.assertEqual(self.results(blob),[dict(name="Mesh A",host="192.168.4.20",port=5007)])
        self.assertEqual(self.results(blob[:-1]),[])
        self.assertEqual(self.results(blob,(1235,)),[])

    def test_ignores_non_meshcore_expired_public_and_pointer_loop(self):
        self.assertFalse(self.results(announcement(1234,base=(b"_http",b"_tcp",b"local"))))
        self.assertFalse(self.results(announcement(1234,addr="8.8.8.8")))
        self.assertFalse(self.results(announcement(1234,ttl=0)))
        self.assertFalse(self.results(response(1234,[answer(b"\xc0\x0c",wifi.A,b"\x01\x02\x03\x04")])))

    def test_followup_addresses_are_still_multicast_and_no_tcp(self):
        sent=[]
        service=(b"Mesh",)+wifi.SERVICE
        host=(b"node",b"local")

        class Socket:
            def __enter__(self): return self
            def __exit__(self,*_): pass
            def bind(self,*_): pass
            def setsockopt(self,*_): pass
            def settimeout(self,*_): pass
            def sendto(self, packet, endpoint):
                sent.append((packet, endpoint))
            def recvfrom(self, _max):
                tx, = struct.unpack_from("!H",sent[-1][0])
                if len(sent)==1:
                    rows=[answer(name(*wifi.SERVICE),wifi.PTR,name(*service))]
                elif len(sent)==2:
                    rows=[answer(name(*service),wifi.SRV,struct.pack("!HHH",0,0,6001)+name(*host))]
                else:
                    rows=[answer(name(*host),wifi.A,b"\xc0\xa8\x01\x70")]
                return response(tx,rows), ("192.168.1.112",5353)

        with patch.object(wifi.socket,"socket",return_value=Socket()) as factory:
            self.assertEqual(wifi.discover(.35),[dict(name="Mesh",host="192.168.1.112",port=6001)])
        factory.assert_called_once_with(socket.AF_INET,socket.SOCK_DGRAM)
        self.assertEqual([item[1] for item in sent],[wifi.MDNS]*3)
        self.assertEqual([struct.unpack("!H",p[-4:-2])[0] for p,_ in sent],[wifi.PTR,wifi.SRV,wifi.A])


if __name__ == "__main__":
    unittest.main()
