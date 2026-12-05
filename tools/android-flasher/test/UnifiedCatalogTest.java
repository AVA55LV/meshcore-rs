package ru.ommesh.otg;

import java.nio.file.*;
import java.util.*;
import org.json.*;

public final class UnifiedCatalogTest {
    static void yes(boolean value,String what){if(!value)throw new AssertionError(what);}
    private static JSONObject asset(String filename) throws Exception {
        return new JSONObject().put("name",filename).put("size",100)
            .put("digest","sha256:"+String.join("",Collections.nCopies(64,"a")))
            .put("browser_download_url","https://github.com/cm4ker/omcasm/releases/download/latest-test/"+filename);
    }
    private static void actual(JSONObject release)throws Exception{
        List<FirmwareLibrary.Version> versions=FirmwareLibrary.parse(new JSONArray().put(release).toString(),FirmwareReleases.Source.OMCASM);
        yes(versions.size()==1&&versions.get(0).prerelease,"test release visible");
        Set<String> names=new HashSet<>();
        for(FirmwareReleases.Asset entry:versions.get(0).select(0,0))names.add(entry.name);
        yes(names.containsAll(Arrays.asList("heltec-v4-repeater.bin","t114-companion.uf2","t096-companion.bin",
            "mesh-pocket-companion.uf2","promicro-installer.bin")),"all roles and BIN families visible");
        yes(!names.contains("SHA256SUMS.txt"),"checksum not a firmware entry");
        if(release.optString("name").contains("bb26c7b"))yes(names.size()==28,"all 28 published firmware binaries");
    }
    public static void main(String[] args)throws Exception{
        yes(FirmwareReleases.Source.labels().length==FirmwareReleases.Source.values().length,"same four sources");
        JSONArray files=new JSONArray();
        for(String filename:Arrays.asList("heltec-v4-repeater.bin","t114-companion.uf2","t096-companion.bin",
            "mesh-pocket-companion.uf2","promicro-installer.bin","SHA256SUMS.txt","arbitrary.bin"))
            files.put(asset(filename));
        JSONObject release=new JSONObject().put("assets",files).put("tag_name","latest-test").put("prerelease",true);
        actual(release);
        if(args.length>0)actual(new JSONObject(new String(Files.readAllBytes(Paths.get(args[0])),"UTF-8")));
        for(FirmwareReleases.Source source:Arrays.asList(FirmwareReleases.Source.YAZI,FirmwareReleases.Source.OFFICIAL)){
            byte[] data={1,2,3};
            String name=source==FirmwareReleases.Source.YAZI?"Heltec_V4.3_UI_0.22-update.bin":"Heltec_T114_companion_radio_ble-v1.19.0.zip";
            JSONObject meta=new JSONObject().put("name",name).put("size",data.length)
                .put("browser_download_url","https://github.com/"+source.repo+"/releases/download/latest-test/"+name)
                .put("digest","sha256:"+FirmwareReleases.hex(Ota.digest(data)));
            ExternalFirmware.FileEntry f=new ExternalFirmware.FileEntry(source,meta,"latest-test",true);
            java.io.File dir=Files.createTempDirectory("unified-catalog").toFile();
            FirmwareLibrary.storeExternal(dir,f,data,(file,bytes)->Files.write(file.toPath(),bytes));
            for(int mode=0;mode<=3;mode++){
                FirmwareLibrary.Saved list=FirmwareLibrary.saved(dir,mode,false,1,null,source,mode==1);
                yes(list.files.size()==1&&list.files.get(0).exportOnly,"external visible without enabling flash");
                yes(FirmwareLibrary.verify(list.files.get(0),dir).getName().equals(name),"verified offline archive");
            }
        }
        System.out.println("Unified firmware catalog: all sources, release BIN and offline export");
    }
}
