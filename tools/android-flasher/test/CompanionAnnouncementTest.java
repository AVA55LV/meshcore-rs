package ru.ommesh.otg;

import java.net.InetAddress;

public final class CompanionAnnouncementTest {
    private static void must(boolean condition,String detail){
        if(!condition)throw new AssertionError(detail);
    }
    public static void main(String[] args)throws Exception{
        CompanionAnnouncement v4=CompanionAnnouncement.from("MeshCore lab", "_meshcore._tcp.",InetAddress.getByName("192.168.4.17"), 5421);
        must(v4!=null&&v4.endpoint.equals("192.168.4.17:5421"),"keep advertised, nonstandard port");
        must(v4.label().equals("MeshCore lab\n192.168.4.17:5421"),"show name and numeric address");
        CompanionAnnouncement v6=CompanionAnnouncement.from("Dual\u202E\nstack","_MeshCore._TCP",
            InetAddress.getByName("fd00::17"),1024);
        must(v6!=null&&v6.name.equals("Dualstack")&&v6.endpoint.endsWith("]:1024"),"safe text and bracketed address");
        must(CompanionAnnouncement.from("other", "_http._tcp.",InetAddress.getByName("192.168.1.1"),5000)==null,
            "known port cannot substitute an advertisement");
        for(String invalid:new String[]{"127.0.0.1","0.0.0.0","224.0.0.251","fe80::17"})
            must(CompanionAnnouncement.from("wrong",CompanionAnnouncement.TYPE,InetAddress.getByName(invalid), 5000)==null,
                 "unusable advertised address "+invalid);
        must(CompanionAnnouncement.from("bad port",CompanionAnnouncement.TYPE,InetAddress.getByName("192.168.1.1"),0)==null,
             "missing advertised port is not guessed");
        System.out.println("DNS-SD advertisement filtering, numeric addressing and advertised port passed");
    }
}
