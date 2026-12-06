package ru.ommesh.otg;

public final class BleDiscoveryTest {
    private static void equal(Object expected,Object actual,String context) {
        if(!expected.equals(actual))throw new AssertionError(context+": "+actual+" != "+expected);
    }

    private static BleDiscovery.Evidence evidence(boolean uart,boolean loader,String name) {
        return BleDiscovery.Evidence.from(uart,loader,name,null);
    }

    public static void main(String[] args) {
        if(!BleDiscovery.repeaterOtaWindow(BleDiscovery.Kind.MESHCORE,"MeshCore-OTA-ava5")||
            BleDiscovery.repeaterOtaWindow(BleDiscovery.Kind.MESHCORE,null)||
            BleDiscovery.repeaterOtaWindow(BleDiscovery.Kind.MESHCORE,"MeshCore-OTA-")||
            BleDiscovery.repeaterOtaWindow(BleDiscovery.Kind.MESHCORE,"MeshCore-ava5")||
            BleDiscovery.repeaterOtaWindow(BleDiscovery.Kind.DFU,"MeshCore-OTA-ava5")||
            BleDiscovery.repeaterOtaWindow(BleDiscovery.Kind.AMBIGUOUS,"MeshCore-OTA-ava5"))
            throw new AssertionError("Only a current MeshCore repeater OTA advert triggers early PIN");

        BleDiscovery.Evidence running=evidence(true,false,"MeshCore-T114");
        BleDiscovery.Evidence loader=evidence(false,true,null);
        BleDiscovery.Evidence board=evidence(false,false,"T114-DFU");

        equal(BleDiscovery.Kind.MESHCORE,running.kind(),"UART is the running protocol");
        equal(BleDiscovery.Kind.MESHCORE,evidence(true,false,"T114-DFU").kind(),"UART overrides a stale loader name");
        equal(BleDiscovery.Kind.DFU,evidence(false,true,"MeshCore-T114").kind(),"DFU service overrides an app name");
        equal(BleDiscovery.Kind.DFU,loader.kind(),"generic Nordic loader");
        equal(BleDiscovery.Kind.DFU,evidence(false,false,"AdaDFU").kind(),"known legacy name fallback");
        equal(BleDiscovery.Kind.UNKNOWN,evidence(false,false,"My Demo DFU").kind(),"arbitrary names aren't bootloaders");
        equal(BleDiscovery.Kind.UNKNOWN,BleDiscovery.Evidence.from(false,false,null,"T114-DFU").kind(),
            "a stale cached name cannot enable UF2");
        equal(BleDiscovery.Kind.AMBIGUOUS,running.merge(loader).kind(),"both services for one address must not be used");
        equal(BleDiscovery.Kind.AMBIGUOUS,evidence(true,true,"MeshCore").kind(),"both services in one record");
        equal(DfuBoard.T114,loader.merge(board).board,"UUID and board name may arrive separately");
        equal(DfuBoard.T114,board.merge(loader).board,"separate advertisements may arrive in either order");
        equal(BleDiscovery.Kind.AMBIGUOUS,loader.merge(board).merge(evidence(false,false,"T096-DFU")).kind(),
            "conflicting exact Nordic board names must not select a target");
        equal("ESP32-S3",BleDiscovery.chip(1),"Heltec V4 board ID");
        equal("ESP32-C6",BleDiscovery.chip(3),"XIAO C6 board ID");
        equal("nRF52840",BleDiscovery.chip(7),"T114 can also run MeshCore UART");
        equal("nRF52840",BleDiscovery.chip(10),"Mesh Pocket board ID");
        equal("",BleDiscovery.chip(0),"unknown board ID should not guess a chip");
        System.out.println("BleDiscoveryTest passed");
    }
}
