"""One plain-text CDC/serial session; independent of the MeshCore OTA protocol."""
import codecs
import queue
import re
import threading

BAUDS = (9600, 19200, 38400, 57600, 115200, 230400, 460800, 921600)
ENDINGS = {"LF": b"\n", "CR": b"\r", "CRLF": b"\r\n"}


def encode_line(text, ending):
    body = text.strip().encode("utf-8")
    if not body or len(body) > 512 or re.search(rb"[\x00-\x1f\x7f]", body):
        raise ValueError("Введите одну непустую команду без управляющих символов (до 512 байт).")
    return body + ENDINGS[ending]


class TextSerial:
    def __init__(self, path, baud, dtr, *, factory=None):
        if baud not in BAUDS:
            raise ValueError("Неподдерживаемая скорость.")
        self.stop = threading.Event()
        self.events = queue.Queue(256)
        self.writes = queue.Queue(16)
        self.thread = threading.Thread(target=self._work, args=(path, baud, dtr, factory), daemon=True)

    def start(self):
        self.thread.start()

    def send(self, command, ending):
        self.writes.put_nowait(encode_line(command, ending))

    def close(self):
        self.stop.set()

    def _emit(self, kind, value=None):
        try:
            self.events.put_nowait((kind, value))
        except queue.Full:
            # Drop oldest display data instead of blocking the USB reader.
            try:
                self.events.get_nowait()
            except queue.Empty:
                pass
            try:
                self.events.put_nowait((kind, value))
            except queue.Full:
                pass

    def _work(self, path, baud, dtr, factory):
        port = None
        try:
            if factory is None:
                import serial
                factory = serial.Serial
            port = factory(baudrate=baud, timeout=.08, write_timeout=.5)
            port.port = path
            port.dtr = bool(dtr)
            port.rts = False
            if self.stop.is_set():
                return
            port.open()
            self._emit("connected")
            decoder = codecs.getincrementaldecoder("utf-8")("replace")
            while not self.stop.is_set():
                try:
                    pending = self.writes.get_nowait()
                except queue.Empty:
                    pending = None
                if pending is not None:
                    if port.write(pending) != len(pending):
                        raise OSError("Команда отправлена не полностью.")
                data = port.read(min(max(port.in_waiting, 1), 4096))
                chunk = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", decoder.decode(data))
                if chunk:
                    self._emit("data", chunk)
        except (OSError, ValueError, ImportError) as exc:
            self._emit("error", str(exc))
        finally:
            if port is not None:
                try:
                    if port.is_open:
                        port.rts = False
                        port.dtr = False
                except (OSError, ValueError):
                    pass
                finally:
                    try:
                        port.close()
                    except OSError:
                        pass
            self._emit("closed")


# CONSOLE_CATALOG_BEGIN
COMMAND_TSV = 'both\tread\tver\tver\tВерсия и номер сборки.\nboth\tread\tmcrs\tmcrs\tИдентификатор сборки MeshCore RS.\nboth\tread\tboard\tboard\tМодель платы по данным прошивки.\nboth\tread\tget name\tget name\tИмя ноды.\nboth\tread\tget radio\tget radio\tЧастота, полоса, SF и CR.\nboth\tread\tget freq\tget freq\tЧастота LoRa.\nboth\tread\tget tx\tget tx\tНастроенная мощность передачи.\nboth\tread\tget af\tget af\tПараметр airtime factor.\nboth\tread\tget dutycycle\tget dutycycle\tНастройка ограничения эфирного времени.\nboth\tread\tget rxdelay\tget rxdelay\tНастройка задержки приёма.\nboth\tread\tget cad\tget cad\tНастройка проверки занятости канала.\nboth\tread\tget radio.rxgain\tget radio.rxgain\tНастройка усиления приёмника.\nboth\tread\tfw\tfw\tСостояние и возможности обновления.\nboth\tread\tget fw.root\tget fw.root\tОтпечатки доверенных ключей обновления.\nboth\tread\tget fw.owner\tget fw.owner\tОтпечатки ключей владельца.\nboth\tread\tget fw.auto\tget fw.auto\tРежим автоматического обновления.\nboth\tread\tget fw.channel\tget fw.channel\tВыбранный канал обновлений.\nboth\tread\tget fw.source\tget fw.source\tВыбранный источник обновлений.\nboth\tread\tget wifi.status\tget wifi.status\tСостояние Wi-Fi на плате с Wi-Fi.\nrep\tread\tneighbors\tneighbors\tСписок известных соседей репитера.\nrep\tread\tclock\tclock\tТекущее время репитера.\nrep\tread\tstats-radio\tstats-radio\tРадиостатистика в USB-консоли репитера.\nrep\tread\tstats-packets\tstats-packets\tСтатистика пакетов в USB-консоли.\nrep\tread\tstats-core\tstats-core\tСчётчики ядра сети в USB-консоли.\nrep\tread\tpower\tpower\tПоказания питания, если доступны.\nrep\tread\tsensor list\tsensor list\tСписок датчиков.\nrep\tread\tpowersaving stats\tpowersaving stats\tПоследняя статистика энергосбережения.\ncomp\tread\tget time.status\tget time.status\tСостояние синхронизации времени.\ncomp\tread\tget time.sync\tget time.sync\tНастройка синхронизации времени.\ncomp\tread\tget tz.offset\tget tz.offset\tСмещение локального времени.\ncomp\tread\tget wifi.ip\tget wifi.ip\tIP-адрес на плате с Wi-Fi.\ncomp\tread\tget screen\tget screen\tРежим экрана, если он есть.\ncomp\tread\tget led\tget led\tСостояние светодиода, если он есть.\ncomp\tread\tget rtpath\tget rtpath\tНастройка прямых путей.\nboth\taction\ttime sync\ttime sync\tЗапрашивает синхронизацию часов.\nboth\taction\tfw check\tfw check\tЗапрашивает проверку обновлений по сети.\nboth\taction\tfw update\tfw update\tЗапрашивает получение доступного обновления.\nboth\taction\tfw install\tfw install\tУстанавливает подготовленное обновление, если поддерживается.\nboth\taction\tfw rollback\tfw rollback\tОткатывает прошивку, если плата и сборка это поддерживают.\nboth\taction\tset name\tset name <имя>\tИзменяет имя ноды.\nboth\taction\tset radio\tset radio <МГц>,<кГц>,<SF>,<CR>\tМеняет настройки LoRa; нода может потерять связь с сетью.\nboth\taction\treboot\treboot\tПерезагружает плату.\nrep\taction\tfw wifi\tfw wifi\tОткрывает страницу обновления и выдаёт одноразовый код на платах с веб-OTA.\nrep\taction\tfw ble\tfw ble\tОткрывает окно Bluetooth OTA на поддерживаемой плате.\nrep\taction\tadvert\tadvert\tОтправляет объявление в сеть.\nrep\taction\tadvert.zerohop\tadvert.zerohop\tОтправляет объявление только соседям в пределах одного перехода.\nrep\taction\tdiscover.neighbors\tdiscover.neighbors\tОтправляет сетевой запрос обнаружения соседей.\nrep\taction\tclear stats\tclear stats\tСбрасывает счётчики статистики.\ncomp\taction\tset time.sync\tset time.sync <режим>\tМеняет режим синхронизации часов.'
# CONSOLE_CATALOG_END

