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

class CatalogAndBoardProbeTest(unittest.TestCase):
    def test_role_help_filter_and_prefix(self):
        from usb_text_console import console_help, console_hints
        self.assertIn("stats-radio   [Репитер]", console_help())
        self.assertIn("get time.status   [Компаньон]", console_help())
        self.assertIn("ver   [Обе роли]", console_help())
        self.assertEqual(console_hints("get  TIME.", "rep"), [])
        self.assertEqual(len(console_hints("get  TIME.", "comp")), 2)
        self.assertEqual(console_hints("fw wi","rep")[0][2], "fw wifi")
        self.assertEqual(console_hints("fw wi","comp"), [])
        self.assertEqual(console_hints("ver"), [])

    def test_model_reply_not_guessed(self):
        from usb_text_console import parse_board_reply, query_board
        self.assertIsNone(parse_board_reply(b"boot log: Heltec V4.3 OLED\n  -> ESP32-S3\r\n"))
        self.assertIsNone(parse_board_reply(b"  -> Heltec V4 but modified\r\n"))
        self.assertIsNone(query_board("COM1",None,None,factory=lambda **_: self.fail("unidentified port")))
        sent = []
        class Link:
            def __init__(self, **kw): self.data = b"board\r\n  -> Heltec V4.3 OLED\r\n"
            def open(self): sent.append((self.port,self.dtr,self.rts))
            def reset_input_buffer(self): pass
            def write(self, data): sent.append(data)
            def read(self, n):
                out,self.data=self.data[:n],self.data[n:]
                return out
            @property
            def in_waiting(self): return len(self.data)
            def close(self): sent.append("closed")
        self.assertEqual(query_board("COM7",0x303a,0x1001,factory=Link),"Heltec V4.3 OLED")
        self.assertEqual(sent,[("COM7",True,False),b"board\r","closed"])
