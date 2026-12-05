"""Regression tests for startup and lifetime of asynchronous USB discovery."""
import subprocess
import sys
import threading
import time
import tkinter as tk
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import app


class TkStartupTest(unittest.TestCase):
    def test_usb_identity_describes_interface_not_board(self):
        from types import SimpleNamespace
        import app
        port=SimpleNamespace(device="COM7", description="USB Serial Device (COM7)", vid=0x303a, pid=0x1001)
        self.assertEqual(app.usb_port_label(port), "USB JTAG/serial debug unit (COM7)")
        port.vid=0xaaaa
        self.assertEqual(app.usb_port_label(port), "USB Serial Device (COM7)")

    def test_cold_import_does_not_load_transports(self):
        subprocess.run([sys.executable, "-c",
                        "import app,sys;"
                        "assert not set(sys.modules)&{'esptool','usb_flash','ota_app','nrf_flash','desktop_connections'}"],
                       check=True)

    def test_slow_usb_is_nonblocking_single_flight_and_stale_result_ignored(self):
        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"Tk display unavailable: {exc}")
        self.addCleanup(root.destroy)
        enter, release = threading.Event(), threading.Event()

        def ports():
            enter.set()
            release.wait(5)
            return [SimpleNamespace(description="fixture", device="test-dev")]

        with patch("app.list_ports.comports", side_effect=ports) as search:
            try:
                ui = app.Flasher(root)
                self.assertTrue(enter.wait(1) and not release.is_set())
                marker = []
                root.after_idle(lambda: marker.append(True))
                root.update()
                self.assertEqual(marker, [True])
                ui.ports(show_result=True)
                self.assertEqual(search.call_count, 1)
                ui.pick_mode(app.TCP)
                ui.address.set("sample.invalid:5000")
                release.set()
                until = time.monotonic() + 1.5
                while ui.port_search is not None and time.monotonic() < until:
                    root.update()
                    time.sleep(.01)
                self.assertIsNone(ui.port_search)
                self.assertEqual(ui.address.get(), "sample.invalid:5000")
                self.assertNotIn("test-dev", ui.labels.values())
            finally:
                release.set()
                for timer in root.tk.splitlist(root.tk.call("after", "info")):
                    root.after_cancel(timer)

    def test_usb_results_do_not_replace_busy_selection(self):
        ui = SimpleNamespace(port_search=1, busy=True, disk=None)
        app.Flasher.ports_finished(ui, 1, {"placeholder": "port"}, None)
        self.assertIsNone(ui.port_search)


if __name__ == "__main__":
    unittest.main()
