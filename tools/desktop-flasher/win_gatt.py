"""Paired-device Win32 GATT for Windows with the classic Bluetooth LE APIs.

Used only by the compatibility bundle. Does not scan advertisements, pair,
guess a new loader address, or open unrelated devices.
"""
from __future__ import annotations

import asyncio
import contextlib
import ctypes as C
import re
import sys
import uuid
from collections import defaultdict
from functools import partial

NUS = "6e400001-b5a3-f393-e0a9-e50e24dcca9e"
DFU = "00001530-1212-efde-1523-785feabcd123"
DEVICE = "781aee18-7733-4ce4-add0-91f41c67b592"
BASE = "-0000-1000-8000-00805f9b34fb"
CCCD = "00002902" + BASE
ALT = C.c_void_p(-1).value
MORE = 234
NO_MORE = 259
SHORT, LONG, BYTE, BOOL, PTR = C.c_uint16, C.c_uint32, C.c_ubyte, C.c_int32, C.c_void_p
SIZE, HR = C.c_size_t, C.c_int32


class Unavailable(OSError):
    pass


def selected():
    return sys.platform == "win32" and sys.version_info[:2] == (3, 8)


class GUID(C.Structure):
    _fields_ = [("a", LONG), ("b", SHORT), ("c", SHORT), ("d", BYTE * 8)]


class UuidValue(C.Union):
    _fields_ = [("short", SHORT), ("long", GUID)]


class BtUuid(C.Structure):
    _fields_ = [("short", BYTE), ("value", UuidValue)]

    def text(self):
        if self.short:
            return f"{self.value.short:08x}" + BASE
        return str(uuid.UUID(bytes_le=bytes(self.value.long)))


class DeviceInfo(C.Structure):
    _fields_ = [("size", LONG), ("guid", GUID), ("instance", LONG), ("reserved", SIZE)]


class Interface(C.Structure):
    _fields_ = [("size", LONG), ("guid", GUID), ("flags", LONG), ("reserved", SIZE)]


class Service(C.Structure):
    _fields_ = [("uuid", BtUuid), ("handle", SHORT)]


class Characteristic(C.Structure):
    _fields_ = [("service", SHORT), ("uuid", BtUuid), ("handle", SHORT), ("value", SHORT),
                *[(n, BYTE) for n in ("broadcast", "read", "write", "write_no_response",
                                       "signed", "notify", "indicate", "extended")]]


class Descriptor(C.Structure):
    _fields_ = [("service", SHORT), ("characteristic", SHORT), ("kind", LONG),
                ("uuid", BtUuid), ("handle", SHORT)]


class Format(C.Structure):
    _fields_ = [("format", BYTE), ("exp", BYTE), ("unit", BtUuid), ("space", BYTE), ("description", BtUuid)]


class DescriptorUnion(C.Union):
    _fields_ = [("config", BYTE * 2), ("format", Format)]


class DescriptorValue(C.Structure):
    _fields_ = [("kind", LONG), ("uuid", BtUuid), ("union", DescriptorUnion), ("length", LONG), ("data", BYTE)]


class Registration(C.Structure):
    _fields_ = [("count", SHORT), ("characteristic", Characteristic)]


class Notification(C.Structure):
    _fields_ = [("attribute", SHORT), ("size", SIZE), ("value", PTR)]


def guid(value):
    return GUID.from_buffer_copy(uuid.UUID(value).bytes_le)


def path_address(path):
    match = re.search(r"(?i)(?:^|[\\#&_])dev_([0-9a-f]{12})(?=[\\#&_]|$)", path)
    if not match:
        return None
    raw = match.group(1).upper()
    return ":".join(raw[i:i + 2] for i in range(0, 12, 2))


async def background(operation, *args):
    task = asyncio.get_running_loop().run_in_executor(None, partial(operation, *args))
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        # A Win32 call may still hold the handle. Finish before its owner closes it.
        with contextlib.suppress(Exception):
            await task
        raise


