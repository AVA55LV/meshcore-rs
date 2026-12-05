package ru.ommesh.otg;

import java.io.*;
import java.nio.file.Files;
import java.util.Arrays;
import java.util.zip.ZipEntry;
import java.util.zip.ZipOutputStream;
import org.json.JSONObject;

/** Host-JVM tests with a simulated ESP adapter, never a physical board. */
final class EspBackupTest {
    private static final String LABEL="Heltec V4.3 OLED";
    private static final int CAPACITY=256*1024;

    private static final class Fake extends EspInstall {
        final byte[] flash;
        final int id;
        int reads,writes,opens,exits;
        boolean disconnect;
        Fake(int id){this(id,CAPACITY);}
        Fake(int id,int size){super(null,EspBackupTest::asset,m->{},false);this.id=id;flash=new byte[size];}
        @Override int beginBackup(int expected)throws IOException{
            opens++;
            Ota.need(expected==0||expected==id,"wrong chip");
            return id;
        }
        @Override int flashCapacity(int chip){return flash.length;}
        @Override void prepareBackupFlash(int size){}
        @Override void exitBackup(){exits++;}
        @Override byte[] read(int at,int size)throws IOException{
            reads++;
            if(disconnect)throw new IOException("USB fixture disconnected");
            return Arrays.copyOfRange(flash,at,at+size);
        }
        @Override void write(int at,byte[] block){writes++;System.arraycopy(block,0,flash,at,block.length);}
    }

    private static InputStream asset(String name)throws IOException{
        File path=new File("assets",name);
        if(!path.isFile())path=new File("tools/android-flasher/assets",name);
        return new FileInputStream(path);
    }

    private static void populateImage(Fake chip,byte[] table,int sequence,byte marker)throws Exception{
        Arrays.fill(chip.flash,marker);
        System.arraycopy(table,0,chip.flash,0x8000,table.length);
        Arrays.fill(chip.flash,0xe000,0x10000,(byte)0xff);
        byte[] ota=new byte[32];Arrays.fill(ota,(byte)0xff);
        java.nio.ByteBuffer.wrap(ota).order(java.nio.ByteOrder.LITTLE_ENDIAN)
            .putInt(0,sequence).putInt(24,2).putInt(28,EspInstall.seqCrc(sequence));
        System.arraycopy(ota,0,chip.flash,0xe000,ota.length);
        byte[] app=new byte[80];app[0]=(byte)0xe9;app[1]=1;app[12]=(byte)chip.id;app[23]=1;
        app[28]=8; // segment length, 8 bytes with the ESP app descriptor
        java.nio.ByteBuffer.wrap(app).order(java.nio.ByteOrder.LITTLE_ENDIAN).putInt(32,0xabcd5432);
        int check=0xef;
        for(int i=32;i<40;i++)check^=app[i]&0xff;
        app[47]=(byte)check;
        System.arraycopy(Ota.digest(Arrays.copyOf(app,48)),0,app,48,32);
        System.arraycopy(app,0,chip.flash,sequence==1?0x10000:0x1d0000,app.length);
    }

    private static void settingsOnly(File dir)throws Exception{
        byte[] factory=EspInstall.load(asset("esp-factory/t3s3.bin"));
        byte[] table=Arrays.copyOfRange(factory,0x8000,0x9000);
        Fake source=new Fake(9,4*1024*1024), target=new Fake(9,4*1024*1024);
        populateImage(source,table,1,(byte)0x66);
        populateImage(target,table,2,(byte)0x77);
        File archive=new File(dir,"settings-test.mcobak"), raw=new File(dir,"settings-flash.bin");
        String board="LilyGo T3-S3 1.2";
        EspBackup.save(source,archive,board,Ota.Progress.NONE);
        JSONObject meta=EspBackup.checked(archive,raw);

        target.flash[0x8ff0]^=1; // even equal parsed tables with different raw padding are rejected
        refuses(()->EspBackup.restore(target,raw,meta,board,EspBackup.RestoreScope.SETTINGS,Ota.Progress.NONE));
        check(target.writes==0,"Different layout wrote flash");
        target.flash[0x8ff0]^=1;

        target.flash[0x1d0024]^=1; // running app differs
        refuses(()->EspBackup.restore(target,raw,meta,board,EspBackup.RestoreScope.SETTINGS,Ota.Progress.NONE));
        check(target.writes==0,"Different firmware wrote flash");
        target.flash[0x1d0024]^=1;

        byte state=target.flash[0xe018];
        target.flash[0xe018]=1; // awaiting trial confirmation
        refuses(()->EspBackup.restore(target,raw,meta,board,EspBackup.RestoreScope.SETTINGS,Ota.Progress.NONE));
        target.flash[0xe018]=state;
        check(target.writes==0,"Unconfirmed OTA slot wrote flash");

        byte[] expected=target.flash.clone();
        int[][] allowed={{0x9000,0x5000},{0x390000,0x10000},{0x3a0000,0x60000}};
        for(int[] part:allowed)System.arraycopy(source.flash,part[0],expected,part[0],part[1]);
        EspBackup.restore(target,raw,meta,board,EspBackup.RestoreScope.SETTINGS,Ota.Progress.NONE);
        check(target.writes==8&&Arrays.equals(target.flash,expected),"Settings-only restore changed unrelated bytes or omitted data");
    }

