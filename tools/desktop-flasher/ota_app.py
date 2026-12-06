"""Update a companion running this firmware over its app link (USB serial, BLE or TCP), or a
repeater over BLE while its update window is open (`start ota ble` prints the pairing PIN).

The image travels as companion frames 0xF0-0xF5 (the requests of crates/meshcore/src/ota.rs, the
same as the LoRa update of a repeater), so no LoRa airtime is used.

    pip install meshcore            # pulls in bleak and pyserial
    espflash save-image --chip esp32c6 --flash-size 4mb <elf> firmware.bin
    python ota_app.py --port COM4 firmware.bin
    python ota_app.py --ble D8:E6:C5:14:21:A8 firmware.bin   # paired first: Windows Settings >
                                                             # Bluetooth > Add device, enter the PIN
    python ota_app.py --ble <address> --pin 123456 release.mcfw   # or pair here (Windows), with
                                                                  # the PIN `fw ble` replied
    python ota_app.py --tcp 192.168.1.50:5000 release.mcfw
    python ota_app.py --port COM4 --info                     # what the device runs
    python ota_app.py --list                                 # serial ports, MeshCore devices on BLE

Every release also carries this script as a program for Windows, macOS and Linux (ota-app-*,
built by tools/ota-app/build.py), with no Python needed: the same options, `ota-app` in place of
`python ota_app.py`.

Delta updates work as over LoRa: the device reports the SHA-256 of the image it runs, and if that
image is in the image store (--images, by default the checkout's .ota-cache/images/<board>) only a
bsdiff patch is sent (tools/ota-delta). Every image sent is added to the store. The program has no
store unless --images names one: it sends whole images.

Signed releases: give the release's `.mcfw` file (tools/ota-sign) instead of the `.bin`; its
envelope goes first. A device that pins a root key (`fw_root` custom variable on a companion,
`set fw.root` on a repeater) only takes an image that key signed.
"""

import argparse
import asyncio
import base64
import contextlib
from dataclasses import dataclass
import hashlib
import json
import math
import pathlib
import struct
import sys
import time
import zlib

import firmware_catalog
import firmware_library
from ble_scan import BluetoothScanUnavailable, discover_ble
from desktop_connections import scan_bluetooth

from meshcore_ota import (  # noqa: E402
    DEFAULT_DELTA_TOOL, ERRORS, REPO, cli_progress, describe_device, describe_envelope, envelope_pieces, find_base,
    is_direct_esp_file, load_firmware, log, make_delta, store_image,
)

# run as the release's program (PyInstaller), away from the repository and its image stores
FROZEN = True
OTA_BEGIN, OTA_DATA, OTA_STATUS, OTA_COMMIT, OTA_ABORT, OTA_INFO, OTA_MANIFEST = range(0xF0, 0xF7)
# a piece of a release envelope: command + offset, total, length (5) + data, within 176 bytes
ENVELOPE_PIECE = 160
CMD_DEVICE_QUERY, RESP_DEVICE_INFO = 22, 13
# up to 176-byte frames: command + chunk index + data (a multiple of 4, for flash writes) + the
# CRC-32 of index and data, so a frame the link mangled is dropped and sent again
CHUNK = 168
FLAG_ZLIB, FLAG_DELTA, FLAG_CRC = 1, 2, 4
NUS_SERVICE = "6e400001-b5a3-f393-e0a9-e50e24dcca9e"
NUS_RX = "6e400002-b5a3-f393-e0a9-e50e24dcca9e"
NUS_TX = "6e400003-b5a3-f393-e0a9-e50e24dcca9e"


def sector_align(n):
    return (n + 4095) // 4096 * 4096


def prepare_delta(path, running):
    data = pathlib.Path(path).read_bytes()
    if len(data) < 54 or data[:5] != b"MCFW\x01" or data[52] > 31:
        raise ValueError("Повреждён заголовок MCFD.")
    index = 53 + data[52]
    if index >= len(data) or data[index] > 8:
        raise ValueError("Повреждён конверт выпуска MCFD.")
    end = index + 1 + 96 * data[index]
    if len(data) < end + 38:
        raise ValueError("Файл MCFD обрезан.")
    if len(running) < 19 or running[12:14] != data[5:7]:
        raise ValueError("Плата или роль не подходит для этого MCFD.")
    size = struct.unpack_from("<I", data, 12)[0]
    base_size = struct.unpack_from("<I", data, end)[0]
    base_hash = data[end+4:end+36]
    if not base_size or running[:12] != data[end:end+12]:
        raise ValueError("MCFD рассчитан на другую исходную прошивку. Выберите подходящую дельту или полный .mcfw.")
    patch = data[end+36:]
    if not size or len(patch) > 65535 * CHUNK:
        raise ValueError("Недопустимый размер дельты.")
    sha = data[16:48]
    begin = struct.pack("<I32sHBII32s", len(patch), sha, CHUNK,
                        FLAG_ZLIB | FLAG_DELTA | FLAG_CRC, size, base_size, base_hash)
    return data[:end], patch, sha, begin



