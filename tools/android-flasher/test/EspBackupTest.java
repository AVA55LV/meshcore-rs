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
            System.out.println("ESP backup: full/settings-only restores, exact unchanged firmware/boot bytes, identity, chip/model/layout/build/hash and disconnect gates passed");
        }finally{
            File[] files=dir.listFiles();
            if(files!=null)for(File f:files)f.delete();
            dir.delete();
        }
    }
}
