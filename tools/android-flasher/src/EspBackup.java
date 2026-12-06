package ru.ommesh.otg;

import java.io.*;
import java.util.*;
import java.util.zip.*;
import java.security.MessageDigest;
import org.json.JSONObject;

/** Portable local ESP flash archives, compatible with the desktop .mcobak reader. */
final class EspBackup {
    private static String filePart(String value,int limit){
        String part=value==null?"":value.replaceAll("[<>:\"/\\\\|?*\\x00-\\x1f\\x7f]","_").replaceAll("^[ .]+|[ .]+$","");
        if(part.length()>limit){
            int end=limit-(Character.isHighSurrogate(part.charAt(limit-1))?1:0);
            part=part.substring(0,end).replaceAll("[ .]+$","");
        }
        return part;
    }
    static String suggestedName(Ota.Device d,String scope,String stamp,String id){
        String name=filePart(d==null?null:d.nodeName,50);
        if(name.isEmpty())name=filePart(d==null?null:d.model,50);
        if(name.isEmpty())name="esp";
        String version=filePart(d==null?null:d.version,30);
        String build=d==null||d.build==0?"":"-build"+(d.build&0xffffffffL);
        return name+(version.isEmpty()?"":"-"+version)+build+"-"+(scope==null?"full":scope)+"-"+stamp+"-"+id;
    }
    static String fileName(String manual,String fallback){
        String name=filePart(manual.trim().replaceFirst("(?i)\\.mcobak$",""),135);
        if(name.isEmpty())name=fallback;
        if(name.matches("(?i)^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(\\..*)?$")) name="_"+name;
        return name+".mcobak";
    }
    static final int CHUNK=65536, LIMIT=256*1024*1024;
    static final String FORMAT="meshcore-esp-backup-1";
    static boolean capacity(int n){return n>=256*1024&&n<=LIMIT&&(n&(n-1))==0;}
    static String label(String s)throws IOException{
        String v=s.trim().replaceAll("\\s+"," ");
        Ota.need(v.length()>=3&&v.length()<=100,"Укажите модель и ревизию платы.");
        for(int i=0;i<v.length();i++)Ota.need(v.charAt(i)>=32,"Некорректное название платы.");
        return v;
    }
    static String chip(int code){return code==9?"ESP32-S3":"ESP32-C6";}
    static String hex(byte[] data){
        StringBuilder s=new StringBuilder(data.length*2);
        for(byte b:data)s.append(Character.forDigit((b>>>4)&15,16)).append(Character.forDigit(b&15,16));
        return s.toString();
    }
    static JSONObject checked(File source,File extract)throws Exception{
        try(ZipFile zip=new ZipFile(source)){
            Ota.need(zip.size()==2,"Это не резервная копия MeshCore OTA.");
            ZipEntry note=zip.getEntry("manifest.json"), raw=zip.getEntry("flash.bin");
            Ota.need(note!=null&&note.getSize()>=2&&note.getSize()<=4096&&raw!=null,
                     "Повреждён заголовок резервной копии.");
            ByteArrayOutputStream text=new ByteArrayOutputStream();
            try(InputStream in=zip.getInputStream(note)){
                byte[] buf=new byte[4096]; int r;
                while((r=in.read(buf))!=-1){Ota.need(text.size()+r<=4096,"Описание копии слишком длинное.");text.write(buf,0,r);}
            }
            JSONObject m=new JSONObject(text.toString("UTF-8"));
            int size=m.getInt("size");
            String name=m.getString("chip"), board=m.getString("board"), sha=m.getString("sha256");
            Ota.need(FORMAT.equals(m.getString("format"))&&"default-spi-flash".equals(m.getString("scope"))
                     &&capacity(size)&&raw.getSize()==size&&sha.matches("[a-f0-9]{64}")&&board.equals(label(board))
                     &&("ESP32-S3".equals(name)||"ESP32-C6".equals(name)),"Несовместимый или повреждённый архив.");
            MessageDigest digest=MessageDigest.getInstance("SHA-256");
            CRC32 crc=new CRC32();
            try(InputStream from=zip.getInputStream(raw);OutputStream to=extract==null?null:new FileOutputStream(extract)){
                byte[] buf=new byte[CHUNK]; int total=0,r;
                while((r=from.read(buf))!=-1){
                    total+=r; Ota.need(total<=size,"Данные выходят за размер флеш-памяти.");
                    digest.update(buf,0,r);crc.update(buf,0,r);if(to!=null)to.write(buf,0,r);
                }
                Ota.need(total==size&&raw.getCrc()==crc.getValue()&&sha.equals(hex(digest.digest())),
                         "Проверка целостности резервной копии не пройдена.");
            }
            return m;
        }
    }
    static JSONObject save(EspInstall esp,File local,String board,Ota.Progress progress)throws Exception{
        board=label(board);
        try{
            int id=esp.beginBackup(0), size=esp.flashCapacity(id);
            Ota.need(capacity(size),"Не удалось определить размер флеш-памяти.");
            esp.prepareBackupFlash(size);
            esp.enableFastBackup(id,size);
            MessageDigest hash=MessageDigest.getInstance("SHA-256");
            try(ZipOutputStream zip=new ZipOutputStream(new BufferedOutputStream(new FileOutputStream(local)))){
                zip.setLevel(Deflater.NO_COMPRESSION);
                zip.putNextEntry(new ZipEntry("flash.bin"));
                for(int at=0;at<size;at+=CHUNK){
                    byte[] data=esp.read(at,Math.min(CHUNK,size-at));
                    hash.update(data);zip.write(data);progress.update("Чтение флеш-памяти ESP",at+data.length,size);
                }
                zip.closeEntry();
                JSONObject manifest=new JSONObject().put("format",FORMAT).put("scope","default-spi-flash")
                     .put("board",board).put("chip",chip(id)).put("size",size).put("sha256",hex(hash.digest()));
                zip.putNextEntry(new ZipEntry("manifest.json"));
                zip.write(manifest.toString().getBytes("UTF-8"));zip.closeEntry();
            }
            return checked(local,null);
        }finally{try{esp.exitBackup();}catch(Exception ignored){}}
    }
    enum RestoreScope { FULL, SETTINGS }

