package ru.ommesh.otg;

import android.content.ContentResolver;
import android.content.ContentUris;
import android.content.ContentValues;
import android.content.Context;
import android.content.Intent;
import android.database.Cursor;
import android.media.MediaScannerConnection;
import android.net.Uri;
import android.os.Build;
import android.os.Environment;
import android.provider.DocumentsContract;
import android.provider.MediaStore;
import android.system.ErrnoException;
import android.system.Os;
import android.system.OsConstants;
import java.io.*;
import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.List;

/** User-visible copies. Public storage is never used as trusted catalog metadata. */
final class PublicFirmwareDownloads {
    static final String MIME="application/octet-stream";
    private static final String ROOT="ota-app/Firmware";
    private static final String EXTERNAL_DOCUMENTS="com.android.externalstorage.documents";

    static String sourcePath(FirmwareReleases.Source source){
        return Environment.DIRECTORY_DOWNLOADS+"/"+ROOT+"/"+FirmwareLibrary.sourceFolder(new File(""),source).getName();
    }

    static String releasePath(FirmwareLibrary.Entry entry){
        String tag=FirmwareReleases.RELEASE_TAG.matcher(entry.tag).matches()?"release-"+entry.tag:"previous-downloads";
        return sourcePath(entry.source)+"/"+tag+"/";
    }

    static synchronized void copy(Context app,FirmwareLibrary.Entry entry,File privateDirectory)throws Exception{
        if(!FirmwareReleases.FILENAME.matcher(entry.file.getName()).matches())
            throw new IOException("Недопустимое имя файла прошивки.");
        if(!OperationLog.canSave(app))
            throw new IOException("Нет разрешения на запись в системные «Загрузки».");
        if(Build.VERSION.SDK_INT>=29)copyMediaStore(app.getContentResolver(),entry,privateDirectory);
        else copyLegacy(app,entry,privateDirectory);
    }

    private static void copyMediaStore(ContentResolver resolver,FirmwareLibrary.Entry entry,File privateDirectory)throws Exception{
        String path=releasePath(entry);
        String name=entry.file.getName();
        String alternate=conflictName(name,entry.digest);
        Uri collection=MediaStore.Downloads.getContentUri(MediaStore.VOLUME_EXTERNAL_PRIMARY);
        boolean occupied=false,alternateOccupied=false;
        List<Uri> candidates=new ArrayList<>();
        String[] columns={MediaStore.Downloads._ID,MediaStore.Downloads.DISPLAY_NAME};
        String query=MediaStore.Downloads.RELATIVE_PATH+"=? AND "+MediaStore.Downloads.IS_PENDING+"=0";
        try(Cursor cursor=resolver.query(collection,columns,query,new String[]{path},null)){
            if(cursor==null)throw new IOException("Не удалось прочитать системные «Загрузки».");
            while(cursor.moveToNext()){
                String found=cursor.getString(1);
                occupied|=name.equals(found);
                alternateOccupied|=alternate.equals(found);
                // MediaStore can assign "name (1).ext" when a row owned by another app
                // already occupies the preferred name, but isn't visible to our query.
                if(isCollisionName(name,found)||isCollisionName(alternate,found))
                    candidates.add(ContentUris.withAppendedId(collection,cursor.getLong(0)));
            }
        }
        for(Uri uri:candidates){
            try(InputStream input=resolver.openInputStream(uri)){
                if(matches(input,entry))return; // People can edit/delete public files; size alone isn't enough.
            }catch(FileNotFoundException ignored){/* Deleted between query and read. */}
        }
        if(occupied&&alternateOccupied)
            throw new IOException("Оба имени прошивки уже заняты изменёнными файлами в «Загрузках».");
        File checked=FirmwareLibrary.verify(entry,privateDirectory);
        ContentValues info=new ContentValues();
        info.put(MediaStore.Downloads.DISPLAY_NAME,occupied?alternate:name);
        info.put(MediaStore.Downloads.MIME_TYPE,MIME);
        info.put(MediaStore.Downloads.RELATIVE_PATH,path);
        info.put(MediaStore.Downloads.IS_PENDING,1);
        Uri uri=resolver.insert(collection,info);
        if(uri==null)throw new IOException("Не удалось сохранить прошивку в «Загрузки».");
        try{
            try(InputStream input=new FileInputStream(checked);OutputStream output=resolver.openOutputStream(uri,"w")){
                if(output==null)throw new IOException("Не удалось открыть новый файл прошивки в «Загрузках».");
                transfer(input,output,entry);
            }
            ContentValues ready=new ContentValues();
            ready.put(MediaStore.Downloads.IS_PENDING,0);
            if(resolver.update(uri,ready,null,null)!=1)throw new IOException("Системные «Загрузки» не приняли файл.");
        }catch(Exception error){
            try{resolver.delete(uri,null,null);}catch(RuntimeException cleanup){error.addSuppressed(cleanup);}
            throw error;
        }
    }

