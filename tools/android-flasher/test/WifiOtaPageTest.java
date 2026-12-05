package ru.ommesh.otg;

public class WifiOtaPageTest {
    public static void main(String[] args) {
        for(String url:new String[]{"http://192.168.1.37/update", "http://192.168.4.1/update",
            "http://10.2.3.4/update", "http://172.31.255.8/update"}) {
            if(!url.equals(WifiOtaPage.validated(" "+url+" ")) || !WifiOtaPage.looksLikeWeb(url))
                throw new AssertionError(url);
        }
        for(String url:new String[]{"http://8.8.8.8/update", "http://172.32.0.1/update", "http://10.0.0.256/update",
            "http://192.168.01.37/update", "http://192.168.1.37:5000/update", "https://192.168.1.37/update",
            "http://192.168.1.37/update?code=123456", "http://192.168.1.37/update#frag",
            "http://192.168.1.37@elsewhere.test/update", "javascript:alert(1)/update"}) {
            if(WifiOtaPage.validated(url)!=null || !WifiOtaPage.looksLikeWeb(url))throw new AssertionError(url);
        }
        for(String tcp:new String[]{"192.168.1.37", "192.168.1.37:5000", "[fd00::1]:5000", "mesh.local"}) {
            if(WifiOtaPage.validated(tcp)!=null || WifiOtaPage.looksLikeWeb(tcp))throw new AssertionError(tcp);
        }
        String url="http://10.0.2.2/update",tcp="10.0.2.2:5000";
        if(!WifiOtaPage.Mode.AUTO.usesWeb(url)||WifiOtaPage.Mode.AUTO.usesWeb(tcp)||
           WifiOtaPage.Mode.COMPANION.usesWeb(url)||!WifiOtaPage.Mode.REPEATER.usesWeb(tcp))
            throw new AssertionError("Wi-Fi mode selection");
        for(String root:new String[]{"http://10.0.2.2/","http://10.0.2.2"})
            if(!url.equals(WifiOtaPage.validated(root)))throw new AssertionError("Wrong root normalization");
        for(int board:new int[]{1,2,3,6,8})
            if(!WifiOtaPage.supportsBoard(board))throw new AssertionError("Missing supported ESP");
        for(int board:new int[]{0,4,5,7,9,10})
            if(WifiOtaPage.supportsBoard(board))throw new AssertionError("Guessed/unrelated model");
        if(!WifiOtaPage.DEFAULT_AP_PAGE.equals(WifiOtaPage.probeAddress("  ",true))||
            WifiOtaPage.probeAddress("  ",false)!=null||
            WifiOtaPage.probeAddress("http://8.8.8.8/update",true)!=null||
            !url.equals(WifiOtaPage.probeAddress("http://10.0.2.2/",true)))
            throw new AssertionError("Only explicit find action may use the AP default");
        System.out.println("Wi-Fi web URL checks passed");
    }
}
