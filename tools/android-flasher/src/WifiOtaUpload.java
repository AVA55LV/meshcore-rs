package ru.ommesh.otg;

import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.security.*;
import java.util.*;
import java.util.regex.*;
import java.util.concurrent.*;

/** The firmware's local HTTP OTA protocol, separate from Companion TCP. */
final class WifiOtaUpload {
    static final int LIMIT = 8 * 1024 * 1024;
    static final String ACCEPTED = "Плата приняла образ и сообщила о перезагрузке. Запуск новой сборки ещё не подтверждён.";
    private static final String UNKNOWN = "Нет подтверждения от платы. Проверьте её версию перед повтором; запись не повторялась.";
    private static final String NOT_READY = "Веб-обновление недоступно. Проверьте локальный адрес и заново выполните fw wifi.";
    private static final String PAGE = "MeshCore repeater:";

    interface Progress { void sent(int count, int total); }
    private static void require(boolean value,String message)throws IOException {
        if(!value)throw new IOException(message);
    }
    static byte[] validate(byte[] file,int board)throws IOException {
        require(WifiOtaPage.supportsBoard(board),"Укажите поддерживаемую модель репитера.");
        require(file.length>=54 && file.length<=LIMIT && file[0]=='M' && file[1]=='C' &&
                file[2]=='F' && file[3]=='W' && file[4]==1,"Выберите полный подписанный файл .mcfw.");
        require((file[5]&255)==board && file[6]==1,
            "Нужен полный образ для выбранной модели и роли «репитер».");
        int versionLength=file[52]&255, signaturesAt=53+versionLength;
        require(versionLength<=31 && signaturesAt<file.length,"Повреждён заголовок .mcfw.");
        int signatures=file[signaturesAt]&255, start=signaturesAt+1+96*signatures;
        int size=(file[12]&255)|((file[13]&255)<<8)|((file[14]&255)<<16)|((file[15]&255)<<24);
        require(signatures>0 && signatures<=8 && size>0 && size==file.length-start,
                "Нужен полный образ .mcfw с подписью, не дельта.");
        try {
            MessageDigest hash=MessageDigest.getInstance("SHA-256");
            hash.update(file,start,size);
            require(MessageDigest.isEqual(Arrays.copyOfRange(file,16,48),hash.digest()),
                    "Контрольная сумма образа .mcfw не совпадает.");
            return hash.digest(file);
        } catch(NoSuchAlgorithmException e){throw new AssertionError(e);}
    }

    static boolean codeValid(String code) { return code.matches("[1-9][0-9]{5}"); }

    static String upload(String rawUrl,String code,byte[] file,int board,Progress progress)throws IOException {
        String address=WifiOtaPage.validated(rawUrl);
        require(address!=null,"Нужен локальный адрес http://…/update из команды fw wifi.");
        return uploadAt(address.substring(7,address.length()-7),80,code,file,board,progress);
    }

    static final String PAGE_AVAILABLE = "Веб-страница репитера доступна. Она не сообщает модель и версию платы; запись не выполнялась.";

    static String checkPage(String rawUrl)throws IOException{
        String address=WifiOtaPage.validated(rawUrl);
        require(address!=null,"Нужен локальный адрес http://…/update из команды fw wifi.");
        return checkPageAt(address.substring(7,address.length()-7),80);
    }

    // Same exact read-only request as upload preflight, without the POST path.
    static String checkPageAt(String host,int port)throws IOException{
        Response check;
        try { check=exchange(host,port,"GET","/update",null,null); }
        catch(IOException error){throw new IOException(NOT_READY);}
        require(check.status==200 && check.body.contains(PAGE) && check.body.contains("/update?code="),NOT_READY);
        return PAGE_AVAILABLE;
    }

