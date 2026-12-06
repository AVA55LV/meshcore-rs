package ru.ommesh.otg;

import java.io.*;
import java.nio.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.*;
import org.json.*;

public final class OmcasmOfflineTest {
    private static final FirmwareReleases.Source OM=FirmwareReleases.Source.OMCASM;
    private static final FirmwareReleases.Source RS=FirmwareReleases.Source.MESHCORE_RS;

    private static void must(boolean condition,String message) {
        if(!condition)throw new AssertionError(message);
    }

    private static JSONObject asset(String project,String tag,String file,int length)throws Exception{
        return new JSONObject().put("name",file).put("size",length).put("digest","sha256:"+String.join("",Collections.nCopies(64,"a")))
            .put("browser_download_url","https://github.com/"+project+"/releases/download/"+tag+"/"+file);
    }

    private static byte[] esp(int chip){
        byte[] image=new byte[48];
        ByteBuffer b=ByteBuffer.wrap(image).order(ByteOrder.LITTLE_ENDIAN);
        b.put(0,(byte)0xe9).put(1,(byte)1).putShort(12,(short)chip).putInt(28,8);
        b.put(47,(byte)0xef);
        return image;
    }

    private static byte[] uf2(){
        ByteBuffer b=ByteBuffer.allocate(512).order(ByteOrder.LITTLE_ENDIAN);
        b.putInt(0x0a324655).putInt(0x9e5d5157).putInt(0x2000).putInt(0x26000)
            .putInt(16).putInt(0).putInt(1).putInt(0xada52840);
        b.putInt(0x20001000).putInt(0x26005);
        b.putInt(508,0x0ab16f30);
        return b.array();
    }

    private static File record(File root,FirmwareReleases.Source source,String name,int board,byte[] bytes)throws Exception{
        File folder=new File(FirmwareLibrary.sourceFolder(root,source),"release-v1.0");
        Files.createDirectories(folder.toPath());
        Files.write(new File(folder,name).toPath(),bytes);
        JSONObject data=new JSONObject().put("source",source.name()).put("tag","v1.0").put("board",board)
            .put("role",2).put("size",bytes.length).put("build",0).put("base",0).put("prerelease",false)
            .put("digest","sha256:"+FirmwareReleases.hex(Ota.digest(bytes)));
        File metadata=new File(folder,name+".json");
        Files.write(metadata.toPath(),data.toString().getBytes(StandardCharsets.UTF_8));
        return metadata;
    }

