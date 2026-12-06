package ru.ommesh.otg;

import org.json.*;
import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.util.*;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

final class FirmwareReleases {
    static final String[] BOARDS={"", "heltec-v4", "heltec-v3", "xiao-c6",
        "t-echo", "promicro", "heltec-paper", "heltec-t114", "t3s3", "heltec-t096", "heltec-mesh-pocket"};
    enum Source {
        MESHCORE_RS("cm4ker/meshcore-rs","MeshCore-RS"), OMCASM("cm4ker/ommesh-fw","OMCASM"),
        YAZI("YaziAranea/MeshCore","MeshCore · YaziAranea"),
        OFFICIAL("meshcore-dev/MeshCore","MeshCore · meshcore-dev (официальный)");

        final String repo, label;
        Source(String repo,String label){this.repo=repo;this.label=label;}
        String api(){return "https://api.github.com/repos/"+repo+"/releases?per_page=20";}
        boolean external(){return this==YAZI||this==OFFICIAL;}
        static String[] labels(){return githubLabels();}
        static String[] githubLabels(){
            Source[] sources=values();
            String[] labels=new String[sources.length];
            for(int i=0;i<sources.length;i++)labels[i]=sources[i].label;
            return labels;
        }
    }
    static final String API=Source.MESHCORE_RS.api();
    static final int REPEATER=1, COMPANION=2;
    static final int MAX_IMAGE=8*1024*1024;
    private static final int MAX_MCFW_ENVELOPE=54+31+8*96;
    static final Pattern RELEASE_BUILD=Pattern.compile("-r([0-9]+)$");
    static final Pattern DELTA_BASE=Pattern.compile("\\.from-r([0-9]+)\\.mcfd$");
    static final Pattern FILENAME=Pattern.compile("[A-Za-z0-9][A-Za-z0-9._-]{0,254}");
    static final Pattern RELEASE_TAG=Pattern.compile("[A-Za-z0-9](?:[A-Za-z0-9._-]{0,94}[A-Za-z0-9])?");

    static boolean usesInPlaceDelta(int board, long build) {
        return board == 7 || board == 9 || board == 10 || board == 5 && build >= 142;
    }

    static final class Target {
        final String board, model;
        final int role, capacity;
        final long installed;
        final boolean uf2, deltaOnly, hasBaseImage, webRepeater, factory;

        private Target(String board,String model,int role,int capacity,long installed,boolean uf2,
                       boolean deltaOnly,boolean hasBaseImage,boolean webRepeater,boolean factory) {
            this.board=board;this.model=model;this.role=role;this.capacity=capacity;
            this.installed=installed;this.uf2=uf2;this.deltaOnly=deltaOnly;this.hasBaseImage=hasBaseImage;this.webRepeater=webRepeater;this.factory=factory;
        }

        static Target ota(Ota.Device device)throws IOException {
            String board=board(device.board);
            Ota.need(device.role==REPEATER||device.role==COMPANION,"Плата не сообщила роль прошивки.");
            long build=device.build&0xffffffffL;
            boolean deltaOnly=usesInPlaceDelta(device.board,build);
            boolean hasBaseImage=false;
            if(device.runningSize>0&&device.hash!=null){
                for(byte value:device.hash){
                    if(value!=0){hasBaseImage=true;break;}
                }
            }
            return new Target(board,device.model.isEmpty()?board:device.model,device.role,
                device.capacity,build,false,deltaOnly,hasBaseImage,false,false);
        }

        static Target uf2(DfuBoard board) {
            return new Target(board.releaseName,board.title,0,0,0,true,false,false,false,false);
        }

        static Target webRepeater(int board) {
            if(!WifiOtaPage.supportsBoard(board))throw new IllegalArgumentException("Выберите модель репитера.");
            return new Target(BOARDS[board],FirmwareLibrary.MODELS[board],REPEATER,0,0,false,false,false,true,false);
        }

