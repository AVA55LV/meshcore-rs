package ru.ommesh.otg;

final class UsbConsoleCommandsTest {
    private static void check(boolean ok) { if (!ok) throw new AssertionError(); }
    public static void main(String[] args) {
        check(UsbConsoleCommands.ENTRIES.size() >= 45);
        check(UsbConsoleCommands.hints("FW WI", 1).get(0).command.equals("fw wifi"));
        check(UsbConsoleCommands.hints("FW WI", 2).isEmpty());
        check(UsbConsoleCommands.hints("get  time.", 2).size() == 2);
        check(UsbConsoleCommands.hints("get  time.", 1).isEmpty());
        check(UsbConsoleCommands.hints(" ", 0).isEmpty());
        check(UsbConsoleCommands.hints("ver", 0).isEmpty());
        check(UsbConsoleCommands.hints("set nam", 0).get(0).insertion().equals("set name "));
        check(UsbConsoleCommands.help(0).contains("stats-radio  [Репитер]"));
        check(UsbConsoleCommands.help(0).contains("get time.status  [Компаньон]"));
        check(UsbConsoleCommands.help(0).contains("fw  [Обе роли]"));
        check(UsbConsoleCommands.help(1).contains("fw wifi  [Репитер · Действие]"));
        check(!UsbConsoleCommands.help(2).contains("fw wifi"));
        check("Heltec V4.3 OLED".equals(UsbConsoleCommands.parseBoardReply("board\r\n  -> Heltec V4.3 OLED\r\n")));
        check(UsbConsoleCommands.parseBoardReply("Found Heltec V4.3 OLED\r\n  -> ESP32-S3\r\n")==null);
        try {
            byte[] hdr={'M','C','F','W',1,1,1};
            EspInstall.requireManualTarget(hdr,1,1);
            try { EspInstall.requireManualTarget(hdr,1,2); throw new AssertionError(); }
            catch(java.io.IOException expected) {}
        } catch(java.io.IOException unexpected) { throw new AssertionError(unexpected); }
        System.out.println("USB console role labels, syntax and hints passed");
    }
}