    private static final String[] KNOWN_FACTORY_LAYOUTS={"heltec-v4","heltec-v3","heltec-paper","t3s3","xiao-c6"};
    private static final Set<String> STOCK_NAMES=new HashSet<>(Arrays.asList("nvs","otadata","ota_0","ota_1","meshcore","companion"));

    static Map<String,int[]> checkedPartialLayout(EspInstall esp,byte[] source,byte[] target,int size)throws Exception{
        Ota.need(source.length==EspInstall.SECTOR_SIZE&&Arrays.equals(source,target),
            "Таблицы разделов копии и платы различаются. Настройки не записаны.");
        Map<String,int[]> parts=EspInstall.partitions(source);
        Ota.need(parts.keySet().equals(STOCK_NAMES),"Разметка MeshCore RS не подтверждена. Настройки не записаны.");
        List<int[]> ordered=new ArrayList<>(parts.values());
        ordered.sort(Comparator.comparingInt(p->p[0]));
        long end=EspInstall.PARTITION_TABLE+EspInstall.SECTOR_SIZE;
        for(int[] part:ordered){
            Ota.need(part[0]>=end&&part[1]>0&&part[0]%EspInstall.SECTOR_SIZE==0&&part[1]%EspInstall.SECTOR_SIZE==0
                &&(long)part[0]+part[1]<=size,"Разделы пересекаются или выходят за границы флеш-памяти.");
            end=(long)part[0]+part[1];
        }
        boolean known=false;
        for(String name:KNOWN_FACTORY_LAYOUTS){
            try(InputStream template=esp.assets.open("esp-factory/"+name+".bin")){
                if(template==null)continue;
                byte[] bundled=EspInstall.load(template);
                if(bundled.length==EspInstall.PARTITION_TABLE+EspInstall.SECTOR_SIZE
                    &&Arrays.equals(source,Arrays.copyOfRange(bundled,EspInstall.PARTITION_TABLE,bundled.length))){
                    known=true;break;
                }
            }catch(FileNotFoundException ignored){}
        }
        Ota.need(known,"Разметка не совпадает с поддерживаемой заводской разметкой MeshCore RS. Настройки не записаны.");
        return parts;
    }

    private static byte[] readAt(RandomAccessFile from,int offset,int size)throws IOException{
        byte[] all=new byte[size];from.seek(offset);from.readFully(all);return all;
    }

