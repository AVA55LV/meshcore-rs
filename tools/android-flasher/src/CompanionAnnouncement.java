package ru.ommesh.otg;

import java.net.Inet6Address;
import java.net.InetAddress;

/** A resolved DNS-SD advertisement, not confirmation of the MeshCore protocol. */
final class CompanionAnnouncement {
    static final String TYPE="_meshcore._tcp.";
    final String name,endpoint;

    private CompanionAnnouncement(String name,String endpoint){
        this.name=name;this.endpoint=endpoint;
    }

    static boolean acceptsType(String type){
        return TYPE.equalsIgnoreCase(type)||"_meshcore._tcp".equalsIgnoreCase(type)||
            "_meshcore._tcp.local.".equalsIgnoreCase(type);
    }

    static CompanionAnnouncement from(String rawName,String type,InetAddress address,int port){
        if(!acceptsType(type)||rawName==null||rawName.length()>255||address==null||port<1||port>65535||
            address.isAnyLocalAddress()||address.isLoopbackAddress()||address.isMulticastAddress())return null;
        if(address instanceof Inet6Address&&address.isLinkLocalAddress()&&((Inet6Address)address).getScopeId()==0)
            return null; // No outgoing interface for that link-local address.
        String name=rawName.replaceAll("[\\p{Cc}\\p{Cf}]","").trim();
        if(name.isEmpty())return null;
        String numeric=address.getHostAddress();
        String formatted=address instanceof Inet6Address?"["+numeric+"]":numeric;
        return new CompanionAnnouncement(name,formatted+":"+port);
    }

    String label(){return name+"\n"+endpoint;}
}
