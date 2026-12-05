"""Shared Bluetooth discovery for the desktop MeshCore and Nordic DFU views."""

class BluetoothScanUnavailable(OSError):
    """A Bluetooth availability problem that the scan UI can show directly."""


def unavailable_message(exc, reason):
    messages = {
        reason.POWERED_OFF: "Адаптер выключен. Включите Bluetooth в настройках системы и повторите поиск.",
        reason.NO_BLUETOOTH: "Адаптер не найден. Подключите адаптер Bluetooth LE и повторите поиск.",
        reason.NO_BLE_CENTRAL_ROLE: "Адаптер не поддерживает поиск устройств Bluetooth LE.",
        reason.DENIED_BY_USER: "Разрешите приложению доступ к Bluetooth в настройках системы.",
        reason.DENIED_BY_SYSTEM: "Система ограничила доступ к Bluetooth.",
    }
    message = messages.get(exc.reason, "Проверьте, что адаптер включён и доступ разрешён.")
    return f"Bluetooth. {message}"


async def discover_ble(timeout=10):
    from bleak import BleakScanner
    from bleak.exc import BleakBluetoothNotAvailableError, BleakBluetoothNotAvailableReason as Reason

    try:
        return await BleakScanner.discover(timeout=timeout, return_adv=True)
    except BleakBluetoothNotAvailableError as exc:
        raise BluetoothScanUnavailable(unavailable_message(exc, Reason)) from exc
