"""Adapter-free checks for the Nordic Legacy reset and Tk confirmation."""
import asyncio
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

import app
import nrf_flash


class FakeLoader:
    def __init__(self, *, service=True, control=True, packet=True, writable=True,
                 acknowledge=True, disconnect=True):
        self.address = "12:34:56:78:9A:BC"
        self.device = SimpleNamespace(address=self.address)
        self.control = SimpleNamespace(properties=["write"] if writable else []) if control else None
        self.service = SimpleNamespace(
            get_characteristic=lambda uuid: {nrf_flash.CONTROL: self.control,
                                              nrf_flash.PACKET: object() if packet else None}.get(uuid)
        ) if service else None
        self.services = SimpleNamespace(get_service=Mock(
            side_effect=lambda uuid: self.service if uuid == nrf_flash.DFU else None))
        self.acknowledge = acknowledge
        self.disconnect = disconnect
        self.callback = None
        self.is_connected = True
        self.write_gatt_char = AsyncMock(side_effect=self.write)
        self.start_notify = AsyncMock()

    async def find(self, predicate, timeout):
        assert not predicate(SimpleNamespace(address="FF:FF:FF:FF:FF:FF"), None)
        return self.device if predicate(self.device, None) else None

    def connect(self, device, disconnected_callback, timeout):
        assert device is self.device
        self.callback = disconnected_callback
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False

    async def write(self, *_args, **_kwargs):
        if self.disconnect:
            self.is_connected = False
            self.callback(self)
        if not self.acknowledge:
            raise OSError("fixture: disconnected before ACK")


class DfuResetProtocolTest(unittest.IsolatedAsyncioTestCase):
    async def run_reset(self, fake, address=None):
        output = []
        with patch("bleak.BleakScanner.find_device_by_filter", fake.find), patch("bleak.BleakClient", fake.connect):
            await nrf_flash.reset_dfu(address or fake.address.lower(), log=output.append, timeout=.1)
        return output

    async def test_only_reset_system_written_to_selected_legacy_control(self):
        fake = FakeLoader()
        output = await self.run_reset(fake)
        fake.services.get_service.assert_called_once_with(nrf_flash.DFU)
        fake.write_gatt_char.assert_awaited_once_with(fake.control, b"\x06", response=True)
        fake.start_notify.assert_not_awaited()
        self.assertIn("Проверьте", output[-1])

    async def test_no_write_to_wrong_address_or_incomplete_service(self):
        fake = FakeLoader()
        with self.assertRaisesRegex(OSError, "не найден"):
            await self.run_reset(fake, "00:00:00:00:00:00")
        fake.write_gatt_char.assert_not_awaited()
        for opts in (dict(service=False), dict(control=False), dict(packet=False), dict(writable=False)):
            with self.subTest(opts=opts):
                fake = FakeLoader(**opts)
                with self.assertRaisesRegex(OSError, "Ничего не отправлено"):
                    await self.run_reset(fake)
                fake.write_gatt_char.assert_not_awaited()

    async def test_disconnect_before_ack_is_uncertain_not_retried(self):
        fake = FakeLoader(acknowledge=False)
        with self.assertRaisesRegex(nrf_flash.DfuResetUnconfirmed, "до подтверждения"):
            await self.run_reset(fake)
        fake.write_gatt_char.assert_awaited_once()

    async def test_no_disconnect_is_not_reported_as_working_firmware(self):
        fake = FakeLoader(disconnect=False)
        output = await self.run_reset(fake)
        self.assertIn("не подтверждено", output[-1])


class DfuResetCliTest(unittest.TestCase):
    def test_windows_status_markers_distinguish_accepted_and_unconfirmed(self):
        for result, code, scope in (
            ("disconnected", 0, dict(return_value="disconnected")),
            ("still_connected", 0, dict(return_value="still_connected")),
            ("unconfirmed", 1, dict(side_effect=nrf_flash.DfuResetUnconfirmed("fixture"))),
        ):
            with self.subTest(result=result), patch("sys.argv", ["nrf_flash.py", "dfu-reset", "selected"]), \
                    patch("nrf_flash.reset_dfu", AsyncMock(**scope)) as reset, patch("builtins.print") as output:
                self.assertEqual(nrf_flash.main(), code)
                reset.assert_awaited_once_with("selected")
                self.assertEqual(output.call_args_list[0].args, ("DFU_RESET_STATUS " + result,))


class DfuResetConfirmationTest(unittest.TestCase):
    def make_ui(self, method=app.DFU, record=None):
        if record is None:
            record = {"kind": "dfu", "address": "fixture", "name": "Адресная плата"}
        gui = SimpleNamespace(busy=False, bt_launch_after_scan=None, root=object(),
                              method=Mock(), address=Mock(), dfu={"chosen": record}, launch=Mock(), notice=Mock())
        gui.method.get.return_value = method
        gui.address.get.return_value = "chosen"
        gui.selected_dfu_loader = lambda: app.Flasher.selected_dfu_loader(gui)
        return gui

    def test_explicit_target_confirmation_no_file(self):
        gui = self.make_ui()
        with patch("app.messagebox.askyesno", return_value=False) as confirm:
            app.Flasher.confirm_dfu_reset(gui)
        gui.launch.assert_not_called()
        self.assertIn("Адресная плата (fixture)", confirm.call_args.args[1])
        self.assertEqual(confirm.call_args.kwargs["default"], "no")
        with patch("app.messagebox.askyesno", return_value=True):
            app.Flasher.confirm_dfu_reset(gui)
        gui.launch.assert_called_once_with("dfu-reset", app.DFU, "fixture", "")

    def test_no_action_if_busy_normal_or_stale(self):
        normal = self.make_ui(app.BLE)
        ambiguous = self.make_ui(record={"kind": "ambiguous", "address": "fixture"})
        busy = self.make_ui()
        busy.busy = True
        for gui in (normal, ambiguous, busy):
            with patch("app.messagebox.askyesno") as confirm:
                app.Flasher.confirm_dfu_reset(gui)
            confirm.assert_not_called()
            gui.launch.assert_not_called()
        gui = self.make_ui()

        def move_target(*args, **kwargs):
            gui.dfu["chosen"] = {"kind": "dfu", "address": "other", "name": "Другая плата"}
            return True

        with patch("app.messagebox.askyesno", side_effect=move_target):
            app.Flasher.confirm_dfu_reset(gui)
        gui.launch.assert_not_called()
        gui.notice.assert_called_once()
