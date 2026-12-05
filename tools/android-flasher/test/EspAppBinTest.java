package ru.ommesh.otg;

import java.nio.*;
import java.nio.file.*;
import java.util.*;

public final class EspAppBinTest {
    private static void ok(boolean v,String why){if(!v)throw new AssertionError(why);}
    private static Map<String,int[]> layout(){
        Map<String,int[]> p=new HashMap<>();
        p.put("settings",new int[]{0x9000,0x5000,1,2});
        p.put("boot-data",new int[]{0xe000,0x2000,1,0});
        p.put("first",new int[]{0x10000,0x300000,0,16});
        p.put("second",new int[]{0x310000,0x300000,0,17});
        return p;
    }
    private static byte[] records(int seq,int state){
        byte[] b=new byte[8192];
        Arrays.fill(b,(byte)0xff);
        if(seq>=0)ByteBuffer.wrap(b).order(ByteOrder.LITTLE_ENDIAN).putInt(0,seq).putInt(24,state).putInt(28,EspInstall.seqCrc(seq));
        return b;
    }
    private static byte[] app(int chip){
        ByteBuffer b=ByteBuffer.allocate(48).order(ByteOrder.LITTLE_ENDIAN);
        b.put(0,(byte)0xe9).put(1,(byte)1).putShort(12,(short)chip).putInt(28,8).putInt(32,0xabcd5432);
        b.put(47,(byte)(0xef^0x32^0x54^0xcd^0xab));
        return b.array();
    }
    public static void main(String[] args)throws Exception{
        for(int chip:new int[]{9,13})ok(EspInstall.inspectBin("firmware.bin",app(chip))==EspInstall.BinKind.APP,"ordinary app BIN");
        EspBackupTest.refuses(()->EspInstall.inspectBin("wrong-chip.bin",app(0)));
        byte[] corrupted=app(9);corrupted[34]^=1;
        EspBackupTest.refuses(()->EspInstall.inspectBin("corrupt.bin",corrupted));
        int size=8*1024*1024, length=180000;
        Map<String,int[]> table=layout();
        EspInstall.AppBinTarget empty=EspInstall.planAppBin(table,size,length,records(-1,-1));
        ok(empty.address==0x10000&&empty.slot==null,"initial ota0");
        ok(EspInstall.planAppBin(table,size,length,records(0,-1)).address==0x10000,"boot_app0 initial");
        EspInstall.AppBinTarget swap=EspInstall.planAppBin(table,size,length,records(1,2));
        ok(swap.address==0x310000&&swap.slot!=null&&swap.meta==0xe000,"inactive ota1 selected");
        ok(EspInstall.planAppBin(table,size,length,records(2,2)).address==0x10000,"inactive ota0 selected");
        EspBackupTest.refuses(()->EspInstall.planAppBin(table,size,length,records(1,1)));
        EspBackupTest.refuses(()->EspInstall.planAppBin(table,size,0x310000,records(1,2)));
        Map<String,int[]> factory=new HashMap<>();factory.put("factory",new int[]{0x10000,0x100000,0,0});
        ok(EspInstall.planAppBin(factory,size,length,null).address==0x10000,"single factory partition");
        table.put("bad",new int[]{0x310000,0x1000,1,2});
        EspBackupTest.refuses(()->EspInstall.planAppBin(table,size,length,records(1,2)));
        if(args.length!=0)ok(EspInstall.inspectBin("author.bin",Files.readAllBytes(Paths.get(args[0])))==EspInstall.BinKind.APP,
            "actual OMCASM ESP BIN");
        System.out.println("Generic ESP BIN: S3/C6, initial/factory/inactive slots, invalid images and layouts refused");
    }
}
