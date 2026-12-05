package ru.ommesh.otg;

import org.json.*;
import java.util.*;
import java.util.regex.*;
import java.io.*;
import java.nio.charset.StandardCharsets;

final class ExternalFirmware {
    static final int MAX_EXTERNAL=16*1024*1024;
    private static final Pattern UPSTREAM=Pattern.compile("^(.+?)_(companion_radio_(?:ble|usb|wifi)|repeater|room_server)-v[0-9][A-Za-z0-9._-]*[.](?:uf2|bin|zip)$",Pattern.CASE_INSENSITIVE);
    private static final Pattern SMART_UI=Pattern.compile("^(.+?)_UI_[0-9]+[.][0-9]+(?:[.][0-9]+)?(?:-(?:merged|update))?[.](?:uf2|bin)$",Pattern.CASE_INSENSITIVE);

    static boolean validName(FirmwareReleases.Source source,String name){
        return source.external()&&FirmwareReleases.FILENAME.matcher(name).matches()&&
            (source==FirmwareReleases.Source.YAZI?SMART_UI:UPSTREAM).matcher(name).matches();
    }

    static final class FileEntry {
        final FirmwareReleases.Source source;
        final String model, tag, name, url, sha, profile;
        final int role, size;
        final boolean test;
        FileEntry(FirmwareReleases.Source source,JSONObject file,String tag,boolean test) throws IOException {
            this.source=source;this.tag=tag;this.test=test;
            name=file.optString("name");url=file.optString("browser_download_url");sha=file.optString("digest");
            size=file.optInt("size");
            Matcher m=(source==FirmwareReleases.Source.YAZI?SMART_UI:UPSTREAM).matcher(name);
            Ota.need(source.external()&&FirmwareReleases.RELEASE_TAG.matcher(tag).matches()&&FirmwareReleases.FILENAME.matcher(name).matches()&&m.matches()
                &&url.equals("https://github.com/"+source.repo+"/releases/download/"+tag+"/"+name)
                &&size>0&&size<=MAX_EXTERNAL&&sha.matches("sha256:[0-9a-f]{64}"),
                "Нет проверяемого файла из выбранного репозитория.");
            model=m.group(1).replace('_',' ');
            String kind=source==FirmwareReleases.Source.YAZI?"":m.group(2).toLowerCase(Locale.ROOT);
            profile=kind;
            role=kind.equals("repeater")?1:kind.equals("room_server")?3:2;
        }
    }

    static List<FileEntry> parse(String json,FirmwareReleases.Source source)throws JSONException {
        List<FileEntry> files=new ArrayList<>();
        JSONArray releases=new JSONArray(json);
        for(int i=0;i<releases.length();i++){
            JSONObject release=releases.getJSONObject(i);
            if(release.optBoolean("draft"))continue;
            JSONArray assets=release.optJSONArray("assets");
            if(assets==null)continue;
            for(int j=0;j<assets.length();j++){
                try{files.add(new FileEntry(source,assets.getJSONObject(j),release.optString("tag_name"),release.optBoolean("prerelease")));}
                catch(IOException ignored){/* Skip non-firmware files and assets with no GitHub SHA-256. */}
            }
        }
        return files;
    }

    static List<FileEntry> load(FirmwareReleases.Source source)throws Exception {
        Ota.need(source.external(),"Неизвестный внешний источник.");
        return parse(new String(FirmwareReleases.fetch("https://api.github.com/repos/"+source.repo+"/releases?per_page=10",
            FirmwareReleases.MAX_IMAGE),StandardCharsets.UTF_8),source);
    }

    private static String modelToken(String model){
        return model.trim().toLowerCase(Locale.ROOT).replaceAll("[ _-]+"," ");
    }

    static boolean hasExactUsbTarget(FileEntry a,Ota.Device d){
        if(d==null||FirmwareFormat.fromName(a.name)!=FirmwareFormat.BIN||d.model==null||d.model.isEmpty())return false;
        String detected=modelToken(d.model),published=modelToken(a.model);
        boolean smart=a.source==FirmwareReleases.Source.YAZI&&EspInstall.isSmartUiName(a.name)&&
            (detected.equals("heltec v4.3")||detected.equals("heltec v4.3 oled"));
        // Accept a read-only model string for this one asset: the pinned image and physical
        // SmartUI layout are validated before any write, even if the running app cannot report role.
        if(d.textOnly)return smart;
        return WifiOtaPage.supportsBoard(d.board)&&d.role==a.role&&
            (detected.equals(published)||smart&&d.board==1);
    }

