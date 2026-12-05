package ru.ommesh.otg;

import java.io.IOException;
import java.util.Arrays;
import java.util.List;
import java.util.Objects;

/** Bind a recommendation to the reported firmware, not just the visible device name. */
final class DeviceFirmware {
    final String endpoint;
    final int mode;
    final Ota.Device device;

    DeviceFirmware(String endpoint,int mode,Ota.Device device){
        this.endpoint=endpoint;this.mode=mode;this.device=device;
    }

    boolean matches(String endpoint,int mode,Ota.Device current){
        return current!=null&&Objects.equals(this.endpoint,endpoint)&&this.mode==mode
            &&current.board==device.board&&current.role==device.role&&current.build==device.build
            &&current.runningSize==device.runningSize&&current.capacity==device.capacity&&current.roots==device.roots
            &&Arrays.equals(current.hash,device.hash);
    }

    String currentBuild(){
        return "r"+(device.build&0xffffffffL);
    }

    String label(){
        final String model=device.model.isEmpty()?FirmwareLibrary.MODELS[device.board]:device.model;
        return model+" · "+FirmwareReleases.roleTitle(device.role);
    }

    FirmwareReleases.Asset stableRecommendation(List<FirmwareReleases.Asset> assets){
        for(FirmwareReleases.Asset asset:assets)if(offers(asset)&&!asset.prerelease)return asset;
        return null;
    }

    FirmwareReleases.Asset stableRecommendation(List<FirmwareReleases.Asset> assets,FirmwareReleases.Source source){
        FirmwareReleases.Asset newest=null;
        for(FirmwareReleases.Asset asset:assets){
            if(asset.source!=source||asset.prerelease||!offers(asset))continue;
            if(newest==null||asset.build>newest.build||asset.build==newest.build&&
                asset.format==FirmwareFormat.MCFD&&newest.format!=FirmwareFormat.MCFD)newest=asset;
        }
        return newest;
    }

    boolean offers(FirmwareReleases.Asset asset){
        if(asset.board!=device.board||asset.role!=device.role||!FirmwareReleases.validAssetUrl(asset))return false;
        if(mode==1&&device.roots==0)return false;
        try{
            FirmwareReleases.Target target=FirmwareReleases.Target.ota(device);
            if(!target.updateIssue(asset).isEmpty())return false;
            return asset.format==FirmwareFormat.MCFD ? asset.base==target.installed :
                asset.format==FirmwareFormat.MCFW;
        }catch(IOException error){
            return false;
        }
    }

    Ota.Image checkPayload(FirmwareFormat format,long build,long base,byte[] bytes)throws Exception{
        boolean delta=format==FirmwareFormat.MCFD;
        long current=device.build&0xffffffffL;
        Ota.need(current>0&&build>current,"Эта сборка не новее установленной.");
        Ota.need(delta||format==FirmwareFormat.MCFW,"Нужен образ для обновления работающей платы.");
        Ota.need(mode!=1||device.roots>0,"Для Wi-Fi / TCP нужен доверенный ключ выпуска.");
        FirmwareReleases.validateFirmware(format,device.board,device.role,build,bytes);
        Ota.Image image=Ota.Image.inspect(bytes,delta);
        String sizeIssue=image.sizeIssue(device);
        Ota.need(sizeIssue.isEmpty(),sizeIssue);
        if(delta){
            Ota.need(base==current&&device.hash!=null&&device.hash.length==8&&
                Ota.i32(bytes,image.envelope)==device.runningSize&&
                Arrays.equals(device.hash,Arrays.copyOfRange(bytes,image.envelope+4,image.envelope+12)),
                "Дельта рассчитана на другую исходную прошивку.");
        }
        return image;
    }
}