    private static void fixtureRecord(Fake dev,int at,long seq,byte[] value){
        java.util.zip.CRC32 crc=new java.util.zip.CRC32();crc.update(value);
        Arrays.fill(dev.flash,at,at+4096,(byte)0xff);
        java.nio.ByteBuffer.wrap(dev.flash,at,4096).order(java.nio.ByteOrder.LITTLE_ENDIAN)
            .putInt(0x5352434d).putInt((int)seq).putInt(value.length).putInt((int)crc.getValue()).put(value);
    }
    private static void selective(File dir)throws Exception{
        byte[] factory=EspInstall.load(asset("esp-factory/t3s3.bin"));
        byte[] table=Arrays.copyOfRange(factory,0x8000,0x9000);
        String model="LilyGo T3-S3 1.2";
        for(String role:new String[]{"repeater","companion"}){
            int base=role.equals("repeater")?0x390000:0x3a0000;
            Fake source=new Fake(9,4*1024*1024),target=new Fake(9,4*1024*1024);
            populateImage(source,table,1,(byte)0x66);populateImage(target,table,2,(byte)0x77);
            for(Fake d:new Fake[]{source,target})Arrays.fill(d.flash,base,base+0x10000,(byte)0xff);
            byte[] key=new byte[96];Arrays.fill(key,(byte)0x5a);
            fixtureRecord(source,base,7,new byte[96]);fixtureRecord(source,base+4096,8,key);
            fixtureRecord(target,base,10,new byte[96]);fixtureRecord(target,base+4096,9,new byte[96]);
            fixtureRecord(source,base+8192,17,new byte[]{3,7});
            fixtureRecord(source,base+12288,18,new byte[]{9});
            source.flash[base+12288+16]^=1; // CRC invalid; keep older valid copy.
            fixtureRecord(source,base+16384,3,new byte[0]); // optional record explicitly cleared
            fixtureRecord(target,base+8192,20,new byte[]{4});
            fixtureRecord(target,base+16384,40,new byte[]{8});
            File archive=new File(dir,role+"-settings.mcobak");
            EspSelectiveBackup.save(source,archive,model,EspSelectiveBackup.SETTINGS,role,Ota.Progress.NONE);
            check(EspSelectiveBackup.isSelective(archive)&&source.writes==0,"Selective archive not read only");
            try(java.util.zip.ZipFile zip=new java.util.zip.ZipFile(archive)){
                byte[] records=EspInstall.load(zip.getInputStream(zip.getEntry("records.bin")));
                check(Arrays.equals(records,new byte[]{1,2,0,3,7,2,0,0}),"Settings included identity or stale values");
            }
            byte[] before=target.flash.clone();
            refuses(()->EspSelectiveBackup.restore(target,archive,"Other board",role,Ota.Progress.NONE));
            refuses(()->EspSelectiveBackup.restore(target,archive,model,"other",Ota.Progress.NONE));
            target.flash[0x1d0024]^=1;
            refuses(()->EspSelectiveBackup.restore(target,archive,model,role,Ota.Progress.NONE));
            target.flash[0x1d0024]^=1;
            target.flash[base+16384+16]^=1;
            refuses(()->EspSelectiveBackup.restore(target,archive,model,role,Ota.Progress.NONE));
            target.flash[base+16384+16]^=1;
            fixtureRecord(target,base+16384,0xffffffffL,new byte[]{8});
            refuses(()->EspSelectiveBackup.restore(target,archive,model,role,Ota.Progress.NONE));
            System.arraycopy(before,base+16384,target.flash,base+16384,4096);
            check(Arrays.equals(before,target.flash)&&target.writes==0,"Invalid archive/target wrote flash");
            EspSelectiveBackup.restore(target,archive,model,role,Ota.Progress.NONE);
            for(int i=0;i<before.length;i++)
                if(!(i>=base+12288&&i<base+16384||i>=base+20480&&i<base+24576))
                    check(before[i]==target.flash[i],"Settings changed unrelated sector");
            check(target.writes==2&&target.flash[base+12288+16]==3&&target.flash[base+12288+4]==21
                &&target.flash[base+20480+8]==0,"Selective values or sequence incorrect");
            File keyArchive=new File(dir,role+"-key.mcobak");
            EspSelectiveBackup.save(source,keyArchive,model,EspSelectiveBackup.KEY,role,Ota.Progress.NONE);
            before=target.flash.clone();
            check(EspSelectiveBackup.restoreManifest(keyArchive,EspSelectiveBackup.KEY).getString("scope")
                .equals(EspSelectiveBackup.KEY),"Key archive must match the key action");
            check(EspSelectiveBackup.restoreManifest(archive,EspSelectiveBackup.SETTINGS).getString("scope")
                .equals(EspSelectiveBackup.SETTINGS),"Settings archive must match the settings action");
            refuses(()->EspSelectiveBackup.restoreManifest(keyArchive,EspSelectiveBackup.SETTINGS));
            refuses(()->EspSelectiveBackup.restoreManifest(archive,EspSelectiveBackup.KEY));
            refuses(()->EspSelectiveBackup.restoreManifest(keyArchive,null));
            refuses(()->EspSelectiveBackup.restoreManifest(archive,null));
            EspSelectiveBackup.restore(target,keyArchive,model,role,Ota.Progress.NONE);
            for(int i=0;i<before.length;i++)if(i<base+4096||i>=base+8192)
                check(before[i]==target.flash[i],"Key-only restore modified a different sector");
            check(target.writes==3&&target.flash[base+4096+4]==11
                &&Arrays.equals(key,Arrays.copyOfRange(target.flash,base+4096+16,base+4096+112)),"Key-only bytes incorrect");
        }
    }