    private static void sameRunningImage(EspInstall esp,RandomAccessFile from,Map<String,int[]> parts,int chip)throws Exception{
        int[] metadata=parts.get("otadata");
        int sourceSlot=EspInstall.backupActiveSlot(readAt(from,metadata[0],metadata[1]));
        int targetSlot=EspInstall.backupActiveSlot(esp.read(metadata[0],metadata[1]));
        int[] src=parts.get("ota_"+sourceSlot), dst=parts.get("ota_"+targetSlot);
        byte[] image=readAt(from,src[0],src[1]);
        int length=EspInstall.embeddedImageEnd(image,0,image.length,chip,true);
        Ota.need(image[23]==1&&length<=dst[1],
            "Активный образ MeshCore из копии не подтверждён. Настройки не записаны.");
        MessageDigest expected=MessageDigest.getInstance("SHA-256"), actual=MessageDigest.getInstance("SHA-256");
        expected.update(image,0,length);
        for(int at=0;at<length;at+=CHUNK){
            int n=Math.min(CHUNK,length-at);
            byte[] data=esp.read(dst[0]+at,n);
            Ota.need(data.length==n,"Не удалось проверить активную прошивку. Настройки не записаны.");
            actual.update(data);
        }
        Ota.need(MessageDigest.isEqual(expected.digest(),actual.digest()),
            "Активные прошивки отличаются. Для переноса настроек нужна та же сборка.");
    }

    static void restore(EspInstall esp,File raw,JSONObject m,String board,RestoreScope scope,Ota.Progress progress)throws Exception{
        Ota.need(scope!=null,"Выберите способ восстановления.");
        Ota.need(label(board).equalsIgnoreCase(m.getString("board")),"Модель/ревизия не совпадает: "+m.getString("board"));
        int id=esp.beginBackup("ESP32-S3".equals(m.getString("chip"))?9:13),size=esp.flashCapacity(id);
        Ota.need(size==m.getInt("size")&&size==raw.length(),"Объём флеш-памяти не совпадает. Запись не начата.");
        esp.prepareBackupFlash(size);
        boolean writing=false;
        try(RandomAccessFile data=new RandomAccessFile(raw,"r")){
            List<int[]> ranges=new ArrayList<>();
            String stage;
            if(scope==RestoreScope.FULL){
                ranges.add(new int[]{0,size});stage="Восстановление флеш-памяти ESP";
            }else{
                progress.update("Сравнение разметки и активной прошивки",0,1);
                byte[] sourceTable=readAt(data,EspInstall.PARTITION_TABLE,EspInstall.SECTOR_SIZE);
                byte[] targetTable=esp.read(EspInstall.PARTITION_TABLE,EspInstall.SECTOR_SIZE);
                Map<String,int[]> parts=checkedPartialLayout(esp,sourceTable,targetTable,size);
                sameRunningImage(esp,data,parts,id);
                for(String name:new String[]{"nvs","meshcore","companion"})ranges.add(parts.get(name));
                stage="Восстановление настроек и ключей ESP";
            }
            int total=0,done=0;
            for(int[] part:ranges)total+=part[1];
            for(int[] part:ranges){
                for(int at=0;at<part[1];at+=CHUNK){
                    int offset=part[0]+at;
                    byte[] block=readAt(data,offset,Math.min(CHUNK,part[1]-at));
                    writing=true;
                    esp.write(offset,block);
                    done+=block.length;progress.update(stage,done,total);
                }
            }
        }catch(Exception e){
            if(!writing)try{esp.exitBackup();}catch(Exception ignored){}
            throw e;
        }
        esp.exitBackup();
    }
    static byte[] fileDigest(InputStream in)throws Exception{
        MessageDigest digest=MessageDigest.getInstance("SHA-256");
        byte[] bytes=new byte[CHUNK];long total=0;int n;
        while((n=in.read(bytes))!=-1){
            total+=n;Ota.need(total<=LIMIT+1048576L,"Архив превышает допустимый размер.");
            digest.update(bytes,0,n);
        }
        return digest.digest();
    }
    static void copy(InputStream in,OutputStream out,long limit)throws IOException{
        Ota.need(in!=null&&out!=null,"Не удалось открыть выбранный файл.");
        byte[] bytes=new byte[CHUNK];long total=0;int n;
        while((n=in.read(bytes))!=-1){total+=n;Ota.need(total<=limit,"Архив превышает допустимый размер.");out.write(bytes,0,n);}
    }
    private EspBackup(){}
}
