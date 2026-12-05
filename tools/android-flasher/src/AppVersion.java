package ru.ommesh.otg;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import org.json.JSONArray;
import org.json.JSONObject;

final class AppVersion {
    static final String REPO="https://github.com/AVA55LV/meshcore-rs/releases";
    static final String API="https://api.github.com/repos/AVA55LV/meshcore-rs/releases?per_page=100";
    private static final String TAG="ota-app-v";
    private static final Pattern VERSION=Pattern.compile("(0|[1-9][0-9]{0,5})[.](0|[1-9][0-9]{0,5})[.](0|[1-9][0-9]{0,5})");

    private static int[] version(String value) {
        if(value==null)return null;
        Matcher match=VERSION.matcher(value);
        if(!match.matches())return null;
        return new int[]{Integer.parseInt(match.group(1)),Integer.parseInt(match.group(2)),Integer.parseInt(match.group(3))};
    }

    private static int compare(int[] a,int[] b){
        for(int i=0;i<3;i++)if(a[i]!=b[i])return Integer.compare(a[i],b[i]);
        return 0;
    }

    static Result parse(String json,String installed)throws Exception{
        int[] actual=version(installed);
        if(actual==null)throw new IOException("Не удалось определить версию приложения.");
        JSONArray list=new JSONArray(json);
        int[] newest=null;
        String latest=null;
        for(int i=0;i<list.length();i++){
            JSONObject row=list.optJSONObject(i);
            if(row==null||!Boolean.FALSE.equals(row.opt("draft"))||!Boolean.FALSE.equals(row.opt("prerelease")))continue;
            String tag=row.optString("tag_name","");
            if(!tag.startsWith(TAG))continue;
            String label=tag.substring(TAG.length());
            int[] candidate=version(label);
            if(candidate!=null&&(newest==null||compare(candidate,newest)>0)){
                newest=candidate;
                latest=label;
            }
        }
        if(newest==null)throw new IOException("Опубликованных версий ota-app в ответе GitHub не найдено.");
        return new Result(installed,latest,compare(newest,actual));
    }

    static Result check(String installed)throws Exception{
        return parse(new String(FirmwareReleases.fetch(API,8*1024*1024),StandardCharsets.UTF_8),installed);
    }

    static final class Result{
        final String installed,published;
        final int relation;
        Result(String current,String latest,int cmp){installed=current;published=latest;relation=cmp;}
        String url(){return REPO+"/tag/"+TAG+published;}
        String message(){
            return "Установлено: "+installed+" · Опубликовано: "+published+".\n"+
                (relation>0?"Доступна новая версия.":relation==0?"Установлена последняя опубликованная версия.":
                 "Установленная сборка новее опубликованной.");
        }
    }
}
