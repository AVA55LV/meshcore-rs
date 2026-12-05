package ru.ommesh.otg;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Locale;

final class UsbConsoleCommands {
    static final String[] ROLES = {"Все роли", "Репитер", "Компаньон"};
    // CONSOLE_CATALOG_BEGIN
static final String DATA =
        "both\tread\tver\tver\tВерсия и номер сборки.\n" +
        "both\tread\tmcrs\tmcrs\tИдентификатор сборки MeshCore RS.\n" +
        "both\tread\tboard\tboard\tМодель платы по данным прошивки.\n" +
        "both\tread\tget name\tget name\tИмя ноды.\n" +
        "both\tread\tget radio\tget radio\tЧастота, полоса, SF и CR.\n" +
        "both\tread\tget freq\tget freq\tЧастота LoRa.\n" +
        "both\tread\tget tx\tget tx\tНастроенная мощность передачи.\n" +
        "both\tread\tget af\tget af\tПараметр airtime factor.\n" +
        "both\tread\tget dutycycle\tget dutycycle\tНастройка ограничения эфирного времени.\n" +
        "both\tread\tget rxdelay\tget rxdelay\tНастройка задержки приёма.\n" +
        "both\tread\tget cad\tget cad\tНастройка проверки занятости канала.\n" +
        "both\tread\tget radio.rxgain\tget radio.rxgain\tНастройка усиления приёмника.\n" +
        "both\tread\tfw\tfw\tСостояние и возможности обновления.\n" +
        "both\tread\tget fw.root\tget fw.root\tОтпечатки доверенных ключей обновления.\n" +
        "both\tread\tget fw.owner\tget fw.owner\tОтпечатки ключей владельца.\n" +
        "both\tread\tget fw.auto\tget fw.auto\tРежим автоматического обновления.\n" +
        "both\tread\tget fw.channel\tget fw.channel\tВыбранный канал обновлений.\n" +
        "both\tread\tget fw.source\tget fw.source\tВыбранный источник обновлений.\n" +
        "both\tread\tget wifi.status\tget wifi.status\tСостояние Wi-Fi на плате с Wi-Fi.\n" +
        "rep\tread\tneighbors\tneighbors\tСписок известных соседей репитера.\n" +
        "rep\tread\tclock\tclock\tТекущее время репитера.\n" +
        "rep\tread\tstats-radio\tstats-radio\tРадиостатистика в USB-консоли репитера.\n" +
        "rep\tread\tstats-packets\tstats-packets\tСтатистика пакетов в USB-консоли.\n" +
        "rep\tread\tstats-core\tstats-core\tСчётчики ядра сети в USB-консоли.\n" +
        "rep\tread\tpower\tpower\tПоказания питания, если доступны.\n" +
        "rep\tread\tsensor list\tsensor list\tСписок датчиков.\n" +
        "rep\tread\tpowersaving stats\tpowersaving stats\tПоследняя статистика энергосбережения.\n" +
        "comp\tread\tget time.status\tget time.status\tСостояние синхронизации времени.\n" +
        "comp\tread\tget time.sync\tget time.sync\tНастройка синхронизации времени.\n" +
        "comp\tread\tget tz.offset\tget tz.offset\tСмещение локального времени.\n" +
        "comp\tread\tget wifi.ip\tget wifi.ip\tIP-адрес на плате с Wi-Fi.\n" +
        "comp\tread\tget screen\tget screen\tРежим экрана, если он есть.\n" +
        "comp\tread\tget led\tget led\tСостояние светодиода, если он есть.\n" +
        "comp\tread\tget rtpath\tget rtpath\tНастройка прямых путей.\n" +
        "both\taction\ttime sync\ttime sync\tЗапрашивает синхронизацию часов.\n" +
        "both\taction\tfw check\tfw check\tЗапрашивает проверку обновлений по сети.\n" +
        "both\taction\tfw update\tfw update\tЗапрашивает получение доступного обновления.\n" +
        "both\taction\tfw install\tfw install\tУстанавливает подготовленное обновление, если поддерживается.\n" +
        "both\taction\tfw rollback\tfw rollback\tОткатывает прошивку, если плата и сборка это поддерживают.\n" +
        "both\taction\tset name\tset name <имя>\tИзменяет имя ноды.\n" +
        "both\taction\tset radio\tset radio <МГц>,<кГц>,<SF>,<CR>\tМеняет настройки LoRa; нода может потерять связь с сетью.\n" +
        "both\taction\treboot\treboot\tПерезагружает плату.\n" +
        "rep\taction\tfw wifi\tfw wifi\tОткрывает страницу обновления и выдаёт одноразовый код на платах с веб-OTA.\n" +
        "rep\taction\tfw ble\tfw ble\tОткрывает окно Bluetooth OTA на поддерживаемой плате.\n" +
        "rep\taction\tadvert\tadvert\tОтправляет объявление в сеть.\n" +
        "rep\taction\tadvert.zerohop\tadvert.zerohop\tОтправляет объявление только соседям в пределах одного перехода.\n" +
        "rep\taction\tdiscover.neighbors\tdiscover.neighbors\tОтправляет сетевой запрос обнаружения соседей.\n" +
        "rep\taction\tclear stats\tclear stats\tСбрасывает счётчики статистики.\n" +
        "comp\taction\tset time.sync\tset time.sync <режим>\tМеняет режим синхронизации часов.\n";
    // CONSOLE_CATALOG_END

