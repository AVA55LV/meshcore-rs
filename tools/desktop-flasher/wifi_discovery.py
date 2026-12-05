"""Small, bounded DNS-SD browser for local MeshCore Wi-Fi companions.

Run only after the user presses Find. This sends mDNS questions to a
single multicast address; it does not scan addresses or connect to a node.
"""
from ipaddress import IPv4Address, IPv4Network
import secrets
import socket
import struct
import time

MDNS = ("224.0.0.251", 5353)
SERVICE = (b"_meshcore", b"_tcp", b"local")
A, PTR, TXT, SRV = 1, 12, 16, 33
LAN = tuple(map(IPv4Network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16")))
MAX_DEVICES = 24


def local_address(value):
    try:
        addr = IPv4Address(value)
    except ValueError:
        return False
    return any(addr in network for network in LAN)


def dns_name(data, offset):
    labels, seen = [], set()
    end = None
    size = 1
    while offset not in seen and offset < len(data) and len(seen) < 128:
        seen.add(offset)
        length = data[offset]
        offset += 1
        if not length:
            return tuple(labels), end if end is not None else offset
        if length & 0xC0 == 0xC0:
            if offset >= len(data):
                break
            target = ((length & 0x3F) << 8) | data[offset]
            if target >= offset - 1:
                break
            if end is None:
                end = offset + 1
            offset = target
            continue
        if length > 63 or offset + length > len(data):
            break
        size += length + 1
        if size > 255:
            break
        labels.append(data[offset:offset+length])
        offset += length
    raise ValueError("Malformed DNS name")


def question(transaction, labels, kind):
    wire_name = b"".join(bytes((len(label),)) + label for label in labels) + bytes(1)
    return struct.pack("!6H", transaction, 0, 1, 0, 0, 0) + wire_name + struct.pack("!2H", kind, 1)


def records(data, ids):
    if not 12 <= len(data) <= 9000:
        return []
    tx, flags, nq, a, ns, ar = struct.unpack_from("!6H", data)
    if flags & 0xf80f != 0x8000 or tx not in ids or nq > 8 or a + ns + ar > 120:
        return []
    p = 12
    out = []
    try:
        for _ in range(nq):
            _, p = dns_name(data, p)
            p += 4
        for _ in range(a + ns + ar):
            owner, p = dns_name(data, p)
            kind, cls, ttl, length = struct.unpack_from("!HHIH", data, p)
            p += 10
            end = p + length
            if end > len(data):
                raise ValueError("Truncated DNS record")
            if ttl and cls & 0x7fff == 1 and owner[-1:] in ((b"local",), (b"LOCAL",)):
                k = tuple(label.lower() for label in owner)
                if kind == PTR and k == SERVICE:
                    target, after = dns_name(data, p)
                    if after == end and len(target) == 4 and tuple(x.lower() for x in target[1:]) == SERVICE:
                        out.append((kind, k, target))
                elif kind == SRV and len(k) == 4 and k[1:] == SERVICE and length >= 7:
                    port, = struct.unpack_from("!H", data, p+4)
                    host, after = dns_name(data, p+6)
                    host = tuple(x.lower() for x in host)
                    if after == end and port and 2 <= len(host) <= 8 and host[-1:] == (b"local",):
                        out.append((kind, k, (host, port)))
                elif kind == A and length == 4:
                    addr = str(IPv4Address(data[p:end]))
                    if local_address(addr):
                        out.append((kind, k, addr))
                elif kind == TXT and len(k) == 4 and k[1:] == SERVICE:
                    cur = p
                    while cur < end:
                        size = data[cur]
                        cur += 1
                        if cur + size > end:
                            break
                        prop = data[cur:cur+size]
                        if prop.startswith(b"node-name="):
                            out.append((kind, k, prop[10:]))
                            break
                        cur += size
            p = end
    except (ValueError, struct.error):
        return []
    return out


class Results:
    def __init__(self):
        self.instances = {}
        self.services = {}
        self.addresses = {}
        self.names = {}

    def add(self, rows):
        for kind, k, value in rows:
            if kind == PTR and len(self.instances) < 2 * MAX_DEVICES:
                self.instances.setdefault(tuple(x.lower() for x in value), value[0])
            elif kind == SRV and len(self.services) < 2 * MAX_DEVICES:
                self.services.setdefault(k, value)
            elif kind == A and len(self.addresses) < 2 * MAX_DEVICES:
                self.addresses.setdefault(k, value)
            elif kind == TXT and len(self.names) < 2 * MAX_DEVICES:
                self.names.setdefault(k, value)

    def followups(self):
        for k in self.instances:
            if k not in self.services:
                yield k, SRV
            else:
                host, _port = self.services[k]
                if host not in self.addresses:
                    yield host, A

    def devices(self):
        found = {}
        for k, label in self.instances.items():
            service = self.services.get(k)
            if not service:
                continue
            host, port = service
            addr = self.addresses.get(host)
            if not addr:
                continue
            name = self.names.get(k, label).decode("utf-8", "replace")
            name = "".join(c for c in name if c.isprintable()).strip()[:64] or "MeshCore"
            found.setdefault((addr, port), dict(name=name, host=addr, port=port))
        return sorted(found.values(), key=lambda d: (d["name"].casefold(), d["host"], d["port"]))[:MAX_DEVICES]


def discover(timeout=3.0):
    """Legacy unicast queries from an ephemeral port, no bind to a shared 5353."""
    result = Results()
    ids, sent = set(), set()
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind(("0.0.0.0", 0))
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 255)
        sock.settimeout(.22)

        def ask(labels, kind):
            tx = secrets.randbelow(65535) + 1
            while tx in ids:
                tx = secrets.randbelow(65535) + 1
            ids.add(tx)
            sock.sendto(question(tx, labels, kind), MDNS)

        deadline = time.monotonic() + min(max(timeout, .3), 5.0)
        again = time.monotonic() + .6
        ask(SERVICE, PTR)
        for _ in range(160):
            now = time.monotonic()
            if now >= deadline:
                break
            if now >= again:
                ask(SERVICE, PTR)
                again = deadline + 1
            try:
                packet, (ip, port) = sock.recvfrom(9001)
            except socket.timeout:
                continue
            if port != 5353 or not local_address(ip):
                continue
            result.add(records(packet, ids))
            for key, kind in result.followups():
                if len(sent) >= 2 * MAX_DEVICES:
                    break
                if (key, kind) not in sent:
                    sent.add((key, kind))
                    ask(key, kind)
    return result.devices()
