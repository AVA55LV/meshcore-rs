package ru.ommesh.otg;
import java.nio.charset.StandardCharsets;

public final class EspBackupNameTest {
    private static void equal(String got,String want) {
        if(!got.equals(want))throw new AssertionError(got+" <> "+want);
    }
    public static void main(String[] args) {
        Ota.Device d=new Ota.Device();
        d.model="Heltec V4.3";
        d.version="v1.18.0-rs";
        d.build=291;
        byte[] raw="Омск/Нода\0хвост".getBytes(StandardCharsets.UTF_8);
        byte[] reply=new byte[57+raw.length];
        System.arraycopy(raw,0,reply,57,raw.length);
        d.nodeName=Ota.selfName(reply);
        equal(d.nodeName,"Омск/Нода");
        equal(Ota.selfName(new byte[8]),"");
        equal(EspBackup.suggestedName(d,null,"stamp","id"),"Омск_Нода-v1.18.0-rs-build291-full-stamp-id");
        equal(EspBackup.fileName("Тест.v2.mcobak",""),"Тест.v2.mcobak");
        equal(EspBackup.fileName("NUL",""),"_NUL.mcobak");
        equal(EspBackup.fileName("..","esp-full-stamp-id"),"esp-full-stamp-id.mcobak");
        d.nodeName="";
        equal(EspBackup.suggestedName(d,"key-only","stamp","id"),"Heltec V4.3-v1.18.0-rs-build291-key-only-stamp-id");
        System.out.println("ESP backup name: live node, installed build, fallback, portable edits passed");
    }
}
