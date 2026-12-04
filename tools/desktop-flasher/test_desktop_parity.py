import asyncio
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import desktop_connections as discovery
import firmware_catalog as catalog
import ota_app
from nrf_flash import DFU


class BluetoothDiscoveryTest(unittest.IsolatedAsyncioTestCase):
    async def test_streams_and_merges_conflicts_before_waiting(self):
        stop = threading.Event()
        seen = []

        class FakeScanner:
            def __init__(self, callback):
                self.callback = callback

            async def __aenter__(self):
                dev = SimpleNamespace(address="test", name="MeshCore cached")
                self.callback(dev, SimpleNamespace(local_name="T114-DFU", service_uuids=[DFU]))
                self.callback(dev, SimpleNamespace(local_name=None, service_uuids=[discovery.NUS]))
                return self

            async def __aexit__(self, *_):
                pass

        def on_row(row):
            seen.append(row)
            if row["kind"] == "ambiguous":
                stop.set()

        with patch("bleak.BleakScanner", FakeScanner):
            rows = await asyncio.wait_for(discovery.scan_bluetooth(on_row, timeout=10, stop_event=stop), 0.5)
        self.assertEqual([item["kind"] for item in seen], ["dfu", "ambiguous"])
        self.assertEqual(seen[0]["board"], "heltec-t114")
        self.assertEqual(rows[0]["kind"], "ambiguous")
        self.assertIsNone(rows[0]["board"])

    async def test_cached_name_cannot_assert_dfu(self):
        device = SimpleNamespace(address="test", name="AdaDFU")
        adv = SimpleNamespace(local_name=None, service_uuids=[])
        self.assertIsNone(discovery.Evidence.from_advertisement(device, adv).kind)
        adv.local_name = "Unrelated demo DFU"
        self.assertIsNone(discovery.Evidence.from_advertisement(device, adv).kind)


class PostRebootVerificationTest(unittest.IsolatedAsyncioTestCase):
    expected = ota_app.ExpectedFirmware(7, 2, 290, 4096, "0102030405060708", b"k"*32)
    observation = dict(board=7, role=2, build=290, running_size=4096, base_hash="0102030405060708")

    async def test_read_only_probe_retries_old_version_and_reuses_endpoint(self):
        endpoint = SimpleNamespace(ble="original")
        replies = iter([(dict(self.observation, build=287), self.expected.identity),
                        (self.observation, self.expected.identity)])
        seen = []

        async def sample(args, require_identity):
            self.assertTrue(require_identity)
            seen.append(args.ble)
            return next(replies)

        state = await ota_app.verify_after_reboot(endpoint, self.expected, delay=0, observe=sample)
        self.assertEqual(state, "confirmed")
        self.assertEqual(seen, ["original", "original"])

    async def test_unknown_hash_never_becomes_confirmed(self):
        self.assertEqual(self.expected.compare(dict(self.observation, base_hash="0000000000000000"),
                                               self.expected.identity), "unknown")
        self.assertEqual(self.expected.compare(self.observation, b"z"*32), "wrong_target")
        self.assertEqual(self.expected.compare(self.observation, None), "unknown")
        self.assertEqual(self.expected.compare(dict(self.observation, role=1), self.expected.identity), "wrong_target")


class CatalogVersionTest(unittest.TestCase):
    def test_latest_state_checks_publishable_assets_even_when_no_applicable_delta(self):
        def release(build, name, test=False):
            tag = f"v1.0-r{build}"
            return dict(tag_name=tag, prerelease=test, assets=[dict(name=name, size=600,
                browser_download_url=f"https://github.com/{catalog.MESHCORE_RS}/releases/download/{tag}/{name}")])

        installed = release(287, "heltec-t114-companion.uf2")
        wrong_base = release(290, "heltec-t114-companion-r290.from-r289.mcfd", True)
        different_role = release(291, "heltec-t114-repeater.uf2")
        device = dict(board=7, role=2, build=287, capacity=8192, running_size=8192, base_hash="0102030405060708")
        self.assertTrue(catalog.parse([installed, different_role], device)["latest_installed"])
        result = catalog.parse([installed, wrong_base], device)
        self.assertFalse(result["latest_installed"])
        self.assertFalse(result["assets"])
        self.assertFalse(catalog.parse([], device)["latest_installed"])
