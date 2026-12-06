package ru.ommesh.otg;

import java.io.*;
import java.nio.*;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.*;
import java.util.zip.*;

final class Ota {
    interface Port { void write(byte[] frame) throws IOException; int read(byte[] buffer,int ms) throws IOException; }
    interface Log { void show(String message); }
    interface Progress {
        Progress NONE=(stage,completed,total)->{};
        void update(String stage,int completed,int total);
    }
    final Port port;
    final Log log;
    final byte[] input=new byte[1024];
    int pos, end;
    static final int CHUNK=168;
    Ota(Port port, Log log){this.port=port;this.log=log;}
    static ByteBuffer le(int n){return ByteBuffer.allocate(n).order(ByteOrder.LITTLE_ENDIAN);}
    static int u16(byte[] a,int i){return (a[i]&255)|((a[i+1]&255)<<8);}
    static int i32(byte[] a,int i){return ByteBuffer.wrap(a,i,4).order(ByteOrder.LITTLE_ENDIAN).getInt();}
    static void need(boolean ok,String m) throws IOException {if(!ok)throw new IOException(m);}
    static byte[] digest(byte[] a) throws Exception {return MessageDigest.getInstance("SHA-256").digest(a);}
    static String field(byte[] a,int start,int limit){int i=start;while(i<a.length && i<limit && a[i]!=0)i++;return i==start?"":new String(a,start,i-start,StandardCharsets.UTF_8);}
    void send(int op,byte[] data)throws IOException {
        port.write(le(4+data.length).put((byte)'<').putShort((short)(1+data.length)).put((byte)op).put(data).array());
    }
    int next(long until)throws IOException {
        while(pos>=end){
            long ms=(until-System.nanoTime())/1000000;
            if(ms<=0)throw new java.net.SocketTimeoutException("Плата не ответила вовремя.");
            end=port.read(input,(int)Math.min(ms,500));pos=0;
        }
        return input[pos++]&255;
    }
    byte[] request(int op,byte[] data,int timeout)throws IOException {
        send(op,data);
        long until=System.nanoTime()+timeout*1000000L;
        for(;;){
            if(next(until)!='>')continue;
            int n=next(until)|(next(until)<<8);
            if(n<1||n>300)continue;
            int code=next(until);
            byte[] reply=new byte[n-1];
            for(int i=0;i<reply.length;i++)reply[i]=(byte)next(until);
            if(code==(op==22?13:op==1?5:op))return reply;
        }
    }
    static final class Device {
        int runningSize, capacity, board=-1,role=-1,build,roots; byte[] hash;
        String model="",version="",nodeName="";
        boolean textOnly;

        String summary() {
            if(textOnly)return model+" · обнаружена через USB-консоль. Роль и USB OTA не подтверждены.";
            String identity=model.isEmpty()?"Устройство MeshCore":model;
            if(!version.isEmpty())identity+=" · "+version;
            String details=board>=0?"Сборка №"+(build&0xffffffffL)+" · ":"";
            if(role==1)details+="Репитер · ";
            if(role==2)details+="Компаньон · ";
            return identity+"\n"+details+"слот "+capacity/1024+" КиБ";
        }
    }
    Device info() throws IOException { return info(Long.MAX_VALUE); }
    Device info(long deadline) throws IOException {
        byte[] dev=request(22,new byte[]{3},budget(deadline,10000));
        need(dev.length>=59,"Неполный ответ с моделью устройства.");
        Device d=new Device();
        d.model=field(dev,19,59);
        d.version=field(dev,59,79);
        log.show(d.model+" · "+d.version);
        byte[] a=request(0xf5,new byte[0],budget(deadline,15000));
        need(a.length>=5,"Плата не вернула параметры OTA.");
        need(a[0]!=0,"У устройства нет слота обновления.");
        d.capacity=i32(a,1);
        int k=5;while(k<a.length&&a[k]!=0)k++;k++;
        if(a.length-k>=12){d.runningSize=i32(a,k);d.hash=Arrays.copyOfRange(a,k+4,k+12);}
        if(a.length-k>=19){d.board=a[k+12]&255;d.role=a[k+13]&255;d.build=i32(a,k+14);d.roots=a[k+18]&255;log.show("Сборка №"+d.build+" · слот "+d.capacity/1024+" КиБ");}
        return d;
    }
    static String selfName(byte[] payload) {
        // The v3 SELF_INFO response code was removed by request().
        return field(payload,57,89).trim();
    }
    Device usbInfoWithName(long deadline)throws IOException {
        Device device=info(deadline);
        if(device.role==1||device.role==2){
            try{device.nodeName=selfName(request(1,new byte[]{3,0,0,0,0,0,0},budget(deadline,400)));}
            catch(IOException unsupported){/* Optional: older nodes may not support SELF_INFO. */}
        }
        return device;
    }
    static int budget(long deadline, int maximum) throws IOException {
        if (deadline == Long.MAX_VALUE) return maximum;
        long remaining = (deadline - System.nanoTime()) / 1000000L;
        if (remaining <= 0) throw new java.net.SocketTimeoutException("Время проверки истекло.");
        return (int)Math.min(remaining, maximum);
    }
    byte[] companionIdentity(long deadline) throws IOException {
        byte[] identity=request(1,new byte[]{3,0,0,0,0,0,0},budget(deadline,1500));
        need(identity.length>=35,"Плата не сообщила идентификатор.");
        return Arrays.copyOfRange(identity,3,35);
    }
    static void accepted(byte[] reply,String stage)throws IOException {
        need(reply.length>=1,"Пустой ответ платы.");
        int code=reply[0]&255;
        if(code!=0){
            String why=code==9?"исходный образ на плате не подходит для этой дельты":code==13?"выбранная сборка старее установленной":code==12?"другая плата или роль":code==11?"неподходящая подпись":code==10?"нужен подписанный выпуск":"код "+code;
            throw new IOException(stage+" — "+why+".");
        }
    }
    byte[] status() throws IOException {
        for(int i=0;;i++){
            try{byte[] r=request(0xf2,new byte[]{0,0},5000);accepted(r,"Статус OTA");need(r.length>=6,"Неполный статус OTA.");return r;}
            catch(java.net.SocketTimeoutException e){if(i==3)throw e;}
        }
    }
    static int aligned(int n){return (n+4095)&~4095;}

