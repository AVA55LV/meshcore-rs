package ru.ommesh.otg;

import java.io.IOException;
import java.util.Arrays;
import org.json.JSONObject;

/** Host-JVM regression test for recommendation and offline compatibility. */
public final class DeviceFirmwareTest {
    private static void require(boolean condition,String message) {
        if(!condition)throw new AssertionError(message);
    }

    private interface CheckedAction {void run()throws Exception;}
    private static void mustReject(CheckedAction action,String message)throws Exception{
        try{action.run();}catch(IOException expected){return;}
        throw new AssertionError(message);
    }

    private static Ota.Device device() {
        Ota.Device d=new Ota.Device();
        d.board=7;d.role=FirmwareReleases.COMPANION;d.build=192;d.runningSize=8192;
        d.capacity=8192;d.roots=1;d.hash=new byte[]{1,2,3,4,5,6,7,8};
        return d;
    }

    private static FirmwareReleases.Asset asset(int build,int base,boolean preview)throws Exception{
        String tag="v1.0-r"+build;
        String name="heltec-t114-companion-1.0-r"+build+".from-r"+base+".mcfd";
        JSONObject metadata=new JSONObject().put("name",name).put("size",500)
            .put("browser_download_url","https://github.com/cm4ker/meshcore-rs/releases/download/"+tag+"/"+name);
        return FirmwareReleases.releaseAsset(metadata,tag,preview);
    }

    private static byte[] delta(Ota.Device d) {
        byte[] file=new byte[188];
        java.nio.ByteBuffer b=java.nio.ByteBuffer.wrap(file).order(java.nio.ByteOrder.LITTLE_ENDIAN);
        b.put(new byte[]{'M','C','F','W',1,(byte)d.board,(byte)d.role,0}).putInt(194).putInt(4096);
        b.put(53,(byte)1);
        b.position(150);
        b.putInt(d.runningSize).put(d.hash);
        return file;
    }

    public static void main(String[] args)throws Exception {
        Ota.Device original=device(), live=device();
        DeviceFirmware context=new DeviceFirmware("ble:01",2,original);
        require(context.matches("ble:01",2,live),"a repeated identical check should be accepted");
        require(!context.matches("ble:02",2,live),"a different endpoint must be rejected");
        require(!context.matches("ble:01",0,live),"a different transport must be rejected");
        live.hash[0]++;
        require(!context.matches("ble:01",2,live),"same number with different payload must be rejected");
        FirmwareReleases.Asset preview=asset(195,192,true), wrongBase=asset(196,191,false), stable=asset(194,192,false);
        require(context.stableRecommendation(Arrays.asList(preview,wrongBase,stable))==stable,
            "skip a preview and a delta for a different build");
        require(context.stableRecommendation(Arrays.asList(preview,wrongBase))==null,
            "preview-only catalog must not imply a stable recommendation");
        FirmwareReleases.Asset newer=asset(197,192,false);
        require(context.stableRecommendation(Arrays.asList(stable,newer,wrongBase),FirmwareReleases.Source.MESHCORE_RS)==newer,
            "select newest compatible release independently of asset order");
        require(context.stableRecommendation(Arrays.asList(newer),FirmwareReleases.Source.OMCASM)==null,
            "do not recommend a file from a different opened repository");
        byte[] compatible=delta(original);
        require(context.checkPayload(FirmwareFormat.MCFD,194,192,compatible).size==4096,
            "matching checked delta should pass");
        mustReject(()->context.checkPayload(FirmwareFormat.MCFD,194,191,compatible),"wrong source number accepted");
        compatible[154]++;
        mustReject(()->context.checkPayload(FirmwareFormat.MCFD,194,192,compatible),"wrong source hash accepted");
        compatible[154]--;
        compatible[6]=FirmwareReleases.REPEATER;
        mustReject(()->context.checkPayload(FirmwareFormat.MCFD,194,192,compatible),"wrong role accepted");
        System.out.println("Catalog recommendation, endpoint binding and cached delta checks passed");
    }
}