        static Target factory(int board,int role){
            if(!WifiOtaPage.supportsBoard(board)||(role!=REPEATER&&role!=COMPANION))
                throw new IllegalArgumentException("Выберите модель ESP и роль.");
            return new Target(BOARDS[board],FirmwareLibrary.MODELS[board],role,0,0,false,false,false,false,true);
        }

        String updateIssue(Asset asset) {
            return updateIssue(asset.format,asset.size,asset.build);
        }

        String updateIssue(FirmwareFormat format,int size,long build) {
            if(uf2)return "";
            if(webRepeater||factory)return format==FirmwareFormat.MCFW?"":"Нужен полный образ .mcfw";
            if(installed==0||build==0)return "Номер сборки неизвестен";
            if(build==installed)return "Эта сборка уже на плате";
            if(build<installed)return "Старее установленной сборки";
            if(format==FirmwareFormat.MCFD)
                return hasBaseImage?"":"Плата не сообщила данные исходной прошивки";
            if(deltaOnly)return "Для обновления этой платы нужна дельта .mcfd";
            if(size-MAX_MCFW_ENVELOPE>capacity)return "Образ больше слота обновления";
            return "";
        }
    }

    static final class Asset {
        final String name, url, digest, tag;
        final FirmwareFormat format;
        final Source source;
        final long build, base;
        final int size, board, role;
        final boolean prerelease;

        Asset(JSONObject metadata,String name,String tag,FirmwareFormat format,int board,int role,long base,
              boolean prerelease,Source source)throws JSONException {
            this.source=source;
            this.name=name;this.tag=tag;this.format=format;this.board=board;this.role=role;this.base=base;this.prerelease=prerelease;
            url=metadata.getString("browser_download_url");
            digest=metadata.optString("digest","");
            size=metadata.getInt("size");
            build=buildNumber(RELEASE_BUILD,tag);
        }
    }

    static String board(int id)throws IOException {
        Ota.need(id>0 && id<BOARDS.length,"Плата не сообщила поддерживаемую модель. Проверьте её прошивку.");
        return BOARDS[id];
    }

    static String roleTitle(int role) {
        return role==REPEATER?"Репитер":"Компаньон";
    }

    static int fileRole(String name,String board) {
        if(name.startsWith(board+"-repeater-")||name.startsWith(board+"-repeater."))return REPEATER;
        if(name.startsWith(board+"-companion-")||name.startsWith(board+"-companion."))return COMPANION;
        return 0;
    }

    static long buildNumber(Pattern pattern,String text) {
        Matcher matcher=pattern.matcher(text);
        if(!matcher.find())return 0;
        try{
            long number=Long.parseLong(matcher.group(1));
            return number<=0xffffffffL?number:0;
        }catch(NumberFormatException ignored){return 0;}
    }

    static int fileBoard(String name){
        if(!FILENAME.matcher(name).matches())return 0;
        for(int id=1;id<BOARDS.length;id++)if(fileRole(name,BOARDS[id])!=0)return id;
        return 0;
    }

    static boolean bundledUf2(String name,int board,int role){
        return (board==4||board==5||board==7||board==9)
            && name.equals(BOARDS[board]+(role==REPEATER?"-repeater.uf2":"-companion.uf2"));
    }

    static Asset releaseAsset(JSONObject metadata,String tag,boolean prerelease)throws JSONException {
        return releaseAsset(metadata,tag,prerelease,Source.MESHCORE_RS);
    }

    static String omcasmName(int board,int role,FirmwareFormat format) {
        if(role!=REPEATER&&role!=COMPANION)return "";
        String slug;
        if(format==FirmwareFormat.UF2||format==FirmwareFormat.BIN&&omcasmEspChip(board)==0) {
            switch(board) {
                case 4: slug="t-echo"; break;
                case 5: slug="promicro"; break;
                case 7: slug="t114"; break;
                case 9: if(role!=COMPANION)return ""; slug="t096"; break;
                case 10: if(role!=COMPANION)return ""; slug="mesh-pocket"; break;
                default: return "";
            }
        } else if(format==FirmwareFormat.BIN && omcasmEspChip(board)!=0) {
            slug=BOARDS[board];
        } else return "";
        return slug+(role==REPEATER?"-repeater.":"-companion.")+format.name().toLowerCase(Locale.ROOT);
    }

