package ru.ommesh.otg;

import java.io.EOFException;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.util.ArrayDeque;
import java.util.Arrays;
import java.util.Queue;
import java.util.concurrent.atomic.AtomicInteger;

public final class OtaVerificationTest {
    private static void check(boolean ok,String message) {
        if(!ok)throw new AssertionError(message);
    }

    private static Ota.Device device(int build,byte[] hash) {
        Ota.Device device=new Ota.Device();
        device.model="New UI-friendly label";
        device.board=1; device.role=1; device.build=build;
        device.runningSize=64; device.capacity=4096; device.hash=Arrays.copyOf(hash,8);
        return device;
    }

    private static final class Fixture implements Ota.Port {
        final Queue<byte[]> frames=new ArrayDeque<>();
        final int commitResult;
        int commits;

        Fixture(int commitResult){this.commitResult=commitResult;}

        @Override public void write(byte[] packet)throws IOException {
            int op=packet[3]&255;
            if(op==0xf1)return;
            byte[] body;
            if(op==22) {
                body=new byte[79];
                byte[] model="Test board".getBytes(java.nio.charset.StandardCharsets.UTF_8);
                System.arraycopy(model,0,body,19,model.length);
            }else if(op==0xf5) {
                body=Ota.le(25).put((byte)1).putInt(4096).put((byte)0).putInt(64)
                    .putLong(0x101L).put((byte)1).put((byte)1).putInt(100).put((byte)0).array();
            }else if(op==0xf2) {
                body=new byte[]{0,1,0,1,0,0};
            }else if(op==0xf3) {
                commits++;
                if(commitResult<0)throw new EOFException("Link closed during commit");
                body=new byte[]{(byte)commitResult};
            }else body=new byte[]{0};
            int response=op==22?13:op;
            frames.add(Ota.le(4+body.length).put((byte)'>').putShort((short)(1+body.length))
                .put((byte)response).put(body).array());
        }

        @Override public int read(byte[] buffer,int ms) {
            byte[] data=frames.remove();
            System.arraycopy(data,0,buffer,0,data.length);
            return data.length;
        }
    }

    private static byte[] image(byte[] payload,int build)throws Exception {
        ByteBuffer signed=Ota.le(54+payload.length);
        signed.put(new byte[]{'M','C','F','W',1,1,1,0});
        signed.putInt(build).putInt(payload.length).put(Ota.digest(payload));
        signed.position(54);
        return signed.put(payload).array();
    }

    public static void main(String[] args)throws Exception {
        byte[] payload=new byte[64];
        Arrays.fill(payload,(byte)47);
        byte[] file=image(payload,-2);
        byte[] hash=Ota.digest(payload);
        Fixture lost=new Fixture(-1);
        OtaVerification.Expected pending=new Ota(lost,msg->{}).transfer(file,false,Ota.Progress.NONE,false);
        check(!pending.acknowledged && lost.commits==1,"lost ACK must not retry the commit");
        check(pending.build==4294967294L,"target build must be read as unsigned");
        AtomicInteger polls=new AtomicInteger();
        OtaVerification.Result restarted=OtaVerification.await(pending,deadline->{
            int attempt=polls.incrementAndGet();
            if(attempt==1)throw new EOFException("board rebooting");
            return new OtaVerification.Observation("fixture",device(attempt==2?100:-2,hash),null);
        },1000,1);
        check(restarted.state==OtaVerification.State.CONFIRMED && polls.get()==3 && lost.commits==1,
            "read-only verifier must wait through lost link and old build");
        check(OtaVerification.await(pending,deadline->new OtaVerification.Observation(
            "fixture",device(100,hash),null),20,1).state==OtaVerification.State.DIFFERENT_BUILD,
            "a persistent old build must not be reported as success");
        check(OtaVerification.await(pending,deadline->{throw new EOFException();},20,1).state
            ==OtaVerification.State.UNKNOWN,"unreachable board outcome must remain unknown");
        check(pending.compare(device(-2,new byte[8]),null)==OtaVerification.State.UNKNOWN,
            "missing hash cannot verify the running image");
        Ota.Device wrong=device(-2,hash);
        wrong.role=2;
        check(pending.compare(wrong,null)==OtaVerification.State.WRONG_TARGET,
            "another role must not verify");
        OtaVerification.Expected withIdentity=new OtaVerification.Expected(device(100,hash),
            true,4294967294L,payload.length,hash,new byte[]{1,2});
        check(withIdentity.compare(device(-2,hash),new byte[]{2,1})==OtaVerification.State.WRONG_TARGET,
            "different node identity must not verify");
        check(withIdentity.compare(device(-2,hash),null)==OtaVerification.State.UNKNOWN,
            "if known before reboot, node identity is required");
        check(withIdentity.compare(device(-2,hash),new byte[]{1,2})==OtaVerification.State.CONFIRMED,
            "same hardware and build must survive a model label rename");
        check(new OtaVerification.Expected(device(100,hash),false,0,64,hash,null)
            .compare(device(-2,hash),null)==OtaVerification.State.UNKNOWN,
            "an image without a target build must not mark success");
        ByteBuffer delta=Ota.le(54+36+2);
        delta.put(file,0,54).putInt(payload.length).putLong(0x101L).put(new byte[24]).putShort((short)0);
        Fixture deltaAccepted=new Fixture(0);
        OtaVerification.Expected deltaTarget=new Ota(deltaAccepted,msg->{}).transfer(
            delta.array(),true,Ota.Progress.NONE,false);
        check(deltaTarget.acknowledged && deltaTarget.build==4294967294L
            && deltaTarget.compare(device(-2,hash),null)==OtaVerification.State.CONFIRMED,
            "MCFD confirmation must use reconstructed target image rather than delta bytes");
        Fixture accepted=new Fixture(0);
        check(new Ota(accepted,msg->{}).transfer(file,false,Ota.Progress.NONE,false).acknowledged,
            "a successful write acknowledgement must be recorded");
        Fixture rejected=new Fixture(12);
        try {
            new Ota(rejected,msg->{}).transfer(file,false,Ota.Progress.NONE,false);
            throw new AssertionError("an explicit rejection cannot enter verification");
        }catch(IOException expected){
            check(rejected.commits==1&&expected.getMessage().contains("другая плата"),"wrong failure");
        }
        System.out.println("OtaVerificationTest passed");
    }
}
