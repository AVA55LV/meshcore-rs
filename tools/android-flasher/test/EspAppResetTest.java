package ru.ommesh.otg;

import java.io.*;
import java.util.*;
import java.nio.*;
import java.nio.file.*;

public final class EspAppResetTest {
    private static InputStream asset(String name)throws IOException{
        Path p=Paths.get("tools/android-flasher/assets",name);
        if(!Files.isRegularFile(p))p=Paths.get("assets",name);
        return Files.newInputStream(p);
    }
    private static final class NoCable implements EspInstall.Wire {
        public void dtr(boolean b){} public void rts(boolean b){}
        public void write(byte[] b){throw new AssertionError();}
        public int read(byte[] b,int m){throw new AssertionError();}
    }
    private static final class Chip extends EspInstall {
        byte[] table;
        final List<String> events=new ArrayList<>();
        boolean failWrite,failErase;
        Chip(byte[] t){super(new NoCable(),EspAppResetTest::asset,m->{},false);table=t;}
        @Override void startBoot(int chip,String slug){check(chip==9);}
        @Override int flashCapacity(int chip){return 16<<20;}
        @Override byte[] read(int at,int size){
            if(at==PARTITION_TABLE)return table.clone();
            check(at==0xe000&&size==8192);
            byte[] boot=new byte[size];Arrays.fill(boot,(byte)0xff);return boot;
        }
        @Override byte[] command(int op,byte[] body,int xor,int ms)throws IOException{
            if(op==0x0b)return new byte[0];
            check(op==0xd1);
            events.add("erase "+Integer.toHexString(Ota.i32(body,0)));
            if(failErase)throw new IOException("fixture");
            return new byte[0];
        }
        @Override void verify(int at,byte[] value){
            for(byte b:value)check(b==(byte)0xff);
            events.add("verify "+Integer.toHexString(at));
        }
        @Override void write(int a,byte[] b,Ota.Progress p)throws IOException{
            events.add("write "+Integer.toHexString(a));
            if(failWrite)throw new IOException("fixture");
        }
    }
    private static void check(boolean b){if(!b)throw new AssertionError();}
    private static byte[] app(){
        ByteBuffer b=ByteBuffer.allocate(48).order(ByteOrder.LITTLE_ENDIAN);
        return b.put(0,(byte)0xe9).put(1,(byte)1).putShort(12,(short)9).putInt(28,8)
            .putInt(32,0xabcd5432).put(47,(byte)(0xef^0x32^0x54^0xcd^0xab)).array();
    }
    public static void main(String[] args)throws Exception{
        byte[] table=Arrays.copyOfRange(EspInstall.load(asset("esp-factory/heltec-v4.bin")),0x8000,0x9000);
        Chip chip=new Chip(table);
        check(chip.planAppDataReset(table,9,16<<20).keySet().containsAll(Arrays.asList("nvs","meshcore","companion")));
        EspBackupTest.refuses(()->chip.planAppDataReset(table,13,16<<20));
        EspBackupTest.refuses(()->chip.planAppDataReset(table,9,8<<20));
        chip.installBin("app.bin",app(),false,false,Ota.Progress.NONE);
        check(chip.events.equals(Arrays.asList("write 10000")));
        chip.events.clear();chip.failWrite=true;
        EspBackupTest.refuses(()->chip.installBin("app.bin",app(),false,true,Ota.Progress.NONE));
        check(chip.events.equals(Arrays.asList("write 10000")));
        chip.events.clear();chip.failWrite=false;chip.failErase=true;
        EspBackupTest.refuses(()->chip.installBin("app.bin",app(),false,true,Ota.Progress.NONE));
        check(chip.events.equals(Arrays.asList("write 10000","erase 9000")));
        chip.events.clear();chip.failErase=false;
        chip.installBin("app.bin",app(),false,true,Ota.Progress.NONE);
        check(chip.events.equals(Arrays.asList("write 10000","erase 9000","verify 9000",
            "erase 400000","verify 400000","erase 800000","verify 800000")));
        chip.events.clear();chip.table=new byte[4096];
        EspBackupTest.refuses(()->chip.installBin("app.bin",app(),false,true,Ota.Progress.NONE));
        check(chip.events.isEmpty());
        System.out.println("ESP app-only reset: write verified first, exact data ranges only, unknown layout and error refusal");
    }
}