    static int omcasmEspChip(int board){
        if(board==3)return 13;
        return board==1||board==2||board==6||board==8?9:0;
    }

    static boolean assetNameMatches(Source source,String name,int board,int role,FirmwareFormat format){
        if(board<=0||board>=BOARDS.length||format==null||!FILENAME.matcher(name).matches())return false;
        if(source==Source.OMCASM){
            if(name.equals(omcasmName(board,role,format)))return true;
            if(format==FirmwareFormat.BIN&&role==0)
                return board==4&&name.equals("t-echo-installer.bin")||board==5&&name.equals("promicro-installer.bin");
        }
        if(format==FirmwareFormat.UF2)return bundledUf2(name,board,role);
        return (format==FirmwareFormat.MCFW||format==FirmwareFormat.MCFD)&&fileRole(name,BOARDS[board])==role
            &&role!=0&&(format!=FirmwareFormat.MCFD||buildNumber(DELTA_BASE,name)>0);
    }

    static Asset releaseAsset(JSONObject metadata,String tag,boolean prerelease,Source source)throws JSONException {
        String name=metadata.getString("name");
        FirmwareFormat format=FirmwareFormat.fromName(name);
        int board=fileBoard(name);
        int role=board==0?0:fileRole(name,BOARDS[board]);
        if(source==Source.OMCASM&&!assetNameMatches(source,name,board,role,format)){
            // Keep recognizing the original short names for already published full images.
            find: for(int id=1;id<BOARDS.length;id++)for(int variant:new int[]{REPEATER,COMPANION,0}){
                if(assetNameMatches(source,name,id,variant,format)){
                    board=id;role=variant;break find;
                }
            }
        }
        if(!assetNameMatches(source,name,board,role,format))return null;
        long base=buildNumber(DELTA_BASE,name);
        Asset asset=new Asset(metadata,name,tag,format,board,role,base,prerelease,source);
        return asset.size>0&&asset.size<=MAX_IMAGE&&validAssetUrl(asset)&&
            (source!=Source.OMCASM||asset.digest.matches("sha256:[0-9a-f]{64}"))&&
            (format==FirmwareFormat.UF2||format==FirmwareFormat.BIN||asset.build>0)?asset:null;
    }

    static boolean webRepeaterAsset(Asset asset,int board){
        return WifiOtaPage.supportsBoard(board)&&asset.board==board&&asset.role==REPEATER&&
            asset.format==FirmwareFormat.MCFW&&validAssetUrl(asset);
    }

    static final class Catalog {
        final List<Asset> assets;
        final boolean latestInstalled;

        Catalog(List<Asset> assets,boolean latestInstalled){
            this.assets=Collections.unmodifiableList(assets);
            this.latestInstalled=latestInstalled;
        }
    }