class DeviceNoReply(RuntimeError):
    def __init__(self, opcode):
        self.opcode = opcode
        super().__init__(f"no reply to 0x{opcode:02X}")


class Link:
    """Frames to and from the device; replies are matched by their first byte."""

    def __init__(self):
        self.frames = asyncio.Queue()

    async def request(self, frame, timeout=15, confirm=True):
        while not self.frames.empty():
            self.frames.get_nowait()
        await self.send(frame, confirm)
        end = time.time() + timeout
        while (left := end - time.time()) > 0:
            try:
                reply = await asyncio.wait_for(self.frames.get(), left)
            except asyncio.TimeoutError:
                break
            expected = {CMD_DEVICE_QUERY: RESP_DEVICE_INFO, 1: 5}.get(frame[0], frame[0])
            if reply and reply[0] == expected:
                return reply[1:]
        raise DeviceNoReply(frame[0])


class StreamLink(Link):
    """USB serial and TCP: `<` + length + frame out, `>` + length + frame in."""

    def __init__(self, reader, writer):
        super().__init__()
        self.reader, self.writer = reader, writer
        self.task = asyncio.create_task(self.pump())

    async def pump(self):
        buf = b""
        while True:
            data = await self.reader.read(1024)
            if not data:
                return
            buf += data
            while True:
                start = buf.find(b">")
                if start < 0:
                    buf = b""
                    break
                buf = buf[start:]
                if len(buf) < 3:
                    break
                n = struct.unpack_from("<H", buf, 1)[0]
                if n > 300:
                    buf = buf[1:]
                    continue
                if len(buf) < 3 + n:
                    break
                await self.frames.put(buf[3:3 + n])
                buf = buf[3 + n:]

    async def send(self, frame, confirm=True):
        self.writer.write(b"<" + struct.pack("<H", len(frame)) + frame)
        await self.writer.drain()

    async def close(self):
        self.task.cancel()
        self.writer.close()


async def ota_status(link, tries=4):
    """OTA_STATUS, asked again if it goes unanswered: a device behind a USB-serial bridge that is
    busy writing flash loses bytes, its frame parser then takes a stray '<' in the chunks that
    follow for a frame and swallows what comes until the link is quiet for half a second, the
    request too."""
    for i in range(tries):
        try:
            return await link.request(bytes([OTA_STATUS, 0, 0]), timeout=5)
        except RuntimeError:
            if i == tries - 1:
                raise


class SerialLink(StreamLink):
    @classmethod
    async def open(cls, port, vid=None):
        import serial
        import serial.tools.list_ports
        import serial_asyncio_fast as serial_asyncio
        # as the meshcore library does: DTR on, RTS off (RTS alone resets an ESP32 on USB-Serial-JTAG).
        # Behind a CP210x bridge (Heltec V3, Wireless Paper) both go to the auto-reset circuit:
        # RTS pulls EN low and DTR GPIO0, and esptool's way into the bootloader is just a reset
        # released with DTR on, so there both stay off from the moment the port opens.
        cp210x = (vid == 0x10C4 if vid is not None else
                  any(p.device == port and p.vid == 0x10C4 for p in serial.tools.list_ports.comports()))
        ser = serial.serial_for_url(port, baudrate=115200, do_not_open=True)
        ser.dtr = not cp210x
        ser.rts = False
        ser.open()
        loop = asyncio.get_running_loop()
        reader = asyncio.StreamReader()
        protocol = asyncio.StreamReaderProtocol(reader)
        transport = serial_asyncio.SerialTransport(loop, protocol, ser)
        writer = asyncio.StreamWriter(transport, protocol, reader, loop)
        # writes that wait until they are done: the transport's non-blocking ones on Windows reuse
        # one OVERLAPPED, so a write issued while the device is busy (erasing flash) and not taking
        # data cuts the end off the one still pending
        writer.transport.serial.write_timeout = 10
        try:
            await asyncio.sleep(0.2)
            return cls(reader, writer)
        except BaseException:
            writer.close()
            raise


class TcpLink(StreamLink):
    @classmethod
    async def open(cls, hostport):
        host, port = hostport.rsplit(":", 1)
        if host.startswith("[") and host.endswith("]"):
            host = host[1:-1]
        reader, writer = await asyncio.open_connection(host, int(port))
        return cls(reader, writer)


class BluetoothLinkError(OSError):
    """A Bluetooth setup error that can be shown directly in the app."""