    private static void copyLegacy(Context context,FirmwareLibrary.Entry entry,File privateDirectory)throws Exception{
        String path=releasePath(entry);
        File root=Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS).getCanonicalFile();
        File folder=new File(root,path.substring(path.indexOf('/')+1));
        String canonical=folder.getCanonicalPath();
        if(!canonical.equals(folder.getAbsolutePath())||
            !canonical.startsWith(root.getPath()+File.separator))
            throw new IOException("Папка загрузок перенаправлена; копирование отменено.");
        if(!folder.isDirectory()&&!folder.mkdirs()&&!folder.isDirectory())
            throw new IOException("Не удалось создать папку прошивок в «Загрузках».");
        File destination=new File(folder,entry.file.getName());
        if(destination.exists()){
            if(matches(destination,entry))return;
            destination=new File(folder,conflictName(entry.file.getName(),entry.digest));
            if(destination.exists()){
                if(matches(destination,entry))return;
                throw new IOException("В «Загрузках» уже есть другой файл с таким именем.");
            }
        }
        File checked=FirmwareLibrary.verify(entry,privateDirectory);
        boolean created=false;
        try(InputStream input=new FileInputStream(checked)){
            // O_EXCL does not replace a file even if another application creates it now.
            FileDescriptor fd=Os.open(destination.getPath(),OsConstants.O_CREAT|OsConstants.O_EXCL|OsConstants.O_WRONLY,0666);
            created=true;
            try(FileOutputStream output=new FileOutputStream(fd)){
                transfer(input,output,entry);
                output.getFD().sync();
            }finally{
                if(fd.valid())Os.close(fd);
            }
        }catch(IOException|ErrnoException error){
            if(created)destination.delete();
            throw error;
        }
        MediaScannerConnection.scanFile(context,new String[]{destination.getPath()},new String[]{MIME},null);
    }

    private static boolean matches(File file,FirmwareLibrary.Entry entry)throws Exception{
        if(!file.isFile()||file.length()!=entry.size||!file.getCanonicalFile().equals(file.getAbsoluteFile()))return false;
        try(InputStream input=new FileInputStream(file)){return matches(input,entry);}
    }

    private static boolean matches(InputStream input,FirmwareLibrary.Entry entry)throws Exception{
        if(input==null) return false;
        MessageDigest sha=MessageDigest.getInstance("SHA-256");
        byte[] buffer=new byte[16384];
        int total=0,n;
        while((n=input.read(buffer))!=-1){
            total+=n;
            if(total>entry.size)return false;
            sha.update(buffer,0,n);
        }
        return total==entry.size&&entry.digest.equals("sha256:"+FirmwareReleases.hex(sha.digest()));
    }

    private static void transfer(InputStream input,OutputStream output,FirmwareLibrary.Entry entry)throws IOException{
        MessageDigest sha;
        try{sha=MessageDigest.getInstance("SHA-256");}
        catch(java.security.NoSuchAlgorithmException impossible){throw new IOException(impossible);}
        int total=0,n;
        byte[] buffer=new byte[16384];
        while((n=input.read(buffer))!=-1){
            total+=n;
            if(total>entry.size)throw new IOException("Файл прошивки изменился при копировании.");
            sha.update(buffer,0,n);
            output.write(buffer,0,n);
        }
        if(total!=entry.size||!entry.digest.equals("sha256:"+FirmwareReleases.hex(sha.digest())))
            throw new IOException("Файл изменился или скопирован не полностью.");
    }

    static boolean isCollisionName(String name,String found){
        if(name.equals(found))return true;
        if(found==null)return false;
        int dot=name.lastIndexOf('.');
        if(dot<0)dot=name.length();
        String prefix=name.substring(0,dot)+" (";
        String suffix=")"+name.substring(dot);
        return found.startsWith(prefix)&&found.endsWith(suffix)&&found.length()>prefix.length()+suffix.length()&&
            found.substring(prefix.length(),found.length()-suffix.length()).matches("[0-9]{1,6}");
    }

    static String conflictName(String name,String digest){
        int dot=name.lastIndexOf('.');
        if(dot<0)dot=name.length();
        String extension=name.substring(dot);
        return name.substring(0,Math.min(dot,255-17-extension.length()))+"-"+digest.substring(7,23)+extension;
    }

    static Intent folderIntent(FirmwareReleases.Source source){
        Uri folder=DocumentsContract.buildDocumentUri(EXTERNAL_DOCUMENTS,"primary:"+sourcePath(source));
        return new Intent(Intent.ACTION_VIEW).setDataAndType(folder,DocumentsContract.Document.MIME_TYPE_DIR)
            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
    }

    static Intent browseIntent(FirmwareReleases.Source source){
        Intent intent=new Intent(Intent.ACTION_OPEN_DOCUMENT).setType("*/*").addCategory(Intent.CATEGORY_OPENABLE);
        if(Build.VERSION.SDK_INT>=26)intent.putExtra(DocumentsContract.EXTRA_INITIAL_URI,
            DocumentsContract.buildDocumentUri(EXTERNAL_DOCUMENTS,"primary:"+sourcePath(source)));
        return intent;
    }
}