    static Catalog parse(String json,Target target,Source source)throws JSONException {
        JSONArray releases=new JSONArray(json);
        List<Asset> result=new ArrayList<>();
        long latestKnown=0;
        boolean unknownBuild=false;
        for(int i=0;i<releases.length();i++){
            JSONObject release=releases.getJSONObject(i);
            if(release.optBoolean("draft"))continue;
            String tag=release.getString("tag_name");
            if(!RELEASE_TAG.matcher(tag).matches())continue;
            boolean prerelease=release.optBoolean("prerelease");
            JSONArray assets=release.getJSONArray("assets");
            for(int j=0;j<assets.length();j++){
                Asset asset=releaseAsset(assets.getJSONObject(j),tag,prerelease,source);
                if(asset==null||!BOARDS[asset.board].equals(target.board))continue;
                if(target.webRepeater){
                    if(webRepeaterAsset(asset,asset.board))result.add(asset);
                    continue;
                }
                if(target.factory){
                    if(asset.role==target.role&&asset.format==FirmwareFormat.MCFW&&validAssetUrl(asset))result.add(asset);
                    continue;
                }
                // Even a full bootloader image or a delta for a different base can prove
                // that a newer release exists. Neither belongs in the normal OTA picker.
                if(!target.uf2&&asset.role==target.role&&validAssetUrl(asset)){
                    latestKnown=Math.max(latestKnown,asset.build);
                    unknownBuild|=asset.build==0;
                }
                if(target.uf2?asset.format==FirmwareFormat.UF2:
                        asset.role==target.role&&(asset.format==FirmwareFormat.MCFW||
                        asset.format==FirmwareFormat.MCFD&&asset.base==target.installed))result.add(asset);
            }
        }
        Collections.sort(result,(first,second)->{
            int newest=Long.compare(second.build,first.build);
            if(newest!=0)return newest;
            return Boolean.compare(second.format==FirmwareFormat.MCFD,first.format==FirmwareFormat.MCFD);
        });
        return new Catalog(result,!target.uf2&&target.installed>0&&latestKnown==target.installed&&!unknownBuild);
    }

    static List<Asset> forChannel(List<Asset> assets,int role,boolean test){
        List<Asset> result=new ArrayList<>();
        for(Asset asset:assets)if(asset.role==role&&asset.prerelease==test)result.add(asset);
        return result;
    }

    static Asset recommended(List<Asset> updates) {
        for(Asset asset:updates)if(!asset.prerelease)return asset;
        return updates.isEmpty()?null:updates.get(0);
    }

    static Catalog load(Target target,Source source)throws Exception {
        return parse(new String(fetch(source.api(),8*1024*1024),StandardCharsets.UTF_8),target,source);
    }
    static byte[] fetch(String address,int limit)throws IOException {
        return fetch(address,limit,0,Ota.Progress.NONE);
    }
    static byte[] fetch(String address,int limit,int expectedSize,Ota.Progress progress)throws IOException {
        URL url=new URL(address);
        for(int redirect=0;redirect<6;redirect++){
            String host=url.getHost();
            Ota.need("https".equals(url.getProtocol())&&("api.github.com".equals(host)||"github.com".equals(host)||
                "release-assets.githubusercontent.com".equals(host)||"objects.githubusercontent.com".equals(host)),
                "GitHub перенаправил загрузку на неожиданный адрес.");
            HttpURLConnection c=(HttpURLConnection)url.openConnection();
            c.setConnectTimeout(15000);c.setReadTimeout(30000);c.setInstanceFollowRedirects(false);
            c.setRequestProperty("User-Agent","ota-app-Android");
            try{
                int status=c.getResponseCode();
                if(status==301||status==302||status==303||status==307||status==308){
                    String location=c.getHeaderField("Location");
                    Ota.need(location!=null,"Пустой адрес перенаправления.");
                    url=new URL(url,location);continue;
                }
                Ota.need(status==200,status==403||status==429?
                    "GitHub ограничил запросы. Попробуйте позже.":"Ошибка загрузки HTTP "+status);
                Ota.need(c.getContentLength()<=limit,"Файл превышает допустимый размер.");
                try(InputStream in=c.getInputStream();ByteArrayOutputStream out=new ByteArrayOutputStream()){
                    byte[] buffer=new byte[16384];int n;
                    while((n=in.read(buffer))!=-1){
                        Ota.need(out.size()+n<=limit,"Файл превышает допустимый размер.");
                        out.write(buffer,0,n);
                        if(expectedSize>0)progress.update("Загрузка прошивки",out.size(),expectedSize);
                    }
                    return out.toByteArray();
                }
            }finally{c.disconnect();}
        }
        throw new IOException("Слишком много перенаправлений.");
    }
    static String canonicalAssetUrl(Asset asset){
        return "https://github.com/"+asset.source.repo+"/releases/download/"+asset.tag+"/"+asset.name;
    }

