"""The local IPv4 web updater printed by ESP MeshCore RS, not companion TCP."""
import hashlib
import http.client
import ipaddress
from pathlib import Path
import re
import struct
import sys

_OCTET = r"(?:0|[1-9][0-9]{0,2})"
_URL = re.compile(r"http://(" + r"\.".join([_OCTET] * 4) + r")/update")
_LAN = tuple(ipaddress.IPv4Network(x) for x in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))


def looks_like_web(text):
    return any(c in text for c in "/\\?#@")


def validated(text):
    address = text.strip(" \t\r\n")
    match = _URL.fullmatch(address)
    if not match:
        return None
    try:
        ip = ipaddress.IPv4Address(match[1])
    except ValueError:
        return None
    return address if any(ip in block for block in _LAN) else None

# Native OTA (the repeater expects a fixed-length raw .mcfw body, not multipart).

LIMIT = 8 * 1024 * 1024
ACCEPTED = "Плата приняла образ и сообщила о перезагрузке. Запуск новой сборки ещё не подтверждён."
UNKNOWN = "Нет подтверждения от платы. Проверьте её версию перед повтором; запись не повторялась."
NOT_READY = "Веб-обновление недоступно. Проверьте локальный адрес и заново выполните fw wifi."


class UploadError(Exception):
    pass


def code_valid(code):
    return re.fullmatch(r"[1-9][0-9]{5}", code) is not None


def validate(data):
    if not 54 <= len(data) <= LIMIT or data[:5] != b"MCFW\x01":
        raise UploadError("Выберите полный подписанный файл .mcfw.")
    if data[5:7] != b"\x01\x01":
        raise UploadError("Нужен образ Heltec V4 для роли «репитер».")
    index = 53 + data[52]
    if data[52] > 31 or index >= len(data):
        raise UploadError("Повреждён заголовок .mcfw.")
    count = data[index]
    start = index + 1 + 96 * count
    size, = struct.unpack_from("<I", data, 12)
    if not 0 < count <= 8 or not size or len(data) - start != size:
        raise UploadError("Нужен полный образ .mcfw с подписью, не дельта.")
    if hashlib.sha256(memoryview(data)[start:]).digest() != data[16:48]:
        raise UploadError("Контрольная сумма образа .mcfw не совпадает.")


def _exchange(host, port, path, data=None, progress=None):
    connection = http.client.HTTPConnection(host, port, timeout=6)
    try:
        # HTTPConnection does not use a system proxy or follow redirects.
        connection.connect()
        connection.sock.settimeout(8 if data is None else 25)
        connection.putrequest("GET" if data is None else "POST", path, skip_accept_encoding=True)
        connection.putheader("Connection", "close")
        if data is not None:
            connection.putheader("Content-Type", "application/octet-stream")
            connection.putheader("Content-Length", str(len(data)))
        connection.endheaders()
        if data is None:
            return _read_reply(connection.getresponse())
        # Listen while sending: the ESP can answer 403 before reading the body.
        # Keep a reference to this exact socket. Never let HTTPConnection.send()
        # reopen a socket after an early reply, and never retry a write.
        from concurrent.futures import ThreadPoolExecutor
        sock = connection.sock
        with ThreadPoolExecutor(max_workers=1) as pool:
            result = pool.submit(_read_post_reply, sock)
            try:
                view = memoryview(data)
                for pos in range(0, len(data), 8192):
                    if result.done():
                        break
                    end = min(pos+8192, len(data))
                    sock.sendall(view[pos:end])
                    if progress:
                        progress(end, len(data))
            except OSError:
                # Read the error if it was delivered; otherwise report unknown.
                pass
            return result.result()
    finally:
        connection.close()


def _read_post_reply(sock):
    with http.client.HTTPResponse(sock) as response:
        response.begin()
        return _read_reply(response)


def _read_reply(result):
    length = result.headers.get_all("Content-Length") or []
    if (len(length) != 1 or not re.fullmatch(r"[0-9]{1,5}", length[0])
            or int(length[0]) > 8192 or result.getheader("Transfer-Encoding") is not None):
        raise OSError("Invalid HTTP response")
    raw = result.read(int(length[0]))
    if len(raw) != int(length[0]):
        raise OSError("Incomplete HTTP response")
    return result.status, raw.decode("utf-8", "replace")


def _upload_at(host, port, code, data, progress=None):
    validate(data)
    if not code_valid(code):
        raise UploadError("Введите шестизначный код из свежего ответа fw wifi.")
    try:
        status, page = _exchange(host, port, "/update")
    except (OSError, http.client.HTTPException):
        raise UploadError(NOT_READY) from None
    if status != 200 or "MeshCore repeater:" not in page or "/update?code=" not in page:
        raise UploadError(NOT_READY)
    try:
        status, reply = _exchange(host, port, "/update?code=" + code, data, progress)
    except (OSError, http.client.HTTPException):
        raise UploadError(UNKNOWN) from None
    if status == 200 and reply.strip() == "OK: image verified, rebooting into it":
        return ACCEPTED
    if status == 403:
        raise UploadError("Код не принят. Выполните fw wifi заново и проверьте свежий код.")
    if status == 413:
        raise UploadError("Образ больше слота обновления на плате.")
    if status == 400:
        if reply.lstrip().startswith(("unsigned image", "release refused:")):
            raise UploadError("Плата отклонила выпуск: проверьте совместимость сборки и доверенный ключ.")
        raise UploadError("Плата отклонила образ. Проверьте формат, целостность и версию файла.")
    raise UploadError(UNKNOWN)


def upload(url, code, path, progress=None):
    address = validated(url)
    if not address:
        raise UploadError("Нужен локальный адрес http://…/update из команды fw wifi.")
    path = Path(path)
    if path.suffix.lower() != ".mcfw":
        raise UploadError("Выберите полный подписанный .mcfw для Heltec V4 (репитер).")
    try:
        with path.open("rb") as stream:
            data = stream.read(LIMIT+1)
    except OSError:
        raise UploadError("Не удалось открыть выбранный файл прошивки.") from None
    return _upload_at(address[7:-7], 80, code, data, progress)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("Ожидаются адрес и файл .mcfw. Код передаётся по закрытому каналу ввода.", file=sys.stderr)
        sys.exit(2)
    try:
        # WinForms passes it over a private pipe, never in arguments or journal.
        code = sys.stdin.readline(16).strip()
        print(upload(sys.argv[1], code, sys.argv[2], lambda n,t: print("OTA_PROGRESS", n, t)))
    except UploadError as error:
        print(error, file=sys.stderr)
        sys.exit(1)
