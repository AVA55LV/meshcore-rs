package ru.ommesh.otg;

import java.io.*;
import java.util.*;
import java.nio.file.*;

final class EspSpeedBinTest {
    private static void ok(boolean v,String m){if(!v)throw new AssertionError(m);}
    private static final class StubWire implements EspInstall.Wire {
        int baud=115200;
        public boolean adjustableBaud(){return true;}
        public void baud(int n){baud=n;}
        public int read(byte[] b,int m){throw new AssertionError();}
        public void write(byte[] b){throw new AssertionError();}
        public void dtr(boolean b){}
        public void rts(boolean b){}
    }
    private static final class Cable extends EspInstall {
        final StubWire serial;
        final List<Integer> speeds=new ArrayList<>();
        int max=460800,resets,liveFailures;
        Cable(StubWire serial){super(serial,null,m->{},false);this.serial=serial;}
        @Override int beginBackup(int chip){ok(chip==9&&serial.baud==115200,"ROM starts at 115200");resets++;return chip;}
        @Override int flashCapacity(int chip){return 16*1024*1024;}
        @Override void prepareBackupFlash(int size){}
        @Override byte[] command(int op,byte[] body,int xor,int ms){
            ok(op==0x0f&&Ota.i32(body,4)==115200,"change baud command");
            speeds.add(Ota.i32(body,0));return new byte[0];
        }
        @Override byte[] readBlock(int at,int length)throws Exception{
            if(serial.baud>max||at!=PARTITION_TABLE&&serial.baud>115200&&liveFailures++==0)
                throw new IOException("fixture read MD5 failure");
            byte[] data=new byte[length];Arrays.fill(data,(byte)(at&255));return data;
        }
    }
    private static final class Smart extends EspInstall {
        final byte[] mem;
        int writes,last=-1,commands,reads,flash=16*1024*1024;
        Smart(byte[] m){super(new StubWire(),null,x->{},false);mem=m;}
        @Override void startBoot(int chip,String slug){ok(chip==9,"wrong chip");}
        @Override int flashCapacity(int chip){return flash;}
        @Override byte[] command(int op,byte[] body,int xor,int ms){
            ok(op==0x0b,"non-read command may erase/disrupt before verification");commands++;return new byte[0];
        }
        @Override byte[] read(int at,int n){reads+=n;return Arrays.copyOfRange(mem,at,at+n);}
        @Override void write(int a,byte[] b,Ota.Progress p){writes++;last=a;}
    }
    public static void main(String[] args)throws Exception{
        StubWire serial=new StubWire();Cable cable=new Cable(serial);
        cable.enableFastBackup(9,16*1024*1024);
        ok(cable.resets==1&&serial.baud==460800&&cable.speeds.equals(Arrays.asList(921600,460800)),"fallback negotiation");
        ok(cable.read(74,60)[59]==74&&cable.resets==2&&serial.baud==115200,"fresh retry of exact failed read");
        cable.exitBackup();
        Cable fast=new Cable(new StubWire());fast.max=921600;fast.liveFailures=1;
        fast.enableFastBackup(9,16*1024*1024);
        ok(fast.serial.baud==921600&&fast.resets==0&&fast.read(1,1)[0]==1,"fast path");
        fast.exitBackup();ok(fast.serial.baud==115200,"exit resets host speed");
        if(args.length==2){
            byte[] app=Files.readAllBytes(Paths.get(args[0])),merged=Files.readAllBytes(Paths.get(args[1]));
            ok(EspInstall.inspectBin("renamed-firmware.bin",merged)==EspInstall.BinKind.MERGED,"full by content");
            ok(EspInstall.inspectBin("renamed-firmware.bin",app)==EspInstall.BinKind.SMARTUI_APP,"known app by SHA");
            Smart good=new Smart(merged.clone());
            EspBackupTest.refuses(()->good.installBin("bad-merged.bin",app,true,Ota.Progress.NONE));
            ok(good.commands==0&&good.writes==0,"app-only never allows erase");
            byte[] exact=good.readActiveImage(EspInstall.APP_ADDRESS,0x640000,9);
            ok(Arrays.equals(app,exact)&&good.reads==app.length,"exact byte count, no empty slot reads");
            good.installBin("test.bin",app,false,Ota.Progress.NONE);
            ok(good.writes==1&&good.last==EspInstall.APP_ADDRESS,"only app0 written");
            int[] checks={0,EspInstall.PARTITION_TABLE,EspInstall.APP_ADDRESS+32};
            for(int i:checks){
                Smart wrong=new Smart(merged.clone());wrong.mem[i]^=1;
                EspBackupTest.refuses(()->wrong.installBin("test.bin",app,false,Ota.Progress.NONE));
                ok(wrong.writes==0,"modified flash evidence accepted");
            }
            Smart wrong=new Smart(merged.clone());wrong.flash=8*1024*1024;
            EspBackupTest.refuses(()->wrong.installBin("test.bin",app,false,Ota.Progress.NONE));
            ok(wrong.writes==0,"wrong capacity accepted");
        }
        System.out.println("ESP backup speed and content-only BIN: negotiated, fresh fallback, unchanged data and guarded app0");
    }
}