async def pair_windows(address, pin):
    """Pair this Windows PC with the device by passkey entry (bleak only does Just Works), dropping
    an earlier bond first: a repeater forgets its bonds when it restarts (the Pro Micro), and
    Windows would keep offering the stale key."""
    from bleak import BleakScanner
    from winrt.windows.devices.bluetooth import BluetoothAddressType, BluetoothLEDevice
    from winrt.windows.devices.enumeration import (
        DevicePairingKinds, DevicePairingProtectionLevel, DevicePairingResultStatus, DeviceUnpairingResultStatus,
    )
    if await BleakScanner.find_device_by_address(address, timeout=20) is None:
        raise BluetoothLinkError("Bluetooth. Плата не найдена для сопряжения.\nОткройте Bluetooth на плате и повторите проверку.")
    raw = int(address.replace(":", ""), 16)
    dev = await BluetoothLEDevice.from_bluetooth_address_async(raw)
    if dev is None:  # a static random address, as the nRF52 boards have
        dev = await BluetoothLEDevice.from_bluetooth_address_with_bluetooth_address_type_async(raw, BluetoothAddressType.RANDOM)
    if dev is None:
        raise BluetoothLinkError("Bluetooth. Windows не нашла плату для сопряжения.")
    try:
        pairing = dev.device_information.pairing
        if pairing.is_paired:
            unpair = await pairing.unpair_async()
            if unpair.status not in (DeviceUnpairingResultStatus.UNPAIRED, DeviceUnpairingResultStatus.ALREADY_UNPAIRED):
                raise BluetoothLinkError(
                    f"Bluetooth. Windows не смогла обновить сопряжение.\nСтатус Windows — {unpair.status.name}."
                )
        custom = pairing.custom
        token = custom.add_pairing_requested(lambda _, req: req.accept_with_pin(pin))
        try:
            result = await custom.pair_with_protection_level_async(
                DevicePairingKinds.PROVIDE_PIN, DevicePairingProtectionLevel.ENCRYPTION_AND_AUTHENTICATION)
        finally:
            custom.remove_pairing_requested(token)
    finally:
        with contextlib.suppress(OSError):
            dev.close()
    if result.status not in (DevicePairingResultStatus.PAIRED, DevicePairingResultStatus.ALREADY_PAIRED):
        raise BluetoothLinkError(
            "Bluetooth. Сопряжение с платой не удалось.\n"
            f"Проверьте текущий PIN на экране платы. Статус Windows — {result.status.name}."
        )
    log("Bluetooth · сопряжение по PIN завершено.")


class BleLink(Link):
    """Nordic UART: write frames to RX (with response: the device acknowledges once queued)."""

    @classmethod
    async def open(cls, address):
        from bleak import BleakClient, BleakScanner
        from bleak.exc import BleakBluetoothNotAvailableError, BleakCharacteristicNotFoundError, BleakError

        windows = sys.platform == "win32"
        subscription_error = None
        for attempt in range(3):
            action = "найти плату"
            link = cls()
            client = None
            ready = False
            try:
                device = await BleakScanner.find_device_by_address(address, timeout=7)
                if device is None:
                    raise BleakError("Плата не появилась в Bluetooth-поиске.")
                action = "подключиться к плате"
                # Windows can return a stale GATT session after a disconnect or firmware change.
                winrt = {"use_cached_services": False} if windows and attempt else {}
                client = link.client = BleakClient(device, services=(NUS_SERVICE,), timeout=12, winrt=winrt)
                await asyncio.wait_for(client.connect(), timeout=15)
                action = "включить уведомления от платы"
                await asyncio.wait_for(
                    client.start_notify(NUS_TX, lambda _, data, frames=link.frames: frames.put_nowait(bytes(data))),
                    timeout=12,
                )
                if not client.is_connected:
                    raise BleakError("Связь прервалась после подписки.")
                ready = True
                return link
            except BleakBluetoothNotAvailableError as exc:
                raise BluetoothLinkError(
                    "Bluetooth. Адаптер недоступен.\nПроверьте, что Bluetooth включён и приложению разрешён доступ."
                ) from exc
            except (OSError, BleakError, asyncio.TimeoutError) as exc:
                detail = str(exc) or "Истекло время ожидания."
                log(f"Bluetooth · попытка {attempt + 1}/3 · не удалось {action}. {detail}")
                if action == "включить уведомления от платы":
                    subscription_error = exc
                if attempt == 2:
                    if isinstance(subscription_error, BleakCharacteristicNotFoundError):
                        action = "найти службу обновления MeshCore"
                    elif subscription_error is not None:
                        action = "включить уведомления от платы"
                    message = f"Bluetooth. Не удалось {action}."
                    message += "\nОткройте Bluetooth на плате и закройте другие приложения, подключённые к ней."
                    if windows:
                        message += " Если на экране платы есть PIN, введите его в поле «PIN Bluetooth»."
                    raise BluetoothLinkError(message) from exc
            finally:
                if client is not None and not ready:
                    with contextlib.suppress(Exception):
                        await asyncio.wait_for(client.disconnect(), timeout=3)
            await asyncio.sleep(1.5)

    async def send(self, frame, confirm=True):
        await self.client.write_gatt_char(NUS_RX, frame, response=confirm)

    async def close(self):
        await self.client.disconnect()


