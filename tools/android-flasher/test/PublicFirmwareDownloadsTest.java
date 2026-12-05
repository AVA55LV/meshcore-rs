package ru.ommesh.otg;

import java.io.File;
import org.json.JSONObject;

final class PublicFirmwareDownloadsTest {
    private static void equal(String got,String expected){
        if(!got.equals(expected))throw new AssertionError(got+" != "+expected);
    }
    private static FirmwareLibrary.Entry entry(FirmwareReleases.Source source,String tag)throws Exception{
        return new FirmwareLibrary.Entry(new File("meshcore-rs-heltec-v4-r287.mcfw"),
            new JSONObject().put("source",source.name()).put("tag",tag)
                .put("digest","sha256:"+"a".repeat(64)).put("board",1).put("role",1)
                .put("size",100).put("build",287).put("base",0).put("prerelease",false));
    }
    public static void main(String[] args)throws Exception{
        equal(PublicFirmwareDownloads.releasePath(entry(FirmwareReleases.Source.MESHCORE_RS,"meshcore-r287")),
            "Download/ota-app/Firmware/library/release-meshcore-r287/");
        equal(PublicFirmwareDownloads.releasePath(entry(FirmwareReleases.Source.OMCASM,"omcasm-1.19-r9")),
            "Download/ota-app/Firmware/library-omcasm/release-omcasm-1.19-r9/");
        equal(PublicFirmwareDownloads.releasePath(entry(FirmwareReleases.Source.OMCASM,"../bad")),
            "Download/ota-app/Firmware/library-omcasm/previous-downloads/");
        equal(PublicFirmwareDownloads.conflictName("node.uf2","sha256:"+"a".repeat(64)),
            "node-aaaaaaaaaaaaaaaa.uf2");
        if(!PublicFirmwareDownloads.isCollisionName("node.uf2","node (11).uf2")||
           !PublicFirmwareDownloads.isCollisionName("node.uf2","node.uf2")||
           PublicFirmwareDownloads.isCollisionName("node.uf2","node (evil).uf2")||
           PublicFirmwareDownloads.isCollisionName("node.uf2","node (2).mcfw"))
            throw new AssertionError("Unexpected MediaStore collision name handling");
    }
}
