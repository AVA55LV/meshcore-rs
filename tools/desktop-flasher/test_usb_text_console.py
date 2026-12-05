import queue
import unittest

from usb_text_console import TextSerial, encode_line


class ConsoleTest(unittest.TestCase):
    def test_exact_line_and_reject_multiline(self):
        self.assertEqual(encode_line(" ver ", "LF"), b"ver\n")
        self.assertEqual(encode_line("get name", "CRLF"), b"get name\r\n")
        self.assertEqual(encode_line("board", "CR"), b"board\r")
        for text in ("", "ver\nboard", "x"*513, "get\x00"):
            with self.assertRaises(ValueError):
                encode_line(text, "LF")

    def test_no_auto_write_text_roundtrip_and_close(self):
        wire = []
        incoming = queue.Queue()
        class Serial:
            port = ""
            is_open = False
            dtr = rts = True
            in_waiting = 1

            def __init__(self, **options):
                assert options["baudrate"] == 115200

            def open(self):
                assert self.port == "loop-device" and self.dtr and not self.rts
                self.is_open = True

            def write(self, data):
                wire.append(data)
                incoming.put("v1.18.0-rs · репитер".encode())
                return len(data)

            def read(self, n):
                try:
                    return incoming.get(timeout=.01)
                except queue.Empty:
                    return b""

            def close(self):
                wire.append(("closed", self.dtr, self.rts))
                self.is_open = False

        link = TextSerial("loop-device",115200,True,factory=Serial)
        link.start()
        self.assertEqual(link.events.get(timeout=2),("connected",None))
        self.assertEqual(wire,[])
        link.send("ver","LF")
        self.assertEqual(link.events.get(timeout=2),("data","v1.18.0-rs · репитер"))
        link.close()
        self.assertEqual(link.events.get(timeout=2),("closed",None))
        self.assertEqual(wire,[b"ver\n",("closed",False,False)])


if __name__ == "__main__":
    unittest.main()
