import asyncio
import ctypes as C
import unittest
from unittest.mock import patch

import win_gatt as w
import nrf_flash


def characteristic(value, *, write=False, packet=False, notify=False):
    c = w.Characteristic()
    c.uuid.value.long = w.guid(value)
    c.value, c.handle = 9, 8
    c.write, c.write_no_response, c.notify = write, packet, notify
    return c


class ApiFixture:
    def __init__(self):
        self.opened, self.closed, self.writes, self.config = [], [], [], []
        self.chars = object()
        self.descs = object()
        self.event_receiver = None

    def radio_present(self):
        return True

    def paths(self, interface):
        addr = "01:23:45:67:89:AB"
        if interface == w.DFU:
            return [(addr, "dfu-path", "DFU Interface")]
        if interface == w.DEVICE:
            return [(addr, "parent-path", "Loader"), ("FF:EE:DD:CC:BB:AA", "other", "Other")]
        return []

    def open_file(self, path, *args):
        self.opened.append(path)
        return 47

    def array(self, fn, args, expected):
        if fn is self.chars:
            return (characteristic(nrf_flash.CONTROL, write=True, notify=True),
                    characteristic(nrf_flash.PACKET, packet=True))
        d = w.Descriptor()
        d.kind, d.uuid.short, d.uuid.value.short = 2, 1, 0x2902
        return (d,)

    def set_char(self, h, char, data, context, flags):
        self.writes.append((C.string_at(C.addressof(data) + 4, w.LONG.from_buffer(data).value), flags))
        return 0

    def set_desc(self, h, descriptor, value, flags):
        self.config.append(tuple(C.cast(value, C.POINTER(w.DescriptorValue)).contents.union.config))
        return 0

    def callback(self, receiver):
        return receiver

    def register(self, h, typ, args, receiver, ctx, target, flags):
        C.cast(target, C.POINTER(w.PTR)).contents.value = 505
        self.event_receiver = receiver
        return 0

    def unregister(self, event, flags):
        self.closed.append(("event", event.value))
        return 0

    def close(self, handle):
        self.closed.append(("handle", handle))
        return 1


class WinGattTest(unittest.TestCase):
    def test_abi_layout(self):
        self.assertEqual((C.sizeof(w.GUID), C.sizeof(w.BtUuid), C.sizeof(w.Service),
                          C.sizeof(w.Characteristic), C.sizeof(w.Descriptor), C.sizeof(w.Registration),
                          C.sizeof(w.DescriptorValue)), (16, 20, 24, 36, 32, 40, 80))

    def test_paths_and_inventory(self):
        addr = "01:23:45:67:89:AB"
        self.assertEqual(w.path_address(r'\\?\BTHLEDevice#{some-service}_Dev_0123456789ab#pnp'), addr)
        self.assertIsNone(w.path_address("Other#NotDev_0123456789ab"))
        self.assertEqual(w.inventory(ApiFixture()), [dict(address=addr, name="Loader", kind="dfu", board=None)])

    def test_explains_no_radio_and_no_pairing_separately(self):
        api = ApiFixture()
        with patch.object(api, "paths", return_value=[]):
            with self.assertRaisesRegex(w.Unavailable, "сопряжённых"):
                w.inventory(api)
            with patch.object(api, "radio_present", return_value=False):
                with self.assertRaisesRegex(w.Unavailable, "не видит"):
                    w.inventory(api)

    def test_selected_loader_notify_and_write(self):
        api = ApiFixture()
        s = w.Session("01:23:45:67:89:ab", w.DFU, api=api)
        s.connect()
        ctl, pkt = s.require(nrf_flash.CONTROL, nrf_flash.PACKET)
        self.assertEqual(api.opened, ["dfu-path"])
        one = []
        s.subscribe(ctl, one.append)
        raw = C.create_string_buffer(b"\x03\x00\x00\x00\x10\x02\x01")
        notice = w.Notification(ctl.value, 7, C.addressof(raw))
        api.event_receiver(0, C.addressof(notice), None)
        self.assertEqual(one, [b"\x10\x02\x01"])
        notice.size = 6
        api.event_receiver(0, C.addressof(notice), None)
        self.assertEqual(len(one), 1)
        s.write(ctl, b"\x06")
        s.write(pkt, b"abc", False)
        with self.assertRaises(OSError):
            s.write(pkt, b"abc", True)
        s.close()
        self.assertEqual(api.writes, [(b"\x06", 0), (b"abc", 0x20)])
        self.assertEqual(api.config, [(1, 0), (0, 0)])
        self.assertEqual(api.closed, [("event", 505), ("handle", 47)])

    def test_no_matching_address_never_opens_unrelated(self):
        api = ApiFixture()
        s = w.Session("FF:EE:DD:CC:BB:01", w.DFU, api=api)
        with self.assertRaises(w.Unavailable):
            s.connect()
        self.assertFalse(api.opened)

    def test_paired_dfu_reuses_existing_update_protocol(self):
        from unittest.mock import AsyncMock
        api = ApiFixture()
        s = w.Session("01:23:45:67:89:AB", w.DFU, api=api)

        async def protocol(image, control, packet, notice, log, *, progress):
            self.assertEqual(image, b"simulated UF2")
            await control(b"\x01\x04")
            await packet(b"simulated chunk")
            raw = C.create_string_buffer(b"\x03\x00\x00\x00\x10\x01\x01")
            event = w.Notification(9, 7, C.addressof(raw))
            api.event_receiver(0, C.addressof(event), None)
            self.assertEqual(await notice(), b"\x10\x01\x01")

        transfer = AsyncMock(side_effect=protocol)
        with patch.object(w, "selected", return_value=True), patch.object(w, "Session", return_value=s), \
                patch.object(nrf_flash, "_check_board"), \
                patch.object(nrf_flash, "_read_uf2", return_value=(None, b"simulated UF2")), \
                patch.object(nrf_flash, "_transfer_legacy", transfer):
            asyncio.run(nrf_flash.install_dfu(s.address, "demo.uf2", "heltec-t114"))
        transfer.assert_awaited_once()
        self.assertEqual(api.writes, [(b"\x01\x04", 0), (b"simulated chunk", 0x20)])
        self.assertEqual(api.closed, [("event", 505), ("handle", 47)])

    def test_reset_emits_only_reset(self):
        api = ApiFixture()
        s = w.Session("01:23:45:67:89:AB", w.DFU, api=api)
        with patch.object(w, "selected", return_value=True), patch.object(w, "Session", return_value=s):
            asyncio.run(nrf_flash.reset_dfu(s.address, log=lambda _: None))
        self.assertEqual(api.writes, [(b"\x06", 0)])
        self.assertEqual(api.closed, [("handle", 47)])

if __name__ == "__main__":
    unittest.main()
