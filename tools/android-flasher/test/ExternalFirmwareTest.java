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

        expect(FirmwareReleases.Source.labels().length==2&&FirmwareReleases.Source.githubLabels().length==4);
        System.out.println("External source origin, format, model and role checks passed");
    }
}