COMMANDS = tuple(tuple(row.split("\t")) for row in COMMAND_TSV.splitlines())
ROLE_LABELS = {"both": "Обе роли", "rep": "Репитер", "comp": "Компаньон"}


def console_hints(text, role="both", limit=8):
    # A suggestion fills only; argument placeholders are never passed to serial.
    prefix = " ".join(text.lower().split()) + (" " if text.strip() and text[-1:].isspace() else "")
    if not prefix or len(prefix) > 80:
        return []
    hints = [row for row in COMMANDS if row[2].startswith(prefix) and (role == "both" or row[0] in ("both", role))]
    return [] if len(hints) == 1 and hints[0][2] == prefix else hints[:limit]


def console_help(role="both"):
    return "\n\n".join(
        f"{syntax}   [{ROLE_LABELS[where]}{' · Действие' if kind == 'action' else ''}]\n{description}"
        for where, kind, _, syntax, description in COMMANDS
        if role == "both" or where in ("both", role)
    )

# Exact firmware model strings; never infer a model from a USB bridge or chipset.
BOARD_REPLIES = frozenset({
    "Heltec V4", "Heltec V4 OLED", "Heltec V4.3 OLED", "Heltec V3",
    "Heltec Wireless Paper", "LilyGO T3-S3", "LilyGo T3-S3", "Seeed XIAO ESP32-C6", "XIAO ESP32-C6",
})


def parse_board_reply(raw):
    for line in raw.decode("ascii", "replace").splitlines():
        # MeshCore RS prefixes the reply on its USB repeater console.
        match = re.fullmatch(r"[ \t]*-> ([^\r\n]{1,60})[ \t]*", line)
        if match and match[1].strip() in BOARD_REPLIES:
            return match[1].strip()
    return None


def query_board(port, vid, pid, *, factory=None):
    """Fixed, bounded, read-only fallback for known ESP USB identities."""
    import time
    if (vid, pid) not in {(0x303a, 0x1001), (0x10c4, 0xea60), (0x1a86, 0x7523), (0x1a86, 0x55d4), (0x0403, 0x6001)}:
        return None
    if factory is None:
        import serial
        factory = serial.Serial
    link = factory(port=None, baudrate=115200, timeout=0.075, write_timeout=0.25)
    try:
        # Keep CP210x DTR/RTS low; DTR only for native ESP USB JTAG.
        link.dtr, link.rts, link.port = (vid, pid) == (0x303a, 0x1001), False, port
        link.open()
        link.reset_input_buffer()
        # Do not send a blank line: some CLI modes take it as a commit.
        link.write(b"board\r")
        retry = time.monotonic() + 0.40
        deadline = retry + 0.48
        repeated = False
        received = bytearray()
        while time.monotonic() < deadline and len(received) < 4096:
            received.extend(link.read(min(128, max(1, link.in_waiting))))
            if received.endswith((b"\n", b"\r")):
                model = parse_board_reply(received)
                if model:
                    return model
            if not repeated and time.monotonic() >= retry:
                link.write(b"board\r")
                repeated = True
    finally:
        link.close()
    return None