    static final class Entry {
        final String role, kind, command, syntax, description;
        Entry(String source) {
            String[] parts = source.split("\t", 5);
            role = parts[0]; kind = parts[1]; command = parts[2];
            syntax = parts[3]; description = parts[4];
        }
        boolean applies(int selected) {
            return selected == 0 || role.equals("both") || role.equals(selected == 1 ? "rep" : "comp");
        }
        String label() {
            return syntax + "  [" + (role.equals("both") ? "Обе роли" : role.equals("rep") ? "Репитер" : "Компаньон")
                   + (kind.equals("action") ? " · Действие" : "") + "]";
        }
        String insertion() { return command + (syntax.equals(command) ? "" : " "); }
    }

    static final List<Entry> ENTRIES;
    static {
        List<Entry> entries = new ArrayList<>();
        for (String line : DATA.split("\n")) entries.add(new Entry(line));
        ENTRIES = Collections.unmodifiableList(entries);
    }

    static List<Entry> hints(String text, int role) {
        List<Entry> entries = new ArrayList<>();
        String prefix = text.trim().toLowerCase(Locale.ROOT).replaceAll("\\s+", " ");
        if (prefix.isEmpty() || prefix.length() > 80) return entries;
        if (Character.isWhitespace(text.charAt(text.length() - 1))) prefix += " ";
        for (Entry entry : ENTRIES)
            if (entry.applies(role) && entry.command.startsWith(prefix) && entries.size() < 8) entries.add(entry);
        if (entries.size() == 1 && entries.get(0).command.equals(prefix)) entries.clear();
        return entries;
    }

    static String parseBoardReply(String reply) {
        String[] models = {"Heltec V4", "Heltec V4 OLED", "Heltec V4.3 OLED", "Heltec V3",
            "Heltec Wireless Paper", "LilyGO T3-S3", "LilyGo T3-S3", "Seeed XIAO ESP32-C6", "XIAO ESP32-C6"};
        for (String line : reply.split("[\\r\\n]+")) {
            String text = line.trim();
            if (!text.startsWith("-> ")) continue;
            String name = text.substring(3).trim();
            for (String known : models) if (known.equals(name)) return name;
        }
        return null;
    }

    static String help(int role) {
        StringBuilder text = new StringBuilder();
        for (Entry entry : ENTRIES)
            if (entry.applies(role)) text.append(entry.label()).append('\n').append(entry.description).append("\n\n");
        return text.toString().trim();
    }
}