    interface Attempt {void run()throws Exception;}
    static void refuses(Attempt attempt)throws Exception{
        boolean failed=false;
        try{attempt.run();}catch(IOException e){failed=true;}
        if(!failed)throw new AssertionError("Unexpected acceptance");
    }
    static void check(boolean b,String message){if(!b)throw new AssertionError(message);}

    public static void main(String[] args)throws Exception{
        File dir=Files.createTempDirectory("esp-backup-test-").toFile();
        File archive=new File(dir,"portable.mcobak"), raw=new File(dir,"flash.bin");
        try{
            byte[] bootHeader=new byte[24];
            refuses(()->EspInstall.checkMergedHeader(bootHeader));
            bootHeader[0]=(byte)0xe9;
            bootHeader[12]=9;
            EspInstall.checkMergedHeader(bootHeader);
            bootHeader[12]=5;
            refuses(()->EspInstall.checkMergedHeader(bootHeader));
            Fake source=new Fake(9), destination=new Fake(9), wrongChip=new Fake(13);
            for(int i=0;i<source.flash.length;i++)source.flash[i]=(byte)(i*17+(i>>>16));
            JSONObject m=EspBackup.save(source,archive,LABEL,Ota.Progress.NONE);
            check(source.reads==CAPACITY/EspBackup.CHUNK&&source.writes==0&&source.exits==1,"Backup not read-only/full");
            JSONObject fromArchive=EspBackup.checked(archive,raw);
            check(EspSelectiveBackup.restoreManifest(archive,null).getString("format").equals(EspBackup.FORMAT),
                "Full archive must match the full restore action");
            refuses(()->EspSelectiveBackup.restoreManifest(archive,EspSelectiveBackup.KEY));
            refuses(()->EspSelectiveBackup.restoreManifest(archive,EspSelectiveBackup.SETTINGS));
            check(m.getString("sha256").equals(EspBackup.hex(Ota.digest(source.flash))),"Bad digest");
            refuses(()->EspBackup.restore(destination,raw,fromArchive,"Heltec V3",EspBackup.RestoreScope.FULL,Ota.Progress.NONE));
            check(destination.opens==0,"Wrong model checked after device was touched");
            refuses(()->EspBackup.restore(wrongChip,raw,fromArchive,LABEL,EspBackup.RestoreScope.FULL,Ota.Progress.NONE));
            check(wrongChip.writes==0,"Wrong chip wrote flash");
            EspBackup.restore(destination,raw,fromArchive,LABEL,EspBackup.RestoreScope.FULL,Ota.Progress.NONE);
            check(destination.writes==CAPACITY/EspBackup.CHUNK&&destination.exits==1
                &&Arrays.equals(source.flash,destination.flash),"Transfer to another ESP changed bytes");
            Fake disconnected=new Fake(13);disconnected.disconnect=true;
            refuses(()->EspBackup.save(disconnected,new File(dir,"partial.mcobak"),LABEL,Ota.Progress.NONE));
            check(disconnected.writes==0&&disconnected.exits==1,"Failed backup touched flash");
            try(ZipOutputStream zip=new ZipOutputStream(new FileOutputStream(archive))){
                zip.putNextEntry(new ZipEntry("flash.bin"));
                zip.write(new byte[CAPACITY]);
                zip.closeEntry();
                zip.putNextEntry(new ZipEntry("manifest.json"));
                zip.write(m.toString().getBytes("UTF-8"));
            }
            refuses(()->EspBackup.checked(archive,null));
            settingsOnly(dir);
            selective(dir);
            System.out.println("ESP backup: v1 full/legacy and v2 key/settings for both roles; exact sector ranges, CRC fallback, clear/delete, wrap guard and device/image gates passed");
        }finally{
            File[] files=dir.listFiles();
            if(files!=null)for(File f:files)f.delete();
            dir.delete();
        }
    }
}
