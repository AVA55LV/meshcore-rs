package ru.ommesh.otg;

import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.security.*;
import java.util.*;
import java.util.concurrent.*;

public class WifiOtaUploadTest {
    static final String SECRET="654321";
    static final byte[] IMAGE=fixture();
    static byte[] fixture(){
        try{
            byte[] data=new byte[150+32768];
            data[0]='M';data[1]='C';data[2]='F';data[3]='W';data[4]=1;data[5]=1;data[6]=1;
            data[13]=(byte)128;data[53]=1;data[150]=(byte)0xe9;
            byte[] hash=MessageDigest.getInstance("SHA-256").digest(Arrays.copyOfRange(data,150,data.length));
            System.arraycopy(hash,0,data,16,32);
            return data;
        }catch(Exception e){throw new AssertionError(e);}
    }

    static String head(Socket s)throws IOException{
        ByteArrayOutputStream h=new ByteArrayOutputStream();
        int marker=0;
        byte[] end={13,10,13,10};
        while(marker<4){
            int c=s.getInputStream().read();
            if(c<0||h.size()>4096)throw new IOException("invalid request head");
            h.write(c);
            marker=(c==end[marker])?marker+1:(c==13?1:0);
        }
        return new String(h.toByteArray(),StandardCharsets.US_ASCII);
    }

    static void send(Socket s,int status,String message)throws IOException{
        byte[] body=message.getBytes(StandardCharsets.UTF_8);
        s.getOutputStream().write(("HTTP/1.1 "+status+" Fixture\r\nContent-Length: "+body.length+
            "\r\nConnection: close\r\n\r\n").getBytes(StandardCharsets.US_ASCII));
        s.getOutputStream().write(body);
        s.getOutputStream().flush();
    }

    static void scenario(int status,String body,boolean validPage,String expected)throws Exception {
        try(ServerSocket server=new ServerSocket(0,4,InetAddress.getByName("127.0.0.1"))){
            server.setSoTimeout(2000);
            FutureTask<Void> test=new FutureTask<>(()->{
                try(Socket get=server.accept()){
                    String request=head(get);
                    if(!request.startsWith("GET /update HTTP/1.1\r\n")||request.contains(SECRET))
                        throw new AssertionError("invalid GET");
                    send(get,validPage?200:302,"<h2>MeshCore repeater: lab</h2> POST /update?code=");
                }
                if(!validPage){
                    try(Socket unexpected=server.accept()){throw new AssertionError("followed redirect");}
                    catch(SocketTimeoutException expectedTimeout){}
                    return null;
                }
                try(Socket post=server.accept()){
                    String request=head(post);
                    if(!request.startsWith("POST /update?code="+SECRET+" HTTP/1.1\r\n")||
                            !request.contains("Content-Length: "+IMAGE.length+"\r\n")||
                            !request.contains("Content-Type: application/octet-stream\r\n"))
                        throw new AssertionError("unexpected wire format");
                    if(status==403){send(post,status,body);return null;}
                    byte[] image=new byte[IMAGE.length];
                    new DataInputStream(post.getInputStream()).readFully(image);
                    if(!Arrays.equals(image,IMAGE))throw new AssertionError("changed image");
                    if(status!=0)send(post,status,body);
                }
                if(status==0)try(Socket retry=server.accept()){throw new AssertionError("retried POST");}
                catch(SocketTimeoutException expectedTimeout){}
                return null;
            });
            Thread daemon=new Thread(test);
            daemon.setDaemon(true);
            daemon.start();
            try{
                String accepted=WifiOtaUpload.uploadAt("127.0.0.1",server.getLocalPort(),SECRET,IMAGE,1,null);
                if(!expected.equals(WifiOtaUpload.ACCEPTED)||!accepted.equals(expected))
                    throw new AssertionError("unexpected success");
            }catch(IOException e){
                if(expected.equals(WifiOtaUpload.ACCEPTED)||!e.getMessage().contains(expected)||
                        e.getMessage().contains(SECRET))throw new AssertionError(e);
            }
            test.get(8,TimeUnit.SECONDS);
        }
    }

    static void readOnlyCheck(int status, String body, boolean success)throws Exception {
        try(ServerSocket server=new ServerSocket(0,4,InetAddress.getByName("127.0.0.1"))){
            server.setSoTimeout(1200);
            FutureTask<Void> fixture=new FutureTask<>(()->{
                try(Socket get=server.accept()){
                    String request=head(get);
                    if(!request.startsWith("GET /update HTTP/1.1\r\n") ||
                       request.contains("Content-Length")||request.contains(SECRET)||request.contains("?"))
                        throw new AssertionError("Expected one GET without body or code.");
                    send(get,status,body);
                }
                try(Socket unexpected=server.accept()){
                    throw new AssertionError("A check attempted a second request or a POST.");
                }catch(SocketTimeoutException done){}
                return null;
            });
            new Thread(fixture).start();
            try{
                String message=WifiOtaUpload.checkPageAt("127.0.0.1",server.getLocalPort());
                if(!success||!message.equals(WifiOtaUpload.PAGE_AVAILABLE)||message.contains(SECRET))
                    throw new AssertionError(message);
            }catch(IOException expected){
                if(success||!expected.getMessage().contains("недоступно"))throw expected;
            }
            fixture.get(3,TimeUnit.SECONDS);
        }
    }

    public static void main(String[] args)throws Exception{
        readOnlyCheck(200,"<h2>MeshCore repeater: lab</h2> /update?code=",true);
        readOnlyCheck(200,"<h2>wrong page</h2>",false);
        readOnlyCheck(302,"<h2>MeshCore repeater: lab</h2> /update?code=",false);
        try{
            WifiOtaUpload.checkPage("http://127.0.0.1/update");
            throw new AssertionError("Non-LAN request allowed");
        }catch(IOException expected){}
        WifiOtaUpload.validate(IMAGE,1);
        for(int board:new int[]{2,3,6,8}){
            byte[] alternate=IMAGE.clone();
            alternate[5]=(byte)board;
            WifiOtaUpload.validate(alternate,board);
            try { WifiOtaUpload.validate(alternate,1); throw new AssertionError("Accepted another model"); }
            catch(IOException expected){}
        }
        try { WifiOtaUpload.validate(IMAGE,0); throw new AssertionError("Missing model accepted"); }
        catch(IOException expected){}
        for(int pos:new int[]{5,6,16,53,151}){
            byte[] damaged=IMAGE.clone();damaged[pos]^=1;
            try { WifiOtaUpload.validate(damaged,1); throw new AssertionError("accepted corrupt/foreign image"); }
            catch(IOException expected){}
        }
        scenario(200,"OK: image verified, rebooting into it\n",true,WifiOtaUpload.ACCEPTED);
        scenario(403,"wrong or missing code\n",true,"Код не принят");
        scenario(413,"too large\n",true,"больше слота");
        scenario(400,"release refused: fixture",true,"доверенный ключ");
        scenario(0,"",true,"перед повтором");
        scenario(200,"",false,"недоступно");
        System.out.println("Native Wi-Fi OTA: exact bytes, fresh code, refusal, interruption and no redirect");
    }
}