    static boolean validAssetUrl(Asset asset){
        return RELEASE_TAG.matcher(asset.tag).matches()&&FILENAME.matcher(asset.name).matches()&&
            (asset.source!=Source.OMCASM||assetNameMatches(asset.source,asset.name,asset.board,asset.role,asset.format))&&
            (asset.url.equals(canonicalAssetUrl(asset))||asset.source==Source.OMCASM&&
                asset.url.equals("https://github.com/cm4ker/omcasm/releases/download/"+asset.tag+"/"+asset.name));
    }

    static byte[] downloadBytes(Asset asset,Ota.Progress progress)throws Exception {
        Ota.need(validAssetUrl(asset),"Неверный адрес файла выпуска.");
        Ota.need(asset.size>0 && asset.size<=MAX_IMAGE,"Недопустимый размер файла выпуска.");
        byte[] bytes=fetch(canonicalAssetUrl(asset),MAX_IMAGE,asset.size,progress);
        Ota.need(bytes.length==asset.size,"Файл загружен не полностью.");
        progress.update("Проверка загруженного файла",bytes.length,asset.size);
        if(!asset.digest.isEmpty())
            Ota.need(asset.digest.equalsIgnoreCase("sha256:"+hex(Ota.digest(bytes))),"Контрольная сумма загрузки не совпадает.");
        validateDownload(asset.source,asset.format,asset.board,asset.role,asset.build,bytes);
        return bytes;
    }

    static void validateDownload(Source source,FirmwareFormat format,int board,int role,long build,byte[] data)throws Exception {
        if(source==Source.OMCASM&&format==FirmwareFormat.BIN){
            if(omcasmEspChip(board)==0){
                Ota.need(data.length>0&&data.length<=MAX_IMAGE,"Недопустимый размер BIN.");
                return; // SHA-256 verified before saving; raw nRF and installer BIN are export only.
            }
            Ota.need(
                EspInstall.embeddedImageEnd(data,0,data.length,omcasmEspChip(board),false)==data.length,
                "Нужен отдельный образ приложения ESP; полный образ флеш-памяти не поддерживается.");
            return;
        }
        validateFirmware(format,board,role,build,data);
    }

    static String hex(byte[] bytes){
        StringBuilder hash=new StringBuilder(bytes.length*2);
        for(byte b:bytes){
            hash.append(Character.forDigit((b>>4)&15,16)).append(Character.forDigit(b&15,16));
        }
        return hash.toString();
    }

    static int envelopeEnd(byte[] data)throws IOException{
        Ota.need(data.length>=54&&data[0]=='M'&&data[1]=='C'&&data[2]=='F'&&data[3]=='W'&&data[4]==1&&(data[52]&255)<=31,
            "Неверный заголовок прошивки.");
        int index=53+(data[52]&255);
        Ota.need(index<data.length&&(data[index]&255)>0&&(data[index]&255)<=8,"Неверный конверт выпуска.");
        int end=index+1+96*(data[index]&255);
        Ota.need(end<data.length,"Неверная длина конверта выпуска.");
        return end;
    }

    static void validateFirmware(FirmwareFormat format,int board,int role,long build,byte[] data)throws Exception{
        if(format==FirmwareFormat.UF2){
            LegacyPackage.fromUf2(data);
            return;
        }
        int end=envelopeEnd(data);
        Ota.need((data[5]&255)==board&&(data[6]&255)==role&&(Ota.i32(data,8)&0xffffffffL)==build,
            "Сборка, модель платы или роль файла не соответствуют выпуску.");
        int imageSize=Ota.i32(data,12);
        Ota.need(imageSize>0,"Неверный размер образа.");
        if(format==FirmwareFormat.MCFD)
            Ota.need(data.length>=end+38&&Ota.i32(data,end)>0,"Неверная длина дельты MCFD.");
        else
            Ota.need(data.length-end==imageSize&&Arrays.equals(Arrays.copyOfRange(data,16,48),
                Ota.digest(Arrays.copyOfRange(data,end,data.length))),"Контрольная сумма образа не совпадает.");
    }
}
