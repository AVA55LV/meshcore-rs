"""One discovery stream for working MeshCore devices and Nordic Legacy DFU."""
import asyncio
from dataclasses import dataclass

from ble_scan import BluetoothScanUnavailable, unavailable_message
from nrf_flash import DFU, _advertised_board, _normalized

NUS = "6e400001-b5a3-f393-e0a9-e50e24dcca9e"
LOADER_NAMES = {"adadfu", "dfu", "dfutarg", "nordicdfu", "nordicdfutarg", "nrf52dfu"}


@dataclass(frozen=True)
class Evidence:
    uart: bool = False
    dfu: bool = False
    running_name: bool = False
    loader_name: bool = False
    boards: frozenset = frozenset()

    @classmethod
    def from_advertisement(cls, device, advertisement):
        local = advertisement.local_name or ""
        cached = device.name or ""
        services = {str(uuid).lower() for uuid in advertisement.service_uuids}
        board = _advertised_board(local)
        return cls(NUS in services, DFU in services, (local or cached).lower().startswith("meshcore"),
                   bool(board or _normalized(local) in LOADER_NAMES),
                   frozenset((board,)) if board else frozenset())

    def merge(self, other):
        return Evidence(self.uart or other.uart, self.dfu or other.dfu,
                        self.running_name or other.running_name, self.loader_name or other.loader_name,
                        self.boards | other.boards)

    @property
    def kind(self):
        if (len(self.boards) > 1 and (self.dfu or not self.uart)) or (self.uart and self.dfu):
            return "ambiguous"
        if self.dfu:
            return "dfu"
        if self.uart:
            return "meshcore"
        if self.running_name and self.loader_name:
            return "ambiguous"
        if self.loader_name:
            return "dfu"
        if self.running_name:
            return "meshcore"
        return None


async def scan_bluetooth(callback=None, timeout=10, stop_event=None):
    """Report changed rows immediately; a stop event releases the adapter for an early probe."""
    import win_gatt
    if win_gatt.selected():
        if stop_event is not None and stop_event.is_set():
            return []
        try:
            rows = await win_gatt.background(win_gatt.inventory)
        except OSError as error:
            detail = str(error)
            raise BluetoothScanUnavailable(detail if detail.startswith("Bluetooth. ") else "Bluetooth. " + detail) from error
        for row in rows:
            if row["kind"] == "dfu":
                row["board"] = _advertised_board(row["name"])
            if callback and (stop_event is None or not stop_event.is_set()):
                callback(row.copy())
        return rows
    from bleak import BleakScanner
    from bleak.exc import BleakBluetoothNotAvailableError, BleakBluetoothNotAvailableReason

    readings, rows, advertised_names = {}, {}, {}

    def on_advertisement(device, advertisement):
        address = device.address
        new = Evidence.from_advertisement(device, advertisement)
        state = readings[address] = readings.get(address, Evidence()).merge(new)
        if advertisement.local_name:
            advertised_names[address] = advertisement.local_name
        kind = state.kind
        if not kind:
            return
        name = advertised_names.get(address) or device.name or ("Nordic DFU" if kind == "dfu" else "MeshCore")
        row = dict(kind=kind, address=address, name=name,
                   board=next(iter(state.boards)) if kind == "dfu" and len(state.boards) == 1 else None)
        if row != rows.get(address):
            rows[address] = row
            if callback:
                callback(row.copy())

    try:
        if stop_event is None or not stop_event.is_set():
            async with BleakScanner(on_advertisement):
                loop = asyncio.get_running_loop()
                end = loop.time() + timeout
                while (stop_event is None or not stop_event.is_set()) and (left := end - loop.time()) > 0:
                    await asyncio.sleep(min(0.10, left))
    except BleakBluetoothNotAvailableError as exc:
        raise BluetoothScanUnavailable(unavailable_message(exc, BleakBluetoothNotAvailableReason)) from exc

    return sorted(rows.values(), key=lambda row: (row["kind"] == "ambiguous", row["name"].casefold(), row["address"]))