    // Package-private endpoint injection for loopback tests. UI only uses validated RFC1918 addresses.
    static String uploadAt(String host,int port,String code,byte[] file,int board,Progress progress)throws IOException {
        validate(file,board);
        require(codeValid(code),"Введите шестизначный код из свежего ответа fw wifi.");
        checkPageAt(host,port);
        Response response;
        try { response=exchange(host,port,"POST","/update?code="+code,file,progress); }
        catch(IOException error){throw new IOException(UNKNOWN);}
        if(response.status==200 && response.body.trim().equals("OK: image verified, rebooting into it"))return ACCEPTED;
        if(response.status==403)throw new IOException("Код не принят. Выполните fw wifi заново и проверьте свежий код.");
        if(response.status==413)throw new IOException("Образ больше слота обновления на плате.");
        if(response.status==400){
            String reason=response.body.trim();
            if(reason.startsWith("unsigned image") || reason.startsWith("release refused:"))
                throw new IOException("Плата отклонила выпуск: проверьте совместимость сборки и доверенный ключ.");
            throw new IOException("Плата отклонила образ. Проверьте формат, целостность и версию файла.");
        }
        throw new IOException(UNKNOWN);
    }

    private static final class Response {
        final int status; final String body;
        Response(int status,String body){this.status=status;this.body=body;}
    }

    private static Response exchange(String host,int port,String method,String path,byte[] file,Progress progress)
        throws IOException {
        // The firmware returns bounded, Content-Length-delimited replies. No redirect, proxy, or retry.
        try(Socket socket=new Socket()){
            Timer timeout=new Timer("Wi-Fi OTA timeout",true);
            timeout.schedule(new TimerTask() {public void run(){try{socket.close();}catch(IOException ignored){}}},110_000L);
            try {
                socket.connect(new InetSocketAddress(host,port),6000);
                socket.setSoTimeout(file==null?8000:100_000);
                OutputStream out=socket.getOutputStream();
                String head=method+" "+path+" HTTP/1.1\r\nHost: "+host+"\r\nConnection: close\r\n";
                if(file!=null)head+="Content-Type: application/octet-stream\r\nContent-Length: "+file.length+"\r\n";
                out.write((head+"\r\n").getBytes(StandardCharsets.US_ASCII));
                out.flush();
                if(file==null)return readResponse(socket.getInputStream());
                FutureTask<Response> response=new FutureTask<>(()->readResponse(socket.getInputStream()));
                Thread reader=new Thread(response,"Wi-Fi OTA reply");
                reader.setDaemon(true);
                reader.start();
                try {
                    for(int i=0;i<file.length&&!response.isDone();){
                        int n=Math.min(8192,file.length-i);
                        out.write(file,i,n);i+=n;
                        if(progress!=null)progress.sent(i,file.length);
                    }
                    out.flush();
                } catch(IOException earlyReply) {
                    // A rejection may arrive before the firmware consumes the body.
                }
                try { return response.get(); }
                catch(InterruptedException error){Thread.currentThread().interrupt();throw new IOException();}
                catch(ExecutionException error){throw new IOException();}
            } finally { timeout.cancel(); }
        }
    }

    private static Response readResponse(InputStream raw)throws IOException {
        InputStream in=new BufferedInputStream(raw);
        Matcher status=Pattern.compile("HTTP/1\\.[01] ([0-9]{3})(?: .*)?").matcher(readLine(in));
        require(status.matches(),"Неверный ответ HTTP.");
        int length=-1;
        for(int headers=0;;headers++){
            require(headers<32,"Неверный ответ HTTP.");
            String line=readLine(in);
            if(line.isEmpty())break;
            if(line.toLowerCase(Locale.ROOT).startsWith("content-length:")){
                String value=line.substring(15).trim();
                require(length==-1 && value.matches("[0-9]{1,5}"),"Неверный размер ответа HTTP.");
                length=Integer.parseInt(value);
            }
            require(!line.toLowerCase(Locale.ROOT).startsWith("transfer-encoding:"),"Неверный ответ HTTP.");
        }
        require(length>=0 && length<=8192,"Неверный размер ответа HTTP.");
        byte[] body=new byte[length];
        new DataInputStream(in).readFully(body);
        return new Response(Integer.parseInt(status.group(1)),new String(body,StandardCharsets.UTF_8));
    }


    private static String readLine(InputStream in)throws IOException {
        ByteArrayOutputStream line=new ByteArrayOutputStream();
        for(int i=0;i<1024;i++){
            int b=in.read();
            if(b<0)break;
            if(b=='\r' && in.read()=='\n')return new String(line.toByteArray(),StandardCharsets.US_ASCII);
            if(b<32 || b>126)break;
            line.write(b);
        }
        throw new IOException("Неверный ответ HTTP.");
    }

    private WifiOtaUpload(){}
}