def hr(code, action, accepted=()):
    if code == 0 or code & 0xFFFFFFFF in accepted:
        return
    raise OSError(f"Bluetooth. {action}: Windows HRESULT 0x{code & 0xFFFFFFFF:08X}.")


class Api:
    def __init__(self):
        if sys.platform != "win32":
            raise Unavailable("Системный Win32 GATT доступен только на Windows.")
        try:
            s = C.WinDLL("setupapi", use_last_error=True)
            k = C.WinDLL("kernel32", use_last_error=True)
            b = C.WinDLL("BluetoothApis", use_last_error=True)
            P = C.POINTER
            self.callback = C.WINFUNCTYPE(None, LONG, PTR, PTR)

            def bind(lib, name, result, *args):
                f = getattr(lib, name)
                f.restype, f.argtypes = result, args
                return f

            self.info = bind(s, "SetupDiGetClassDevsW", PTR, P(GUID), C.c_wchar_p, PTR, LONG)
            self.enum = bind(s, "SetupDiEnumDeviceInterfaces", BOOL, PTR, PTR, P(GUID), LONG, P(Interface))
            self.detail = bind(s, "SetupDiGetDeviceInterfaceDetailW", BOOL, PTR, P(Interface), PTR, LONG, P(LONG), P(DeviceInfo))
            self.prop = bind(s, "SetupDiGetDeviceRegistryPropertyW", BOOL, PTR, P(DeviceInfo), LONG, PTR, PTR, LONG, PTR)
            self.destroy = bind(s, "SetupDiDestroyDeviceInfoList", BOOL, PTR)
            self.open_file = bind(k, "CreateFileW", PTR, C.c_wchar_p, LONG, LONG, PTR, LONG, LONG, PTR)
            self.close = bind(k, "CloseHandle", BOOL, PTR)
            self.radio = bind(b, "BluetoothFindFirstRadio", PTR, P(LONG), P(PTR))
            self.radio_end = bind(b, "BluetoothFindRadioClose", BOOL, PTR)
            self.services = bind(b, "BluetoothGATTGetServices", HR, PTR, SHORT, P(Service), P(SHORT), LONG)
            self.chars = bind(b, "BluetoothGATTGetCharacteristics", HR, PTR, P(Service), SHORT, P(Characteristic), P(SHORT), LONG)
            self.descs = bind(b, "BluetoothGATTGetDescriptors", HR, PTR, P(Characteristic), SHORT, P(Descriptor), P(SHORT), LONG)
            self.set_desc = bind(b, "BluetoothGATTSetDescriptorValue", HR, PTR, P(Descriptor), P(DescriptorValue), LONG)
            self.set_char = bind(b, "BluetoothGATTSetCharacteristicValue", HR, PTR, P(Characteristic), PTR, C.c_uint64, LONG)
            self.register = bind(b, "BluetoothGATTRegisterEvent", HR, PTR, LONG, P(Registration), self.callback, PTR, P(PTR), LONG)
            self.unregister = bind(b, "BluetoothGATTUnregisterEvent", HR, PTR, LONG)
        except (AttributeError, OSError) as exc:
            raise Unavailable("Драйвер/Windows не предоставляет Win32 BLE GATT. На Windows 7 обычного BLE-адаптера недостаточно; используйте USB или Wi-Fi.") from exc

    def radio_present(self):
        params = LONG(C.sizeof(LONG))
        radio = PTR()
        finder = self.radio(C.byref(params), C.byref(radio))
        if not finder:
            return False
        try:
            return bool(radio.value)
        finally:
            if radio.value:
                self.close(radio)
            self.radio_end(finder)

    def paths(self, what):
        cls = guid(what)
        group = self.info(C.byref(cls), None, None, 0x12)  # PRESENT | DEVICEINTERFACE
        if group == ALT:
            raise C.WinError(C.get_last_error())
        try:
            for index in range(1024):
                interface = Interface()
                interface.size = C.sizeof(interface)
                if not self.enum(group, None, C.byref(cls), index, C.byref(interface)):
                    err = C.get_last_error()
                    if err == NO_MORE:
                        break
                    raise C.WinError(err)
                count = LONG()
                self.detail(group, C.byref(interface), None, 0, C.byref(count), None)
                if not 6 <= count.value <= 65536:
                    continue
                buffer = C.create_string_buffer(count.value)
                LONG.from_buffer(buffer).value = 8 if C.sizeof(PTR) == 8 else 6
                device = DeviceInfo()
                device.size = C.sizeof(device)
                if not self.detail(group, C.byref(interface), buffer, count, None, C.byref(device)):
                    continue
                path = C.wstring_at(C.addressof(buffer) + 4)
                friendly = C.create_unicode_buffer(512)
                # SPDRP_FRIENDLYNAME, then SPDRP_DEVICEDESC.
                for prop in (12, 0):
                    if self.prop(group, C.byref(device), prop, None, C.byref(friendly), C.sizeof(friendly), None):
                        break
                address = path_address(path)
                if address:
                    yield address, path, friendly.value.strip()
        finally:
            self.destroy(group)

    @staticmethod
    def array(fn, args, typ, flags=0):
        n = SHORT()
        hr(fn(*args, 0, None, C.byref(n), flags), "чтение GATT", (0x80070000 | MORE,))
        if not n.value:
            return ()
        if n.value > 1024:
            raise OSError("Bluetooth вернул слишком много GATT-атрибутов.")
        arr = (typ * n.value)()
        hr(fn(*args, n.value, arr, C.byref(n), flags), "чтение GATT")
        if n.value > len(arr):
            raise OSError("Bluetooth изменил список GATT-атрибутов. Повторите подключение.")
        return tuple(arr[:n.value])