    static final class Image {
        final int size, envelope, payload;
        final boolean delta;

        private Image(int size, int envelope, int payload, boolean delta) {
            this.size = size;
            this.envelope = envelope;
            this.payload = payload;
            this.delta = delta;
        }

        static Image inspect(byte[] file, boolean delta) throws IOException {
            need(file.length > 0, "Пустой файл.");
            boolean signed = file.length >= 4 && file[0]=='M' && file[1]=='C' && file[2]=='F' && file[3]=='W';
            need(!delta || signed, "Повреждён заголовок MCFD.");
            if (!signed) return new Image(file.length, 0, file.length, false);
            need(file.length >= 54 && file[4] == 1 && (file[52]&255) <= 31, "Повреждён заголовок выпуска.");
            int count = 53 + (file[52]&255);
            need(count < file.length && (file[count]&255) <= 8, "Повреждён конверт выпуска.");
            int end = count + 1 + 96 * (file[count]&255);
            int size = i32(file, 12);
            int payload = file.length - end - (delta ? 36 : 0);
            need(size > 0 && (delta ? payload >= 2 : payload == size), "Неполный файл прошивки.");
            return new Image(size, end, payload, delta);
        }

        String sizeIssue(Device device) {
            if (device.capacity <= 0) return "На плате нет слота обновления.";
            if (FirmwareReleases.usesInPlaceDelta(device.board, device.build & 0xffffffffL)) {
                return delta ? "" : "Для обновления этой платы нужна дельта .mcfd для установленной сборки.";
            }
            return size > device.capacity ? tooLarge(device.capacity) : "";
        }

        String sizeWarning(Device device) {
            if (delta && payload > device.capacity && FirmwareReleases.usesInPlaceDelta(device.board, device.build & 0xffffffffL)) {
                return "Данные дельты занимают " + payload + " Б, рабочая область — " + device.capacity
                    + " Б. Размер плана записи проверит плата.";
            }
            return "";
        }

        String tooLarge(int capacity) {
            return "Образ больше слота обновления. Образ — " + size + " Б, слот — " + capacity + " Б.";
        }
    }

