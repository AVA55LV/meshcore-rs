package ru.ommesh.otg;

import android.app.AlertDialog;
import android.content.Context;
import android.hardware.usb.UsbDevice;
import android.hardware.usb.UsbDeviceConnection;
import android.hardware.usb.UsbManager;
import android.os.Handler;
import android.text.Editable;
import android.text.InputFilter;
import android.text.TextWatcher;
import android.view.KeyEvent;
import android.view.View;
import android.view.inputmethod.EditorInfo;
import android.widget.*;
import com.hoho.android.usbserial.driver.*;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.CharBuffer;
import java.nio.charset.CodingErrorAction;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.concurrent.ArrayBlockingQueue;

final class UsbTextConsole {
    private static final String[] SPEEDS = {"9600", "19200", "38400", "57600", "115200", "230400", "460800", "921600"};
    private static final String[] END_LABELS = {"CRLF", "LF", "CR"};
    private static final String[] ENDS = {"\r\n", "\n", "\r"};
    private final MainActivity owner;
    private final UsbDevice device;
    private final int portIndex;
    private final TextView state, log;
    private final ScrollView transcript;
    private final EditText command;
    private final Spinner speed, ending, role;
    private final CheckBox dtr;
    private final Button connect, send;
    private final ListPopupWindow popup;
    private final AlertDialog dialog;
    private final Handler ui;
    private Session session;
    private boolean closed, filling;
    private List<UsbConsoleCommands.Entry> hints = new ArrayList<>();
    private boolean permissionPending;

