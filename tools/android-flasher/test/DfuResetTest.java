package ru.ommesh.otg;

import java.io.IOException;
import java.util.Arrays;

final class DfuResetTest {
    static void check(boolean value,String message){if(!value)throw new AssertionError(message);}
    public static void main(String[] args)throws Exception{
        for(BleDiscovery.Kind kind:BleDiscovery.Kind.values()){
            check(!LegacyDfu.canReset(kind,true),"Reset enabled during another operation.");
            check(LegacyDfu.canReset(kind,false)==(kind==BleDiscovery.Kind.DFU),"Reset ready for "+kind);
        }
        byte[][] sent={null};
        IOException failure=new IOException("adapter error");
        boolean[] reject={false};
        LegacyDfu.Link port=new LegacyDfu.Link(){
            public void control(byte... v)throws IOException{
                if(reject[0])throw failure;
                check(sent[0]==null,"More than one control write.");
                sent[0]=v;
            }
            public void packet(byte[] v){throw new AssertionError("Reset cannot send firmware.");}
            public byte[] notice(){throw new AssertionError("Legacy Reset System has no DFU response.");}
        };
        LegacyDfu.reset(port);
        check(Arrays.equals(sent[0],new byte[]{6}),"Use Reset System only, never Activate & Reset.");
        reject[0]=true;
        try{LegacyDfu.reset(port);throw new AssertionError("Masked the write error.");}
        catch(IOException e){check(e==failure,"Wrong write error.");}
        System.out.println("DfuResetTest: passed");
    }
}
