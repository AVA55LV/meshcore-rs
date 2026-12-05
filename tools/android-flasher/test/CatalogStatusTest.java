package ru.ommesh.otg;

import org.json.JSONArray;
import org.json.JSONObject;

public final class CatalogStatusTest {
    private static void require(boolean value,String message){
        if(!value)throw new AssertionError(message);
    }

    private static JSONObject release(String tag,String filename,boolean preview)throws Exception{
        JSONObject asset=new JSONObject().put("name",filename).put("size",500)
            .put("browser_download_url","https://github.com/cm4ker/meshcore-rs/releases/download/"+tag+"/"+filename);
        return new JSONObject().put("tag_name",tag).put("prerelease",preview)
            .put("assets",new JSONArray().put(asset));
    }

    private static FirmwareReleases.Catalog catalog(FirmwareReleases.Target target,JSONObject... releases)throws Exception{
        JSONArray json=new JSONArray();
        for(JSONObject release:releases)json.put(release);
        return FirmwareReleases.parse(json.toString(),target,FirmwareReleases.Source.MESHCORE_RS);
    }

    public static void main(String[] args)throws Exception{
        Ota.Device d=new Ota.Device();
        d.board=9;d.role=FirmwareReleases.COMPANION;d.build=287;
        d.runningSize=8192;d.hash=new byte[]{1,2,3,4,5,6,7,8};
        FirmwareReleases.Target target=FirmwareReleases.Target.ota(d);
        JSONObject installed=release("v1.18.0-r287","heltec-t096-companion.uf2",false);
        JSONObject old=release("v1.17.0-r286","heltec-t096-companion.uf2",false);
        JSONObject newer=release("v1.19.0-r290","heltec-t096-companion-v1.19.0-r290.from-r289.mcfd",false);
        JSONObject preview=release("v1.19.0-r290","heltec-t096-companion.uf2",true);
        JSONObject otherRole=release("v1.19.0-r290","heltec-t096-repeater.uf2",false);
        JSONObject otherBoard=release("v1.19.0-r290","heltec-t114-companion.uf2",false);
        JSONObject unknown=release("nightly","heltec-t096-companion.uf2",false);
        require(catalog(target,installed,old,otherRole,otherBoard).latestInstalled,"same board and role at newest build");
        require(!catalog(target).latestInstalled,"empty catalog cannot confirm latest");
        require(!catalog(target,old).latestInstalled,"catalog without installed build cannot confirm latest");
        require(!catalog(target,installed,newer).latestInstalled,"newer delta for another base still means a new build");
        require(catalog(target,installed,newer).assets.isEmpty(),"wrong-base delta is not offered");
        require(!catalog(target,installed,preview).latestInstalled,"a known newer preview must not be hidden by latest status");
        require(!catalog(target,installed,unknown).latestInstalled,"unknown versions cannot confirm latest");
        JSONObject releaseDelta=release("v1.19.0-r290","heltec-t096-companion-v1.19.0-r290.from-r287.mcfd",false);
        JSONObject testDelta=release("v1.20.0-dev-r291","heltec-t096-companion-v1.20.0-r291.from-r287.mcfd",true);
        FirmwareReleases.Catalog mixed=catalog(target,testDelta,releaseDelta);
        int companion=FirmwareReleases.COMPANION;
        require(FirmwareReleases.forChannel(mixed.assets,companion,false).size()==1
                &&FirmwareReleases.forChannel(mixed.assets,companion,false).get(0).build==290,
                "release channel excludes test builds");
        require(FirmwareReleases.forChannel(mixed.assets,companion,true).size()==1
                &&FirmwareReleases.forChannel(mixed.assets,companion,true).get(0).build==291,
                "test channel excludes release builds");
        require(FirmwareReleases.forChannel(mixed.assets,FirmwareReleases.REPEATER,true).isEmpty(),
                "channel must respect selected role");
        require(!FirmwareFormat.allowed("firmware.uf2",2)&&FirmwareFormat.allowed("firmware.mcfd",2),
                "ordinary Bluetooth only offers running firmware formats");
        require(FirmwareFormat.allowed("firmware.uf2",3)&&!FirmwareFormat.allowed("firmware.mcfd",3)
                &&FirmwareFormat.extensions(3).equals(".uf2"),"Bluetooth loader offers UF2");
        String tag="v1.19.0-r300";
        JSONObject v4=release(tag,"heltec-v4-repeater-v1.19.0-r300.mcfw",false);
        JSONObject v3=release(tag,"heltec-v3-repeater-v1.19.0-r300.mcfw",false);
        JSONObject companionV3=release(tag,"heltec-v3-companion-v1.19.0-r300.mcfw",false);
        JSONObject deltaV3=release(tag,"heltec-v3-repeater-v1.19.0-r300.from-r299.mcfd",false);
        FirmwareReleases.Target web=FirmwareReleases.Target.webRepeater(2);
        FirmwareReleases.Catalog webCatalog=catalog(web,v4,v3,companionV3,deltaV3);
        require(webCatalog.assets.size()==1&&webCatalog.assets.get(0).board==2&&
                webCatalog.assets.get(0).role==FirmwareReleases.REPEATER&&
                webCatalog.assets.get(0).format==FirmwareFormat.MCFW&&!webCatalog.latestInstalled,
                "web catalog offers only signed container format for selected repeater model");
        FirmwareReleases.Target factory=FirmwareReleases.Target.factory(2,companion);
        FirmwareReleases.Catalog clean=catalog(factory,v4,v3,companionV3,deltaV3);
        require(clean.assets.size()==1&&clean.assets.get(0).board==2&&
                clean.assets.get(0).role==companion&&clean.assets.get(0).format==FirmwareFormat.MCFW&&
                !clean.latestInstalled,"clean install offers only matching full images, with no running device");
        JSONArray sameUrls=new JSONArray().put(v4).put(v3);
        require(FirmwareReleases.parse(sameUrls.toString(),web,FirmwareReleases.Source.OMCASM).assets.isEmpty(),
                "web catalog cannot substitute the other repo");
        System.out.println("Catalog version status and Bluetooth format routing checks passed");
    }
}
