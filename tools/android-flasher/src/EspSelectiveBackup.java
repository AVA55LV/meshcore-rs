package ru.ommesh.otg;

import java.io.*;
import java.util.*;
import java.util.zip.*;
import java.security.MessageDigest;
import org.json.JSONObject;

/** Portable MeshCore RS ESP small records, never raw NVS, firmware, or OTA metadata. */
final class EspSelectiveBackup {
    static final String FORMAT="meshcore-esp-backup-2";
    static final String KEY="key-only", SETTINGS="settings-only";
    private static final int SECTOR=4096, HEADER=16, MAX_RECORDS=4*(SECTOR-HEADER+3);
    private static final int MAGIC=0x5352434d;
    private static int le(byte[] b,int at){
        return (b[at]&255)|(b[at+1]&255)<<8|(b[at+2]&255)<<16|(b[at+3]&255)<<24;
    }
    private static void put(byte[] b,int at,int v){
        for(int i=0;i<4;i++)b[at+i]=(byte)(v>>>(8*i));
    }
    private static int crc(byte[] b,int from,int len){
        CRC32 c=new CRC32();c.update(b,from,len);return (int)c.getValue();
    }
    private static String hash(byte[] b,int len)throws Exception{
        MessageDigest h=MessageDigest.getInstance("SHA-256");h.update(b,0,len);return EspBackup.hex(h.digest());
    }
    private static void scope(String s)throws IOException{
        Ota.need(KEY.equals(s)||SETTINGS.equals(s),"Неизвестный тип выборочной копии.");
    }
    private static String partition(String role)throws IOException{
        if("repeater".equals(role))return "meshcore";
        Ota.need("companion".equals(role),"Неизвестная роль устройства.");
        return "companion";
    }
    private static int[] indices(String scope,String role){
        return KEY.equals(scope)?new int[]{0}:"repeater".equals(role)?new int[]{1,2,5,8}:new int[]{1,2};
    }
    private static final class Slot{
        final long seq;final byte[] data;
        Slot(long seq,byte[] data){this.seq=seq;this.data=data;}
    }
    private static Slot slot(byte[] raw,int at){
        if(le(raw,at)!=MAGIC)return null;
        int n=le(raw,at+8);
        if(n<0||n>SECTOR-HEADER||crc(raw,at+HEADER,n)!=le(raw,at+12))return null;
        return new Slot(le(raw,at+4)&0xffffffffL,Arrays.copyOfRange(raw,at+HEADER,at+HEADER+n));
    }
    private static final class Pair{
        final Slot current;final int inactive;
        Pair(byte[] raw)throws IOException{
            Ota.need(raw.length==2*SECTOR,"Неполное чтение пары секторов настроек.");
            Slot first=slot(raw,0),second=slot(raw,SECTOR);
            if(first==null&&second==null){
                for(byte b:raw)Ota.need(b==(byte)0xff,"Повреждены обе копии записи MeshCore RS.");
            }
            boolean useFirst=first!=null&&(second==null||first.seq>=second.seq);
            current=useFirst?first:second;inactive=useFirst?SECTOR:0;
        }
    }
    private static final class Device{
        final EspInstall esp;
        final int id,size,address,length;
        final String tableHash,appHash;
        Device(EspInstall esp,int id,String role)throws Exception{
            this.esp=esp;this.id=id;size=esp.flashCapacity(id);
            Ota.need(EspBackup.capacity(size),"Не удалось определить размер флеш-памяти.");
            esp.prepareBackupFlash(size);
            byte[] table=esp.read(EspInstall.PARTITION_TABLE,SECTOR);
            Map<String,int[]> parts=EspBackup.checkedPartialLayout(esp,table,table,size);
            tableHash=hash(table,table.length);
            int[] meta=parts.get("otadata");
            int active=EspInstall.backupActiveSlot(esp.read(meta[0],meta[1]));
            int[] app=parts.get("ota_"+active);
            byte[] image=new byte[app[1]];
            for(int at=0;at<image.length;at+=EspBackup.CHUNK){
                int n=Math.min(EspBackup.CHUNK,image.length-at);
                byte[] chunk=esp.read(app[0]+at,n);
                Ota.need(chunk.length==n,"Неполное чтение активной прошивки.");
                System.arraycopy(chunk,0,image,at,n);
            }
            int end=EspInstall.embeddedImageEnd(image,0,image.length,id,true);
            Ota.need(image[23]==1,"Активный образ MeshCore не подтверждён.");
            appHash=hash(image,end);
            int[] target=parts.get(partition(role));address=target[0];length=target[1];
            Slot identity=pair(0).current;
            Ota.need(identity!=null&&identity.data.length==96,"В разделе для выбранной роли не найден ключ MeshCore RS.");
        }
        int addr(int index)throws IOException{
            Ota.need(index>=0&&index<=8&&(index+1)*SECTOR*2<=length,"Запись выходит за пределы раздела.");
            return address+index*SECTOR*2;
        }
        Pair pair(int index)throws Exception{return new Pair(esp.read(addr(index),2*SECTOR));}
    }
    private static byte[] readEntry(ZipFile zip,String name,int min,int max)throws Exception{
        ZipEntry e=zip.getEntry(name);
        Ota.need(e!=null&&!e.isDirectory()&&e.getSize()>=min&&e.getSize()<=max,"Повреждён заголовок выборочной копии.");
        ByteArrayOutputStream out=new ByteArrayOutputStream();
        try(InputStream in=zip.getInputStream(e)){EspBackup.copy(in,out,max);}
        byte[] b=out.toByteArray();
        Ota.need(b.length==e.getSize()&&(crc(b,0,b.length)&0xffffffffL)==e.getCrc(),"Повреждена выборочная копия.");
        return b;
    }
    private static JSONObject manifest(ZipFile zip)throws Exception{
        return new JSONObject(new String(readEntry(zip,"manifest.json",2,4096),"UTF-8"));
    }
    static boolean isSelective(File source)throws Exception{
        try(ZipFile zip=new ZipFile(source)){
            String format=manifest(zip).getString("format");
            Ota.need(FORMAT.equals(format)||EspBackup.FORMAT.equals(format),"Формат резервной копии не поддерживается.");
            return FORMAT.equals(format);
        }
    }
    private static final class Archive{
        final JSONObject note;
        final SortedMap<Integer,byte[]> records=new TreeMap<>();
        Archive(File source)throws Exception{
            try(ZipFile zip=new ZipFile(source)){
                Ota.need(zip.size()==2,"Это не выборочная резервная копия MeshCore OTA.");
                note=manifest(zip);
                String scope=note.getString("scope"),role=note.getString("role"),chip=note.getString("chip"),board=note.getString("board");
                scope(scope);partition(role);
                Ota.need(FORMAT.equals(note.getString("format"))&&board.equals(EspBackup.label(board))&&EspBackup.capacity(note.getInt("size"))
                    &&("ESP32-S3".equals(chip)||"ESP32-C6".equals(chip)),"Повреждено описание выборочной копии.");
                for(String f:new String[]{"sha256","app_sha256","table_sha256"})
                    Ota.need(note.getString(f).matches("[a-f0-9]{64}"),"Повреждена контрольная сумма копии.");
                byte[] raw=readEntry(zip,"records.bin",3,MAX_RECORDS);
                Ota.need(hash(raw,raw.length).equals(note.getString("sha256")),"Проверка целостности записей не пройдена.");
                int prev=-1;int[] allowed=indices(scope,role);
                for(int at=0;at<raw.length;){
                    Ota.need(raw.length-at>=3,"Неполная запись в копии.");
                    int id=raw[at]&255,n=(raw[at+1]&255)|(raw[at+2]&255)<<8;at+=3;
                    Ota.need(id>prev&&Arrays.binarySearch(allowed,id)>=0&&n<=SECTOR-HEADER&&n<=raw.length-at,
                        "Недопустимая или повторная запись в копии.");
                    Ota.need((id!=0||n==96)&&(id!=1||n>0),"В копии нет действительных данных выбранного типа.");
                    records.put(id,Arrays.copyOfRange(raw,at,at+n));prev=id;at+=n;
                }
                Ota.need(records.containsKey(KEY.equals(scope)?0:1),"Не найдены обязательные данные выбранного типа.");
            }
        }
    }
    static JSONObject restoreManifest(File source,String expectedScope)throws Exception{
        boolean selective=isSelective(source);
        Ota.need(selective==(expectedScope!=null),expectedScope==null?
            "Для полного восстановления выберите полную копию ESP. Запись не начата.":
            "Для этого действия нужна выборочная копия. Запись не начата.");
        if(!selective)return EspBackup.checked(source,null);
        JSONObject note=checked(source);
        Ota.need(expectedScope.equals(note.getString("scope")),"Тип выборочной копии не совпадает с выбранным действием. Запись не начата.");
        return note;
    }
    static JSONObject checked(File source)throws Exception{return new Archive(source).note;}
    static JSONObject save(EspInstall esp,File local,String board,String scope,String role,Ota.Progress progress)throws Exception{
        board=EspBackup.label(board);scope(scope);partition(role);
        try{
            int id=esp.beginBackup(0);
            progress.update("Проверка платы и активной прошивки",0,1);
            Device dev=new Device(esp,id,role);
            ByteArrayOutputStream records=new ByteArrayOutputStream();
            int[] allowed=indices(scope,role);int done=0;
            for(int i:allowed){
                if(i>1&&(i+1)*2*SECTOR>dev.length){progress.update("Чтение выбранных записей ESP",++done,allowed.length);continue;}
                Slot v=dev.pair(i).current;
                Ota.need(i!=0&&i!=1||v!=null&&(i==0?v.data.length==96:v.data.length>0),
                    "Обязательная запись MeshCore RS отсутствует.");
                if(v!=null){int n=v.data.length;records.write(i);records.write(n&255);records.write(n>>>8);records.write(v.data);}
                progress.update("Чтение выбранных записей ESP",++done,allowed.length);
            }
            byte[] raw=records.toByteArray();
            JSONObject note=new JSONObject().put("format",FORMAT).put("scope",scope).put("role",role)
                .put("board",board).put("chip",EspBackup.chip(id)).put("size",dev.size).put("sha256",hash(raw,raw.length))
                .put("table_sha256",dev.tableHash).put("app_sha256",dev.appHash);
            try(ZipOutputStream zip=new ZipOutputStream(new BufferedOutputStream(new FileOutputStream(local)))){
                zip.putNextEntry(new ZipEntry("manifest.json"));zip.write(note.toString().getBytes("UTF-8"));zip.closeEntry();
                zip.putNextEntry(new ZipEntry("records.bin"));zip.write(raw);zip.closeEntry();
            }
            return checked(local);
        }finally{try{esp.exitBackup();}catch(Exception ignored){}}
    }
    static void restore(EspInstall esp,File source,String board,String role,Ota.Progress progress)throws Exception{
        Archive a=new Archive(source);
        Ota.need(EspBackup.label(board).equalsIgnoreCase(a.note.getString("board")),"Модель/ревизия не совпадает.");
        Ota.need(a.note.getString("role").equals(role),"Роль устройства не совпадает.");
        boolean writing=false;
        try{
            int chip=esp.beginBackup("ESP32-S3".equals(a.note.getString("chip"))?9:13);
            progress.update("Проверка платы и активной прошивки",0,1);
            Device dev=new Device(esp,chip,role);
            Ota.need(dev.size==a.note.getInt("size")&&dev.tableHash.equals(a.note.getString("table_sha256"))
                &&dev.appHash.equals(a.note.getString("app_sha256")),"Объём, разметка или активная сборка отличаются. Запись не начата.");
            SortedMap<Integer,byte[]> writes=new TreeMap<>();
            for(Map.Entry<Integer,byte[]> entry:a.records.entrySet()){
                int index=entry.getKey();
                Pair pair=dev.pair(index);
                long seq=pair.current==null?0:pair.current.seq;
                Ota.need(seq<0xffffffffL,"Счётчик записи исчерпан. Запись не начата.");
                byte[] data=entry.getValue(), image=new byte[SECTOR];
                Arrays.fill(image,(byte)0xff);
                put(image,0,MAGIC);put(image,4,(int)(seq+1));put(image,8,data.length);put(image,12,crc(data,0,data.length));
                System.arraycopy(data,0,image,HEADER,data.length);
                writes.put(dev.addr(index)+pair.inactive,image);
            }
            int done=0;
            for(Map.Entry<Integer,byte[]> entry:writes.entrySet()){
                writing=true;
                esp.write(entry.getKey(),entry.getValue()); // sector erase/write + checked device MD5
                progress.update("Восстановление выбранных записей ESP",++done,writes.size());
            }
        }catch(Exception e){
            if(!writing)try{esp.exitBackup();}catch(Exception ignored){}
            throw e;
        }
        esp.exitBackup();
    }
    private EspSelectiveBackup(){}
}