    public static void main(String[] args)throws Exception{
        must(Arrays.equals(FirmwareReleases.Source.labels(),FirmwareReleases.Source.githubLabels()),
            "both source choosers must use the same short labels");
        must(!OM.api().equals(RS.api()),"display labels must not affect source URLs");
        must(FirmwareLibrary.parse("[]",OM).isEmpty(),"empty OMCASM releases");
        must(OM.api().equals("https://api.github.com/repos/cm4ker/ommesh-fw/releases?per_page=20"),"canonical renamed repository");
        String v4="heltec-v4-companion.bin";
        String rolling="latest-test";
        FirmwareReleases.Asset legacy=FirmwareReleases.releaseAsset(asset("cm4ker/omcasm",rolling,v4,194864),rolling,true,OM);
        FirmwareReleases.Asset renamed=FirmwareReleases.releaseAsset(asset("cm4ker/ommesh-fw",rolling,v4,194864),rolling,true,OM);
        must(legacy!=null&&renamed!=null&&FirmwareReleases.canonicalAssetUrl(legacy).equals(renamed.url),
             "old metadata normalized; new test BIN visible");
        must(FirmwareReleases.releaseAsset(asset("someone/ommesh-fw",rolling,v4,194864),rolling,true,OM)==null,
             "other owner's same repository name must be refused");
        JSONArray assets=new JSONArray()
            .put(asset(OM.repo,"v1.0","t114-companion.uf2",512))
            .put(asset(OM.repo,"v1.0","heltec-v4-companion.bin",48))
            .put(asset(OM.repo,"v1.0","mesh-pocket-companion.uf2",512))
            .put(asset(OM.repo,"v1.0","heltec-v4-companion-merged.bin",72))
            .put(asset(OM.repo,"v1.0","t096-repeater.uf2",512))
            .put(asset(RS.repo,"v1.0","promicro-companion.uf2",512))
            .put(asset(OM.repo,"v1.0","t114-companion.bin",48));
        JSONArray releases=new JSONArray().put(new JSONObject().put("tag_name","v1.0").put("assets",assets));
        List<FirmwareLibrary.Version> versions=FirmwareLibrary.parse(releases.toString(),OM);
        must(versions.size()==1&&versions.get(0).assets.size()==4,"known OMCASM firmware including archive-only nRF BIN");
        must(versions.get(0).select(1,2).get(0).format==FirmwareFormat.BIN,"ESP app BIN listed");
        must(versions.get(0).select(7,2).get(0).format==FirmwareFormat.UF2,"nRF full UF2 listed");
        must(versions.get(0).select(9,1).isEmpty(),"unsupported role excluded");
        must(FirmwareLibrary.parse(releases.toString(),RS).get(0).assets.size()==1,"repos never mix");

        String tag="v1.1-r290", fullName="heltec-v4-companion-r290.mcfw";
        String deltaName="heltec-t114-companion-r290.from-r287.mcfd";
        JSONArray shared=new JSONArray().put(new JSONObject().put("tag_name",tag)
            .put("assets",new JSONArray().put(asset(OM.repo,tag,fullName,152))
                .put(asset(OM.repo,tag,deltaName,188)).put(asset(OM.repo,tag,"heltec-t114-companion.uf2",512))));
        Ota.Device d=new Ota.Device();
        d.board=7;d.role=2;d.build=287;d.runningSize=8192;d.capacity=8192;d.roots=1;
        d.hash=new byte[]{1,2,3,4,5,6,7,8};
        FirmwareReleases.Catalog ota=FirmwareReleases.parse(shared.toString(),FirmwareReleases.Target.ota(d),OM);
        must(ota.assets.size()==1&&ota.assets.get(0).format==FirmwareFormat.MCFD&&ota.assets.get(0).base==287,
            "OMCASM uses the same deltas and base filter over regular BLE");
        must(new DeviceFirmware("ble:01",2,d).stableRecommendation(ota.assets)==ota.assets.get(0),
            "OMCASM-compatible delta can be recommended");
        must(FirmwareReleases.parse(shared.toString(),FirmwareReleases.Target.uf2(DfuBoard.T114),OM).assets.size()==1,
            "standard UF2 appears for the bootloader only");
        must(FirmwareLibrary.parse(shared.toString(),OM).get(0).assets.size()==3,"all standard formats in the offline set");
        d.build=288;
        must(FirmwareReleases.parse(shared.toString(),FirmwareReleases.Target.ota(d),OM).assets.isEmpty(),
            "cannot offer a delta to a different source build");
        d.board=1;
        must(FirmwareReleases.parse(shared.toString(),FirmwareReleases.Target.ota(d),OM).assets.get(0).format==FirmwareFormat.MCFW,
            "standard full OTA image is available for ESP");
        d.board=7;d.build=287;
        byte[] delta=new byte[188];
        ByteBuffer b=ByteBuffer.wrap(delta).order(ByteOrder.LITTLE_ENDIAN);
        b.put(new byte[]{'M','C','F','W',1,7,2,0}).putInt(290).putInt(4096);
        b.put(53,(byte)1);b.position(150);b.putInt(d.runningSize).put(d.hash);
        FirmwareReleases.validateDownload(OM,FirmwareFormat.MCFD,7,2,290,delta);
        try{
            FirmwareReleases.validateDownload(OM,FirmwareFormat.MCFD,9,2,290,delta);
            throw new AssertionError("OMCASM envelope for a different board accepted");
        }catch(IOException expected){}

        File root=Files.createTempDirectory("omcasm-offline-test").toFile();
        try{
            byte[] binary=esp(9), nrf=uf2();
            File metadata=record(root,OM,"heltec-v4-companion.bin",1,binary);
            record(root,OM,"t114-companion.uf2",7,nrf);
            record(root,RS,"heltec-t114-companion.uf2",7,nrf);
            must(FirmwareLibrary.readEntry(metadata,RS)==null,"reject a different source record");
            FirmwareLibrary.Saved offline=FirmwareLibrary.saved(root,3,true,7,null,OM);
            must(offline.files.size()==2,"only OMCASM files shown");
            for(FirmwareLibrary.Entry entry:offline.files){
                must(entry.exportOnly==(entry.format==FirmwareFormat.BIN),"only matching UF2 selectable");
                FirmwareLibrary.verify(entry,root);
            }
            for(int[] probe : new int[][]{{1,2},{1,1},{2,2},{0,0}}){
                Ota.Device usb=null;
                if(probe[0]!=0){usb=new Ota.Device();usb.board=probe[0];usb.role=probe[1];}
                FirmwareLibrary.Entry selectedBin=FirmwareLibrary.saved(root,0,false,0,usb,OM).files.stream()
                    .filter(entry->entry.format==FirmwareFormat.BIN).findFirst().get();
                must(selectedBin.enabled&&!selectedBin.exportOnly,
                    "USB ESP BIN stays selectable for matching, mismatched and unknown running firmware");
                FirmwareLibrary.verify(selectedBin,root);
            }
            must(FirmwareLibrary.canSelectOmcasmEspBin(OM,FirmwareFormat.BIN,1,0,false,false),
                "GitHub ESP BIN can be prepared in USB without a connected device");
            must(!FirmwareLibrary.canSelectOmcasmEspBin(OM,FirmwareFormat.BIN,7,0,false,false),
                "raw nRF BIN is never attached as ESP");
            must(!FirmwareLibrary.canSelectOmcasmEspBin(OM,FirmwareFormat.BIN,1,0,true,false),
                "BIN remains unavailable in USB UF2 disk mode");
            must(!FirmwareLibrary.canSelectOmcasmEspBin(OM,FirmwareFormat.BIN,1,1,false,true),
                "BIN cannot be selected in Wi-Fi web update");
            must(!FirmwareLibrary.canSelectOmcasmEspBin(RS,FirmwareFormat.MCFW,1,0,false,false),
                "MeshCore RS full images must keep their own checks");
            must(FirmwareLibrary.saved(root,2,false,0,null,OM).files.stream().allMatch(e->e.exportOnly),"running BLE is export-only");
            must(FirmwareLibrary.saved(root,3,true,5,null,OM).files.stream().allMatch(e->e.exportOnly),"other board is export-only");
            must(FirmwareLibrary.saved(root,3,true,7,null).files.size()==1,"old source remains separate");
            try{
                FirmwareReleases.validateDownload(OM,FirmwareFormat.BIN,1,2,0,esp(13));
                throw new AssertionError("wrong ESP chip accepted");
            }catch(IOException expected){}
            File deltaMetadata=record(root,OM,deltaName,7,delta);
            JSONObject metadataUpdate=new JSONObject(new String(Files.readAllBytes(deltaMetadata.toPath()),StandardCharsets.UTF_8));
            metadataUpdate.put("build",290).put("base",287).put("base_size",8192)
                .put("base_hash",FirmwareReleases.hex(d.hash)).put("image_size",4096);
            Files.write(deltaMetadata.toPath(),metadataUpdate.toString().getBytes(StandardCharsets.UTF_8));
            FirmwareLibrary.Entry savedDelta=FirmwareLibrary.saved(root,2,false,0,d,OM).files.stream()
                .filter(entry->entry.format==FirmwareFormat.MCFD).findFirst().get();
            must(savedDelta.enabled&&!savedDelta.exportOnly&&savedDelta.recommended,"standard verified delta selectable offline");
            FirmwareLibrary.verify(savedDelta,root);
            d.hash[0]++;
            must(FirmwareLibrary.saved(root,2,false,0,d,OM).files.stream()
                .noneMatch(entry->entry.format==FirmwareFormat.MCFD&&entry.enabled),"offline delta still requires matching base hash");
            binary[47]^=1;
            Files.write(new File(metadata.getParentFile(),"heltec-v4-companion.bin").toPath(),binary);
            try{
                FirmwareLibrary.verify(FirmwareLibrary.readEntry(metadata,OM),root);
                throw new AssertionError("corrupted cache accepted");
            }catch(IOException expected){}
        }finally{
            try(java.util.stream.Stream<java.nio.file.Path> paths=Files.walk(root.toPath())){
                for(java.nio.file.Path path:(Iterable<java.nio.file.Path>)paths.sorted(Comparator.reverseOrder())::iterator)
                    Files.delete(path);
            }
        }
        System.out.println("OMCASM standard OTA and legacy full-image filtering, local storage and integrity passed");
    }
}