async def open_link(args):
    if args.port:
        return await SerialLink.open(args.port)
    if args.ble:
        if args.pin and not getattr(args, "paired", False):
            if sys.platform != "win32":
                sys.exit("--pin pairs on Windows only. On macOS leave it out: the system asks for the PIN when it "
                         "connects. On Linux pair first (bluetoothctl, `pair <address>`, type the PIN), then "
                         "run without --pin.")
            if len(args.pin) != 6 or not args.pin.isascii() or not args.pin.isdecimal():
                raise BluetoothLinkError("Bluetooth. Введите шестизначный PIN с экрана платы.")
            from bleak.exc import BleakError
            try:
                await pair_windows(args.ble, args.pin)
            except BluetoothLinkError:
                raise
            except (OSError, BleakError) as exc:
                raise BluetoothLinkError(f"Bluetooth. Не удалось выполнить сопряжение.\n{exc}") from exc
            args.paired = True
        return await BleLink.open(args.ble)
    return await TcpLink.open(args.tcp)


def read_self_name(payload):
    # Link.request removes RESP_SELF_INFO: the v3 name begins at byte 57.
    return payload[57:89].split(b"\0", 1)[0].decode("utf-8", errors="replace").strip()


async def read_device(link, *, include_node_name=False):
    dev = await link.request(bytes([CMD_DEVICE_QUERY, 3]))
    model = dev[19:59].split(b"\0")[0].decode(errors="replace")
    version = dev[59:79].split(b"\0")[0].decode(errors="replace")
    info = await link.request(bytes([OTA_INFO]))
    if len(info) < 5:
        raise ValueError("Плата вернула неполные сведения об обновлении.")
    capacity = struct.unpack_from("<I", info, 1)[0] if info[0] else 0
    _, _, running = info[5:].partition(b"\0")
    device = firmware_catalog.device_summary(model, version, capacity, running)
    if include_node_name and device["role"] in (1, 2):
        try:
            device["node_name"] = read_self_name(await link.request(bytes([1, 3, 0, 0, 0, 0, 0, 0]), timeout=0.4))
        except (DeviceNoReply, asyncio.TimeoutError, OSError):
            pass
    return device, running


async def probe(args):
    link = await open_link(args)
    try:
        device, _ = await read_device(link, include_node_name=bool(args.port))
        if args.tcp:
            device["tcp"] = True
        return device
    finally:
        await link.close()


# Enumerate all serial ports, but do not send frames to built-in COM ports,
# Bluetooth serial emulation, modems, or unidentified USB devices.
USB_PROBE_IDS = {(0x303a, 0x1001), (0x10c4, 0xea60), (0x1a86, 0x7523),
                 (0x1a86, 0x55d4), (0x0403, 0x6001)}
USB_PROBE_VENDORS = {0x239a, 0x1915}  # Adafruit/Nordic USB CDC, never UF2 volumes.


async def usb_board_details(port, vid=None,pid=None):
    from usb_text_console import query_board
    if vid is None:
        from serial.tools import list_ports
        found = next((p for p in list_ports.comports() if p.device == port), None)
        if found is None:
            return None
        vid, pid = found.vid, found.pid
    model = await asyncio.to_thread(query_board, port, vid, pid)
    if not model:
        return None
    return dict(model=model, version="", role=0, board=0, text_only=True,
                summary=f"{model} · обнаружена через USB-консоль. Роль и USB OTA не подтверждены.")


async def probe_usb_details(args):
    try:
        return await asyncio.wait_for(probe(args), 2.8)
    except (DeviceNoReply, asyncio.TimeoutError):
        model = await usb_board_details(args.port)
        if model:
            return model
        raise


async def usb_nodes(ports):
    sem = asyncio.Semaphore(8)

    async def examine(port):
        vid, pid = getattr(port, "vid", None), getattr(port, "pid", None)
        if (vid,pid) not in USB_PROBE_IDS and vid not in USB_PROBE_VENDORS:
            return None

        async def handshake():
            link = await SerialLink.open(port.device, vid)
            try:
                # Read only. No OTA begin, write, reboot, baud changes or bootloader entry.
                device, _ = await read_device(link, include_node_name=True)
                if not device["model"] or not device["version"] or device["role"] not in (1, 2):
                    return None
                return dict(port=port.device, device=device, vid=vid, pid=pid)
            finally:
                await link.close()

        async with sem:
            try:
                return await asyncio.wait_for(handshake(), 2.8)
            except (DeviceNoReply, asyncio.TimeoutError):
                try:
                    device = await usb_board_details(port.device, vid, pid)
                    return dict(port=port.device, device=device, vid=vid, pid=pid) if device else None
                except (OSError, ValueError, RuntimeError):
                    return None
            except (OSError, ValueError, RuntimeError):
                return None

    distinct = {port.device: port for port in ports}
    return [result for result in await asyncio.gather(*(examine(p) for p in distinct.values())) if result]


class OtaVerificationUnconfirmed(OSError):
    """The write was attempted, but the live firmware result was not proven."""

    def __init__(self, state):
        self.state = state
        message = {
            "different_build": "Плата сообщила другую сборку после перезапуска.",
            "wrong_target": "После перезапуска ответило другое устройство или другая роль.",
            "unknown": "Не удалось подтвердить установленную прошивку после перезапуска.",
        }[state]
        super().__init__(message+" Не повторяйте прошивку автоматически. Проверьте устройство.")