def inventory(api=None):
    api = api or Api()
    rows = defaultdict(dict)
    for service, kind in ((NUS, "meshcore"), (DFU, "dfu")):
        for address, _, name in api.paths(service):
            rows[address][kind] = name
    # Prefer the friendly name from the parent device when available.
    if not rows:
        if not api.radio_present():
            raise Unavailable("Windows не видит включённый Bluetooth-адаптер. Включите Bluetooth или проверьте драйвер в диспетчере устройств.")
        raise Unavailable("Не найдено сопряжённых нод MeshCore или загрузчиков Nordic DFU. Проверьте драйвер, включите Bluetooth и выполните сопряжение в настройках Windows. При необходимости переведите плату в DFU вручную.")
    names = {address: name for address, _, name in api.paths(DEVICE)}
    result = []
    for address, kinds in sorted(rows.items()):
        kind = next(iter(kinds)) if len(kinds) == 1 else "ambiguous"
        fallback = {"meshcore": "MeshCore", "dfu": "Nordic DFU", "ambiguous": "BLE"}[kind]
        name = names.get(address) or kinds.get(kind) or fallback
        result.append(dict(kind=kind, address=address, name=name, board=None))
    return result


class Session:
    def __init__(self, address, service, *, api=None):
        if not re.fullmatch(r"(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}", address):
            raise ValueError("Укажите MAC-адрес выбранной сопряжённой платы.")
        self.api = api or Api()
        self.address, self.service = address.upper(), service
        self.handle = None
        self.event = PTR()
        self.callback = None
        self.chars = {}
        self.name = None

    def connect(self):
        service_paths = [(p, n, False) for a, p, n in self.api.paths(self.service) if a == self.address]
        device_paths = [(p, n, True) for a, p, n in self.api.paths(DEVICE) if a == self.address]
        self.name = next((name for _, name, _ in device_paths if name), "")
        for path, name, parent in service_paths + device_paths:
            handle = self.api.open_file(path, 0xC0000000, 3, None, 3, 0, None)
            if handle in (None, ALT):
                continue
            try:
                if parent:
                    services = self.api.array(self.api.services, (handle,), Service)
                    svc = next((s for s in services if s.uuid.text() == self.service), None)
                    if svc is None:
                        self.api.close(handle)
                        continue
                else:
                    svc = None  # Handle already identifies the service.
                chars = self.api.array(self.api.chars, (handle, C.byref(svc) if svc is not None else None), Characteristic)
                if not chars:
                    self.api.close(handle)
                    continue
                self.chars = {ch.uuid.text(): ch for ch in chars}
            except OSError:
                self.api.close(handle)
                continue
            self.handle = handle
            self.name = self.name or name
            return
        raise Unavailable("Служба GATT на выбранном устройстве недоступна. Проверьте, что плата включена, сопряжена именно в текущем режиме и не занята другим приложением.")

    def require(self, control, packet, *, notify=True):
        a, b = self.chars.get(control), self.chars.get(packet)
        if a is None or b is None or not a.write or (notify and not (a.notify or a.indicate)):
            raise OSError("Bluetooth: выбранное устройство не предоставило обязательные характеристики.")
        return a, b

    def write(self, ch, payload, response=True):
        if not (ch.write if response else ch.write_no_response):
            raise OSError("Bluetooth: характеристика не поддерживает запрошенный режим записи.")
        if not 0 < len(payload) <= 512:
            raise ValueError("Недопустимый размер записи GATT.")
        data = C.create_string_buffer(4 + len(payload))
        LONG.from_buffer(data).value = len(payload)
        C.memmove(C.addressof(data) + 4, payload, len(payload))
        hr(self.api.set_char(self.handle, C.byref(ch), data, 0, 0 if response else 0x20), "запись GATT")

    def subscribe(self, ch, receiver):
        if not (ch.notify or ch.indicate):
            raise OSError("Характеристика Bluetooth не поддерживает уведомления.")
        descriptors = self.api.array(self.api.descs, (self.handle, C.byref(ch)), Descriptor)
        desc = next((d for d in descriptors if d.kind == 2 and d.uuid.text() == CCCD), None)
        if desc is None:
            raise OSError("Bluetooth: отсутствует дескриптор подписки CCCD.")
        registration = Registration(1, ch)
        def receive(kind, pointer, _):
            if kind != 0 or not pointer:
                return
            event = C.cast(pointer, C.POINTER(Notification)).contents
            if event.attribute not in (ch.handle, ch.value) or not event.value or event.size < 4:
                return
            n = LONG.from_address(event.value).value
            if 0 < n <= min(event.size - 4, 512):
                receiver(C.string_at(event.value + 4, n))

        self.callback = self.api.callback(receive)
        hr(self.api.register(self.handle, 0, C.byref(registration), self.callback, None, C.byref(self.event), 0), "подписка GATT")
        value = DescriptorValue()
        value.kind, value.uuid = 2, desc.uuid
        value.union.config[0], value.union.config[1] = bool(ch.notify), bool(not ch.notify and ch.indicate)
        hr(self.api.set_desc(self.handle, C.byref(desc), C.byref(value), 0), "включение уведомлений GATT")
        self.subscription = desc

    def close(self):
        if self.handle is not None:
            try:
                if self.event.value:
                    self.api.unregister(self.event, 0)
                    self.event = PTR()
                desc = getattr(self, "subscription", None)
                if desc is not None:
                    value = DescriptorValue()
                    value.kind, value.uuid = 2, desc.uuid
                    self.api.set_desc(self.handle, C.byref(desc), C.byref(value), 0)
            finally:
                self.api.close(self.handle)
                self.handle = None
                self.callback = None


async def notifications(session, char, queue):
    loop = asyncio.get_running_loop()
    def receive(data):
        if not loop.is_closed():
            loop.call_soon_threadsafe(queue.put_nowait, data)
    await background(session.subscribe, char, receive)