    UsbTextConsole(MainActivity owner, UsbDevice device, int portIndex, Handler ui) {
        this.owner = owner; this.device = device; this.portIndex=portIndex; this.ui = ui;
        LinearLayout body = new LinearLayout(owner);
        body.setOrientation(LinearLayout.VERTICAL);
        body.setPadding(owner.dp(16), owner.dp(10), owner.dp(16), owner.dp(3));
        state = new TextView(owner);
        state.setText("Подготовка USB-порта…");
        body.addView(state);
        LinearLayout settings = row(body);
        speed = spinner(settings, SPEEDS, 4, "Скорость USB");
        ending = spinner(settings, END_LABELS, 0, "Окончание строки");
        dtr = new CheckBox(owner);
        dtr.setText("DTR");
        dtr.setChecked(device.getVendorId() == 0x303a || device.getVendorId() == 0x239a || device.getVendorId() == 0x1915);
        settings.addView(dtr);
        LinearLayout actions = row(body);
        connect = button(actions, "Подключить");
        role = spinner(actions, UsbConsoleCommands.ROLES, 0, "Роль устройства для справки");
        Button guide = button(actions, "Команды…");
        transcript = new ScrollView(owner);
        log = new TextView(owner);
        log.setTypeface(android.graphics.Typeface.MONOSPACE);
        log.setTextIsSelectable(true);
        transcript.addView(log);
        body.addView(transcript, new LinearLayout.LayoutParams(-1, owner.dp(155)));
        LinearLayout input = row(body);
        command = new EditText(owner);
        command.setSingleLine(true);
        command.setHint("Команда, например ver");
        command.setInputType(android.text.InputType.TYPE_CLASS_TEXT | android.text.InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        command.setImeOptions(EditorInfo.IME_ACTION_SEND);
        command.setFilters(new InputFilter[]{new InputFilter.LengthFilter(512)});
        input.addView(command, new LinearLayout.LayoutParams(0, -2, 1));
        send = button(input, "Отправить");
        popup = new ListPopupWindow(owner);
        popup.setAnchorView(command);
        popup.setModal(false);
        popup.setHeight(owner.dp(168));
        popup.setOnItemClickListener((parent, view, index, id) -> fill(index));
        command.addTextChangedListener(new TextWatcher() {
            public void beforeTextChanged(CharSequence s, int start, int count, int after) {}
            public void onTextChanged(CharSequence s, int start, int before, int count) { refreshHints(); }
            public void afterTextChanged(Editable s) {}
        });
        command.setOnFocusChangeListener((view, focus) -> { if (!focus) popup.dismiss(); });
        command.setOnEditorActionListener((view, action, key) -> {
            if (action != EditorInfo.IME_ACTION_SEND && !(key != null && key.getAction() == KeyEvent.ACTION_DOWN
                    && key.getKeyCode() == KeyEvent.KEYCODE_ENTER)) return false;
            if (popup.isShowing()) fill(Math.max(0, popup.getSelectedItemPosition()));
            else transmit();
            return true;
        });
        role.setOnItemSelectedListener(new android.widget.AdapterView.OnItemSelectedListener() {
            public void onItemSelected(AdapterView<?> view, View v, int pos, long id) { refreshHints(); }
            public void onNothingSelected(AdapterView<?> view) {}
        });
        guide.setOnClickListener(v -> {
            popup.dismiss();
            new AlertDialog.Builder(owner).setTitle("Команды MeshCore RS")
                .setMessage("Роль указана у каждой команды. Набор зависит от версии и платы.\n"
                    + "У компаньона текстовый USB-режим есть не во всех сборках.\n\n"
                    + UsbConsoleCommands.help(selectedRole()))
                .setPositiveButton("Закрыть", null).show();
        });
        connect.setOnClickListener(v -> {
            if (session != null) {
                session.stop = true;
                connect.setEnabled(false);
                setOnline(false);
            } else connectPort();
        });
        send.setOnClickListener(v -> transmit());
        Button clear = new Button(owner);
        clear.setText("Очистить вывод");
        clear.setOnClickListener(v -> log.setText(""));
        body.addView(clear);
        dialog = new AlertDialog.Builder(owner).setTitle("USB-консоль").setView(body)
            .setNegativeButton("Закрыть", (d, w) -> {}).create();
        dialog.setOnDismissListener(d -> close());
        setOnline(false);
    }

    void show() { dialog.show(); connectPort(); }

    private void connectPort(){
        if(closed||session!=null||permissionPending)return;
        if(owner.usb.hasPermission(device))granted(true);
        else{
            permissionPending=true;
            connect.setEnabled(false);
            state.setText("Ожидание разрешения на USB…");
            owner.requestConsolePermission(device);
        }
    }
    boolean isFor(UsbDevice target) {
        return device.getDeviceId() == target.getDeviceId() && device.getDeviceName().equals(target.getDeviceName());
    }
    void detach() {
        dialog.dismiss();
        close();
    }
    void granted(boolean granted) {
        permissionPending = false;
        if (closed) return;
        if (!granted) {
            state.setText("Доступ к USB не предоставлен.");
            connect.setEnabled(true);
            return;
        }
        if (session != null) return;
        Session next = new Session(Integer.parseInt((String)speed.getSelectedItem()), dtr.isChecked());
        session = next;
        speed.setEnabled(false); ending.setEnabled(false); dtr.setEnabled(false);
        connect.setEnabled(false);
        state.setText("Подключение…");
        new Thread(next::run, "MeshCore-USB-console").start();
    }

    static String queryBoard(UsbDevice device, UsbSerialPort port) throws IOException {
        int vid=device.getVendorId(),pid=device.getProductId();
        if(!(vid==0x303a&&pid==0x1001||vid==0x10c4&&pid==0xea60||
            vid==0x1a86&&(pid==0x7523||pid==0x55d4)||vid==0x0403&&pid==0x6001))return null;
        ByteBuffer reply=ByteBuffer.allocate(4096);
        byte[] chunk=new byte[128];
        // No blank line before the query; a blank line commits some device CLI modes.
        byte[] query={'b','o','a','r','d','\r'};
        port.write(query,250);
        long retry=System.nanoTime()+400000000L,end=retry+480000000L;
        boolean repeated=false;
        while(System.nanoTime()<end&&reply.remaining()>=chunk.length&&!Thread.currentThread().isInterrupted()){
            int n=port.read(chunk,75);
            if(n>0){
                reply.put(chunk,0,n);
                if(chunk[n-1]=='\r'||chunk[n-1]=='\n'){
                    String name=UsbConsoleCommands.parseBoardReply(new String(reply.array(),0,reply.position(),StandardCharsets.US_ASCII));
                    if(name!=null)return name;
                }
            }
            if(!repeated&&System.nanoTime()>=retry){port.write(query,250);repeated=true;}
        }
        return null;
    }

    private int selectedRole() { return Math.max(0, role.getSelectedItemPosition()); }
    private void refreshHints() {
        hints = filling || !command.isEnabled() ? new ArrayList<>()
             : UsbConsoleCommands.hints(command.getText().toString(), selectedRole());
        if (hints.isEmpty() || !command.hasFocus() || !command.isShown()) { popup.dismiss(); return; }
        List<String> labels = new ArrayList<>();
        for (UsbConsoleCommands.Entry item : hints) labels.add(item.label());
        popup.setWidth(command.getWidth() + send.getWidth());
        popup.setAdapter(new ArrayAdapter<>(owner, android.R.layout.simple_list_item_1, labels));
        popup.show();
    }

    private void fill(int index) {
        if (index < 0 || index >= hints.size()) return;
        String next = hints.get(index).insertion();
        filling = true;
        try {
            popup.dismiss();
            command.setText(next);
            command.setSelection(next.length());
        } finally { filling = false; }
    }

    private void transmit() {
        Session next = session;
        if (next == null || next.stop || !command.isEnabled()) return;
        String line = command.getText().toString().trim();
        if (line.isEmpty()) return;
        for (int i = 0; i < line.length(); ++i)
            if (Character.isISOControl(line.charAt(i))) {
                state.setText("Введите одну строку без управляющих символов.");
                return;
            }
        if (next.writes.offer((line + ENDS[ending.getSelectedItemPosition()]).getBytes(StandardCharsets.UTF_8))) {
            popup.dismiss();
            command.setText("");
        } else state.setText("Дождитесь отправки предыдущей команды.");
    }

    private void setOnline(boolean online) {
        command.setEnabled(online); send.setEnabled(online);
        if (!online) popup.dismiss();
    }

    private void close() {
        if (closed) return;
        closed = true;
        popup.dismiss();
        if (session != null) session.stop = true;
        else owner.consoleClosed(this, permissionPending);
    }

    private void output(String part) {
        if (closed || part.isEmpty()) return;
        String text = log.getText().toString() + part;
        log.setText(text.substring(Math.max(0, text.length() - 16000)));
        transcript.post(() -> transcript.fullScroll(View.FOCUS_DOWN));
    }

    private static LinearLayout row(LinearLayout parent) {
        LinearLayout row = new LinearLayout(parent.getContext());
        row.setGravity(android.view.Gravity.CENTER_VERTICAL);
        parent.addView(row, new LinearLayout.LayoutParams(-1, -2));
        return row;
    }
    private static Spinner spinner(LinearLayout parent, String[] values, int initial, String description) {
        Context context = parent.getContext();
        Spinner spinner = new Spinner(context);
        ArrayAdapter<String> adapter = new ArrayAdapter<>(context, android.R.layout.simple_spinner_item, Arrays.asList(values));
        adapter.setDropDownViewResource(android.R.layout.simple_spinner_dropdown_item);
        spinner.setAdapter(adapter);
        spinner.setSelection(initial);
        spinner.setContentDescription(description);
        parent.addView(spinner, new LinearLayout.LayoutParams(0, -2, 1));
        return spinner;
    }
    private static Button button(LinearLayout row, String text) {
        Button button = new Button(row.getContext());
        button.setText(text);
        row.addView(button);
        return button;
    }

    private final class Session {
        final ArrayBlockingQueue<byte[]> writes = new ArrayBlockingQueue<>(8);
        final int baud;
        final boolean dtrOn;
        volatile boolean stop;
        Session(int baud, boolean dtrOn) { this.baud = baud; this.dtrOn = dtrOn; }

        void run() {
            UsbDeviceConnection conn = null;
            UsbSerialPort port = null;
            String result = "Порт закрыт.";
            try {
                UsbSerialDriver driver = UsbSerialProber.getDefaultProber().probeDevice(device);
                if (driver == null || portIndex<0 || portIndex>=driver.getPorts().size())
                    throw new IOException("Выбранный USB-порт не найден.");
                conn = owner.usb.openDevice(device);
                if (conn == null) throw new IOException("USB-порт недоступен.");
                port = driver.getPorts().get(portIndex);
                port.open(conn);
                port.setParameters(baud, 8, UsbSerialPort.STOPBITS_1, UsbSerialPort.PARITY_NONE);
                try { port.setRTS(false); } catch (UnsupportedOperationException ignored) {}
                if (dtrOn) port.setDTR(true);
                ui.post(() -> {
                    if (closed || stop || session != this) return;
                    state.setText("Подключено");
                    connect.setText("Отключить");
                    connect.setEnabled(true);
                    setOnline(true);
                });
                byte[] incoming = new byte[2048];
                ByteBuffer buffer = ByteBuffer.allocate(incoming.length + 4);
                CharBuffer chars = CharBuffer.allocate(buffer.capacity());
                java.nio.charset.CharsetDecoder decoder = StandardCharsets.UTF_8.newDecoder()
                    .onMalformedInput(CodingErrorAction.REPLACE).onUnmappableCharacter(CodingErrorAction.REPLACE);
                while (!stop) {
                    byte[] line = writes.poll();
                    if (line != null && !stop) port.write(line, 500);
                    if (stop) break;
                    int count = port.read(incoming, 80);
                    if (count > 0) {
                        buffer.put(incoming, 0, count).flip();
                        decoder.decode(buffer, chars, false);
                        buffer.compact();
                        chars.flip();
                        String chunk = chars.toString().replaceAll("[\\x00-\\x08\\x0B\\x0C\\x0E-\\x1F\\x7F]", "");
                        chars.clear();
                        // Limit queued UI work under sustained serial output.
                        queueOutput(chunk);
                    }
                }
            } catch (IOException | RuntimeException e) {
                if (!stop) result = "USB-порт занят, отключён или недоступен.";
            } finally {
                if (port != null) {
                    try { port.setDTR(false); } catch (IOException | RuntimeException ignored) {}
                    try { port.close(); } catch (IOException | RuntimeException ignored) {}
                }
                if (conn != null) conn.close();
                String message = result;
                ui.post(() -> {
                    if (session != this) return;
                    session = null;
                    if (closed) { owner.consoleClosed(UsbTextConsole.this, false); return; }
                    speed.setEnabled(true); ending.setEnabled(true); dtr.setEnabled(true);
                    connect.setText("Подключить"); connect.setEnabled(true);
                    setOnline(false);
                    command.setText("");
                    state.setText(message);
                });
            }
        }

        final StringBuilder buffered = new StringBuilder();
        boolean draining;
        private void queueOutput(String chunk) {
            synchronized (buffered) {
                buffered.append(chunk);
                if (buffered.length() > 16000) buffered.delete(0, buffered.length() - 16000);
                if (draining) return;
                draining = true;
            }
            ui.postDelayed(() -> {
                String text;
                synchronized (buffered) {
                    text = buffered.toString();
                    buffered.setLength(0);
                    draining = false;
                }
                if (session == this) output(text);
            }, 45);
        }
    }
}