    void update(byte[] file) throws Exception {
        update(file,false);
    }
    void update(byte[] file,boolean delta) throws Exception {
        update(file,delta,Progress.NONE);
    }
    void update(byte[] file,boolean delta,Progress progress) throws Exception {
        update(file, delta, progress, false);
    }
    void update(byte[] file,boolean delta,Progress progress,boolean wireless) throws Exception {
        OtaVerification.Expected result = transfer(file, delta, progress, wireless);
        if (!result.acknowledged) throw new IOException("Ответ после записи не получен.");
    }
    OtaVerification.Expected transfer(byte[] file,boolean delta,Progress progress,boolean wireless) throws Exception {
        Device device=info();
        Image firmware = Image.inspect(file, delta);
        if (wireless) {
            String issue = firmware.sizeIssue(device);
            need(issue.isEmpty(), issue);
            String warning = firmware.sizeWarning(device);
            if (!warning.isEmpty()) log.show(warning);
        }
        int env = firmware.envelope, imageSize = firmware.size;
        boolean signed = env != 0;
        byte[] image=file, hash;
        if(signed){
            hash=Arrays.copyOfRange(file,16,48);
            if(device.board>=0)need((file[5]&255)==device.board&&(file[6]&255)==device.role,"Выпуск предназначен для другой платы или роли.");
            if(!delta){
                image=Arrays.copyOfRange(file,env,file.length);
                need(Arrays.equals(hash,digest(image)),"Неверная SHA-256 образа.");
            }
            log.show("Выбран выпуск №"+i32(file,8));
        }else{
            need(device.roots==0,"Плата принимает только подписанные выпуски.");
            hash=digest(image);
        }
        need(delta||imageSize<=device.capacity,firmware.tooLarge(device.capacity));
        need(!Arrays.equals(Arrays.copyOf(hash,8),device.hash),"Этот образ уже установлен.");
        byte[] nodeIdentity = null;
        if (device.role == 2) {
            try { nodeIdentity = companionIdentity(Long.MAX_VALUE); }
            catch (IOException unsupported) { /* Older firmware may not expose it on its OTA link. */ }
        }
        OtaVerification.Expected expected = new OtaVerification.Expected(device, signed,
            signed ? i32(file,8) & 0xffffffffL : 0L, imageSize, hash, nodeIdentity);
        byte[] payload, begin;
        if(delta){
            need(device.board>=0&&file.length>=env+38,"Неполный MCFD или плата не поддерживает этот формат.");
            int baseSize=i32(file,env);
            byte[] baseHash=Arrays.copyOfRange(file,env+4,env+36);
            need(baseSize>0&&baseSize==device.runningSize&&Arrays.equals(Arrays.copyOf(baseHash,8),device.hash),
                 "MCFD рассчитан на другую исходную прошивку. Выберите подходящую дельту или полный .mcfw.");
            payload=Arrays.copyOfRange(file,env+36,file.length);

            begin=le(79).putInt(payload.length).put(hash).putShort((short)CHUNK).put((byte)7)
                .putInt(imageSize).putInt(baseSize).put(baseHash).array();
        }else{
            ByteArrayOutputStream compressed=new ByteArrayOutputStream();
            Deflater z=new Deflater(9);
            try(DeflaterOutputStream out=new DeflaterOutputStream(compressed,z)){out.write(image);}finally{z.end();}
            boolean useZip=aligned(compressed.size())+aligned(image.length)<=device.capacity;
            payload=useZip?compressed.toByteArray():image;
            begin=le(43).putInt(payload.length).put(hash).putShort((short)CHUNK).put((byte)(useZip?5:4)).putInt(useZip?image.length:0).array();
        }
        if(signed&&device.board>=0){
            for(int off=0;off<env;off+=160){
                int len=Math.min(160,env-off);
                byte[] b=le(5+len).putShort((short)off).putShort((short)env).put((byte)len).put(file,off,len).array();
                accepted(request(0xf6,b,15000),"Плата отклонила выпуск");
            }
        }
        int total=(payload.length+CHUNK-1)/CHUNK;
        need(total>0&&total<=65535,"Слишком большой образ.");
        accepted(request(0xf0,begin,30000),"Начало OTA");
        log.show("Передача прошивки…");
        progress.update("Передача прошивки",0,total);
        int confirmationInterval=Math.min(500,Math.max(20,total/30));
        int lastLogged=0;
        int[] missing=new int[total];for(int i=0;i<total;i++)missing[i]=i;
        boolean complete=false;
        for(int round=0;round<50&&!complete;round++){
            for(int k=0;k<missing.length;k++){
                int part=missing[k],off=part*CHUNK,len=Math.min(CHUNK,payload.length-off);
                byte[] body=le(len+6).putShort((short)part).put(payload,off,len).array();
                CRC32 crc=new CRC32();crc.update(body,0,len+2);
                ByteBuffer.wrap(body).order(ByteOrder.LITTLE_ENDIAN).putInt(len+2,(int)crc.getValue());
                send(0xf1,body);
                if(round==0&&k+1<missing.length&&(k+1)%confirmationInterval==0){
                    int have=confirmedBlocks(status(),total);
                    progress.update("Передача прошивки",have,total);
                    if(have-lastLogged>=500){
                        log.show("Принято "+have+" из "+total+" блоков");
                        lastLogged=have;
                    }
                }
            }
            byte[] r=status();int have=confirmedBlocks(r,total),count=r[5]&255;
            progress.update("Передача прошивки",have,total);
            complete=have==total;
            if(!complete){
                need(count>0&&r.length>=6+2*count,"Плата не вернула пропущенные блоки.");
                missing=new int[count];for(int i=0;i<count;i++){missing[i]=u16(r,6+2*i);need(missing[i]<total,"Некорректный номер блока.");}
            }
        }
        need(complete,"Плата не получила все блоки.");
        progress.update("Проверка и запись образа",total,total);
        log.show("Плата проверяет полученный образ…");
        byte[] commit;
        try {commit=request(0xf3,new byte[0],120000);}
        catch(IOException lost){
            log.show("Ответ о записи потерян. Проверяем, загрузилась ли новая прошивка.");
            return expected;
        }
        if (commit.length==0) {
            log.show("Подтверждение записи неполное. Проверяем запущенную прошивку.");
            return expected;
        }
        accepted(commit,"Завершение OTA");
        log.show("Запись подтверждена. Ожидаем перезагрузку.");
        return expected.acknowledged();
    }
    static int confirmedBlocks(byte[] response,int total)throws IOException{
        int received=u16(response,1);
        need(u16(response,3)==total&&received<=total,"Некорректное число блоков в ответе.");
        return received;
    }
}