@dataclass(frozen=True)
class ExpectedFirmware:
    board: int
    role: int
    build: int
    size: int
    hash8: str
    identity: bytes | None

    def compare(self, device, identity):
        if not self.board or not self.role or not device["board"] or not device["role"]:
            return "unknown"
        if (self.board, self.role) != (device["board"], device["role"]):
            return "wrong_target"
        if self.identity is not None:
            if identity is None:
                return "unknown"
            if self.identity != identity:
                return "wrong_target"
        if not self.build or not device["build"]:
            return "unknown"
        if self.build != device["build"]:
            return "different_build"
        if device["running_size"] == self.size and self.hash8 == device["base_hash"] and self.hash8 != "0000000000000000":
            return "confirmed"
        return "unknown"


async def companion_identity(link):
    with contextlib.suppress(OSError, RuntimeError, asyncio.TimeoutError):
        response = await link.request(bytes([1, 3, 0, 0, 0, 0, 0, 0]), timeout=1.5)
        if len(response) >= 35 and any(response[3:35]):
            return response[3:35]
    return None


async def observe_reboot(args, require_identity):
    link = await open_link(args)
    try:
        device, _ = await read_device(link)
        key = await companion_identity(link) if require_identity and device["role"] == 2 else None
        return device, key
    finally:
        with contextlib.suppress(Exception):
            await asyncio.wait_for(link.close(), timeout=1.5)


