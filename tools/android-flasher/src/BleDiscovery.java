package ru.ommesh.otg;

import java.util.Locale;

/** Bluetooth discovery evidence, independent of GATT and Android UI. */
final class BleDiscovery {
    enum Kind { UNKNOWN, MESHCORE, DFU, AMBIGUOUS }

    static final class Evidence {
        final boolean uart, legacyDfu, runningName, loaderName, conflictingBoards;
        final DfuBoard board;

        private Evidence(boolean uart,boolean legacyDfu,boolean runningName,boolean loaderName,DfuBoard board,
                         boolean conflictingBoards){
            this.uart=uart;this.legacyDfu=legacyDfu;this.runningName=runningName;this.loaderName=loaderName;this.board=board;
            this.conflictingBoards=conflictingBoards;
        }

        static Evidence from(boolean uart,boolean legacyDfu,String advertisedName,String cachedName) {
            String name=advertisedName==null?cachedName:advertisedName;
            boolean runningName=name!=null&&name.toLowerCase(Locale.ROOT).startsWith("meshcore");
            // Do not infer a bootloader or a precise model from Android's possibly stale cached name.
            DfuBoard board=DfuBoard.fromAdvertisement(advertisedName);
            String key=advertisedName==null?"":advertisedName.toLowerCase(Locale.ROOT).replaceAll("[^a-z0-9]","");
            boolean loaderName=board!=null||key.equals("adadfu")||key.equals("dfutarg")||key.equals("dfu")
                ||key.equals("nordicdfu")||key.equals("nordicdfutarg")||key.equals("nrf52dfu");
            return new Evidence(uart,legacyDfu,runningName,loaderName,board,false);
        }

        Evidence merge(Evidence other) {
            boolean conflict=conflictingBoards||other.conflictingBoards
                ||(board!=null&&other.board!=null&&board!=other.board);
            return new Evidence(uart||other.uart,legacyDfu||other.legacyDfu,
                runningName||other.runningName,loaderName||other.loaderName,
                conflict?null:(other.board==null?board:other.board),conflict);
        }

        Kind kind() {
            if(conflictingBoards && (legacyDfu||!uart))return Kind.AMBIGUOUS;
            if(uart&&legacyDfu)return Kind.AMBIGUOUS;
            if(legacyDfu)return Kind.DFU;
            if(uart)return Kind.MESHCORE;
            if(runningName&&loaderName)return Kind.AMBIGUOUS;
            if(loaderName)return Kind.DFU;
            return runningName?Kind.MESHCORE:Kind.UNKNOWN;
        }

        boolean sameAs(Evidence other){
            return uart==other.uart&&legacyDfu==other.legacyDfu
                &&runningName==other.runningName&&loaderName==other.loaderName
                &&conflictingBoards==other.conflictingBoards&&board==other.board;
        }
    }

    /** Only the fresh advertised OTA name qualifies; never a cached or DFU name. */
    static boolean repeaterOtaWindow(Kind kind,String advertisedName){
        String prefix="meshcore-ota-";
        return kind==Kind.MESHCORE&&advertisedName!=null&&advertisedName.length()>prefix.length()
            &&advertisedName.regionMatches(true,0,prefix,0,prefix.length());
    }

    /** MeshCore UART itself is common to nRF52 and ESP; only a protocol board ID identifies the chip. */
    static String chip(int board) {
        switch(board) {
            case 1: case 2: case 6: case 8: return "ESP32-S3";
            case 3: return "ESP32-C6";
            case 4: case 5: case 7: case 9: case 10: return "nRF52840";
            default: return "";
        }
    }

    private BleDiscovery() {}
}
