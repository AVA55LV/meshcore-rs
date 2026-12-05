package ru.ommesh.otg;

public final class AppVersionTest {
    public static void main(String[] args)throws Exception{
        String list="[{tag_name:'ota-app-v99.0.0',draft:true,prerelease:false},"+
            "{tag_name:'ota-app-v98.0.0',draft:false,prerelease:true},"+
            "{tag_name:'ota-app-v97.0.0-rc.1',draft:false,prerelease:false},"+
            "{tag_name:'v99.0.0',draft:false,prerelease:false},"+
            "{tag_name:'ota-app-v1.9.9',draft:false,prerelease:false},"+
            "{tag_name:'ota-app-v1.10.0',draft:false,prerelease:false}]";
        AppVersion.Result result=AppVersion.parse(list,"1.9.9");
        if(result.relation!=1||!result.published.equals("1.10.0")||
                !result.url().equals(AppVersion.REPO+"/tag/ota-app-v1.10.0"))
            throw new AssertionError("Only newest public stable ota-app tag is eligible.");
        if(AppVersion.parse(list,"1.10.0").relation!=0||AppVersion.parse(list,"1.11.0").relation!=-1)
            throw new AssertionError("Incorrect version relation.");
        System.out.println("AppVersionTest passed");
    }
}
