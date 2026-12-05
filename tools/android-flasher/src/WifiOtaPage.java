package ru.ommesh.otg;

import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Recognize the local IPv4 URL printed by the ESP repeater, never its one-time code. */
final class WifiOtaPage {
    private static final String OCTET = "(0|[1-9][0-9]{0,2})";
    private static final Pattern URL = Pattern.compile("http://" + OCTET + "\\." + OCTET + "\\." +
        OCTET + "\\." + OCTET + "(?:/update|/)?");

    enum Mode {
        AUTO, COMPANION, REPEATER;

        boolean usesWeb(String text){
            return this==REPEATER||this==AUTO&&looksLikeWeb(text);
        }
    }

    static boolean looksLikeWeb(String text) {
        return text.indexOf('/') >= 0 || text.indexOf('\\') >= 0 ||
            text.indexOf('?') >= 0 || text.indexOf('#') >= 0 || text.indexOf('@') >= 0;
    }

    static String validated(String text) {
        String address = text.trim();
        Matcher match = URL.matcher(address);
        if (!match.matches()) return null;
        int a = Integer.parseInt(match.group(1)), b = Integer.parseInt(match.group(2));
        if (a > 255 || b > 255 || Integer.parseInt(match.group(3)) > 255 ||
            Integer.parseInt(match.group(4)) > 255) return null;
        if (!(a == 10 || a == 172 && b >= 16 && b <= 31 || a == 192 && b == 168)) return null;
        return "http://"+match.group(1)+"."+match.group(2)+"."+match.group(3)+"."+match.group(4)+"/update";
    }

    static final String DEFAULT_AP_PAGE="http://192.168.4.1/update";
    static String probeAddress(String text,boolean find){
        return find&&text.trim().isEmpty()?DEFAULT_AP_PAGE:validated(text);
    }

    static final int[] MODEL_IDS={0,1,2,3,6,8};
    static boolean supportsBoard(int board){
        for(int supported:MODEL_IDS)if(supported!=0&&board==supported)return true;
        return false;
    }

    private WifiOtaPage() {}
}