    static final class NrfTarget {
        final String family, variant, profile;
        NrfTarget(String family,String variant,String profile){
            this.family=family;this.variant=modelToken(variant);this.profile=profile;
        }
    }

    static boolean hasExactNrfTarget(FileEntry a,NrfTarget t){
        if(t==null||a.source!=FirmwareReleases.Source.OFFICIAL||
            !a.name.toLowerCase(Locale.ROOT).endsWith(".uf2")||
            !a.profile.equals(t.profile)||!modelToken(a.model).equals(t.variant))return false;
        switch(t.family){
            case "t096":return t.variant.equals("heltec t096");
            case "t114":return t.variant.equals("heltec t114")||t.variant.equals("heltec t114 without display");
            case "mesh-pocket": return t.variant.equals("mesh pocket")||t.variant.equals("heltec meshpocket v2");
            case "mesh-pocket-v2":return t.variant.equals("heltec meshpocket v2");
            default:return false;
        }
    }

    static String nrfFamily(DfuBoard board,Uf2Drive.Info disk){
        if(board==DfuBoard.T096)return "t096";
        if(board==DfuBoard.T114)return "t114";
        if(disk==null)return "";
        String model=modelToken(disk.model),id=modelToken(disk.boardId);
        if(model.matches("(?:heltec )?mesh ?pocket v2")||id.matches("(?:heltec )?mesh ?pocket v2"))
            return "mesh-pocket-v2";
        if(model.matches("(?:heltec )?mesh ?pocket")||id.matches("(?:heltec )?mesh ?pocket"))return "mesh-pocket";
        return "";
    }

    static final class SavedFile{
        final String path,issue;
        final File ready;
        SavedFile(String path,File ready,String issue){this.path=path;this.ready=ready;this.issue=issue;}
    }

    static SavedFile saveForUsb(MainActivity app,FileEntry a,Ota.Device checked,NrfTarget nrf,Ota.Progress progress)throws Exception{
        byte[] bytes=FirmwareReleases.fetch(a.url,MAX_EXTERNAL,a.size,progress);
        Ota.need(bytes.length==a.size&&a.sha.equals("sha256:"+FirmwareReleases.hex(Ota.digest(bytes))),
            "Размер или SHA-256 скачанного файла не совпадает с GitHub.");
        File library=new File(app.getFilesDir(),"firmware");
        FirmwareLibrary.Entry entry=FirmwareLibrary.storeExternal(library,a,bytes);
        String saved="офлайн-библиотека · "+a.name;
        try{
            PublicFirmwareDownloads.copy(app,entry,library);
            saved=PublicFirmwareDownloads.releasePath(entry)+a.name;
        }catch(Exception noPublicCopy){/* Verified internal offline copy is still available. */}
        boolean exactNrf=hasExactNrfTarget(a,nrf);
        if(!exactNrf&&!hasExactUsbTarget(a,checked))return new SavedFile(saved,null,
            "Модель, роль или формат для текущего USB-порта не подтверждены.");
        try{
            if(exactNrf)LegacyPackage.fromUf2(bytes);
            else EspInstall.checkExternalUsbImage(a.name,bytes,checked.textOnly?1:checked.board);
            File folder=new File(app.getFilesDir(),"firmware/external/"+a.source.name()+"/release-"+a.tag);
            Ota.need(folder.isDirectory()||folder.mkdirs(),"Не удалось создать закрытую папку образов.");
            File candidate=new File(folder,a.name);
            FirmwareLibrary.write(candidate,bytes);
            return new SavedFile(saved,candidate,"");
        }catch(Exception ineligible){
            return new SavedFile(saved,null,ineligible.getMessage()==null?"Совместимость USB не подтверждена.":ineligible.getMessage());
        }
    }

}
