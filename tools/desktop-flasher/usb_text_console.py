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
