package ru.ommesh.otg;

import org.json.*;
import java.util.*;

final class ExternalFirmwareTest {
    private static JSONObject file(String source,String tag,String name,int size)throws Exception {
        return new JSONObject().put("name",name).put("size",size)
            .put("digest","sha256:"+String.join("",Collections.nCopies(64,"a")))
            .put("browser_download_url","https://github.com/"+source+"/releases/download/"+tag+"/"+name);
    }
    private static String release(String tag,JSONObject... files)throws Exception{
        return new JSONArray().put(new JSONObject().put("tag_name",tag).put("assets",new JSONArray(Arrays.asList(files)))).toString();
    }
    static void expect(boolean yes){if(!yes)throw new AssertionError();}
    public static void main(String[] args)throws Exception{
        FirmwareReleases.Source y=FirmwareReleases.Source.YAZI,o=FirmwareReleases.Source.OFFICIAL;
        String t="smartui-0.22";
        List<ExternalFirmware.FileEntry> a=ExternalFirmware.parse(release(t,
            file(y.repo,t,"Heltec_V4.3_UI_0.22-merged.bin",16711680),
            file(o.repo,t,"Heltec_V4.3_UI_0.22-update.bin",500),
            file(y.repo,t,"SmartUI_Developer_Kit_0.22.zip",4000)),y);
        expect(a.size()==1&&a.get(0).model.equals("Heltec V4.3")&&a.get(0).role==2);
        ExternalFirmware.FileEntry update=ExternalFirmware.parse(release(t,
            file(y.repo,t,EspInstall.SMARTUI_V43,500)),y).get(0);
        Ota.Device oled=new Ota.Device();oled.board=1;oled.role=2;oled.model="Heltec V4.3 OLED";
        expect(ExternalFirmware.hasExactUsbTarget(update,oled));
        oled.model="Heltec V4.3 R8";expect(!ExternalFirmware.hasExactUsbTarget(update,oled));
        oled.model="Heltec V4.3 OLED";oled.role=1;expect(!ExternalFirmware.hasExactUsbTarget(update,oled));
        oled.textOnly=true;oled.board=0;oled.role=0;expect(ExternalFirmware.hasExactUsbTarget(update,oled));
        expect(!ExternalFirmware.hasExactUsbTarget(a.get(0),oled));
        t="repeater-v1.19.0";
        List<ExternalFirmware.FileEntry> b=ExternalFirmware.parse(release(t,
            file(o.repo,t,"heltec_v4_repeater-v1.19.0-a292187-merged.bin",200),
            file(o.repo,t,"heltec_v4_r8_repeater-v1.19.0-a292187-merged.bin",300),
            file(o.repo,t,"Heltec_t114_room_server-v1.19.0-a292187.zip",150)),o);
        expect(b.size()==3&&b.get(0).role==1&&b.get(2).role==3);
        expect(!b.get(0).model.equals(b.get(1).model));
        Ota.Device v4=new Ota.Device();v4.board=1;v4.role=1;v4.model="Heltec V4";
        expect(ExternalFirmware.hasExactUsbTarget(b.get(0),v4));
        expect(!ExternalFirmware.hasExactUsbTarget(b.get(1),v4)); // R8 must not be inferred.
        v4.role=2;expect(!ExternalFirmware.hasExactUsbTarget(b.get(0),v4));
        v4.role=1;v4.textOnly=true;expect(!ExternalFirmware.hasExactUsbTarget(b.get(0),v4));
        expect(!ExternalFirmware.hasExactUsbTarget(b.get(0),null));

        t="companion-v1.19.0";
        List<ExternalFirmware.FileEntry> n=ExternalFirmware.parse(release(t,
            file(o.repo,t,"Heltec_t096_companion_radio_ble-v1.19.0-a292187.uf2",512),
            file(o.repo,t,"Heltec_t114_companion_radio_ble-v1.19.0-a292187.uf2",512),
            file(o.repo,t,"Heltec_t114_without_display_companion_radio_ble-v1.19.0-a292187.uf2",512),
            file(o.repo,t,"Heltec_t114_without_display_companion_radio_usb-v1.19.0-a292187.uf2",512),
            file(o.repo,t,"Heltec_t114_without_display_companion_radio_ble-v1.19.0-a292187.zip",512),
            file(o.repo,t,"Mesh_pocket_companion_radio_ble-v1.19.0-a292187.uf2",512),
            file(o.repo,t,"heltec_meshpocket_v2_companion_radio_ble-v1.19.0-a292187.uf2",512)),o);
        expect(n.size()==7);
        ExternalFirmware.NrfTarget screenless=new ExternalFirmware.NrfTarget(
            "t114","Heltec T114 without display","companion_radio_ble");
        expect(ExternalFirmware.hasExactNrfTarget(n.get(2),screenless));
        for(int i:new int[]{0,1,3,4,5,6})expect(!ExternalFirmware.hasExactNrfTarget(n.get(i),screenless));
        expect(!ExternalFirmware.hasExactNrfTarget(n.get(2),null));
        expect(!ExternalFirmware.hasExactUsbTarget(n.get(2),v4));
        expect(ExternalFirmware.hasExactNrfTarget(n.get(0),
            new ExternalFirmware.NrfTarget("t096","Heltec T096","companion_radio_ble")));
        expect(ExternalFirmware.hasExactNrfTarget(n.get(6),
            new ExternalFirmware.NrfTarget("mesh-pocket","Heltec meshpocket v2","companion_radio_ble")));
        expect(!ExternalFirmware.hasExactNrfTarget(n.get(5),
            new ExternalFirmware.NrfTarget("mesh-pocket-v2","Mesh pocket","companion_radio_ble")));
        expect(ExternalFirmware.nrfFamily(null,new Uf2Drive.Info("Unknown nRF52840","X","1","")).isEmpty());
        expect(ExternalFirmware.nrfFamily(null,new Uf2Drive.Info("Heltec MeshPocket V2","X","1","")).equals("mesh-pocket-v2"));
        expect(ExternalFirmware.nrfFamily(DfuBoard.T114,null).equals("t114"));
        expect(FirmwareReleases.Source.labels().length==2&&FirmwareReleases.Source.githubLabels().length==4);
        System.out.println("External source origin, format, model and role checks passed");
    }
}