async def verify_after_reboot(args, expected, *, timeout=32, delay=1.2, observe=observe_reboot):
    """Read only: a slow reboot may temporarily report the old build, never send a second write."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    state = "unknown"
    while (remaining := deadline - loop.time()) > 0:
        await asyncio.sleep(min(delay, remaining))
        if (remaining := deadline - loop.time()) <= 0:
            break
        try:
            device, identity = await asyncio.wait_for(
                observe(args, expected.identity is not None), timeout=min(remaining, 7))
        except (OSError, RuntimeError, ValueError, asyncio.TimeoutError):
            continue
        new_state = expected.compare(device, identity)
        if new_state in ("confirmed", "wrong_target"):
            return new_state
        state = new_state
    return state


async def running_sha8(args):
    """The start of the SHA-256 of the image the device runs, asked again after its reboot."""
    for _ in range(6):
        await asyncio.sleep(10)
        try:
            link = await open_link(args)
        except Exception:
            continue
        try:
            _, _, running = (await link.request(bytes([OTA_INFO])))[5:].partition(b"\0")
            return running[4:12] if len(running) >= 12 else None
        except Exception:
            pass
        finally:
            with contextlib.suppress(Exception):
                await link.close()
    return None


async def list_devices():
    """The serial ports, and the MeshCore devices advertising over BLE."""
    import serial.tools.list_ports
    # USB ones only: Linux lists thirty-odd /dev/ttyS* of the board's own UARTs, nothing behind them
    ports = sorted((p for p in serial.tools.list_ports.comports() if p.vid is not None), key=lambda p: p.device)
    log("USB serial ports (--port):" if ports else "no USB serial ports")
    for p in ports:
        usb = f"  USB {p.vid:04X}:{p.pid:04X}" if p.vid is not None else ""
        print(f"  {p.device}  {p.description}{usb}")
    try:
        await list_ble_devices()
    except Exception as e:  # no adapter, or Bluetooth off
        log(f"no BLE: {e or type(e).__name__}")


async def list_ble_devices():
    log("MeshCore devices advertising over BLE (--ble), 10 s:")
    found = await discover_ble()
    devices = sorted(((adv.rssi, d.address, adv.local_name or d.name or "") for d, adv in found.values()
                      if (adv.local_name or d.name or "").startswith("MeshCore")), reverse=True)
    for rssi, address, name in devices:
        print(f"  {address}  {name}  RSSI {rssi}")
    if not devices:
        print("  none (a repeater advertises only while its update window is open: `fw ble`)")


async def main(argv=None, *, progress=None):
    ap = argparse.ArgumentParser(description=" ".join(__doc__.split("\n\n")[0].split()))
    ap.add_argument("image", nargs="?", help="release .mcfw, delta .mcfd, or image .bin")
    link_args = ap.add_mutually_exclusive_group()
    link_args.add_argument("--port", help="USB serial port")
    link_args.add_argument("--ble", help="BLE address (pair it first)")
    link_args.add_argument("--tcp", help="host:port of the Wi-Fi interface")
    ap.add_argument("--pin", help="with --ble on Windows: pair with this PIN first (the one `fw ble` replied)")
    ap.add_argument("--images", type=pathlib.Path, help="image store (delta bases)")
    ap.add_argument("--delta-tool", type=pathlib.Path, default=DEFAULT_DELTA_TOOL)
    ap.add_argument("--no-delta", action="store_true", help="always send the whole image")
    ap.add_argument("--raw", action="store_true",
                    help="send the whole image uncompressed: the device only checks it at the end (slow, but "
                    "it gets firmware whose commit of a compressed update fails onto a new one)")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--info", action="store_true", help="only show the device and the image it runs")
    mode.add_argument("--list", action="store_true", help="list the serial ports and the MeshCore devices on BLE")
    mode.add_argument("--scan-ble", action="store_true", help="scan for MeshCore devices on BLE")
    mode.add_argument("--scan-ble-combined", action="store_true", help="stream MeshCore and Nordic DFU discovery as JSON lines")
    mode.add_argument("--device-json", action="store_true", help="show the device information as JSON")
    mode.add_argument("--check-app-version", action="store_true")
    mode.add_argument("--discover-usb", action="store_true", help="read-only identification of USB serial nodes")
    mode.add_argument("--discover-wifi", action="store_true", help="browse local MeshCore companion mDNS advertisements")
    mode.add_argument("--catalog", action="store_true", help="show releases for the selected device as JSON")
    mode.add_argument("--web-repeater-catalog", action="store_true",
                      help="show full .mcfw releases for a manually selected ESP repeater")
    mode.add_argument("--factory-catalog", nargs=2, type=int, metavar=("BOARD", "ROLE"),
                      help="list complete ESP USB packages without connecting to a running node")
    ap.add_argument("--web-board", type=int, help="board ID for --web-repeater-catalog")
    mode.add_argument("--download-release", help="download a catalog asset (base64-encoded JSON)")
    ap.add_argument("--download-dir", type=pathlib.Path, help="directory for the downloaded release")
    ap.add_argument("--catalog-source", choices=firmware_catalog.SOURCES, default=firmware_catalog.MESHCORE_RS,
                    help="GitHub firmware source")
    ap.add_argument("--uf2-board", help="with --catalog: list UF2 files for this board")
    ap.add_argument("--uf2-role", choices=("companion", "repeater"))
    args = ap.parse_args(argv)
    if args.discover_usb:
        from serial.tools import list_ports
        with contextlib.redirect_stdout(sys.stderr):
            ports = list(list_ports.comports())
            found = await usb_nodes(ports)
        print(json.dumps({"ports":[p.device for p in ports], "nodes": found}, ensure_ascii=True))
        return
    if args.check_app_version:
        try:
            print(json.dumps(await asyncio.to_thread(firmware_catalog.check_app_version), ensure_ascii=True))
        except (OSError, ValueError) as exc:
            sys.exit(str(exc))
        return
    if args.discover_wifi:
        from wifi_discovery import discover
        try:
            print(json.dumps({"devices": discover()}, ensure_ascii=True))
        except OSError:
            sys.exit("Не удалось выполнить локальный поиск Wi-Fi. Укажите адрес компаньона вручную.")
        return
    if args.list:
        return await list_devices()
    if args.scan_ble:
        return await list_ble_devices()
    if args.scan_ble_combined:
        return await scan_bluetooth(lambda row: print(json.dumps(row, ensure_ascii=False), flush=True))
    if args.download_release:
        if not args.download_dir:
            ap.error("--download-release requires --download-dir")
        try:
            asset = json.loads(base64.b64decode(args.download_release, validate=True))
            path, _ = await asyncio.to_thread(firmware_library.store, asset, args.download_dir, progress=progress)
        except (OSError, TypeError, ValueError, KeyError) as exc:
            sys.exit(str(exc))
        print(json.dumps({"path": str(path)}, ensure_ascii=False))
        return
    if args.factory_catalog or args.web_repeater_catalog:
        try:
            device = (firmware_catalog.factory_target(*args.factory_catalog) if args.factory_catalog else
                      firmware_catalog.web_repeater_target(args.web_board))
            result = await asyncio.to_thread(firmware_catalog.catalog, device, args.catalog_source)
        except (OSError, ValueError) as exc:
            sys.exit(str(exc))
        print(json.dumps(result, ensure_ascii=False))
        return
    if args.catalog and args.uf2_board:
        try:
            device = firmware_catalog.uf2_target(args.uf2_board, args.uf2_role)
            result = await asyncio.to_thread(firmware_catalog.catalog, device, args.catalog_source)
        except (OSError, ValueError) as exc:
            sys.exit(str(exc))
        print(json.dumps(result, ensure_ascii=False))
        return
    if not (args.port or args.ble or args.tcp):
        ap.error("say how to reach the device: --port, --ble or --tcp (--list shows what is there)")
    if args.catalog or args.device_json:
        try:
            with contextlib.redirect_stdout(sys.stderr):
                device = (await probe_usb_details(args) if args.device_json and args.port else
                          await asyncio.wait_for(probe(args), 4.0) if args.port else await probe(args))
                result = await asyncio.to_thread(firmware_catalog.catalog, device, args.catalog_source) if args.catalog else device
        except (DeviceNoReply, asyncio.TimeoutError) as exc:
            if args.port:
                sys.exit("USB-порт открыт, но устройство не ответило на бинарную проверку OTA. Для текстового управления репитером откройте USB-консоль.")
            sys.exit(f"Устройство не ответило на проверку OTA: {exc}")
        except (OSError, ValueError) as exc:
            sys.exit(str(exc))
        print(json.dumps(result, ensure_ascii=False))
        return
    if not args.info and not args.image:
        ap.error("an image is required (or --info)")
    if args.image and is_direct_esp_file(args.image):
        ap.error("Для этого образа ESP выберите USB и нажмите «Прошить через USB».")
    if args.tcp and args.image and pathlib.Path(args.image).suffix.lower() not in (".mcfw", ".mcfd"):
        ap.error("Через Wi-Fi / TCP можно установить только подписанный .mcfw или .mcfd.")

    link = await open_link(args)
    try:
        device, running = await read_device(link)
        model, version, capacity = device["model"], device["version"], device["capacity"]
        log(f"device: {model}, firmware {version}")
        board = ("xiao-c6" if "Xiao" in model else "t-echo" if "T-Echo" in model
                 else "promicro" if "ProMicro" in model else "heltec")
        images = args.images or (None if FROZEN else REPO / ".ota-cache" / "images" / board)
        # every board keeps the previous firmware and falls back to it; the T-Echo only from
        # 0.9.0-dev.4 on (before, it copied the image over its own)
        after = ("it installs the image and restarts, on trial from 0.9.0-dev.4 on" if board == "t-echo"
                 else "on trial until it has run healthy for 2 minutes")

        if not capacity:
            sys.exit("the device has no update slot (single-slot partition table?)")
        log(f"update slot {capacity // 1024} KiB")
        if len(running) >= 12:
            run_len, run_sha8 = struct.unpack_from("<I", running)[0], running[4:12]
            log(f"running image: {run_len} bytes, sha256 {run_sha8.hex()}..."
                + ("" if images is None or find_base(images, run_len, run_sha8) else f" (not in {images})"))
        roots, about = describe_device(running)
        log(about)
        repeater = len(running) >= 19 and running[13] == 1
        if args.info:
            return
        if args.tcp and not roots:
            sys.exit("Для Wi-Fi / TCP плата должна доверять ключу подписанного выпуска.")

        is_delta = pathlib.Path(args.image).suffix.lower() == ".mcfd"
        if is_delta:
            envelope, payload, sha, begin = prepare_delta(args.image, running)
            how = f"MCFD: {len(payload)} байт"
        else:
            image, envelope = load_firmware(args.image)
            sha = hashlib.sha256(image).digest()
        if args.ble or args.tcp:
            image_size = struct.unpack_from("<I", envelope, 12)[0] if is_delta else len(image)
            issue, warning = firmware_catalog.ota_size_check(device, image_size, is_delta, len(payload) if is_delta else 0)
            if issue:
                sys.exit(issue)
            if warning:
                log(warning)
        if len(running) >= 12 and running[4:12] == sha[:8]:
            sys.exit("the device already runs this image")
        if args.tcp and not envelope:
            sys.exit("Через Wi-Fi / TCP нужен подписанный выпуск .mcfw или .mcfd.")
        expected = None
        if envelope and pathlib.Path(args.image).suffix.lower() in (".mcfw", ".mcfd"):
            build, size = struct.unpack_from("<II", envelope, 8)
            identity = await companion_identity(link) if device["role"] == 2 else None
            expected = ExpectedFirmware(device["board"], device["role"], build, size, sha[:8].hex(), identity)
        if envelope:
            log(describe_envelope(envelope))
        elif roots:
            sys.exit("the device only takes signed releases: give the release's .mcfw")
        if envelope and roots is None:
            # firmware from before signed releases knows no MANIFEST request: the image alone
            log("the device predates signed releases: sending the release's image without its envelope")
        elif envelope:
            for piece in envelope_pieces(envelope, ENVELOPE_PIECE):
                reply = await link.request(bytes([OTA_MANIFEST]) + piece)
                if reply[0]:
                    sys.exit(f"release refused: {ERRORS.get(reply[0], reply[0])}")
            log("release accepted" if roots else "release envelope sent (not needed: no root key pinned)")

        if not is_delta:
            payload = zlib.compress(image, 9)
            how = f"zlib {len(image)} -> {len(payload)} bytes"
            begin = struct.pack("<I", len(payload)) + sha + struct.pack("<HBI", CHUNK, FLAG_ZLIB | FLAG_CRC, len(image))
            # the device stages a compressed stream at the end of the slot and inflates it to the start
            if args.raw or sector_align(len(payload)) + sector_align(len(image)) > capacity:
                payload = image
                how = f"raw {len(image)} bytes" + ("" if args.raw else " (image and its zlib stream do not both fit the slot)")
                begin = struct.pack("<I", len(payload)) + sha + struct.pack("<HBI", CHUNK, FLAG_CRC, 0)
            if images is not None and len(running) >= 12 and not args.no_delta and not args.raw:
                run_len, run_sha8 = struct.unpack_from("<I", running)[0], running[4:12]
                base = find_base(images, run_len, run_sha8)
                if base is None:
                    log(f"running image ({run_len} bytes, sha256 {run_sha8.hex()}...) is not in {images}: whole image")
                else:
                    delta = zlib.compress(make_delta(args.delta_tool, base, image), 9)
                    if len(delta) < len(payload):
                        payload = delta
                        how = f"delta {len(base)} -> {len(image)} bytes as {len(delta)} bytes"
                        begin = struct.pack("<I", len(payload)) + sha + struct.pack("<H", CHUNK)
                        begin += struct.pack("<BII", FLAG_ZLIB | FLAG_DELTA | FLAG_CRC, len(image), len(base))
                        begin += hashlib.sha256(base).digest()

        total = math.ceil(len(payload) / CHUNK)
        reply = await link.request(bytes([OTA_BEGIN]) + begin, timeout=30)
        if reply[0]:
            sys.exit(f"begin failed: {ERRORS.get(reply[0], reply[0])}")
        log(f"session open: {how}, {total} chunks")
        if progress:
            progress(0, total)

        start = time.time()
        status_interval = max(64, min(500, math.ceil(total / 30))) if progress else 500
        last_logged = 0
        missing = list(range(total))
        for round_no in range(50):
            for k, i in enumerate(missing):
                body = struct.pack("<H", i) + payload[i * CHUNK:(i + 1) * CHUNK]
                await link.send(bytes([OTA_DATA]) + body + struct.pack("<I", zlib.crc32(body)))
                if round_no == 0 and (k + 1) % status_interval == 0:
                    # asking for the status also keeps a serial link from queueing far ahead
                    reply = await ota_status(link)
                    received = struct.unpack_from("<H", reply, 1)[0] if not reply[0] else k + 1
                    if progress and not reply[0]:
                        progress(received, total)
                    if k + 1 - last_logged >= 500:
                        last_logged = k + 1
                        rate = received * CHUNK / max(time.time() - start, 1e-3) / 1024
                        log(f"device has {received}/{total} chunks ({rate:.1f} KiB/s)")
            reply = await ota_status(link)
            if reply[0]:
                sys.exit(f"status failed: {ERRORS.get(reply[0], reply[0])}")
            received, tot, n = struct.unpack_from("<HHB", reply, 1)
            if progress:
                progress(received, tot)
            if received == tot:
                break
            missing = list(struct.unpack_from(f"<{n}H", reply, 6))
            log(f"device has {received}/{tot} chunks, resending {len(missing)}")
        else:
            sys.exit("transfer did not complete")
        took = max(time.time() - start, 1e-3)
        log(f"transfer done in {took:.0f} s ({len(payload) / took / 1024:.1f} KiB/s); "
            "committing (the device rebuilds and verifies the image)")
        try:
            # Sent without the BLE write's own confirmation: the device builds and checks the image
            # before it can confirm anything, and on an S3 that takes about 30 s, as long as a BLE
            # write may wait (the write then failed although the commit went through). Its answer
            # comes as a notification once it is done.
            reply = await link.request(bytes([OTA_COMMIT]), timeout=120, confirm=False)
        except Exception as e:  # rebuilding the image stalls the device; a BLE link may drop meanwhile
            log(f"no answer to the commit ({e or type(e).__name__})")
            reply = None
        if reply == b"":
            reply = None
        if reply and reply[0]:
            sys.exit(f"commit failed: {ERRORS.get(reply[0], reply[0])}")
        if expected is not None:
            with contextlib.suppress(Exception):
                await asyncio.wait_for(link.close(), timeout=2)
            link = None
            log("Проверяем сборку после перезапуска…")
            state = await verify_after_reboot(args, expected)
            print(f"OTA_VERIFY_STATUS {state}", flush=True)
            if state != "confirmed":
                raise OtaVerificationUnconfirmed(state)
            log(f"Обновлено до r{expected.build}. Плата запустила нужную прошивку.")
            if not is_delta:
                store_image(images, image)
            return
        if reply is None:
            with contextlib.suppress(Exception):
                await link.close()
            link = None
            if args.ble and repeater:
                sys.exit("a repeater's BLE window closes when it reboots, so this link cannot tell whether the "
                         "image took: check `ver` and `fw` on its console or over LoRa")
            log("asking again after the reboot")
            got = await running_sha8(args)
            if got is None:
                sys.exit("the device did not come back on this link (a repeater's BLE window closes when it "
                         "reboots): check `ver` and `fw` on its console or over LoRa")
            if got != sha[:8]:
                sys.exit(f"the device runs {got.hex()}..., not the new image: the update did not take")
            if not is_delta:
                store_image(images, image)
            log(f"the device runs the new image ({after})")
            return
        if not is_delta:
            store_image(images, image)
        log(f"image verified; the device reboots into it ({after})")
    finally:
        if link:
            await link.close()


if __name__ == "__main__":
    try:
        asyncio.run(main(progress=cli_progress()))
    except (BluetoothLinkError, BluetoothScanUnavailable, OtaVerificationUnconfirmed) as exc:
        sys.exit(str(exc))

