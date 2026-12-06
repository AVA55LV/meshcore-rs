package ru.ommesh.otg;

import android.app.*;
import android.bluetooth.*;
import android.bluetooth.le.*;
import android.content.pm.PackageManager;
import android.Manifest;
import android.os.*;
import android.content.*;
import android.database.Cursor;
import android.hardware.usb.*;
import android.net.Uri;
import android.provider.OpenableColumns;
import android.provider.DocumentsContract;
import android.provider.MediaStore;
import android.text.Editable;
import android.text.TextUtils;
import android.text.TextWatcher;
import android.view.*;
import android.view.inputmethod.EditorInfo;
import android.widget.*;
import com.hoho.android.usbserial.driver.*;
import java.io.*;
import java.util.*;

public class MainActivity extends Activity {
    static final String PERMISSION="ru.ommesh.otg.USB_PERMISSION";
    static final String BLUETOOTH_UPDATE_MODE="Обновление по Bluetooth";
    static final String NRF52_BOOTLOADER_MODE="Загрузчик nRF52 (UF2)";
    static final int SELECT_FIRMWARE=1, EXPORT_DFU=2, CHECK_UF2_DRIVE=3, INSTALL_UF2=4, CATALOG_UF2=5;
    private static final int ENABLE_BLUETOOTH_FOR_SCAN = 6, EXPORT_OFFLINE_FIRMWARE = 7;
    private static final int ESP_BACKUP_FILE = 8;
    private static final class EspBackupJob {
        final UsbDevice target; final String board; final boolean restore;
        final String backupName;
        Uri uri;
        boolean useDefaultDownloads;
        final String selectiveScope;
        String role;
        File staged;
        EspBackupJob(UsbDevice target,String board,boolean restore,String selectiveScope,String role,String backupName){
            this.target=target;this.board=board;this.restore=restore;
            this.selectiveScope=selectiveScope;this.role=role;this.backupName=backupName;
        }
        synchronized File takeStage(){
            File old=staged;staged=null;return old;
        }
    }
    private EspBackupJob pendingEspBackup;
    private static final int LOG_STORAGE_PERMISSION = 43, FIRMWARE_STORAGE_PERMISSION = 44;
    private Runnable pendingFirmwarePermission;
    private boolean askedForFirmwarePermission;
    UsbManager usb;
    private UsbTextConsole console;
    private Button usbConsoleButton;
    Spinner devices;
    TextView fileName, fileHint, report, previousStatus, status, deviceLabel, deviceDetails, modelLabel;
    JournalPanel journal;
    CheckBox saveLogs;
    Button scan, selectFile, clearFile, info, update, releases, offline;
    final List<UsbSerialDriver> drivers=new ArrayList<>();
    boolean usbDiskPresent;
    Uf2Drive uf2Drive;
    int usbDiskGeneration;
    String checkedEndpoint;
    Ota.Device checkedDevice;
    private String autoCheckedEndpoint;
    private List<String> usbProbeSnapshot=Collections.emptyList();
    private final Map<String,String> usbModelLabels=new HashMap<>();
    private Uri pendingWirelessUpdate;
    private FirmwareLibrary.Entry pendingOfflineExport;
    private PendingVerification pendingVerification;

    private static final class PendingVerification {
        final Uri file;
        final OtaVerification.Expected expected;
        final OtaVerification.Probe probe;
        final String endpoint, serial;

        PendingVerification(Uri file,OtaVerification.Expected expected,OtaVerification.Probe probe,
                            String endpoint,String serial){
            this.file=file;this.expected=expected;this.probe=probe;this.endpoint=endpoint;this.serial=serial;
        }
    }
    private Uri inspectedFile;
    private Ota.Image inspectedImage;
    private String inspectionError = "";
    String lastMessage="";
    private String reportFile = "";
    Uri file;
    UsbDevice pending;
    String requested="info";
    boolean busy, scanning;
    private static final String[] MODE_LABELS={"USB OTG","Wi-Fi",BLUETOOTH_UPDATE_MODE,NRF52_BOOTLOADER_MODE};
    private int activeMode;
    private RadioButton[] modeTiles;
    Spinner dfuModel;
    EditText host;
    private RadioGroup wifiRouteGroup;
    private RadioButton wifiCompanion,wifiRepeater;
    private TextView wifiAddressLabel;
    private WifiOtaPage.Mode wifiRoute=WifiOtaPage.Mode.AUTO;
    private String companionAddress="",repeaterAddress="";
    private String checkedWebEndpoint;
    private CompanionDiscovery wifiDiscovery;
    private AlertDialog wifiDiscoveryProgress;
    private View wifiRepeaterCodeForm;
    private EditText wifiRepeaterCode;
    private Spinner wifiRepeaterModel;
    private TextView firmwareSectionTitle;
    private Uri webInspectedFile;
    private int webInspectedBoard;
    private byte[] webImageDigest;
    private boolean webInspectionPending;
    private String webImageIssue="";

    ProgressBar progress;
    View operationProgress;
    TextView progressStage, progressPercent;
    boolean trackingProgress;
    Button usbRecovery, exportDfu, resetDfu;
    private CheckBox eraseBeforeFlash;
    private Uri eraseFile;
    private String erasePort;
    private Uri inspectedEraseFile;
    private boolean compatibleEraseImage;
    private EspInstall.BinKind inspectedBin;
    private byte[] inspectedBinHash;
    private String inspectedBinIssue="";
    private long eraseInspectionGeneration;

    LegacyPackage pendingExport;
    TextView guide;
    BluetoothLeScanner scanner;
    ScanCallback callback;
    final Handler handler=new Handler(Looper.getMainLooper());
    private final Runnable autoCheck = () -> {
        if (busy || isFinishing() || mode() == 3 || usesUf2Drive() || isWifiWeb()) return;
        String target = endpoint();
        if (target == null || target.equals("tcp:") || target.equals(autoCheckedEndpoint)) return;
        autoCheckedEndpoint = target;
        ask("info");
    };
    final ArrayList<BleTarget> found=new ArrayList<>();
    final DfuBoard[] dfuBoards=DfuBoard.values();
    String dfuAddress;

    private RadioGroup modeGroup;
    private ArrayAdapter<String> bleChoices;
    private List<String> bleLabels=Collections.emptyList();
    private String selectedBleAddress;
    private int bleDiscoveryEpoch;
    private BleDiscovery.Kind selectedBleKind=BleDiscovery.Kind.UNKNOWN;

    static final class BleTarget {
        final BluetoothDevice device;
        final String advertisedName, cachedName;
        final BleDiscovery.Evidence evidence;
        final BleDiscovery.Kind kind;
        final DfuBoard board;

        BleTarget(BluetoothDevice device,String advertisedName,String cachedName,BleDiscovery.Evidence evidence){
            this.device=device;this.advertisedName=advertisedName;this.cachedName=cachedName;this.evidence=evidence;
            kind=evidence.kind();board=kind==BleDiscovery.Kind.DFU?evidence.board:null;
        }

        boolean usable(){return kind==BleDiscovery.Kind.MESHCORE||kind==BleDiscovery.Kind.DFU;}

        String label(Ota.Device checked){
            String name=advertisedName!=null?advertisedName:cachedName;
            if(kind==BleDiscovery.Kind.DFU){
                name=board==null?advertisedName:board.title;
                return (name==null?"Bluetooth":name)+" · загрузчик nRF52\n"+device.getAddress();
            }
            if(kind==BleDiscovery.Kind.AMBIGUOUS)
                return (name==null?"Bluetooth":name)+" · тип не подтверждён\n"+device.getAddress();
            if(checked!=null&&!checked.model.isEmpty())name=checked.model;
            String chip=checked==null?"":BleDiscovery.chip(checked.board);
            return (name==null?"Bluetooth":name)+" · "+(chip.isEmpty()?"MeshCore":chip)+"\n"+device.getAddress();
        }
    }

    int mode(){return activeMode;}

    private void selectMode(int requestedMode){
        if(busy||requestedMode==Math.min(activeMode,2)){syncModeTiles();return;}
        activeMode=requestedMode;
        usbProbeSnapshot=Collections.emptyList();
        clearRepeaterCode();
        stopScan();
        handler.removeCallbacks(autoCheck);
        found.clear();bleDiscoveryEpoch++;
        selectedBleAddress=null;selectedBleKind=BleDiscovery.Kind.UNKNOWN;
        dfuAddress=null;dfuModel.setSelection(0);
        autoCheckedEndpoint=null;
        checkedDevice=null;
        if(requestedMode<2)clearIncompatibleFile();
        resetStatus();
        showFile();
        refresh();
    }

    private void syncModeTiles(){
        modeGroup.check(modeTiles[Math.min(activeMode,2)].getId());
        for(RadioButton tile:modeTiles)tile.setEnabled(!busy);
    }

    final BroadcastReceiver permissionReceiver=new BroadcastReceiver(){
        public void onReceive(Context c,Intent event){
            if(!PERMISSION.equals(event.getAction())||pending==null)return;
            UsbDevice target=pending;
            UsbDevice grantedDevice=event.getParcelableExtra(UsbManager.EXTRA_DEVICE);
            if(grantedDevice!=null&&(grantedDevice.getDeviceId()!=target.getDeviceId()
                ||!grantedDevice.getDeviceName().equals(target.getDeviceName())))return;
            pending=null;
            if("usb-console".equals(requested)){
                if(console!=null&&console.isFor(target)) console.granted(usb.hasPermission(target));
                return;
            }
            if(usb.hasPermission(target))runOperation(target,requested);
            else{line("Доступ к USB не предоставлен.");failProgress();idle();}
        }
    };
    final BroadcastReceiver devicesReceiver=new BroadcastReceiver(){
        public void onReceive(Context c,Intent event){
            UsbDevice changed=event.getParcelableExtra(UsbManager.EXTRA_DEVICE);
            if(changed!=null&&UsbManager.ACTION_USB_DEVICE_DETACHED.equals(event.getAction())&&console!=null&&console.isFor(changed)){
                console.detach();
                return;
            }
            if(isUsbDisk(changed)){
                uf2Drive=null;
                usbDiskGeneration++;
            }
            if(changed!=null&&UsbManager.ACTION_USB_DEVICE_DETACHED.equals(event.getAction())
                &&Objects.equals(checkedEndpoint,"usb:"+changed.getDeviceName())){
                checkedDevice=null;
            }
            if(changed!=null&&UsbManager.ACTION_USB_DEVICE_DETACHED.equals(event.getAction())&&
                pendingEspBackup!=null&&changed.getDeviceName().equals(pendingEspBackup.target.getDeviceName())){
                discardEspBackup();
            }
            if (changed != null && UsbManager.ACTION_USB_DEVICE_DETACHED.equals(event.getAction())
                && Objects.equals(autoCheckedEndpoint, "usb:" + changed.getDeviceName())) autoCheckedEndpoint = null;
            if(!busy&&mode()==0){usbProbeSnapshot=Collections.emptyList();usbModelLabels.clear();refresh();}
            else if(pending!=null&&!usb.getDeviceList().containsKey(pending.getDeviceName())){
                pending=null;line("Устройство отключено.");failProgress();idle();
            }
        }
    };
    @Override public void onCreate(Bundle saved){
        super.onCreate(saved);
        usb=(UsbManager)getSystemService(USB_SERVICE);
        setContentView(getResources().getIdentifier("activity_main","layout",getPackageName()));
        NotoText.apply(findViewById(android.R.id.content));
        bindScreen();
        if(saved!=null){
            int restored=saved.getInt("mode",0);
            if(restored>=0&&restored<MODE_LABELS.length)activeMode=Math.min(restored,2);
            wifiRoute=WifiOtaPage.Mode.values()[Math.max(0,Math.min(WifiOtaPage.Mode.values().length-1,saved.getInt("wifi_route")))];
            companionAddress=saved.getString("companion_address",companionAddress);
            repeaterAddress=saved.getString("repeater_address","");
            int model=saved.getInt("wifi_model_position",0);
            if(model>0&&model<WifiOtaPage.MODEL_IDS.length)wifiRepeaterModel.setSelection(model);
            boolean savedWeb=wifiRoute==WifiOtaPage.Mode.REPEATER||
                wifiRoute==WifiOtaPage.Mode.AUTO&&saved.getBoolean("wifi_was_web");
            host.setText(savedWeb?repeaterAddress:companionAddress);
            String uri=saved.getString("file");
            if(uri!=null)file=Uri.parse(uri);
        }
        showFile();
        if(mode()<2)clearIncompatibleFile();
        IntentFilter hotplug=new IntentFilter(UsbManager.ACTION_USB_DEVICE_ATTACHED);hotplug.addAction(UsbManager.ACTION_USB_DEVICE_DETACHED);
        if(Build.VERSION.SDK_INT>=33){
            registerReceiver(permissionReceiver,new IntentFilter(PERMISSION),Context.RECEIVER_NOT_EXPORTED);
            registerReceiver(devicesReceiver,hotplug,Context.RECEIVER_EXPORTED);
        }else{registerReceiver(permissionReceiver,new IntentFilter(PERMISSION));registerReceiver(devicesReceiver,hotplug);}
        devices.setOnItemSelectedListener(selectionListener());
        dfuModel.setOnItemSelectedListener(selectionListener());
        refresh();
    }

    int dp(int value){return Math.round(getResources().getDisplayMetrics().density*value);}

    <T extends View> T view(String id){
        return findViewById(getResources().getIdentifier(id,"id",getPackageName()));
    }

    ArrayAdapter<String> choices(List<String> labels){
        int row=getResources().getIdentifier("port_item","layout",getPackageName());
        return NotoText.adapter(this,row,labels);
    }

    AdapterView.OnItemSelectedListener selectionListener(){
        return new AdapterView.OnItemSelectedListener(){
            public void onItemSelected(AdapterView<?> v,View item,int position,long id){
                if(v==devices&&mode()>=2)applyBleSelection(devices.getSelectedItemPosition());
                controls();
                if(v==devices&&mode()==0)queueDeviceCheck();
            }
            public void onNothingSelected(AdapterView<?> v){controls();}
        };
    }

    void queueDeviceCheck() {
        handler.removeCallbacks(autoCheck);
        handler.postDelayed(autoCheck, 200);
    }

    void bindScreen(){
        devices=view("devices");dfuModel=view("dfu_model");
        modeGroup=view("mode_group");
        modeTiles=new RadioButton[]{view("mode_usb"),view("mode_tcp"),view("mode_ble")};
        for(int i=0;i<modeTiles.length;i++){
            final int modeIndex=i;
            modeTiles[i].setOnClickListener(v->selectMode(modeIndex));
        }
        List<String> models=new ArrayList<>();
        models.add("Выберите модель");
        for(DfuBoard board:dfuBoards)models.add(board.title);
        dfuModel.setAdapter(choices(models));
        deviceLabel=view("device_label");deviceDetails=view("device_details");
        modelLabel=view("model_label");guide=view("guide");
        fileName=view("file_name");fileHint=view("file_hint");status=view("status");progress=view("progress");
        operationProgress=view("operation_progress");
        progressStage=view("progress_stage");progressPercent=view("progress_percent");
        previousStatus=view("previous_status");
        saveLogs = view("save_journal");
        saveLogs.setOnCheckedChangeListener((button, checked) -> {
            if (checked && !OperationLog.canSave(this)) {
                requestPermissions(new String[]{Manifest.permission.WRITE_EXTERNAL_STORAGE}, LOG_STORAGE_PERMISSION);
            }
        });
        wifiRouteGroup=view("wifi_route_group");
        wifiCompanion=view("wifi_companion");
        wifiRepeater=view("wifi_repeater");
        wifiAddressLabel=view("wifi_address_label");
        wifiRepeaterCodeForm=view("wifi_repeater_code_form");
        wifiRepeaterCode=view("wifi_repeater_code");
        wifiRepeaterModel=view("wifi_repeater_model");
        List<String> webModels=new ArrayList<>();
        webModels.add("Выберите модель репитера");
        for(int id:WifiOtaPage.MODEL_IDS)if(id!=0)webModels.add(FirmwareLibrary.MODELS[id]);
        wifiRepeaterModel.setAdapter(choices(webModels));
        wifiRepeaterModel.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener(){
            public void onItemSelected(AdapterView<?> v,View item,int position,long id){
                clearRepeaterCode();
                controls();
            }
            public void onNothingSelected(AdapterView<?> v){controls();}
        });
        firmwareSectionTitle=view("firmware_section_title");
        wifiRepeaterCode.addTextChangedListener(new TextWatcher(){
            public void beforeTextChanged(CharSequence s,int start,int count,int after){}
            public void onTextChanged(CharSequence s,int start,int before,int count){controls();}
            public void afterTextChanged(Editable text){}
        });
        wifiCompanion.setOnClickListener(v->selectWifiRoute(WifiOtaPage.Mode.COMPANION));
        wifiRepeater.setOnClickListener(v->selectWifiRoute(WifiOtaPage.Mode.REPEATER));
        host=view("host");
        companionAddress=getPreferences(0).getString("host","");
        host.setText(companionAddress);
        host.addTextChangedListener(new TextWatcher(){
            public void beforeTextChanged(CharSequence s,int start,int count,int after){}
            public void onTextChanged(CharSequence s,int start,int before,int count){
                host.setError(null);
                checkedWebEndpoint=null;
                clearRepeaterCode();
                controls();
            }
            public void afterTextChanged(Editable text){}
        });
        host.setOnEditorActionListener((field, action, event) -> {
            if (action == EditorInfo.IME_ACTION_DONE || event != null
                && event.getKeyCode() == KeyEvent.KEYCODE_ENTER && event.getAction() == KeyEvent.ACTION_DOWN) {
                if(isWifiWeb()){ask("info");return true;}
                queueDeviceCheck();
            }
            return false;
        });
        scan=view("scan");
        scan.setOnClickListener(v->{
            if(mode()>=2)scanBle();
            else if(mode()==1){
                if(isWifiWeb())checkWifiOtaPage(true);
                else findWifiCompanion();
            }else{
                refresh();
                if(saveLogs.isChecked())startReport("Поиск USB-устройств…");
                if(usbDiskPresent&&usesUf2Drive())line("Обнаружен USB-диск. Нажмите «Проверить устройство», чтобы прочитать данные загрузчика.");
                else line(drivers.isEmpty()?"USB-устройства не найдены.":"Найдено USB-устройств: "+drivers.size());
                saveJournal();
            }
        });
        view("help").setOnClickListener(v->showHelp());
        selectFile=view("select_file");
        selectFile.setOnClickListener(v->startActivityForResult(FirmwareFormat.picker(mode()),SELECT_FIRMWARE));
        clearFile=view("clear_file");
        clearFile.setOnClickListener(v->{
            file=null;
            showFile();controls();
            line("Выбор файла снят.");
        });
        releases=view("releases");releases.setOnClickListener(v->chooseRelease());
        offline=view("offline");offline.setOnClickListener(v->openLibrary());
        deviceUpdateCard=view("device_update_card");
        deviceUpdateSummary=view("device_update_summary");
        deviceUpdateInstall=view("device_update_install");
        deviceUpdateArchive=view("device_update_archive");
        devicePrepareOffline=view("device_prepare_offline");
        deviceUpdateInstall.setOnClickListener(v->startSuggestedUpdate());
        deviceUpdateArchive.setOnClickListener(v->showCatalogArchive());
        devicePrepareOffline.setOnClickListener(v->prepareDeviceOffline());
        info=view("info");info.setOnClickListener(v->{
            if(canRetryVerification())retryVerification(pendingVerification);
            else if(usesUf2Drive())selectUf2Drive(CHECK_UF2_DRIVE);
            else ask("info");
        });
        eraseBeforeFlash=view("erase_before_flash");
        eraseBeforeFlash.setOnClickListener(v->{
            UsbDevice target=selectedUsbDevice();
            if(eraseBeforeFlash.isChecked()&&canOfferErase(target)){
                erasePort=usbSelectionKey(target);eraseFile=file;
            }else clearEraseChoice();
            controls();
        });
        update=view("update");update.setOnClickListener(v->{
            Ota.Device node=checkedDeviceForSelection();
            if(eraseSelected(selectedUsbDevice()))ask(inspectedBin==EspInstall.BinKind.APP?"reset-app-data":"reset");
            else if(mode()==0&&EspInstall.isDirectName(displayName))ask("flash");
            else if(mode()==0&&node!=null&&node.textOnly)openManualUsb();
            else ask("update");
        });
        usbConsoleButton=view("usb_text_console");
        usbConsoleButton.setOnClickListener(v->openTextConsole());
        usbRecovery=view("usb_recovery");usbRecovery.setOnClickListener(v->openUsbRecovery());
        exportDfu=view("export_dfu");exportDfu.setOnClickListener(v->prepareExport());
        resetDfu=view("reset_dfu");resetDfu.setOnClickListener(v->askDfuReset());
        report=view("journal_report");
        journal=view("journal_panel");
    }

    void showHelp(){
        String[] instructions={"help_usb","help_wifi","help_ble","help_dfu"};
        int selected=mode();
        CharSequence guideText=getText(getResources().getIdentifier(instructions[selected],"string",getPackageName()));
        CharSequence formats=getText(getResources().getIdentifier("help_formats","string",getPackageName()));
        CharSequence journal=getText(getResources().getIdentifier("help_journal","string",getPackageName()));
        CharSequence risk=getText(getResources().getIdentifier("help_risk","string",getPackageName()));
        CharSequence bootloaderHelp=selected==2?
            getText(getResources().getIdentifier("help_dfu","string",getPackageName())):"";
        CharSequence message=selected==2?TextUtils.concat(risk,"\n\n",guideText,"\n\n",bootloaderHelp,
            "\n\n",formats,"\n\n",journal):TextUtils.concat(risk,"\n\n",guideText,"\n\n",formats,"\n\n",journal);
        AlertDialog dialog=new AlertDialog.Builder(this).setTitle(selected>=2?"Bluetooth":MODE_LABELS[selected])
            .setMessage(message).setPositiveButton("Закрыть",null)
            .setNeutralButton("Проверить версию приложения",(window,which)->checkAppVersion()).show();
        NotoText.apply(dialog.getWindow().getDecorView());
        dialog.getButton(AlertDialog.BUTTON_NEUTRAL).setEnabled(!busy);
    }

    private void checkAppVersion(){
        if(busy)return;
        libraryWork("Проверка версии MeshCore OTA…",false,
            ()->AppVersion.check(getPackageManager().getPackageInfo(getPackageName(),0).versionName),
            result->{
                AlertDialog.Builder info=new AlertDialog.Builder(this).setTitle("Версия MeshCore OTA")
                    .setMessage(result.message()).setPositiveButton("Закрыть",null);
                if(result.relation>0)info.setNeutralButton("Открыть GitHub",(dialog,which)->{
                    try{startActivity(new Intent(Intent.ACTION_VIEW,Uri.parse(result.url())));}
                    catch(android.content.ActivityNotFoundException e){noticeFirmware(result.url());}
                });
                info.show();
            });
    }

    private String writeWarning(String details){
        return getString(getResources().getIdentifier("flash_risk","string",getPackageName()))+"\n\n"+details;
    }

    private void renderConnectionMode(){
        int m=mode();
        BleTarget ble=selectedBleTarget();
        guide.setText(m==3?"Откройте BLE OTA на плате. Если модель не определилась, выберите её вручную.":
            m==0?"Подключите плату по USB. Для UF2 переведите её в режим USB-загрузчика.":
            m==1?"Адрес платы (TCP 5000) или ссылка /update из команды fw wifi.":
            ble!=null&&ble.kind==BleDiscovery.Kind.AMBIGUOUS
                ?"Не удалось различить MeshCore и загрузчик. Выберите другой пункт или повторите поиск."
                :"Включите подключение MeshCore или BLE OTA на плате и запустите поиск.");
        deviceLabel.setText(m>=2?"Устройства Bluetooth":"Устройство");
        deviceLabel.setVisibility(m==1?View.GONE:View.VISIBLE);
        modelLabel.setVisibility(m==3?View.VISIBLE:View.GONE);
        dfuModel.setVisibility(m==3?View.VISIBLE:View.GONE);
        wifiRouteGroup.setVisibility(m==1?View.VISIBLE:View.GONE);
        wifiAddressLabel.setVisibility(m==1?View.VISIBLE:View.GONE);
        host.setVisibility(m==1?View.VISIBLE:View.GONE);devices.setVisibility(m==1?View.GONE:View.VISIBLE);
        scan.setVisibility(View.VISIBLE);
        info.setVisibility(m==3?View.GONE:View.VISIBLE);
        scan.setText(m==1?(isWifiWeb()?"Найти страницу":"Найти компаньона"):
            m>=2?"Найти Bluetooth-устройства":"Найти USB-устройства");
    }

    void refresh(){
        renderConnectionMode();
        int m=mode();
        if(m==1){controls();return;}
        if(m>=2){showBle();return;}
        UsbDevice previous=selectedUsbDevice();
        String old=previous==null?"":previous.getDeviceName();
        drivers.clear();drivers.addAll(UsbSerialProber.getDefaultProber().findAllDrivers(usb));
        usbDiskPresent=false;
        for(UsbDevice device:usb.getDeviceList().values()){
            if(isUsbDisk(device)){usbDiskPresent=true;break;}
        }
        List<String> labels=new ArrayList<>();int current=0;
        if(!drivers.isEmpty())labels.add("Выберите USB-устройство");
        for(int k=0;k<drivers.size();k++){UsbDevice dev=drivers.get(k).getDevice();String name=dev.getProductName();
            if(dev.getVendorId()==0x303a&&dev.getProductId()==0x1001)name="USB JTAG/serial debug unit";
            String label=String.format(Locale.ROOT,"%s · %04X:%04X",name==null?"USB Serial":name,dev.getVendorId(),dev.getProductId());
            String confirmed=usbModelLabels.get(dev.getDeviceName());
            if(confirmed!=null)label=confirmed+" · "+label;
            labels.add(drivers.size()>1?label+"\n"+dev.getDeviceName():label);
            if(old.equals(dev.getDeviceName()))current=k+1;
        }
        if(labels.isEmpty())labels.add(usbDiskPresent?"USB-диск подключён":"USB-устройство не найдено");
        devices.setAdapter(choices(labels));devices.setSelection(current);
        controls();
        discoverUsbNodes();
    }

    private static boolean canProbeUsb(UsbDevice device){
        int vid=device.getVendorId(),pid=device.getProductId();
        return !isUsbDisk(device)&&(vid==0x303a&&pid==0x1001||vid==0x10c4&&pid==0xea60||
            vid==0x1a86&&(pid==0x7523||pid==0x55d4)||vid==0x0403&&pid==0x6001||
            vid==0x239a||vid==0x1915);
    }

    private List<String> usbNodesSnapshot(){
        List<String> snapshot=new ArrayList<>();
        for(UsbDevice device:usb.getDeviceList().values())
            if(canProbeUsb(device))snapshot.add(device.getDeviceName()+":"+device.getDeviceId()+":"+usb.hasPermission(device));
        Collections.sort(snapshot);
        return snapshot;
    }

    private void discoverUsbNodes(){
        if(busy||mode()!=0||usesUf2Drive()||selectedUsbDevice()!=null)return;
        List<String> snapshot=usbNodesSnapshot();
        if(snapshot.equals(usbProbeSnapshot))return;
        usbProbeSnapshot=snapshot;
        List<UsbDevice> candidates=new ArrayList<>();
        for(UsbSerialDriver driver:drivers){
            UsbDevice device=driver.getDevice();
            if(!canProbeUsb(device))continue;
            // Do not open a series of system prompts or select a board while
            // another supported board is still waiting for USB permission.
            if(!usb.hasPermission(device))return;
            candidates.add(device);
        }
        if(candidates.isEmpty())return;
        busy=true;controls();status.setText("Поиск USB-нод…");
        new Thread(()->{
            java.util.concurrent.ExecutorService pool=java.util.concurrent.Executors.newFixedThreadPool(Math.min(4,candidates.size()));
            Map<UsbDevice,Ota.Device> found=new LinkedHashMap<>();
            try{
                List<java.util.concurrent.Callable<Ota.Device>> tasks=new ArrayList<>();
                for(UsbDevice node:candidates)tasks.add(()->probeUsbNode(node));
                List<java.util.concurrent.Future<Ota.Device>> answers=pool.invokeAll(tasks,4200,java.util.concurrent.TimeUnit.MILLISECONDS);
                for(int i=0;i<answers.size();i++){
                    try{
                        Ota.Device device=answers.get(i).get();
                        if(device!=null)found.put(candidates.get(i),device);
                    }catch(java.util.concurrent.ExecutionException|java.util.concurrent.CancellationException ignored){}
                }
            }catch(InterruptedException stopped){Thread.currentThread().interrupt();}
            finally{pool.shutdownNow();}
            runOnUiThread(()->{
                if(isDestroyed())return;
                busy=false;
                if(mode()!=0||usesUf2Drive()||!snapshot.equals(usbNodesSnapshot())){refresh();return;}
                usbModelLabels.clear();
                for(Map.Entry<UsbDevice,Ota.Device> answer:found.entrySet())
                    usbModelLabels.put(answer.getKey().getDeviceName(),answer.getValue().model);
                if(!found.isEmpty())refresh();
                if(found.size()==1&&selectedUsbDevice()==null){
                    Map.Entry<UsbDevice,Ota.Device> result=found.entrySet().iterator().next();
                    for(int i=0;i<drivers.size();i++)if(drivers.get(i).getDevice().equals(result.getKey())){
                        checkedEndpoint=autoCheckedEndpoint="usb:"+result.getKey().getDeviceName();
                        checkedDevice=result.getValue();
                        devices.setSelection(i+1);
                        break;
                    }
                    status.setText("USB-нода выбрана автоматически.");
                }else if(found.size()>1)status.setText("Найдено USB-нод: "+found.size()+". Выберите устройство.");
                else status.setText("Нода не ответила. Выберите USB-устройство вручную.");
                controls();
            });
        },"USB-discovery").start();
    }

    private Ota.Device probeUsbNode(UsbDevice target){
        UsbSerialDriver driver=UsbSerialProber.getDefaultProber().probeDevice(target);
        if(driver==null||driver.getPorts().isEmpty())return null;
        UsbDeviceConnection connection=null;
        try{
            connection=usb.openDevice(target);
            if(connection==null)return null;
            try(UsbSerialPort port=driver.getPorts().get(0)){
                port.open(connection);
                port.setParameters(115200,8,UsbSerialPort.STOPBITS_1,UsbSerialPort.PARITY_NONE);
                port.setRTS(false);port.setDTR(target.getVendorId()!=0x10c4);
                Thread.sleep(200);
                Ota session=new Ota(new EspInstall.Wire(){
                    public void dtr(boolean on)throws IOException{port.setDTR(on);}
                    public void rts(boolean on)throws IOException{port.setRTS(on);}
                    public void write(byte[] data)throws IOException{port.write(data,800);}
                    public int read(byte[] data,int timeout)throws IOException{return port.read(data,timeout);}
                },message->{});
                try {
                    Ota.Device device=session.usbInfoWithName(System.nanoTime()+2100000000L);
                    return !device.model.isEmpty()&&!device.version.isEmpty()&&(device.role==1||device.role==2)?device:null;
                }catch(java.net.SocketTimeoutException e){
                    return usbTextModel(target,port);
                }
            }
        }catch(InterruptedException e){Thread.currentThread().interrupt();return null;}
        catch(IOException|RuntimeException e){return null;}
        finally{if(connection!=null)connection.close();}
    }

    private static Ota.Device usbTextModel(UsbDevice target,UsbSerialPort port)throws IOException{
        String name=UsbTextConsole.queryBoard(target,port);
        if(name==null)return null;
        Ota.Device device=new Ota.Device();
        device.model=name;
        device.textOnly=true;
        return device;
    }

    private static String usbSelectionKey(UsbDevice target){
        return target==null?null:target.getDeviceName()+":"+target.getDeviceId();
    }

    private boolean canOfferErase(UsbDevice target){
        return mode()==0&&!usesUf2Drive()&&target!=null&&!isUsbDisk(target)&&file!=null
            &&file.equals(inspectedEraseFile)&&compatibleEraseImage;
    }

    private boolean eraseSelected(UsbDevice target){
        return eraseBeforeFlash.isChecked()&&canOfferErase(target)&&file.equals(eraseFile)
            &&usbSelectionKey(target).equals(erasePort);
    }

    private void clearEraseChoice(){
        erasePort=null;eraseFile=null;
        if(eraseBeforeFlash!=null)eraseBeforeFlash.setChecked(false);
    }

    private void inspectEraseEligibility(){
        final long generation=++eraseInspectionGeneration;
        final Uri candidate=file;
        inspectedEraseFile=candidate;
        compatibleEraseImage=false;
        inspectedBin=null;inspectedBinHash=null;inspectedBinIssue="";
        final String name=displayName;
        final boolean bin=FirmwareFormat.fromName(name)==FirmwareFormat.BIN;
        clearEraseChoice();
        if(candidate==null||(!bin&&FirmwareFormat.fromName(name)!=FirmwareFormat.MCFW))return;
        new Thread(()->{
            boolean supported=false;
            EspInstall.BinKind kind=null;
            byte[] binaryHash=null;
            String error="";
            try{
                if(bin){
                    byte[] data=readFile(candidate,16);
                    kind=EspInstall.inspectBin(name,data);
                    supported=kind==EspInstall.BinKind.MERGED||kind==EspInstall.BinKind.APP;
                    binaryHash=Ota.digest(data);
                }else try(InputStream input=getContentResolver().openInputStream(candidate)){
                    if(input!=null){
                        byte[] header=new byte[7];
                        new DataInputStream(input).readFully(header);
                        EspInstall.factoryDescription(header);
                        supported=true;
                    }
                }
            }catch(Exception fail){error=fail.getMessage()==null?"Этот BIN не проверен.":fail.getMessage();}
            final boolean result=supported;
            final EspInstall.BinKind binResult=kind;
            final byte[] pin=binaryHash;
            final String issue=error;
            runOnUiThread(()->{
                if(!isDestroyed()&&generation==eraseInspectionGeneration&&Objects.equals(candidate,file)){
                    compatibleEraseImage=result;inspectedBin=binResult;inspectedBinHash=pin;inspectedBinIssue=issue;
                    controls();
                }
            });
        },"ESP-erase-image-check").start();
    }

    void controls(){
        int m=mode();
        boolean web=isWifiWeb();
        if(m==1){
            renderWifiRoute(web);
            scan.setText(web?"Найти страницу":"Найти компаньона");
        }
        wifiRepeaterCodeForm.setVisibility(web?View.VISIBLE:View.GONE);
        wifiRepeaterCode.setEnabled(!busy);
        wifiRepeaterModel.setEnabled(!busy);
        boolean webModelReady=web&&WifiOtaPage.supportsBoard(webBoard());
        firmwareSectionTitle.setText(web?"Веб-обновление репитера":"Прошивка");
        inspectRepeaterFile(web);
        boolean dfu=m==3;
        boolean uf2=isUf2();
        boolean usbUf2=m==0&&uf2;
        boolean checkDrive=usesUf2Drive();
        BleTarget target=selectedBleTarget();
        UsbDevice serial=selectedUsbDevice();
        boolean connected=m==1||(m>=2?target!=null&&target.usable():serial!=null&&!isUsbDisk(serial));
        DfuBoard board=null;
        if(dfu){
            String address=target==null?null:target.device.getAddress();
            if(dfuAddress!=null&&!dfuAddress.equals(address))dfuModel.setSelection(0);
            dfuAddress=address;
            DfuBoard detected=target==null?null:target.board;
            if(detected!=null && dfuModel.getSelectedItemPosition()!=detected.ordinal()+1)
                dfuModel.setSelection(detected.ordinal()+1);
            dfuModel.setEnabled(!busy&&detected==null);
            modelLabel.setText(detected==null?"Модель платы":"Модель распознана");
            board=selectedDfuBoard();
        }
        syncModeTiles();
        host.setEnabled(!busy);devices.setEnabled(!busy&&(m==0?!drivers.isEmpty():m>=2&&!found.isEmpty()));
        scan.setEnabled(!busy);selectFile.setEnabled(!busy&&(web?webModelReady:(m<2||connected)));
        clearFile.setEnabled(!busy);
        clearFile.setVisibility(file==null?View.GONE:View.VISIBLE);
        releases.setEnabled(!busy);
        offline.setEnabled(!busy);
        String mismatch=web?webImageIssue:dfu?dfuFirmwareIssue(board):
            usbUf2&&uf2Drive!=null?dfuFirmwareIssue(uf2Drive.info.board):"";
        boolean wireless = m == 1 || m == 2;
        Ota.Device detected = checkedDeviceForSelection();
        String warning = web&&!webModelReady?"Укажите модель репитера вручную.":
            web&&webInspectionPending?"Проверка образа репитера…":"";
        if (wireless && !web && file != null) {
            mismatch = inspectionError;
            if (inspectedImage != null && detected != null) {
                mismatch = inspectedImage.sizeIssue(detected);
                warning = inspectedImage.sizeWarning(detected);
            } else if (inspectedImage == null && mismatch.isEmpty()) warning = "Проверка размера файла…";
        }
        boolean loaderImage = m == 0 && EspInstall.isDirectName(displayName);
        boolean eraseEligible=canOfferErase(serial);
        if(!eraseSelected(serial))clearEraseChoice();
        boolean erase=eraseSelected(serial);
        eraseBeforeFlash.setVisibility(m==0&&!checkDrive?View.VISIBLE:View.GONE);
        eraseBeforeFlash.setEnabled(!busy&&eraseEligible);
        boolean appReset=inspectedBin==EspInstall.BinKind.APP;
        eraseBeforeFlash.setText(appReset?"Сбросить настройки и ключ":"Очистить память перед прошивкой");
        if (loaderImage && mismatch.isEmpty()){
            mismatch=inspectedBinIssue;
            warning=inspectedBin==null?"Проверка содержимого BIN…":
                inspectedBin==EspInstall.BinKind.MERGED?"Переход с MeshCore-RS? Сделайте резервную копию и прошейте полный BIN с очисткой.":
                inspectedBin==EspInstall.BinKind.SMARTUI_APP?"SmartUI для Heltec V4.3 OLED · только приложение. Для смены прошивки с очисткой нужен полный BIN.":
                "BIN приложения ESP. Полное стирание недоступно. Сброс данных возможен на известной разметке.";
        }
        fileHint.setText(mismatch.isEmpty() ? warning : mismatch);
        fileHint.setTextColor(getColor(getResources().getIdentifier(mismatch.isEmpty()?"muted":"danger","color",getPackageName())));
        fileHint.setVisibility(mismatch.isEmpty() && warning.isEmpty() ? View.GONE : View.VISIBLE);
        boolean ready=!busy&&connected&&file!=null&&FirmwareFormat.allowed(displayName,m);
        boolean retryVerification=canRetryVerification();
        info.setVisibility(dfu?View.GONE:View.VISIBLE);
        boolean askBlePin=m==2&&target!=null&&BleDiscovery.repeaterOtaWindow(target.kind,target.advertisedName)
            &&target.device.getBondState()!=BluetoothDevice.BOND_BONDED;
        info.setText(web?"Проверить веб-страницу":retryVerification?"Проверить снова":
            askBlePin?"Ввести PIN Bluetooth":"Проверить устройство");
        info.setEnabled(!busy&&(retryVerification||connected||checkDrive));
        update.setText(web?"Прошить репитер по Wi-Fi":dfu?"Установить UF2 по Bluetooth":usbUf2?"Установить UF2 по USB":
            erase?(appReset?"Прошить со сбросом данных":"Очистить и прошить"):
            m==0?"Прошить":"Обновить прошивку");
        update.setEnabled(web ? readyForWebUpdate() : usbUf2 ? !busy && file!=null && mismatch.isEmpty() : ready && mismatch.isEmpty()
            && (!loaderImage || inspectedBin!=null) && (!dfu || board != null) && (!wireless || inspectedImage != null));
        usbConsoleButton.setVisibility(m==0&&!checkDrive?View.VISIBLE:View.GONE);
        usbConsoleButton.setEnabled(!busy&&!drivers.isEmpty());
        usbRecovery.setVisibility(m==0&&!checkDrive?View.VISIBLE:View.GONE);
        usbRecovery.setEnabled(!busy);
        exportDfu.setVisibility(dfu||usbUf2?View.VISIBLE:View.GONE);
        exportDfu.setEnabled(!busy&&uf2&&file!=null);
        resetDfu.setVisibility(dfu?View.VISIBLE:View.GONE);
        resetDfu.setEnabled(dfu&&target!=null&&LegacyDfu.canReset(target.kind,busy));
        showDeviceDetails();
        renderDeviceCatalog();
    }

    static boolean isUsbDisk(UsbDevice device){
        if(device==null)return false;
        if(device.getDeviceClass()==UsbConstants.USB_CLASS_MASS_STORAGE)return true;
        for(int i=0;i<device.getInterfaceCount();i++){
            if(device.getInterface(i).getInterfaceClass()==UsbConstants.USB_CLASS_MASS_STORAGE)return true;
        }
        return false;
    }

    UsbDevice selectedUsbDevice(){
        int position=devices.getSelectedItemPosition()-1;
        return mode()==0&&position>=0&&position<drivers.size()?drivers.get(position).getDevice():null;
    }

    boolean usesUf2Drive(){
        if(mode()!=0)return false;
        UsbDevice selected=selectedUsbDevice();
        return isUf2()||(uf2Drive!=null||usbDiskPresent)&&(selected==null||isUsbDisk(selected));
    }

    String endpoint(){
        if(mode()==1)return (isWifiWeb()?"web:":"tcp:")+host.getText().toString().trim();
        UsbDevice usbDevice=selectedUsbDevice();
        if(usbDevice!=null)return "usb:"+usbDevice.getDeviceName();
        BleTarget ble=selectedBleTarget();
        return ble!=null&&ble.usable()?"ble:"+ble.device.getAddress():null;
    }

    private Ota.Device checkedDeviceForSelection() {
        return mode() != 3 && Objects.equals(checkedEndpoint, endpoint()) ? checkedDevice : null;
    }

    void showDeviceDetails(){
        String details="";
        Ota.Device detected = checkedDeviceForSelection();
        if(isWifiWeb()&&Objects.equals(checkedWebEndpoint,endpoint()))details=WifiOtaUpload.PAGE_AVAILABLE;
        else if(usesUf2Drive()&&uf2Drive!=null)details=uf2Drive.info.summary();
        else if(detected!=null&&mode()!=0)details=detected.summary();
        deviceDetails.setText(details);
        deviceDetails.setVisibility(details.isEmpty()?View.GONE:View.VISIBLE);
    }

    BleTarget selectedBleTarget(){
        if(mode()<2||selectedBleAddress==null)return null;
        for(BleTarget target:found)if(selectedBleAddress.equals(target.device.getAddress()))return target;
        return null;
    }

    DfuBoard selectedDfuBoard(){
        BleTarget target=selectedBleTarget();
        if(target!=null&&target.board!=null)return target.board;
        int index=dfuModel.getSelectedItemPosition()-1;
        return index>=0&&index<dfuBoards.length?dfuBoards[index]:null;
    }

    String dfuFirmwareIssue(DfuBoard board){
        if(file==null)return "";
        if(!isUf2())return "Для Bluetooth DFU выберите файл .uf2.";
        DfuBoard firmware=DfuBoard.fromFirmwareName(displayName);
        if(board!=null&&firmware!=null&&firmware!=board)
            return "Выбран файл для "+firmware.title+". Нужен UF2 для "+board.title+".";
        return "";
    }
    String displayName="";
    String nameOf(Uri source){
        if("file".equals(source.getScheme())){
            String name=source.getLastPathSegment();
            return name==null?"Выбранный файл":name;
        }
        try(Cursor c=getContentResolver().query(source,new String[]{OpenableColumns.DISPLAY_NAME},null,null,null)){
            if(c!=null&&c.moveToFirst()&&c.getString(0)!=null)return c.getString(0);
        }catch(RuntimeException ignored){}
        return "Выбранный файл";
    }
    void clearIncompatibleFile(){
        if(file!=null&&!FirmwareFormat.allowed(displayName,mode())){
            file=null;
            showFile();
        }
    }
    void showFile(){
        clearEraseChoice();
        displayName=file==null?"":nameOf(file);
        inspectEraseEligibility();
        if(file!=null)fileName.setText(displayName);
        else fileName.setText(isWifiWeb()?"Прикрепите полный .mcfw для репитера":
            "Выберите файл "+FirmwareFormat.extensions(mode()));
        inspectWirelessFile();
    }

    private void inspectWirelessFile() {
        Uri selected = (mode() == 1&&!isWifiWeb() || mode() == 2) ? file : null;
        if (Objects.equals(inspectedFile, selected)) return;
        inspectedFile = selected;
        inspectedImage = null;
        inspectionError = "";
        if (selected == null) return;
        FirmwareFormat format = FirmwareFormat.fromName(displayName);
        new Thread(() -> {
            Ota.Image image = null;
            String error = "";
            try {
                image = Ota.Image.inspect(readOtaFirmware(selected, format), format == FirmwareFormat.MCFD);
            } catch (IOException | RuntimeException e) {
                error = e.getMessage() == null ? "Не удалось прочитать прошивку." : e.getMessage();
            }
            Ota.Image result = image;
            String message = error;
            runOnUiThread(() -> {
                if (isDestroyed() || inspectedFile != selected) return;
                inspectedImage = result;
                inspectionError = message;
                controls();
            });
        }, "Firmware-size").start();
    }
    boolean isUf2(){return FirmwareFormat.fromName(displayName)==FirmwareFormat.UF2;}
    void openUsbRecovery(){
        if(busy||mode()!=0||usesUf2Drive())return;
        android.widget.ScrollView scroll=new android.widget.ScrollView(this);
        LinearLayout groups=new LinearLayout(this);
        groups.setOrientation(LinearLayout.VERTICAL);
        groups.setPadding(dp(20),dp(6),dp(20),dp(8));
        scroll.addView(groups);
        AlertDialog dialog=new AlertDialog.Builder(this).setTitle("Резервная копия / восстановление")
            .setView(scroll).setNeutralButton("Инструменты прошивки",(d,w)->openUsbFirmwareRecovery())
            .setNegativeButton("Отмена",null).create();
        String[] scopes={EspSelectiveBackup.KEY,EspSelectiveBackup.SETTINGS,null};
        for(boolean restore:new boolean[]{false,true}){
            TextView heading=new TextView(this);
            heading.setText(restore?"Восстановление":"Сохранение");
            heading.setTextSize(15);
            heading.setTypeface(null,android.graphics.Typeface.BOLD);
            heading.setPadding(dp(10),dp(8),dp(10),dp(4));
            if(Build.VERSION.SDK_INT>=28)heading.setAccessibilityHeading(true);
            groups.addView(heading);
            String[] labels=restore?
                new String[]{"Восстановить ключ","Восстановить настройки","Восстановить полную копию"}:
                new String[]{"Сохранить ключ","Сохранить настройки","Сохранить полную копию"};
            for(int i=0;i<scopes.length;i++){
                String scope=scopes[i];
                Button action=new Button(this);
                action.setText(labels[i]);action.setTextSize(15);action.setAllCaps(false);
                action.setMinimumHeight(0);action.setMinHeight(dp(44));
                action.setGravity(android.view.Gravity.CENTER);
                action.setPadding(dp(6),dp(4),dp(6),dp(4));
                int outline=getResources().getIdentifier("outline_action","drawable",getPackageName());
                int ink=getResources().getIdentifier("action_text","color",getPackageName());
                action.setBackgroundResource(outline);
                action.setTextColor(getColorStateList(ink));
                android.util.TypedValue ripple=new android.util.TypedValue();
                if(getTheme().resolveAttribute(android.R.attr.selectableItemBackground,ripple,true))
                    action.setForeground(getDrawable(ripple.resourceId));
                action.setOnClickListener(v->{dialog.dismiss();openEspBackup(restore,scope);});
                LinearLayout.LayoutParams row=new LinearLayout.LayoutParams(-1,-2);
                row.bottomMargin=dp(4);
                groups.addView(action,row);
            }
        }
        dialog.show();
        NotoText.apply(dialog.getWindow().getDecorView());
    }

    private void openUsbFirmwareRecovery(){
        if(busy||mode()!=0||usesUf2Drive())return;
        UsbDevice target=selectedUsbDevice();
        final Uri selected=file;
        AlertDialog dialog=new AlertDialog.Builder(this).setTitle("Инструменты прошивки")
            .setItems(new String[]{"Восстановить прошивку без полной очистки…","Выбрать модель вручную…"},(d,which)->{
                if(which==1){openManualUsb();return;}
                FirmwareFormat format=FirmwareFormat.fromName(displayName);
                if(target==null||isUsbDisk(target)||selected==null||
                        (format!=FirmwareFormat.MCFW&&format!=FirmwareFormat.BIN)){
                    noticeFirmware("Подключите ESP по USB и выберите полный образ: .mcfw или подходящий .bin.");
                }else if(sameUsbTarget(target,selected))ask("flash");
            }).setNegativeButton("Отмена",null).show();
        NotoText.apply(dialog.getWindow().getDecorView());
    }

    private boolean sameEspBackupTarget(EspBackupJob job){
        UsbDevice current=selectedUsbDevice();
        return mode()==0&&!usesUf2Drive()&&current!=null&&!isUsbDisk(current)
            &&current.getDeviceId()==job.target.getDeviceId()&&current.getDeviceName().equals(job.target.getDeviceName());
    }

    private static String detectedEspRole(Ota.Device device){
        if(device==null||device.textOnly)return null;
        return device.role==FirmwareReleases.REPEATER?"repeater":
            device.role==FirmwareReleases.COMPANION?"companion":null;
    }

    private void openEspBackup(boolean restore,String scope){
        if(busy||mode()!=0||usesUf2Drive())return;
        UsbDevice target=selectedUsbDevice();
        if(target==null||isUsbDisk(target)){noticeFirmware("Сначала выберите USB-устройство ESP.");return;}
        Ota.Device checked=checkedDeviceForSelection();
        if(checked!=null&&(checked.board==4||checked.board==5||checked.board==7||checked.board==9||checked.board==10||
            checked.textOnly&&DfuBoard.fromUsbIdentity(checked.model,"")!=null)){
            noticeFirmware("Этот раздел только для ESP32. Выбрана плата nRF52; её данные здесь не читаются и не записываются.");
            return;
        }
        EditText text=new EditText(this);
        text.setSingleLine(true);
        text.setHint("Модель и ревизия по маркировке");
        text.setFilters(new android.text.InputFilter[]{new android.text.InputFilter.LengthFilter(100)});
        final EditText backupName=new EditText(this);
        final String suggested=restore?"":EspBackup.suggestedName(checked,scope,
            new java.text.SimpleDateFormat("yyyyMMdd-HHmmss",Locale.ROOT).format(new Date()),
            UUID.randomUUID().toString().substring(0,8));
        View fields=text;
        if(!restore){
            if(checked!=null)text.setText(checked.model);
            LinearLayout lines=new LinearLayout(this);
            lines.setOrientation(LinearLayout.VERTICAL);
            lines.setPadding(dp(20),0,dp(20),0);
            TextView boardTitle=new TextView(this);
            boardTitle.setText("Модель и ревизия по маркировке платы");
            lines.addView(boardTitle);
            lines.addView(text);
            TextView fileTitle=new TextView(this);
            fileTitle.setText("Имя файла копии (можно дополнить)");
            lines.addView(fileTitle);
            backupName.setSingleLine(true);
            backupName.setFilters(new android.text.InputFilter[]{new android.text.InputFilter.LengthFilter(135)});
            backupName.setText(suggested);
            backupName.setSelection(backupName.length());
            lines.addView(backupName);
            fields=lines;
        }
        String title=restore?(EspSelectiveBackup.KEY.equals(scope)?"Восстановление ключа ноды":
            EspSelectiveBackup.SETTINGS.equals(scope)?"Восстановление настроек":"Полное восстановление ESP"):
            EspSelectiveBackup.KEY.equals(scope)?"Копия ключа ноды":
            EspSelectiveBackup.SETTINGS.equals(scope)?"Копия настроек":"Полная копия ESP";
        String message=restore?"Сверьте модель и ревизию платы назначения. Выберите файл .mcobak для выбранного действия. Несовпадающий тип копии не принимается.":
            EspSelectiveBackup.KEY.equals(scope)?"Будет сохранён только ключ ноды, без настроек. Файл не зашифрован. Храните его в закрытом месте.":
            EspSelectiveBackup.SETTINGS.equals(scope)?"Будут сохранены настройки MeshCore RS без ключа ноды и Bluetooth-сопряжений. Файл не зашифрован и может содержать секретные настройки.":
            "Укажите модель и ревизию. Будет только чтение основной флеш-памяти; нода перезапустится в загрузчик. Копия без пароля может содержать секретные данные.";
        new AlertDialog.Builder(this).setTitle(title).setMessage(message)
            .setView(fields).setNegativeButton("Отмена",null)
            .setPositiveButton(restore?"Выбрать копию":"Сохранить копию",(d,n)->{
                try{
                    String role=scope==null?null:detectedEspRole(checkedDeviceForSelection());
                    EspBackupJob job=new EspBackupJob(target,EspBackup.label(text.getText().toString()),restore,scope,role,EspBackup.fileName(backupName.getText().toString(),suggested));
                    if(busy||!sameEspBackupTarget(job))return;
                    if(!restore&&scope!=null&&role==null){
                        new AlertDialog.Builder(this).setTitle("Роль MeshCore RS на плате").setItems(
                            new String[]{"Репитер","Компаньон"},(window,index)->{
                                if(busy||!sameEspBackupTarget(job))return;
                                job.role=index==0?"repeater":"companion";
                                chooseEspBackupLocation(job);
                            }).setNegativeButton("Отмена",null).show();
                    }else chooseEspBackupLocation(job);
                }catch(Exception e){discardEspBackup();idle();noticeFirmware(e.getMessage());}
            }).show();
    }

    private void chooseEspBackupLocation(EspBackupJob job){
        if(busy||!sameEspBackupTarget(job))return;
        // A plaintext private key always requires explicitly choosing the local destination.
        if(!job.restore&&!EspSelectiveBackup.KEY.equals(job.selectiveScope)&&Build.VERSION.SDK_INT>=29){
            AlertDialog save=new AlertDialog.Builder(this).setTitle("Куда сохранить копию?")
                .setItems(new String[]{"Загрузки / ota-app / Backups","Выбрать папку вручную…"},(window,index)->{
                    if(busy||!sameEspBackupTarget(job))return;
                    if(index==0){
                        job.useDefaultDownloads=true;
                        pendingEspBackup=job;
                        permission(job.target,"esp-backup");
                    }else launchEspBackupPicker(job);
                }).setNegativeButton("Отмена",null).show();
            NotoText.apply(save.getWindow().getDecorView());
        }else launchEspBackupPicker(job);
    }

    private void discardEspBackup(){
        EspBackupJob job=pendingEspBackup;pendingEspBackup=null;
        if(job!=null){
            File old=job.takeStage();
            if(old!=null)old.delete();
        }
    }

    private void launchEspBackupPicker(EspBackupJob job){
        if(busy||!sameEspBackupTarget(job))return;
        try{
            Intent picker=new Intent(job.restore?Intent.ACTION_OPEN_DOCUMENT:Intent.ACTION_CREATE_DOCUMENT)
                .setType(job.restore?"*/*":"application/octet-stream").addCategory(Intent.CATEGORY_OPENABLE)
                .putExtra(Intent.EXTRA_LOCAL_ONLY,true);
            if(!job.restore)picker.putExtra(Intent.EXTRA_TITLE,job.backupName);
            if(Build.VERSION.SDK_INT>=26){
                picker.putExtra(DocumentsContract.EXTRA_INITIAL_URI,DocumentsContract.buildDocumentUri(
                    "com.android.externalstorage.documents","primary:Download/ota-app/Backups"));
            }
            pendingEspBackup=job;
            busy=true;controls();
            startActivityForResult(picker,ESP_BACKUP_FILE);
        }catch(RuntimeException e){discardEspBackup();idle();noticeFirmware(e.getMessage());}
    }

    private void pickedEspBackup(int result,Intent intent) {
        EspBackupJob job=pendingEspBackup;
        if(job==null||result!=RESULT_OK||intent==null||intent.getData()==null||!sameEspBackupTarget(job)){
            discardEspBackup();idle();return;
        }
        job.uri=intent.getData();
        if(!job.restore){permission(job.target,"esp-backup");return;}
        new Thread(()->{
            File staged=null;
            try{
                staged=File.createTempFile("esp-restore-",".mcobak",getCacheDir());
                try(InputStream in=getContentResolver().openInputStream(job.uri);OutputStream out=new FileOutputStream(staged)){
                    EspBackup.copy(in,out,EspBackup.LIMIT+1048576L);
                }
                org.json.JSONObject manifest=EspSelectiveBackup.restoreManifest(staged,job.selectiveScope);
                String role=job.selectiveScope==null?null:manifest.getString("role");
                Ota.need(EspBackup.label(job.board).equalsIgnoreCase(manifest.getString("board")),
                    "Модель или ревизия в копии не совпадает. Запись не начата.");
                final File local=staged;staged=null;
                runOnUiThread(()->{
                    if(isDestroyed()||pendingEspBackup!=job||!sameEspBackupTarget(job)){
                        local.delete();
                        if(!isDestroyed()){discardEspBackup();idle();}
                        return;
                    }
                    String detected=detectedEspRole(checkedDeviceForSelection());
                    if(role!=null&&detected!=null&&!detected.equals(role)){
                        local.delete();discardEspBackup();idle();
                        noticeFirmware("Роль платы и роль выборочной копии различаются. Запись не начата.");
                        return;
                    }
                    synchronized(job){job.staged=local;}
                    job.role=role;
                    confirmEspRestore(job);
                });
            }catch(Exception e){
                runOnUiThread(()->{
                    if(isDestroyed())return;
                    discardEspBackup();idle();noticeFirmware(e.getMessage()==null?"Не удалось прочитать копию.":e.getMessage());
                });
            }finally{if(staged!=null)staged.delete();}
        },"ESP backup preflight").start();
    }

    private void confirmEspRestore(EspBackupJob job){
        boolean full=job.selectiveScope==null;
        boolean key=EspSelectiveBackup.KEY.equals(job.selectiveScope);
        String scope=full?"Вся флеш-память выбранной платы будет заменена: прошивка, настройки и ключи.":
            key?"Будет заменён только ключ ноды. Настройки и прошивка не изменятся.":
            "Будут восстановлены только настройки MeshCore RS. Ключ ноды, сопряжения и прошивка не изменятся.";
        String checks=full?"":" Нужны та же активная сборка MeshCore RS и совпадающая поддерживаемая разметка.";
        String title=full?"Восстановить плату полностью?":key?"Восстановить только ключ ноды?":
            "Восстановить только настройки?";
        String role=job.role==null?"":" · "+("repeater".equals(job.role)?"репитер":"компаньон");
        String identityWarning=!full&&!key?"":"Отключите исходную ноду от этой сети. ";
        AlertDialog confirm=new AlertDialog.Builder(this).setTitle(title)
            .setMessage(scope+checks+"\n\nПлата: "+job.board+role+"\n"+identityWarning+
                "Не отключайте питание или кабель во время записи.")
            .setNegativeButton("Отмена",(d,n)->{discardEspBackup();idle();})
            .setPositiveButton("Восстановить",(d,n)->{
                String current=detectedEspRole(checkedDeviceForSelection());
                if(pendingEspBackup!=job||!sameEspBackupTarget(job)||
                    job.role!=null&&current!=null&&!job.role.equals(current)){
                    discardEspBackup();idle();return;
                }
                permission(job.target,"esp-backup");
            }).create();
        confirm.setOnCancelListener(d->{discardEspBackup();idle();});
        confirm.show();
        NotoText.apply(confirm.getWindow().getDecorView());
    }

    private void exportEspBackup(File archive,EspBackupJob job)throws Exception{
        if(!job.useDefaultDownloads){
            try(InputStream in=new FileInputStream(archive);OutputStream out=getContentResolver().openOutputStream(job.uri,"rwt")){
                EspBackup.copy(in,out,EspBackup.LIMIT+1048576L);
            }
            return;
        }
        Ota.need(Build.VERSION.SDK_INT>=29,"На этой версии Android выберите папку вручную.");
        ContentValues values=new ContentValues();
        values.put(MediaStore.MediaColumns.DISPLAY_NAME,job.backupName);
        values.put(MediaStore.MediaColumns.MIME_TYPE,"application/octet-stream");
        values.put(MediaStore.MediaColumns.RELATIVE_PATH,Environment.DIRECTORY_DOWNLOADS+"/ota-app/Backups");
        values.put(MediaStore.MediaColumns.IS_PENDING,1);
        ContentResolver resolver=getContentResolver();
        Uri result=resolver.insert(MediaStore.Downloads.getContentUri(MediaStore.VOLUME_EXTERNAL_PRIMARY),values);
        Ota.need(result!=null,"Не удалось создать файл в Загрузки / ota-app / Backups.");
        boolean committed=false;
        try{
            try(InputStream in=new FileInputStream(archive);OutputStream out=resolver.openOutputStream(result,"rwt")){
                EspBackup.copy(in,out,EspBackup.LIMIT+1048576L);
            }
            try(InputStream written=resolver.openInputStream(result);InputStream source=new FileInputStream(archive)){
                Ota.need(written!=null,"Не удалось проверить сохранённую копию.");
                Ota.need(java.security.MessageDigest.isEqual(EspBackup.fileDigest(source),EspBackup.fileDigest(written)),
                    "Сохранённая копия не совпадает с исходной.");
            }
            ContentValues ready=new ContentValues();
            ready.put(MediaStore.MediaColumns.IS_PENDING,0);
            committed=resolver.update(result,ready,null,null)==1;
            Ota.need(committed,"Не удалось подтвердить сохранение резервной копии.");
        }finally{
            if(!committed)try{resolver.delete(result,null,null);}catch(RuntimeException ignored){}
        }
    }

    private void performEspBackup(EspInstall esp,EspBackupJob job)throws Exception {
        File archive=job.restore?job.takeStage():File.createTempFile("esp-copy-",".mcobak",getCacheDir());
        Ota.need(archive!=null,"Проверенная копия недоступна. Выберите её заново.");
        File raw=null;
        try{
            org.json.JSONObject manifest;
            if(job.restore){
                if(job.selectiveScope!=null){
                    manifest=EspSelectiveBackup.checked(archive);
                    Ota.need(job.selectiveScope.equals(manifest.getString("scope")),"Тип копии изменился.");
                    EspSelectiveBackup.restore(esp,archive,job.board,job.role,reportProgress());
                }else{
                    raw=File.createTempFile("esp-restore-",".bin",getCacheDir());
                    manifest=EspBackup.checked(archive,raw);
                    EspBackup.restore(esp,raw,manifest,job.board,EspBackup.RestoreScope.FULL,reportProgress());
                }
            }else{
                manifest=job.selectiveScope==null?EspBackup.save(esp,archive,job.board,reportProgress()):
                    EspSelectiveBackup.save(esp,archive,job.board,job.selectiveScope,job.role,reportProgress());
                exportEspBackup(archive,job);
            }
            line((job.restore?"Запись проверена. Запуск платы проверьте отдельно. ":
                    job.useDefaultDownloads?"Копия сохранена: Загрузки / ota-app / Backups. ":"Копия сохранена и проверена. ")
                +manifest.getString("chip")+".");
        }finally{archive.delete();if(raw!=null)raw.delete();}
    }

    private void openManualUsb(){
        if(!factoryScreen())return;
        final UsbDevice target=selectedUsbDevice();
        final Uri selected=file;
        if(target==null||isUsbDisk(target)||selected==null||FirmwareFormat.fromName(displayName)!=FirmwareFormat.MCFW){
            noticeFirmware("Выберите USB-порт и полный .mcfw из GitHub, офлайн-библиотеки или памяти устройства. Дельта не подходит.");
            return;
        }
        final int[] boards={1,2,3,6,8};
        String[] names=new String[boards.length];
        for(int i=0;i<boards.length;i++)names[i]=FirmwareLibrary.MODELS[boards[i]];
        new AlertDialog.Builder(this).setTitle("Модель по маркировке платы")
            .setItems(names,(d,b)->new AlertDialog.Builder(this).setTitle("Текущая роль ноды")
                .setItems(new String[]{"Репитер","Компаньон"},(rd,r)->{
                    if(!sameUsbTarget(target,selected))return;
                    byte[] header=new byte[7];
                    try(InputStream input=getContentResolver().openInputStream(selected)){
                        Ota.need(input!=null,"Не удалось открыть .mcfw.");
                        new DataInputStream(input).readFully(header);
                        EspInstall.requireManualTarget(header,boards[b],r+1);
                    }catch(IOException e){noticeFirmware(e.getMessage()==null?"Не удалось прочитать .mcfw.":e.getMessage());return;}
                    String message=displayName+"\n"+names[b]+" · "+(r==0?"Репитер":"Компаньон")
                        +"\n\nЗагрузчик проверит чип, разметку и активный слот. Запись только в свободный слот, без стирания данных."
                        +" Проверьте маркировку и не меняйте роль: чип не всегда отличает разные модели.";
                    new AlertDialog.Builder(this).setTitle("Записать .mcfw через USB?")
                        .setMessage(writeWarning(message)).setNegativeButton("Отмена",null)
                        .setPositiveButton("Прошить",(cd,w)->{
                            if(sameUsbTarget(target,selected))permission(target,"flash-manual:"+boards[b]+":"+(r+1));
                        }).show();
                }).setNegativeButton("Отмена",null).show()).setNegativeButton("Отмена",null).show();
    }

    boolean factoryScreen(){
        return !busy&&mode()==0&&!usesUf2Drive();
    }

    void chooseFactoryModel(boolean online){
        if(!factoryScreen())return;
        final int[] boards={1,2,3,6,8};
        String[] models=new String[boards.length];
        for(int i=0;i<boards.length;i++)models[i]=FirmwareLibrary.MODELS[boards[i]];
        new AlertDialog.Builder(this).setTitle("Модель ESP")
            .setItems(models,(dialog,b)->new AlertDialog.Builder(this).setTitle("Роль прошивки")
                .setItems(new String[]{"Репитер","Компаньон"},(roleDialog,r)->
                    chooseFactorySource(online,boards[b],r+1)).setNegativeButton("Отмена",null).show())
            .setNegativeButton("Отмена",null).show();
    }

    private void chooseFactorySource(boolean online,int board,int role){
        if(!factoryScreen())return;
        new AlertDialog.Builder(this).setTitle(online?"Из GitHub":"Офлайн-библиотека")
            .setItems(FirmwareReleases.Source.labels(),(dialog,index)->{
                if(!factoryScreen())return;
                FirmwareReleases.Source source=FirmwareReleases.Source.values()[index];
                if(source.external()||source==FirmwareReleases.Source.OMCASM){
                    if(online)chooseReleaseFrom(source);else openLibrary(source);
                }else if(online){
                    catalogSource=source;
                    loadReleases(FirmwareReleases.Target.factory(board,role));
                }else withDownloadsAccess(()->{
                    if(!factoryScreen())return;
                    libraryWork("Чтение полных образов ESP…",false,
                        ()->FirmwareLibrary.savedFactory(firmwareDirectory(),board,role,source),
                        saved->{if(factoryScreen())FirmwareLibraryDialogs.showSaved(this,saved,source);});
                });
            }).setNegativeButton("Отмена",null).show();
    }

    boolean sameUsbTarget(UsbDevice target,Uri selected){
        if(!busy&&mode()==0&&Objects.equals(target,selectedUsbDevice())&&Objects.equals(file,selected))return true;
        line("Плата или файл сменились. Выберите действие заново.");
        return false;
    }

    void prepareExport(){
        if(busy||file==null||!isUf2())return;
        final Uri source=file;
        final String name=displayName;
        busy=true;controls();
        beginProgress("Подготовка DFU-пакета");
        new Thread(()->{
            try{
                LegacyPackage pkg=LegacyPackage.fromUf2(readFile(source));
                runOnUiThread(()->{
                    if(isDestroyed())return;
                    pendingExport=pkg;
                    Intent out=new Intent(Intent.ACTION_CREATE_DOCUMENT).setType("application/zip");
                    out.addCategory(Intent.CATEGORY_OPENABLE);
                    out.putExtra(Intent.EXTRA_TITLE,name.substring(0,name.length()-4)+"-dfu.zip");
                    try{startActivityForResult(out,EXPORT_DFU);}catch(RuntimeException ex){pendingExport=null;line(ex.toString());failProgress();idle();}
                });
            }catch(Exception ex){line("Ошибка: "+ex.getMessage());runOnUiThread(()->{if(!isDestroyed()){failProgress();idle();}});}
        },"DFU-package").start();
    }
    @Override protected void onActivityResult(int request,int result,Intent data){
        super.onActivityResult(request,result,data);
        if(request==ESP_BACKUP_FILE){pickedEspBackup(result,data);return;}
        if (request == ENABLE_BLUETOOTH_FOR_SCAN) {
            if (result == RESULT_OK && mode() >= 2) scanBle();
            return;
        }
        if(request==CHECK_UF2_DRIVE||request==INSTALL_UF2||request==CATALOG_UF2){
            if(result==RESULT_OK&&data!=null&&data.getData()!=null&&mode()==0)inspectUf2Drive(data.getData(),request);
            else idle();
            return;
        }
        if(request==EXPORT_OFFLINE_FIRMWARE){
            FirmwareLibrary.Entry entry=pendingOfflineExport;
            pendingOfflineExport=null;
            Uri destination=result==RESULT_OK&&data!=null?data.getData():null;
            idle();
            if(entry!=null&&destination!=null){
                libraryWork("Экспорт сохранённой прошивки",false,()->{
                    File verified=FirmwareLibrary.verify(entry,firmwareDirectory());
                    try(InputStream input=new FileInputStream(verified);
                        OutputStream output=getContentResolver().openOutputStream(destination,"wt")){
                        Ota.need(output!=null,"Не удалось открыть выбранное место для записи.");
                        byte[] buffer=new byte[16384];
                        int n;
                        while((n=input.read(buffer))!=-1)output.write(buffer,0,n);
                    }
                    return verified.getName();
                },name->line("Файл сохранён: "+name));
            }
            return;
        }
        if(request==EXPORT_DFU){
            final LegacyPackage pkg=pendingExport;pendingExport=null;
            if(result!=RESULT_OK||data==null||data.getData()==null){clearProgress();idle();return;}
            final Uri dest=data.getData(), source=file;
            busy=true;controls();
            beginProgress("Сохранение DFU-пакета");
            new Thread(()->{
                try{
                    LegacyPackage ready=pkg!=null?pkg:LegacyPackage.fromUf2(readFile(source));
                    try(OutputStream out=getContentResolver().openOutputStream(dest,"wt")){
                        if(out==null)throw new IOException("Не удалось открыть файл для записи.");
                        ready.save(out);
                    }
                    line("DFU-пакет сохранён.");
                    runOnUiThread(()->{if(!isDestroyed())finishProgress("DFU-пакет сохранён");});
                }catch(Exception e){
                    line("Ошибка сохранения: "+e.getMessage());
                    runOnUiThread(()->{if(!isDestroyed())failProgress();});
                }
                finally{runOnUiThread(()->{if(!isDestroyed())idle();});}
            },"DFU-save").start();
            return;
        }
        if(request==SELECT_FIRMWARE&&result==RESULT_OK&&data!=null&&data.getData()!=null){
            Uri selected=data.getData();
            if(isWifiWeb()&&(!WifiOtaPage.supportsBoard(webBoard())||FirmwareFormat.fromName(nameOf(selected))!=FirmwareFormat.MCFW)){
                line("Выберите полный подписанный .mcfw для выбранной модели и роли «репитер».");
                return;
            }
            if(!FirmwareFormat.allowed(nameOf(selected),mode())){
                line("Выберите прошивку с расширением "+FirmwareFormat.extensions(mode())+".");
                return;
            }
            inspectedFile = null;
            file=selected;
            showFile();
            clearProgress();
            controls();
        }
    }
    @Override protected void onSaveInstanceState(Bundle b){
        super.onSaveInstanceState(b);
        b.putInt("mode",mode());
        b.putInt("wifi_route",wifiRoute.ordinal());
        b.putInt("wifi_model_position",wifiRepeaterModel.getSelectedItemPosition());
        boolean savedWeb=wifiRoute.usesWeb(host.getText().toString());
        b.putBoolean("wifi_was_web",savedWeb);
        String currentTcp=savedWeb?companionAddress:host.getText().toString();
        b.putString("companion_address",WifiOtaPage.looksLikeWeb(currentTcp)?"":currentTcp);
        String currentWeb=savedWeb?host.getText().toString():repeaterAddress;
        String validWeb=WifiOtaPage.validated(currentWeb);
        b.putString("repeater_address",validWeb==null?"":validWeb); // Never retain a pasted code.
        if(file!=null)b.putString("file",file.toString());
    }

    void startReport(String message){
        report.setText("");
        reportFile = file == null ? "" : displayName;
        resetStatus();
        line(message);
        if(journal.isExpanded())journal.scrollToLatest();
    }

    void resetStatus(){
        clearProgress();
        lastMessage="";
        previousStatus.setText("");
        previousStatus.setVisibility(View.GONE);
        status.setText("Готово к работе");
    }

    void clearProgress(){
        trackingProgress=false;
        operationProgress.setVisibility(View.GONE);
    }

    void beginProgress(String stage){
        trackingProgress=true;
        showProgress(stage,0);
        operationProgress.setVisibility(View.VISIBLE);
    }

    void showProgress(String stage,int percent){
        progressStage.setText(stage);
        progressPercent.setText(percent+" %");
        progress.setProgress(percent);
    }

    Ota.Progress reportProgress(){
        return new Ota.Progress(){
            int lastPercent=0;
            String lastStage="";

            public void update(String stage,int completed,int total){
                int percent=total<=0?0:(int)Math.min(99,100L*completed/total);
                // A retry can report fewer accepted units. Keep the last confirmed display.
                final int confirmed=Math.max(lastPercent,percent);
                if(confirmed==lastPercent&&stage.equals(lastStage))return;
                lastPercent=confirmed;
                lastStage=stage;
                runOnUiThread(()->{
                    if(!isDestroyed()&&trackingProgress)showProgress(stage,confirmed);
                });
            }
        };
    }

    void finishProgress(String stage){
        if(!trackingProgress)return;
        trackingProgress=false;
        showProgress(stage,100);
    }

    void failProgress(){
        if(!trackingProgress)return;
        trackingProgress=false;
        progressStage.setText("Ошибка · "+progressStage.getText());
    }

    void line(String message){
        runOnUiThread(()->{
            if(isDestroyed())return;
            previousStatus.setText(lastMessage);
            previousStatus.setVisibility(lastMessage.isEmpty()?View.GONE:View.VISIBLE);
            status.setText(message);
            lastMessage=message;
            appendJournalLine(message);
        });
    }

    private void appendJournalLine(String message){
        boolean followLatest=journal.followsLatest();
        report.append(message+"\n");
        if(followLatest)journal.scrollToLatest();
    }

    void saveJournal() {
        if (saveLogs == null || !saveLogs.isChecked() || lastMessage.isEmpty() || !OperationLog.canSave(this)) return;
        StringBuilder snapshot = new StringBuilder(MODE_LABELS[mode()]).append('\n');
        if (!reportFile.isEmpty()) snapshot.append("Файл · ").append(reportFile).append('\n');
        if (operationProgress.getVisibility() == View.VISIBLE) {
            snapshot.append(progressStage.getText()).append(' ').append(progressPercent.getText()).append('\n');
        }
        snapshot.append('\n').append(report.getText());
        String transcript = snapshot.toString();
        Context context = getApplicationContext();
        new Thread(() -> {
            String message;
            try {
                OperationLog.save(context, transcript);
                message = "Журнал сохранён в Загрузки";
            } catch (IOException | RuntimeException e) {
                message = "Не удалось сохранить журнал в Загрузки";
            }
            String result = message;
            runOnUiThread(() -> Toast.makeText(context, result, Toast.LENGTH_SHORT).show());
        }, "Save-operation-log").start();
    }

    void showBle(){
        int keep=-1, firstUsable=-1;
        List<String> labels=new ArrayList<>();
        for(int i=0;i<found.size();i++){
            BleTarget target=found.get(i);
            String address=target.device.getAddress();
            if(address.equals(selectedBleAddress))keep=i;
            if(firstUsable<0&&target.usable())firstUsable=i;
            Ota.Device checked=target.kind==BleDiscovery.Kind.MESHCORE&&Objects.equals(checkedEndpoint,"ble:"+address)
                ?checkedDevice:null;
            labels.add(target.label(checked));
        }
        if(labels.isEmpty())labels.add("Устройство не выбрано");
        // Preserve the user's selection while later advertisements append or refine other devices.
        int index=keep>=0?keep:firstUsable>=0?firstUsable:0;
        if(bleChoices==null)bleChoices=choices(new ArrayList<String>());
        if(!labels.equals(bleLabels)){
            bleLabels=labels;
            bleChoices.setNotifyOnChange(false);
            bleChoices.clear();
            bleChoices.addAll(labels);
            bleChoices.notifyDataSetChanged();
        }
        if(devices.getAdapter()!=bleChoices)devices.setAdapter(bleChoices);
        devices.setSelection(index);
        applyBleSelection(index);
        controls();
    }

    private void applyBleSelection(int index){
        if(busy||mode()<2)return;
        BleTarget target=index>=0&&index<found.size()?found.get(index):null;
        String address=target==null?null:target.device.getAddress();
        BleDiscovery.Kind kind=target==null?BleDiscovery.Kind.UNKNOWN:target.kind;
        if(Objects.equals(address,selectedBleAddress)&&kind==selectedBleKind)return;
        selectedBleAddress=address;
        selectedBleKind=kind;
        activeMode=kind==BleDiscovery.Kind.DFU?3:2;
        handler.removeCallbacks(autoCheck);
        autoCheckedEndpoint=null;
        checkedDevice=null;
        dfuAddress=null;
        dfuModel.setSelection(0);
        if(target!=null&&target.usable())clearIncompatibleFile();
        showFile();
        renderConnectionMode();
        // Queue immediately after the selected row is established, not after scan completion.
        if(kind==BleDiscovery.Kind.MESHCORE)handler.post(autoCheck);
    }

    String[] blePermissions(){return Build.VERSION.SDK_INT>=31?
        new String[]{Manifest.permission.BLUETOOTH_SCAN,Manifest.permission.BLUETOOTH_CONNECT}:
        new String[]{Manifest.permission.ACCESS_FINE_LOCATION};}
    void scanBle(){
        if(busy)return;
        for(String perm:blePermissions())if(checkSelfPermission(perm)!=PackageManager.PERMISSION_GRANTED){requestPermissions(blePermissions(),42);return;}
        stopScan();
        clearProgress();
        if(saveLogs.isChecked())startReport("Поиск устройств Bluetooth…");
        try{
            BluetoothManager manager = getSystemService(BluetoothManager.class);
            BluetoothAdapter adapter = manager == null ? null : manager.getAdapter();
            if (adapter == null) {
                line("Адаптер Bluetooth недоступен на этом устройстве.");
                saveJournal();
                return;
            }
            if (!adapter.isEnabled()) {
                line("Bluetooth выключен. Включите его для поиска.");
                try {
                    startActivityForResult(new Intent(BluetoothAdapter.ACTION_REQUEST_ENABLE), ENABLE_BLUETOOTH_FOR_SCAN);
                } catch (ActivityNotFoundException e) {
                    line("Включите Bluetooth в настройках телефона и повторите поиск.");
                }
                saveJournal();
                return;
            }
            scanner=adapter.getBluetoothLeScanner();if(scanner==null){line("Сканирование Bluetooth недоступно.");saveJournal();return;}
            found.clear();bleDiscoveryEpoch++;
            showBle();
            callback=new ScanCallback(){
                public void onScanResult(int type,ScanResult r){
                    if(!scanning||callback!=this||mode()<2)return;
                    BluetoothDevice dev=r.getDevice();ScanRecord rec=r.getScanRecord();
                    String name=rec==null?null:rec.getDeviceName();
                    String cachedName=name==null?dev.getName():null;
                    List<ParcelUuid> services=rec==null?null:rec.getServiceUuids();
                    boolean uart=services!=null&&services.contains(new ParcelUuid(BlePort.SERVICE));
                    boolean legacy=services!=null&&services.contains(new ParcelUuid(BlePort.DFU));
                    BleDiscovery.Evidence evidence=BleDiscovery.Evidence.from(uart,legacy,name,cachedName);
                    if(evidence.kind()!=BleDiscovery.Kind.UNKNOWN)recordBleTarget(dev,name,cachedName,evidence);
                }
                public void onScanFailed(int e){
                    if(!scanning||callback!=this)return;
                    scanning=false;
                    controls();
                    String message="Ошибка поиска Bluetooth: "+e;
                    if(!found.isEmpty())appendJournalLine(message);
                    else{line(message);saveJournal();}
                }
            };
            final int seconds=20;
            scanning=true;
            scanner.startScan(null,new ScanSettings.Builder().setScanMode(ScanSettings.SCAN_MODE_LOW_LATENCY).build(),callback);
            controls();
            line("Поиск Bluetooth… Устройство можно выбрать сразу, как оно появится.");
            final ScanCallback started=callback;
            handler.postDelayed(()->{
                if(!scanning||callback!=started)return;
                stopScan();
                String summary="Устройств BLE найдено: "+found.size();
                if(!found.isEmpty()){
                    // Discovery ending must not replace the status of the device check.
                    appendJournalLine(summary);
                }else{
                    line(summary);
                    line("Откройте MeshCore или BLE OTA на плате и повторите поиск.");
                    saveJournal();
                }
            },seconds*1000L);
        }catch(RuntimeException e){stopScan();line("Bluetooth: "+e.getMessage());saveJournal();}
    }
    void recordBleTarget(BluetoothDevice device,String name,String cachedName,BleDiscovery.Evidence evidence){
        for(int i=0;i<found.size();i++){
            BleTarget prior=found.get(i);
            if(prior.device.equals(device)){
                BleDiscovery.Evidence joined=prior.evidence.merge(evidence);
                String advertised=name==null?prior.advertisedName:name;
                String cached=cachedName==null?prior.cachedName:cachedName;
                if(!prior.evidence.sameAs(joined)||!Objects.equals(advertised,prior.advertisedName)
                        ||!Objects.equals(cached,prior.cachedName)){
                    found.set(i,new BleTarget(device,advertised,cached,joined));
                    showBle();
                }
                return;
            }
        }
        found.add(new BleTarget(device,name,cachedName,evidence));
        showBle();
    }
    void stopScan(){
        if(scanning&&scanner!=null&&callback!=null)try{scanner.stopScan(callback);}catch(RuntimeException ignored){}
        scanning=false;
    }
    @Override public void onRequestPermissionsResult(int req,String[] perms,int[] results){
        super.onRequestPermissionsResult(req,perms,results);
        if(req==FIRMWARE_STORAGE_PERMISSION){
            Runnable resume=pendingFirmwarePermission;
            pendingFirmwarePermission=null;
            if(resume!=null&&!isFinishing()&&!isDestroyed())resume.run();
            return;
        }
        if(req==LOG_STORAGE_PERMISSION){
            if(!OperationLog.canSave(this)){
                saveLogs.setChecked(false);
                line("Разрешите доступ к памяти, чтобы сохранять журнал в Загрузки.");
            }
            return;
        }
        if(req==42&&mode()>=2){for(String p:blePermissions())if(checkSelfPermission(p)!=PackageManager.PERMISSION_GRANTED){line("Для поиска требуется разрешение Bluetooth (на старых Android — местоположение).");return;}scanBle();}
    }
    boolean isWifiWeb(){
        return host!=null && mode()==1 && wifiRoute.usesWeb(host.getText().toString());
    }

    private int webBoard(){
        int index=wifiRepeaterModel==null?-1:wifiRepeaterModel.getSelectedItemPosition();
        return index>=0&&index<WifiOtaPage.MODEL_IDS.length?WifiOtaPage.MODEL_IDS[index]:0;
    }

    private void renderWifiRoute(boolean web){
        wifiRouteGroup.check((web?wifiRepeater:wifiCompanion).getId());
        wifiCompanion.setEnabled(!busy);
        wifiRepeater.setEnabled(!busy);
        wifiAddressLabel.setText(web?"Ссылка из команды fw wifi":"Адрес платы и порт TCP");
        host.setHint(web?"http://192.168.1.50/update":"192.168.1.50:5000");
        guide.setText(web?"Проверка покажет только доступность страницы, без модели и версии платы.":
            "Найдите объявление компаньона в локальной сети или укажите его адрес вручную. Порт по умолчанию: 5000.");
    }

    private void selectWifiRoute(WifiOtaPage.Mode next){
        if(busy||mode()!=1){renderWifiRoute(isWifiWeb());return;}
        boolean wasWeb=isWifiWeb();
        String address=host.getText().toString();
        if(wasWeb)repeaterAddress=address;
        else companionAddress=address;
        wifiRoute=next;
        boolean nowWeb=next==WifiOtaPage.Mode.REPEATER;
        if(wasWeb!=nowWeb){
            clearRepeaterCode();
            handler.removeCallbacks(autoCheck);
            autoCheckedEndpoint=null;
            pendingWirelessUpdate=null;
            pendingVerification=null;
            checkedEndpoint=null;
            checkedDevice=null;
            checkedWebEndpoint=null;
            String restore=nowWeb?repeaterAddress:companionAddress;
            if(!nowWeb&&WifiOtaPage.looksLikeWeb(restore))restore="";
            host.setText(restore);
            resetStatus();
            showFile();
        }
        controls();
    }

    private void findWifiCompanion(){
        if(busy||mode()!=1||isWifiWeb())return;
        final String prior=host.getText().toString();
        final WifiOtaPage.Mode priorRoute=wifiRoute;
        handler.removeCallbacks(autoCheck);
        busy=true;
        controls();
        wifiDiscoveryProgress=new AlertDialog.Builder(this).setTitle("Поиск компаньона")
            .setMessage("Ищем объявления MeshCore в локальной сети. Подключение к платам не выполняется.")
            .setNegativeButton("Отмена",(dialog,button)->cancelWifiDiscovery()).create();
        wifiDiscoveryProgress.setOnCancelListener(dialog->cancelWifiDiscovery());
        wifiDiscoveryProgress.show();
        wifiDiscovery=new CompanionDiscovery(this,handler,(nodes,issue)->{
            wifiDiscovery=null;
            dismissWifiDiscoveryProgress();
            if(isDestroyed()||isFinishing())return;
            idle();
            if(mode()!=1||isWifiWeb()||wifiRoute!=priorRoute||!prior.equals(host.getText().toString()))return;
            if(nodes.isEmpty()){
                noticeFirmware(issue.isEmpty()?"Объявления MeshCore не найдены. Проверьте Wi-Fi или введите адрес вручную.":issue);
                return;
            }
            String[] labels=new String[nodes.size()];
            for(int i=0;i<nodes.size();i++)labels[i]=nodes.get(i).label();
            new AlertDialog.Builder(this).setTitle("Объявления MeshCore")
                .setItems(labels,(dialog,index)->{
                    if(busy||mode()!=1||isWifiWeb()||wifiRoute!=priorRoute||
                        !prior.equals(host.getText().toString()))return;
                    handler.removeCallbacks(autoCheck);
                    checkedDevice=null;
                    checkedEndpoint=null;
                    autoCheckedEndpoint=null;
                    pendingWirelessUpdate=null;
                    pendingVerification=null;
                    host.setText(nodes.get(index).endpoint);
                    line("Адрес выбран. Для подтверждения устройства нажмите «Проверить устройство».");
                }).setNegativeButton("Закрыть",null).show();
        });
        wifiDiscovery.start();
    }

    private void dismissWifiDiscoveryProgress(){
        if(wifiDiscoveryProgress!=null){
            wifiDiscoveryProgress.dismiss();
            wifiDiscoveryProgress=null;
        }
    }

    private void cancelWifiDiscovery(){
        if(wifiDiscovery!=null){
            wifiDiscovery.cancel();
            wifiDiscovery=null;
            dismissWifiDiscoveryProgress();
            if(!isDestroyed()&&!isFinishing())idle();
        }
    }

    private void checkWifiOtaPage(){checkWifiOtaPage(false);}

    private void checkWifiOtaPage(boolean find){
        if(busy||!isWifiWeb())return;
        final String before=host.getText().toString();
        final WifiOtaPage.Mode beforeMode=wifiRoute;
        final boolean ap=find&&before.trim().isEmpty();
        final String address=WifiOtaPage.probeAddress(before,find);
        if(address==null){
            host.setError("Вставьте локальный адрес http://…/update из команды fw wifi, без кода.");
            return;
        }
        checkedWebEndpoint=null;
        busy=true;
        controls();
        startReport(ap?"Проверка страницы стандартной точки доступа 192.168.4.1…":"Проверка веб-страницы репитера…");
        new Thread(()->{
            String report;
            boolean found;
            try{report=WifiOtaUpload.checkPage(address);found=true;}
            catch(IOException e){
                report=ap?"Страница 192.168.4.1 не найдена. Подключитесь к точке доступа репитера или введите адрес из fw wifi.":e.getMessage();
                found=false;
            }
            final String result=report;
            final boolean ok=found;
            runOnUiThread(()->{
                if(isDestroyed()||isFinishing())return;
                if(!isWifiWeb()||wifiRoute!=beforeMode||!before.equals(host.getText().toString())){
                    idle();
                    return;
                }
                if(ok){
                    if(ap)host.setText(address);
                    checkedWebEndpoint=endpoint();
                }
                line(result);
                idle();
                new AlertDialog.Builder(this).setTitle(ok?"Веб-страница доступна":"Веб-страница не подтверждена")
                    .setMessage(result).setPositiveButton("Закрыть",null).show();
            });
        },"Heltec Wi-Fi check").start();
    }

    private void clearRepeaterCode(){
        if(wifiRepeaterCode!=null&&wifiRepeaterCode.length()!=0)wifiRepeaterCode.setText("");
    }

    private boolean readyForWebUpdate(){
        return !busy&&isWifiWeb()&&file!=null&&file.equals(webInspectedFile)&&webInspectedBoard==webBoard()&&webImageDigest!=null&&
            WifiOtaPage.validated(host.getText().toString())!=null&&
            WifiOtaUpload.codeValid(wifiRepeaterCode.getText().toString());
    }

    private void inspectRepeaterFile(boolean web){
        int board=web?webBoard():0;
        Uri selected=WifiOtaPage.supportsBoard(board)?file:null;
        if(Objects.equals(webInspectedFile,selected)&&webInspectedBoard==board)return;
        webInspectedFile=selected;
        webInspectedBoard=board;
        webImageDigest=null;
        webInspectionPending=false;
        webImageIssue="";
        if(selected==null)return;
        if(FirmwareFormat.fromName(displayName)!=FirmwareFormat.MCFW){
            webImageIssue="Для веб-обновления нужен полный .mcfw.";
            return;
        }
        webInspectionPending=true;
        new Thread(()->{
            String issue="";
            byte[] digest=null;
            try{digest=WifiOtaUpload.validate(readFile(selected),board);}
            catch(IOException|RuntimeException error){
                issue=error.getMessage()==null?"Не удалось прочитать файл прошивки.":error.getMessage();
            }
            final String result=issue;
            final byte[] fingerprint=digest;
            runOnUiThread(()->{
                if(isDestroyed()||webInspectedFile!=selected||webInspectedBoard!=board)return;
                webInspectionPending=false;
                webImageIssue=result;
                webImageDigest=fingerprint;
                controls();
            });
        },"Heltec web image review").start();
    }

    private void askWifiOtaUpload(){
        if(!readyForWebUpdate())return;
        final String address=WifiOtaPage.validated(host.getText().toString());
        final Uri selected=file;
        final int board=webBoard();
        final byte[] digest=webImageDigest;
        final String expectedCode=wifiRepeaterCode.getText().toString();
        String target=address+"\n"+FirmwareLibrary.MODELS[board]+" · репитер · "+displayName
            +"\n\nСверьте адрес с ответом именно своего репитера. Используйте доверенную локальную сеть.";
        new AlertDialog.Builder(this).setTitle("Обновить репитер по Wi-Fi?")
            .setMessage(writeWarning(target)).setNegativeButton("Отмена",null)
            .setPositiveButton("Прошить",(dialog,button)->{
                if(!readyForWebUpdate()||!address.equals(WifiOtaPage.validated(host.getText().toString()))
                    ||board!=webBoard()||!Arrays.equals(digest,webImageDigest)||
                    !expectedCode.equals(wifiRepeaterCode.getText().toString())||!Objects.equals(selected,file)){
                    noticeFirmware("Адрес, модель, код или файл изменились. Подтвердите обновление заново.");
                    return;
                }
                clearRepeaterCode();
                uploadWifiOta(address,expectedCode,selected,board,digest);
            }).show();
    }

    private void uploadWifiOta(String address,String code,Uri selected,int board,byte[] digest){
        pendingVerification=null;busy=true;controls();
        startReport("Подготовка веб-обновления "+FirmwareLibrary.MODELS[board]+"…");
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        beginProgress("Проверка образа");
        final Ota.Progress report=reportProgress();
        new Thread(()->{
            String text;
            boolean accepted=false;
            try {
                byte[] image=readFile(selected);
                Ota.need(Arrays.equals(digest,WifiOtaUpload.validate(image,board)),
                    "Файл изменился после проверки. Выберите его заново.");
                text=WifiOtaUpload.upload(address,code,image,board,
                    (sent,total)->report.update("Отправка образа",sent,total));
                accepted=true;
            } catch(IOException e) {
                text=e.getMessage()==null?"Не удалось прочитать или отправить образ.":e.getMessage();
            } catch(SecurityException e) {
                text="Не удалось открыть выбранный файл. Выберите его заново.";
            }
            final String result=text;
            final boolean ok=accepted;
            runOnUiThread(()->{
                if(isDestroyed())return;
                line(result);
                if(ok)finishProgress("Образ принят");else failProgress();
                idle();
                new AlertDialog.Builder(this).setTitle(ok?"Образ принят":"Обновление не подтверждено")
                    .setMessage(result).setPositiveButton("Закрыть",null).show();
            });
        },"Heltec Wi-Fi OTA").start();
    }

    void ask(String op){
        CatalogSelection selection=!(op.equals("info")||op.equals("catalog"))&&attachedCatalog!=null&&Objects.equals(attachedCatalog.file,file)?
            attachedCatalog:null;
        if(selection==null||allowCatalogWrite(selection))ask(op,selection);
    }

    private void ask(String op,CatalogSelection selection){
        if(busy)return;
        if(isWifiWeb()){
            if(op.equals("info"))checkWifiOtaPage();
            else if(op.equals("update"))askWifiOtaUpload();
            return;
        }
        boolean flashing=!(op.equals("info")||op.equals("catalog"));
        if(flashing&&(file==null||!FirmwareFormat.allowed(displayName,mode())))return;
        FirmwareFormat format=FirmwareFormat.fromName(displayName);
        if((op.equals("flash")||op.equals("reset"))&&format==FirmwareFormat.MCFD){
            line("Дельта подходит только для обновления работающей платы.");return;
        }
        boolean merged = flashing && inspectedBin==EspInstall.BinKind.MERGED;
        boolean direct = mode()==0 && flashing && EspInstall.isDirectName(displayName);
        if(direct&&(inspectedBin==null||!checkAttachedExternalUsb()))return;
        if (direct && op.equals("update")) {
            line("Для этого образа ESP выберите USB и нажмите «Прошить через USB».");
            return;
        }
        if (direct && !merged && op.equals("reset")) {
            line("Для полной очистки выберите полный BIN с загрузчиком для своей модели.");
            return;
        }
        if(mode()==3){
            askDfu();
            return;
        }
        if(mode()==0&&format==FirmwareFormat.UF2&&flashing){
            if(op.equals("update"))selectUf2Drive(INSTALL_UF2);
            return;
        }
        if(mode()!=0){
            if(!(op.equals("info")||op.equals("update")||op.equals("catalog")))return;
            BleTarget target=selectedBleTarget();
            BluetoothDevice ble=target==null||target.kind!=BleDiscovery.Kind.MESHCORE?null:target.device;
            String addr=host.getText().toString().trim();
            if(mode()==1&&(addr.isEmpty()||WifiOtaPage.looksLikeWeb(addr))){
                host.setError("Укажите адрес платы и порт (не веб-ссылку).");return;
            }
            if(mode()==2&&ble==null)return;
            Runnable start=()->{
                BleTarget chosen=selectedBleTarget();
                if(ble!=null&&(mode()!=2||chosen==null||chosen.kind!=BleDiscovery.Kind.MESHCORE
                        ||!chosen.device.equals(ble))){
                    line("Устройство или режим Bluetooth изменились. Проверьте выбранное устройство.");
                    return;
                }
                wireless(ble,addr,op);
            };
            if (!flashing) {
                start.run();
                return;
            }
            if (inspectedImage == null) return;
            Ota.Device detected = checkedDeviceForSelection();
            if (detected == null) {
                pendingWirelessUpdate = file;
                wireless(ble, addr, "info");
                return;
            }
            String issue = inspectedImage.sizeIssue(detected);
            if (!issue.isEmpty()) { line(issue); return; }
            String warning = inspectedImage.sizeWarning(detected);
            String message = displayName+"\n"+(ble==null?addr:ble.getAddress());
            if (!warning.isEmpty()) message += "\n\n" + warning;
            final Uri selected=file;
            final String selectedEndpoint=endpoint();
            final int selectedMode=mode();
            new AlertDialog.Builder(this).setTitle("Обновить прошивку?").setMessage(writeWarning(message))
                .setPositiveButton("Прошить",(d,w)->{
                    if(!busy&&mode()==selectedMode&&Objects.equals(selectedEndpoint,endpoint())
                            &&Objects.equals(selected,file)&&allowCatalogWrite(selection))start.run();
                    else line("Устройство или файл сменились. Подтвердите обновление заново.");
                })
                .setNegativeButton("Отмена",null).show();
            return;
        }
        UsbDevice target=selectedUsbDevice();
        if(target==null||isUsbDisk(target))return;
        if (!flashing) {
            permission(target, op);
            return;
        }
        boolean reset = op.equals("reset");
        boolean appReset=op.equals("reset-app-data");
        if((reset||appReset)&&(!eraseSelected(target)||appReset!=(inspectedBin==EspInstall.BinKind.APP))){
            line("Выберите совместимый образ ESP и подтвердите выбранное действие галочкой.");return;
        }
        final Uri selected=file;
        String message = displayName + "\n" + devices.getSelectedItem()
            + "\n\nСверьте модель платы и файл. Оставьте USB подключённым до окончания записи.";
        if (reset && format == FirmwareFormat.MCFW) {
            byte[] header = new byte[7];
            try (InputStream input = getContentResolver().openInputStream(selected)) {
                Ota.need(input != null, "Не удалось открыть .mcfw.");
                new DataInputStream(input).readFully(header);
                message += "\n\n" + EspInstall.factoryDescription(header);
            } catch (IOException e) {
                line(e.getMessage() == null ? "Не удалось прочитать заголовок .mcfw." : e.getMessage());
                return;
            }
        } else if (merged) {
            message += "\n\nПолный образ содержит загрузчик и таблицу разделов.";
            if(!reset)message += " Образ перезапишет занимаемую область; сохранение данных не гарантируется."
                +"\n\nПри переходе с MeshCore-RS на другую прошивку старые настройки могут мешать работе. "
                +"Рекомендуем сначала сохранить ключ и настройки, затем включить «Очистить память перед прошивкой».";
        } else if(direct){
            message += "\n\nЭто BIN приложения. Загрузчик и таблица разделов сохраняются. Сверьте модель платы и роль.";
            if(appReset)message += "\n\nБудут удалены ключ ноды, настройки, каналы, контакты и сопряжения."
                +" Сначала сделайте резервную копию. При неизвестной разметке записи не будет.";
        }
        if(reset){
            message = (format==FirmwareFormat.MCFW||merged
                ? "Вся флеш-память будет очищена."
                : "Разделы с данными ноды будут очищены.")
                +" Ключ ноды, настройки, каналы, контакты и сопряжения будут удалены.\n\n"+message;
        }
        String title = appReset?"Сбросить настройки и ключ?":reset ? "Стереть данные ноды?" : op.equals("flash")
            ? "Записать через загрузчик USB?" : "Обновить и сохранить настройки?";
        AlertDialog confirm = new AlertDialog.Builder(this).setTitle(title).setMessage(writeWarning(message))
            .setNegativeButton("Отмена", null)
            .setPositiveButton(appReset?"Сбросить и прошить":reset?"Стереть и установить":"Прошить", (d,w)->{
                if(!sameUsbTarget(target,selected)||!allowCatalogWrite(selection)||(direct&&!checkAttachedExternalUsb()))return;
                if((reset||appReset)&&(!eraseSelected(target)||appReset!=(inspectedBin==EspInstall.BinKind.APP))){
                    line("Плата, файл или выбор очистки изменились. Подтвердите заново.");
                    return;
                }
                clearEraseChoice();
                permission(target,op);
            }).show();
        if(reset||appReset)confirm.getButton(AlertDialog.BUTTON_POSITIVE)
            .setTextColor(getColor(getResources().getIdentifier("danger","color",getPackageName())));
    }
    private void askDfuReset(){
        BleTarget target=selectedBleTarget();
        if(mode()!=3||target==null||!LegacyDfu.canReset(target.kind,busy))return;
        stopScan();
        new AlertDialog.Builder(this).setTitle("Перезагрузить плату?")
            .setMessage(target.label(null)+"\n\nКоманда не записывает прошивку. "
                +"Не перезагружайте плату, если её сейчас прошивает другое приложение.")
            .setNegativeButton("Отмена",null)
            .setPositiveButton("Перезагрузить",(d,w)->{
                BleTarget current=selectedBleTarget();
                if(mode()!=3||current==null||!LegacyDfu.canReset(current.kind,busy)
                        ||!current.device.equals(target.device)){
                    line("Загрузчик сменился или занят. Выберите его заново.");
                    return;
                }
                restartDfu(current.device);
            }).show();
    }

    private void restartDfu(BluetoothDevice device){
        busy=true;controls();startReport("Подключение к загрузчику для перезагрузки…");
        reportFile="";  // Reset is independent of the file currently selected.
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        new Thread(()->{
            boolean linkClosed=false;
            try(BlePort port=BlePort.open(this,device,true,this::line)){
                LegacyDfu.reset(port);
                linkClosed=port.awaitDisconnect(8000);
                if(linkClosed)line("Команда отправлена, загрузчик отключился. Проверьте запуск платы и повторите поиск Bluetooth.");
                else line("Команда отправлена, но загрузчик не отключился. Проверьте экран платы. При необходимости нажмите RESET, только если запись не идёт.");
            }catch(Exception e){line("Перезагрузка DFU: "+e.getMessage());}
            finally{
                final boolean refreshNeeded=linkClosed;
                runOnUiThread(()->{
                    if(isDestroyed())return;
                    if(refreshNeeded){found.clear();bleDiscoveryEpoch++;}
                    idle();
                });
            }
        },"nRF52-DFU-Reset").start();
    }

    void askDfu(){
        BleTarget target=selectedBleTarget();
        DfuBoard board=selectedDfuBoard();
        if(busy||!isUf2()||target==null||target.kind!=BleDiscovery.Kind.DFU
                ||board==null||!dfuFirmwareIssue(board).isEmpty()||!checkAttachedExternalNrf())return;
        stopScan();
        String message=board.title+"\n"+target.label(null)+"\n\n"+displayName
            +"\n\nПроверьте модель и роль прошивки. Держите плату рядом с телефоном.";
        if(board==DfuBoard.PRO_MICRO){
            message+="\n\nИспользуйте однобанковый загрузчик. Двухбанковая запись может затронуть контакты.";
        }
        final Uri selected=file;
        new AlertDialog.Builder(this).setTitle("Установить UF2 по Bluetooth?")
            .setMessage(writeWarning(message)).setPositiveButton("Прошить",(d,w)->{
                BleTarget current=selectedBleTarget();
                if(!busy&&mode()==3&&current!=null&&current.kind==BleDiscovery.Kind.DFU
                        &&current.device.equals(target.device)&&selectedDfuBoard()==board&&Objects.equals(file,selected)&&checkAttachedExternalNrf())
                    sendDfu(current.device);
                else line("Загрузчик или файл сменились. Подтвердите установку заново.");
            })
            .setNegativeButton("Отмена",null).show();
    }

    void selectUf2Drive(int request){
        if(busy||mode()!=0)return;
        if(request!=CHECK_UF2_DRIVE&&uf2Drive!=null){
            inspectUf2Drive(uf2Drive.tree,request);
            return;
        }
        busy=true;controls();
        line("В системном меню откройте USB-диск платы и нажмите «Использовать эту папку».");
        Intent picker=new Intent(Intent.ACTION_OPEN_DOCUMENT_TREE)
            .putExtra(Intent.EXTRA_LOCAL_ONLY,true)
            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION|Intent.FLAG_GRANT_WRITE_URI_PERMISSION);
        try{startActivityForResult(picker,request);}
        catch(ActivityNotFoundException e){
            line("На телефоне недоступен системный выбор папки USB.");
            idle();
        }
    }

    void inspectUf2Drive(Uri tree,int request){
        busy=true;controls();startReport("Чтение данных с USB-диска…");
        int generation=usbDiskGeneration;
        new Thread(()->{
            try{
                Uf2Drive drive=Uf2Drive.inspect(getContentResolver(),tree);
                runOnUiThread(()->{
                    if(isDestroyed())return;
                    if(generation!=usbDiskGeneration){
                        line("USB-диск отключился. Подключите загрузчик и повторите проверку.");
                        idle();
                        return;
                    }
                    uf2Drive=drive;
                    line(drive.info.summary().replace('\n',' '));
                    idle();
                    if(request==INSTALL_UF2)confirmUsbUf2(drive);
                    if(request==CATALOG_UF2){
                        DfuBoard board=drive.info.board;
                        if(board!=null)loadReleases(FirmwareReleases.Target.uf2(board));
                        else line("Модель диска не определена. Выберите UF2 для вашей платы вручную.");
                    }
                });
            }catch(Exception e){
                line("USB UF2. "+e.getMessage());
                runOnUiThread(()->{if(!isDestroyed())idle();});
            }
        },"UF2-drive").start();
    }

    void confirmUsbUf2(Uf2Drive drive){
        if(mode()!=0||file==null||!isUf2()||!checkAttachedExternalNrf())return;
        try{
            drive.info.checkFirmwareName(displayName);
        }catch(IOException e){
            line(e.getMessage());
            return;
        }
        String message=drive.info.summary()+"\n\n"+displayName
            +"\n\nСверьте модель платы и файл. Оставьте USB подключённым до окончания передачи.";
        final Uri selected=file;
        new AlertDialog.Builder(this).setTitle("Прошить UF2 по USB?")
            .setMessage(writeWarning(message)).setNegativeButton("Отмена",null)
            .setPositiveButton("Прошить",(d,w)->{
                if(!busy&&mode()==0&&uf2Drive==drive&&Objects.equals(file,selected)&&checkAttachedExternalNrf())sendUsbUf2(drive);
                else line("Диск или файл сменились. Подтвердите установку заново.");
            }).show();
    }

    void sendUsbUf2(Uf2Drive drive){
        if(busy||mode()!=0||file==null||!isUf2())return;
        final Uri source=file;
        final String name=displayName;
        busy=true;controls();startReport("Запись UF2 на USB-диск…");
        beginProgress("Подготовка UF2");
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        new Thread(()->{
            Uri installed=null;
            try{
                drive.write(getContentResolver(),name,readFile(source),this::line,reportProgress());
                installed=source;
                line("UF2 записан. Дождитесь перезагрузки платы.");
            }catch(Exception e){line("USB UF2. "+e.getMessage());}
            finally{
                Uri applied=installed;
                runOnUiThread(()->{
                    if(isDestroyed())return;
                    if(applied!=null)uf2Drive=null;
                    finishOperation(null,null,false,applied);
                });
            }
        },"UF2-USB").start();
    }

    private static final class ConsolePortChoice{
        final UsbDevice device;
        final int index;
        final String label;
        ConsolePortChoice(UsbDevice device,int index,String label){
            this.device=device;this.index=index;this.label=label;
        }
    }

    private void openTextConsole() {
        if(busy||mode()!=0||usesUf2Drive()||console!=null)return;
        handler.removeCallbacks(autoCheck);
        UsbDevice preferred=selectedUsbDevice();
        List<ConsolePortChoice> choices=new ArrayList<>();
        for(UsbSerialDriver candidate:UsbSerialProber.getDefaultProber().findAllDrivers(usb)){
            UsbDevice device=candidate.getDevice();
            if(isUsbDisk(device)||preferred!=null&&!usbSelectionKey(device).equals(usbSelectionKey(preferred)))continue;
            String name=usbModelLabels.get(device.getDeviceName());
            if(name==null)name=device.getProductName();
            if(name==null)name="USB Serial";
            for(int i=0;i<candidate.getPorts().size();i++){
                String label=String.format(Locale.ROOT,"%s · %04X:%04X · порт %d\n%s",name,
                    device.getVendorId(),device.getProductId(),i+1,device.getDeviceName());
                choices.add(new ConsolePortChoice(device,i,label));
            }
        }
        if(choices.isEmpty()){noticeFirmware("Подключите USB-устройство с последовательным портом.");return;}
        if(choices.size()==1){startTextConsole(choices.get(0));return;}
        String[] names=new String[choices.size()];
        for(int i=0;i<choices.size();i++)names[i]=choices.get(i).label;
        new AlertDialog.Builder(this).setTitle("Порт USB-консоли").setItems(names,(dialog,index)->
            startTextConsole(choices.get(index))).setNegativeButton("Отмена",null).show();
    }

    private void startTextConsole(ConsolePortChoice choice){
        if(busy||mode()!=0||usesUf2Drive()||console!=null)return;
        UsbDevice current=usb.getDeviceList().get(choice.device.getDeviceName());
        if(current==null||isUsbDisk(current)||!usbSelectionKey(choice.device).equals(usbSelectionKey(current))){
            noticeFirmware("USB-порт отключился. Откройте консоль заново.");
            return;
        }
        handler.removeCallbacks(autoCheck);
        busy=true;
        controls();
        console=new UsbTextConsole(this,current,choice.index,handler);
        console.show();
    }

    void requestConsolePermission(UsbDevice target) {
        if(console==null||!console.isFor(target))return;
        pending=target;requested="usb-console";
        try {
            PendingIntent grant=PendingIntent.getBroadcast(this,target.getDeviceId(),new Intent(PERMISSION).setPackage(getPackageName()),
                PendingIntent.FLAG_UPDATE_CURRENT|PendingIntent.FLAG_IMMUTABLE);
            usb.requestPermission(target,grant);
        } catch(RuntimeException e) {
            pending=null;
            console.granted(false);
        }
    }

    void consoleClosed(UsbTextConsole closing,boolean permissionPending){
        if(console!=closing)return;
        if(permissionPending&&"usb-console".equals(requested))pending=null;
        console=null;
        // Don't automatically send a binary OTA probe into a recently closed text console.
        usbProbeSnapshot=usbNodesSnapshot();
        busy=false;
        if(!isFinishing()&&!isDestroyed())controls();
    }

    void permission(UsbDevice target,String op){
        if(!op.equals("info")&&!op.equals("catalog"))clearEraseChoice();
        busy=true;controls();startReport("Подключение по USB…");getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        if(!op.equals("info")&&!op.equals("catalog"))beginProgress("Подключение по USB");
        if(usb.hasPermission(target)){runOperation(target,op);return;}
        pending=target;requested=op;
        try {
            PendingIntent grant=PendingIntent.getBroadcast(this,target.getDeviceId(),new Intent(PERMISSION).setPackage(getPackageName()),
                PendingIntent.FLAG_UPDATE_CURRENT|PendingIntent.FLAG_IMMUTABLE);
            usb.requestPermission(target,grant);
        }catch(RuntimeException e){pending=null;line(e.toString());failProgress();idle();}
    }
    byte[] readFile(Uri selected)throws IOException{
        return readFile(selected, 8);
    }
    byte[] readFile(Uri selected, int limitMiB)throws IOException{
        try(InputStream in=getContentResolver().openInputStream(selected);ByteArrayOutputStream out=new ByteArrayOutputStream()){
            if(in==null)throw new IOException("Не удалось открыть файл.");
            byte[] b=new byte[16384];int n;
            while((n=in.read(b))!=-1){if(out.size()+n>limitMiB*1024*1024)throw new IOException("Файл больше "+limitMiB+" МиБ.");out.write(b,0,n);}
            return out.toByteArray();
        }
    }
    void sendDfu(BluetoothDevice device){
        stopScan();busy=true;controls();startReport("Подготовка UF2…");getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        beginProgress("Подготовка UF2");
        final Uri selected=file;
        new Thread(()->{
            boolean installed=false;
            try{
                LegacyPackage pkg=LegacyPackage.fromUf2(readFile(selected));
                line("Подготовлен образ приложения: "+pkg.image.length+" байт.");
                try(BlePort port=BlePort.open(this,device,true,this::line)){
                    LegacyDfu.send(port,pkg,this::line,reportProgress());
                    installed=true;
                }
            }catch(Exception e){line("Ошибка DFU: "+e.getMessage());}
            finally{finishOperation("ble:"+device.getAddress(),null,false,installed?selected:null);}
        },"nRF52-DFU").start();
    }
    void wireless(BluetoothDevice dev,String address,String op){
        if (busy) return;
        boolean flashing=op.equals("update");
        if(flashing)pendingVerification=null;
        final BleTarget target=dev==null?null:selectedBleTarget();
        final boolean pairFirst=!flashing&&target!=null&&dev.equals(target.device)
            &&BleDiscovery.repeaterOtaWindow(target.kind,target.advertisedName)
            &&dev.getBondState()!=BluetoothDevice.BOND_BONDED;
        final String targetEndpoint=dev==null?"tcp:"+address:"ble:"+dev.getAddress();
        if (op.equals("info")) {
            autoCheckedEndpoint = targetEndpoint;
            checkedDevice = null;
        }
        // Reading the selected MeshCore device must not interrupt discovery of other nodes.
        if (dev == null || !op.equals("info")) stopScan();
        busy=true;controls();
        startReport(pairFirst?"Введите PIN репитера в запросе Android. Если окно не видно, проверьте уведомления.":
            flashing?"Подключение к плате…":"Проверка устройства…");
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        if(flashing)beginProgress("Подключение к плате");
        if(dev==null)getPreferences(0).edit().putString("host",address).apply();
        final Uri selected=file;
        final FirmwareFormat format=FirmwareFormat.fromName(displayName);
        new Thread(()->{
            Ota.Device detected=null;
            OtaVerification.Expected expected=null;
            OtaVerification.Probe verify=null;
            try{
                byte[] image=flashing?readOtaFirmware(selected,format):null;
                // Request the Android PIN before service discovery and CCCD writes could time out.
                // Keep discovery of other nodes running; the selected device is captured above.
                if(pairFirst){
                    BlePort.waitForBond(this,dev);
                    line("Сопряжение завершено. Проверяем модель и параметры обновления…");
                }
                Ota.Port transport=dev==null?new TcpPort(address):BlePort.open(this,dev,false,this::line);
                try(Closeable session=(Closeable)transport){
                    Ota ota=new Ota(transport,this::line);
                    if(flashing){
                        if(dev==null){
                            TcpPort tcp=(TcpPort)transport;
                            java.net.InetAddress ip=tcp.socket.getInetAddress();
                            int port=tcp.socket.getPort();
                            verify=deadline->{
                                try(TcpPort probe=new TcpPort(ip,port,Ota.budget(deadline,3000))){
                                    return observe(targetEndpoint,probe,deadline);
                                }
                            };
                        }else{
                            verify=deadline->{
                                try(BlePort probe=BlePort.open(this,dev,false,message->{},deadline)){
                                    return observe(targetEndpoint,probe,deadline);
                                }
                            };
                        }
                        expected=ota.transfer(image,format==FirmwareFormat.MCFD,reportProgress(),true);
                    }else detected=ota.info();
                }
            }catch(Exception e){
                if(expected==null)line("Ошибка: "+e.getMessage());
            }finally{
                if(expected!=null)verifyOta(new PendingVerification(selected,expected,verify,targetEndpoint,""));
                else finishOperation(targetEndpoint,detected,op.equals("catalog"),null);
            }
        },"MeshCore-network").start();
    }
    void runOperation(UsbDevice target,String op){
        boolean flashing=!(op.equals("info")||op.equals("catalog"));
        String targetEndpoint="usb:"+target.getDeviceName();
        if(flashing)pendingVerification=null;
        final Uri selected=file;
        final FirmwareFormat format=FirmwareFormat.fromName(displayName);
        final EspBackupJob backupJob=op.equals("esp-backup")?pendingEspBackup:null;
        if(op.equals("esp-backup")&&(backupJob==null||!sameEspBackupTarget(backupJob)||
            backupJob.target.getDeviceId()!=target.getDeviceId()||!backupJob.target.getDeviceName().equals(target.getDeviceName()))){
            discardEspBackup();idle();noticeFirmware("Устройство сменилось. Выберите действие заново.");return;
        }
        final boolean manual = op.startsWith("flash-manual:");
        final boolean appReset=op.equals("reset-app-data");
        final boolean bootloader = op.equals("flash") || op.equals("reset") || appReset || manual || backupJob!=null;
        final boolean reset = op.equals("reset");
        final boolean direct = backupJob==null && !manual && bootloader && format==FirmwareFormat.BIN;
        final String selectedName=displayName;
        final byte[] confirmedBinHash=direct?inspectedBinHash:null;
        new Thread(()->{
            UsbDeviceConnection connection=null;
            Ota.Device detected=null;
            boolean installed=false;
            OtaVerification.Expected expected=null;
            OtaVerification.Probe verify=null;
            final String serial=flashing&&!bootloader?usbSerial(target):"";
            try{
                Ota.need(!op.equals("esp-backup")||(backupJob!=null
                    &&(backupJob.uri!=null||!backupJob.restore&&backupJob.useDefaultDownloads)),"Копирование отменено.");
                byte[] bytes=flashing&&backupJob==null?(direct?readFile(selected,16):readOtaFirmware(selected,format)):null;
                Ota.need(!appReset||direct,"Сброс настроек доступен только для отдельного BIN приложения ESP.");
                if(direct)Ota.need(confirmedBinHash!=null&&Arrays.equals(confirmedBinHash,Ota.digest(bytes)),
                    "Содержимое BIN изменилось. Выберите и подтвердите файл заново.");
                UsbSerialDriver driver=UsbSerialProber.getDefaultProber().probeDevice(target);
                if(driver==null||driver.getPorts().isEmpty())throw new IOException("Драйвер этого USB-устройства не найден.");
                connection=usb.openDevice(target);
                if(connection==null)throw new IOException("Не удалось открыть USB. Проверьте разрешение и кабель.");
                try(UsbSerialPort p=driver.getPorts().get(0)){
                    p.open(connection);p.setParameters(115200,8,UsbSerialPort.STOPBITS_1,UsbSerialPort.PARITY_NONE);
                    p.setRTS(false);p.setDTR(target.getVendorId()!=0x10c4);Thread.sleep(250);
                    EspInstall.Wire w=new EspInstall.Wire(){
                        public void dtr(boolean b)throws IOException{p.setDTR(b);} public void rts(boolean b)throws IOException{p.setRTS(b);}
                        public boolean adjustableBaud(){return true;}
                        public void baud(int speed)throws IOException{
                            try{p.setParameters(speed,8,UsbSerialPort.STOPBITS_1,UsbSerialPort.PARITY_NONE);}
                            catch(RuntimeException denied){throw new IOException("USB-адаптер не принял скорость "+speed+".",denied);}
                        }
                        public void write(byte[] data)throws IOException{p.write(data,10000);}
                        public int read(byte[] buffer,int ms)throws IOException{return p.read(buffer,ms);}
                    };
                    Ota session=new Ota(w,this::line);
                    if(bootloader){
                        EspInstall installer = new EspInstall(w, getAssets()::open, this::line,
                            target.getVendorId() == 0x303a && target.getProductId() == 0x1001);
                        Ota.Progress progress = reportProgress();
                        if (backupJob!=null) {
                            performEspBackup(installer,backupJob);
                        } else if (manual) {
                            String[] choice=op.split(":");
                            if(format!=FirmwareFormat.MCFW)throw new IOException("Ручной режим принимает только .mcfw.");
                            installer.installManual(bytes,Integer.parseInt(choice[1]),Integer.parseInt(choice[2]),progress);
                        } else if (reset && format == FirmwareFormat.MCFW) installer.installFactory(bytes, progress);
                        else if (direct) installer.installBin(selectedName,bytes,reset,appReset,progress);
                        else {
                            Ota.Device device;
                            try { device = session.info(); }
                            catch (java.net.SocketTimeoutException e) {
                                throw new IOException("Плата не ответила на запрос MeshCore-RS. Для первой установки .mcfw "
                                    + "поставьте галочку «Очистить память перед прошивкой» и подтвердите очистку.", e);
                            }
                            installer.install(bytes, device, reset, progress);
                        }
                        installed=true;
                    }else if(flashing){
                        verify=deadline->observeUsb(target,serial,deadline);
                        expected=session.transfer(bytes,format==FirmwareFormat.MCFD,reportProgress(),false);
                    }else if(op.equals("info")){
                        try { detected=session.usbInfoWithName(System.nanoTime()+2600000000L); }
                        catch(java.net.SocketTimeoutException e){
                            detected=usbTextModel(target,p);
                            if(detected==null)throw new IOException("Плата не ответила на USB-опрос. Модель можно выбрать вручную.",e);
                            line(detected.summary());
                        }
                    }else detected=session.info();
                }
            }catch(Exception e){
                if(expected==null)line("Ошибка: "+(e.getMessage()==null?e.toString():e.getMessage()));
            }finally{
                try { if(connection!=null)connection.close(); }
                finally {
                    if(expected!=null)verifyOta(new PendingVerification(selected,expected,verify,targetEndpoint,serial));
                    else if(backupJob!=null){
                        final boolean ok=installed;
                        runOnUiThread(()->{
                            if(isDestroyed())return;
                            checkedDevice=null;autoCheckedEndpoint=null;discardEspBackup();
                            if(ok)finishProgress(backupJob.restore?"Запись проверена":"Копия сохранена");
                            else failProgress();
                            idle();
                        });
                    }else finishOperation(targetEndpoint,detected,op.equals("catalog"),installed?selected:null);
                }
            }
        },"MeshCore-USB").start();
    }
    private static String usbSerial(UsbDevice device) {
        try {
            String serial=device.getSerialNumber();
            return serial==null?"":serial;
        }catch(SecurityException unavailable){return "";}
    }

    private OtaVerification.Observation observeUsb(UsbDevice original,String serial,long deadline)throws IOException{
        UsbDevice target=null;
        for(UsbDevice candidate:usb.getDeviceList().values()){
            if(candidate.getVendorId()!=original.getVendorId()||candidate.getProductId()!=original.getProductId()
                    ||isUsbDisk(candidate)||!usb.hasPermission(candidate))continue;
            boolean match=serial.isEmpty()?original.getDeviceName().equals(candidate.getDeviceName()):
                serial.equals(usbSerial(candidate));
            if(!match)continue;
            if(target!=null)throw new IOException("USB-плата не определена однозначно.");
            target=candidate;
        }
        if(target==null)throw new IOException("Исходное USB-устройство недоступно.");
        UsbSerialDriver driver=UsbSerialProber.getDefaultProber().probeDevice(target);
        if(driver==null||driver.getPorts().isEmpty())throw new IOException("USB-порт платы недоступен.");
        UsbDeviceConnection connection=usb.openDevice(target);
        if(connection==null)throw new IOException("Не удалось открыть USB-порт платы.");
        try(UsbSerialPort port=driver.getPorts().get(0)){
            port.open(connection);
            port.setParameters(115200,8,UsbSerialPort.STOPBITS_1,UsbSerialPort.PARITY_NONE);
            port.setRTS(false);
            port.setDTR(target.getVendorId()!=0x10c4);
            Ota.Port wire=new Ota.Port(){
                public void write(byte[] data)throws IOException{port.write(data,Ota.budget(deadline,1000));}
                public int read(byte[] buffer,int ms)throws IOException{
                    return port.read(buffer,Ota.budget(deadline,ms));
                }
            };
            return observe("usb:"+target.getDeviceName(),wire,deadline);
        }finally{connection.close();}
    }

    private OtaVerification.Observation observe(String endpoint,Ota.Port port,long deadline)throws IOException{
        Ota ota=new Ota(port,message->{});
        Ota.Device device=ota.info(deadline);
        byte[] identity=null;
        if(device.role==2){
            try{identity=ota.companionIdentity(deadline);}
            catch(IOException unsupported){/* Not every device exposes a companion key on the OTA link. */}
        }
        return new OtaVerification.Observation(endpoint,device,identity);
    }

    private boolean canRetryVerification(){
        if(pendingVerification==null||mode()==3||usesUf2Drive())return false;
        if(mode()!=0)return pendingVerification.endpoint.equals(endpoint());
        UsbDevice target=selectedUsbDevice();
        return target!=null&&usb.hasPermission(target)&&pendingVerification.endpoint.startsWith("usb:")
            &&(pendingVerification.serial.isEmpty()?pendingVerification.endpoint.equals(endpoint()):
                pendingVerification.serial.equals(usbSerial(target)));
    }

    private void retryVerification(PendingVerification retry){
        if(busy||isDestroyed()||retry==null)return;
        stopScan();
        busy=true;controls();
        startReport("Повторная проверка устройства…");
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        beginProgress("Переподключение и проверка сборки");
        new Thread(()->verifyOta(retry),"OTA-check").start();
    }

    private void verifyOta(PendingVerification verification){
        OtaVerification.Expected expected=verification.expected;
        Uri selected=verification.file;
        line("Проверяем сборку после перезагрузки…");
        runOnUiThread(()->{
            if(!isDestroyed()){
                trackingProgress=true;
                showProgress("Переподключение и проверка сборки",99);
            }
        });
        OtaVerification.Result result=OtaVerification.await(expected,verification.probe,32000,1200);
        runOnUiThread(()->{
            if(isDestroyed())return;
            boolean confirmed=result.state==OtaVerification.State.CONFIRMED;
            if(result.actual!=null&&result.state!=OtaVerification.State.WRONG_TARGET){
                checkedEndpoint=result.actual.endpoint;
                checkedDevice=result.actual.device;
            }else{
                checkedDevice=null;
            }
            if(confirmed){
                pendingVerification=null;
                if(selected!=null&&selected.equals(file)){file=null;showFile();}
                finishProgress("Обновлено до r"+expected.build);
                line("Обновлено до r"+expected.build+". Плата запустила нужную прошивку.");
                idle();
                return;
            }

            trackingProgress=false;
            clearProgress();
            String message=verificationMessage(expected,result);
            pendingVerification=verification;
            line(message);
            idle();
            new AlertDialog.Builder(this).setTitle("Обновление не подтверждено")
                .setMessage(message+"\n\nКнопка «Проверить снова» только читает сборку и не повторяет прошивку.")
                .setNegativeButton("Закрыть",null)
                .setPositiveButton("Проверить снова",(dialog,which)->retryVerification(verification)).show();
        });
    }

    private static String verificationMessage(OtaVerification.Expected expected,OtaVerification.Result result){
        if(result.state==OtaVerification.State.WRONG_TARGET)
            return "После перезагрузки ответило другое устройство или другая роль. Проверьте подключение.";
        if(result.state==OtaVerification.State.DIFFERENT_BUILD)
            return "Плата запустила r"+(result.actual.device.build&0xffffffffL)+", ожидалась r"+expected.build
                +". Новая сборка не подтверждена; возможен откат.";
        if(!expected.signed||expected.build==0)
            return "У файла нет номера сборки. Автоматически подтвердить результат нельзя.";
        if(result.actual!=null && (result.actual.device.build&0xffffffffL)==expected.build)
            return "Плата сообщила r"+expected.build+", но не удалось сверить образ или идентификатор устройства.";
        return "Не удалось подтвердить запуск r"+expected.build
            +". Если нужно, откройте Bluetooth на плате или проверьте USB/Wi-Fi и повторите проверку.";
    }
    byte[] readOtaFirmware(Uri selected,FirmwareFormat format)throws IOException{
        Ota.need(selected!=null&&format!=null&&format!=FirmwareFormat.UF2,"Выберите файл .mcfw, .mcfd или .bin.");
        byte[] firmware=readFile(selected);
        if(format==FirmwareFormat.MCFW||format==FirmwareFormat.MCFD)
            Ota.need(firmware.length>=54&&firmware[0]=='M'&&firmware[1]=='C'&&firmware[2]=='F'&&firmware[3]=='W',
                "Файл не содержит заголовок прошивки MeshCore-RS.");
        return firmware;
    }
    void idle(){
        discardEspBackup();
        if (busy) saveJournal();
        reportFile = "";
        busy=false;getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);refresh();
    }
    void finishOperation(String targetEndpoint,Ota.Device detected,boolean catalog,Uri installedFile){
        runOnUiThread(()->{
            if(isDestroyed())return;
            if(detected!=null){
                checkedEndpoint=targetEndpoint;
                checkedDevice=detected;
                if(detected.textOnly&&targetEndpoint!=null&&targetEndpoint.startsWith("usb:"))
                    usbModelLabels.put(targetEndpoint.substring(4),detected.model);
            }
            if(installedFile!=null&&installedFile.equals(file)){
                file=null;
                showFile();
                if(Objects.equals(checkedEndpoint,targetEndpoint))checkedDevice=null;
            }
            if(installedFile!=null)finishProgress("Запись завершена");
            else failProgress();
            idle();
            Uri pendingUpdate = pendingWirelessUpdate;
            pendingWirelessUpdate = null;
            if (pendingUpdate != null && detected != null && pendingUpdate.equals(file)
                && Objects.equals(targetEndpoint, endpoint())) {
                ask("update");
            }
            if(catalog && detected!=null){
                if(!Objects.equals(targetEndpoint,endpoint())){
                    line("Устройство сменилось. Снова нажмите «Из GitHub».");return;
                }
                try{loadReleases(FirmwareReleases.Target.ota(detected));}
                catch(IOException e){line(e.getMessage());}
            }
        });
    }
    private FirmwareReleases.Source catalogSource=FirmwareReleases.Source.MESHCORE_RS;

    private View deviceUpdateCard;
    private TextView deviceUpdateSummary;
    private Button deviceUpdateInstall,deviceUpdateArchive,devicePrepareOffline;
    private DeviceFirmware catalogDevice;
    private CatalogSelection attachedCatalog;
    private final EnumMap<FirmwareReleases.Source,Boolean> recommendationState=new EnumMap<>(FirmwareReleases.Source.class);
    private FirmwareReleases.Target catalogTarget;
    private FirmwareReleases.Source deviceCatalogSource=FirmwareReleases.Source.MESHCORE_RS;
    private FirmwareReleases.Catalog deviceCatalog=new FirmwareReleases.Catalog(Collections.emptyList(),false);

    private static final class CatalogSelection {
        final DeviceFirmware context;
        final Uri file;
        CatalogSelection(DeviceFirmware context,Uri file){this.context=context;this.file=file;}
    }

    boolean recommendationsEnabled(FirmwareReleases.Source source){
        return !Boolean.FALSE.equals(recommendationState.get(source));
    }

    void setRecommendations(FirmwareReleases.Source source,boolean enabled){
        recommendationState.put(source,enabled);
        renderDeviceCatalog();
    }

    DeviceFirmware catalogRecommendationContext(){return currentFirmware();}

    private DeviceFirmware currentFirmware(){
        if(mode()==3||usesUf2Drive())return null;
        Ota.Device device=checkedDeviceForSelection();
        String selected=endpoint();
        if(device==null||device.textOnly||selected==null||device.board<=0||
                device.board>=FirmwareLibrary.MODELS.length||
                (device.role!=FirmwareReleases.REPEATER&&device.role!=FirmwareReleases.COMPANION)||
                device.build==0)return null;
        return new DeviceFirmware(selected,mode(),device);
    }

    private boolean sameFirmware(DeviceFirmware context){
        return context!=null&&!usesUf2Drive()&&context.matches(endpoint(),mode(),checkedDeviceForSelection());
    }

    private boolean allowCatalogWrite(CatalogSelection selection){
        if(selection==null)return true;
        if(!busy&&sameFirmware(selection.context)&&Objects.equals(selection.file,file))return true;
        noticeFirmware("Плата или файл изменились. Проверьте устройство и выберите обновление заново.");
        return false;
    }

    private void noticeFirmware(String message){
        new AlertDialog.Builder(this).setTitle("Прошивка").setMessage(message)
            .setPositiveButton("Закрыть",null).show();
    }

    private void renderDeviceCatalog(){
        if(deviceUpdateCard==null)return;
        DeviceFirmware current=currentFirmware();
        devicePrepareOffline.setVisibility(current==null?View.GONE:View.VISIBLE);
        devicePrepareOffline.setEnabled(!busy);
        boolean valid=sameFirmware(catalogDevice)&&recommendationsEnabled(deviceCatalogSource);
        deviceUpdateCard.setVisibility(valid?View.VISIBLE:View.GONE);
        if(!valid)return;
        FirmwareReleases.Asset stable=catalogDevice.stableRecommendation(deviceCatalog.assets,deviceCatalogSource);
        String result=stable==null?(deviceCatalog.latestInstalled?
            "Установлена последняя версия":missingFirmwareText(catalogDevice,false)):
            (stable.format==FirmwareFormat.MCFD?"":catalogDevice.currentBuild()+" → r"+stable.build+" · ")+
                ReleasePicker.details(stable)+"\n"+
                (catalogDevice.device.version.isEmpty()?"":catalogDevice.device.version+" → ")+stable.tag+
                "\nФайл проверится перед подтверждением.";
        deviceUpdateSummary.setText(deviceCatalogSource.label+"\n"+catalogDevice.label()+"\n"+result);
        deviceUpdateInstall.setVisibility(stable==null?View.GONE:View.VISIBLE);
        deviceUpdateInstall.setEnabled(!busy);
        deviceUpdateArchive.setEnabled(!busy);
    }

    private String missingFirmwareText(DeviceFirmware context,boolean offline){
        if(context.mode==1&&context.device.roots==0)
            return "Для Wi-Fi / TCP нужен доверенный ключ выпуска.";
        String where=offline?"В офлайн-библиотеке":"В каталоге";
        if(FirmwareReleases.usesInPlaceDelta(context.device.board,context.device.build&0xffffffffL))
            return where+" нет подходящей дельты для "+context.currentBuild()+".";
        return where+" нет подходящего обновления для "+context.currentBuild()+".";
    }

    private void showCatalogArchive(){
        if(busy||!sameFirmware(catalogDevice))return;
        DeviceFirmware context=catalogDevice;
        new ReleasePicker(this,catalogTarget,deviceCatalog,deviceCatalogSource,context,asset->{
            if(sameFirmware(context))downloadRelease(asset);
            else noticeFirmware("Плата изменилась. Откройте каталог заново.");
        }).show();
    }

    private void startSuggestedUpdate(){
        if(busy||!sameFirmware(catalogDevice))return;
        FirmwareReleases.Asset stable=catalogDevice.stableRecommendation(deviceCatalog.assets,deviceCatalogSource);
        if(stable!=null)downloadForDevice(catalogDevice,stable,true);
    }

    private static final class ReadyForDevice {
        final File file;
        final Ota.Image image;
        final String label;
        ReadyForDevice(File file,Ota.Image image,String label){this.file=file;this.image=image;this.label=label;}
    }

    private ReadyForDevice validateForDevice(DeviceFirmware context,FirmwareFormat format,long build,long base,
                                             File downloaded,String label)throws Exception{
        byte[] bytes=readOtaFirmware(Uri.fromFile(downloaded),format);
        return new ReadyForDevice(downloaded,context.checkPayload(format,build,base,bytes),label);
    }

    private void downloadForDevice(DeviceFirmware context,FirmwareReleases.Asset asset,boolean updateAfterDownload){
        if(busy||asset.prerelease||!context.offers(asset)||!sameFirmware(context))return;
        withDownloadsAccess(()->downloadForDeviceReady(context,asset,updateAfterDownload));
    }

    private void downloadForDeviceReady(DeviceFirmware context,FirmwareReleases.Asset asset,boolean updateAfterDownload){
        if(busy||!sameFirmware(context))return;
        libraryWork("Загрузка подходящей прошивки…",true,"Прошивка проверена и сохранена",()->{
            File downloaded=storeWithPublicCopy(asset,reportProgress());
            return validateForDevice(context,asset.format,asset.build,asset.base,downloaded,
                "r"+asset.build+" · "+ReleasePicker.details(asset));
        },ready->{
            if(!sameFirmware(context)){
                noticeFirmware("Файл сохранён, но устройство изменилось. Обновление не запущено.");
                return;
            }
            selectReadyFirmware(context,ready,updateAfterDownload);
            if(!updateAfterDownload)line("Совместимый файл выбран. Запись не выполнялась.");
        });
    }

    private void selectReadyFirmware(DeviceFirmware context,ReadyForDevice ready,boolean confirmUpdate){
        if(busy||!sameFirmware(context)){
            noticeFirmware("Плата изменилась. Сначала проверьте устройство.");
            return;
        }
        file=Uri.fromFile(ready.file);
        attachedCatalog=new CatalogSelection(context,file);
        if(context.mode==1||context.mode==2){
            inspectedFile=file;
            inspectedImage=ready.image;
            inspectionError="";
        }
        showFile();controls();
        if(confirmUpdate)ask("update",new CatalogSelection(context,file));
    }

    private void prepareDeviceOffline(){
        DeviceFirmware context=currentFirmware();
        if(context==null||busy)return;
        FirmwareReleases.Source source=sameFirmware(catalogDevice)?deviceCatalogSource:FirmwareReleases.Source.MESHCORE_RS;
        libraryWork("Проверка офлайн-библиотеки для этой платы…",false,()->{
            FirmwareLibrary.Saved saved=FirmwareLibrary.saved(firmwareDirectory(),context.mode,false,
                context.device.board,context.device,source);
            for(FirmwareLibrary.Entry entry:saved.files){
                if(entry.prerelease||entry.exportOnly||entry.format==FirmwareFormat.UF2||!entry.issue.isEmpty())continue;
                try{
                    File checked=FirmwareLibrary.verify(entry,firmwareDirectory());
                    return validateForDevice(context,entry.format,entry.build,entry.base,checked,entry.label());
                }catch(Exception invalid){/* Corrupt or mismatched files cannot mark the node ready. */}
            }
            return null;
        },ready->{
            if(!sameFirmware(context))return;
            AlertDialog.Builder dialog=new AlertDialog.Builder(this).setTitle("Офлайн для этой платы")
                .setNegativeButton("Закрыть",null);
            String device=context.label()+" · "+context.currentBuild()+"\n\n";
            if(ready!=null){
                dialog.setMessage(device+"Подходящая прошивка проверена и сохранена. Интернет не нужен.\n"+ready.label)
                    .setPositiveButton("Обновить из файла",(d,w)->selectReadyFirmware(context,ready,true));
            }else{
                dialog.setMessage(device+missingFirmwareText(context,true));
                if(sameFirmware(catalogDevice)){
                    FirmwareReleases.Asset stable=context.stableRecommendation(deviceCatalog.assets);
                    if(stable!=null)dialog.setPositiveButton("Скачать один файл",(d,w)->downloadForDevice(context,stable,false));
                }else if(context.mode!=1||context.device.roots>0){
                    dialog.setPositiveButton("Найти в GitHub",(d,w)->{
                        if(sameFirmware(context))chooseReleaseFrom(FirmwareReleases.Source.MESHCORE_RS);
                    });
                }
            }
            dialog.show();
        });
    }


    void chooseRelease(){
        if(!busy)chooseNormalReleaseSource();
    }

    private void chooseNormalReleaseSource(){
        new AlertDialog.Builder(this).setTitle("Источник прошивок")
            .setItems(FirmwareReleases.Source.labels(),
                (dialog,index)->chooseReleaseFrom(FirmwareReleases.Source.values()[index]))
            .setNegativeButton("Отмена",null).show();
    }

    private void chooseReleaseFrom(FirmwareReleases.Source source){
        if(busy)return;
        if(source.external()){
            libraryWork("Загрузка списка выпусков "+source.label+"…",false,()->ExternalFirmware.load(source),
                files->{if(externalFirmwareScreen())FirmwareLibraryDialogs.showExternal(this,files,source);});
            return;
        }
        if(source==FirmwareReleases.Source.OMCASM||
            (isWifiWeb()? !WifiOtaPage.supportsBoard(webBoard()): mode()!=0&&
                (mode()==3?selectedDfuBoard()==null:currentFirmware()==null))){
            libraryWork("Загрузка списка выпусков "+source.label+"…",false,()->FirmwareLibrary.versions(source),
                versions->{if(externalFirmwareScreen())FirmwareLibraryDialogs.showUsbCatalog(this,versions,source,null);});
            return;
        }
        catalogSource=source;
        if(isWifiWeb()){
            if(WifiOtaPage.supportsBoard(webBoard()))loadReleases(FirmwareReleases.Target.webRepeater(webBoard()));
            return;
        }
        if(usesUf2Drive()){selectUf2Drive(CATALOG_UF2);return;}
        if(mode()==0){
            libraryWork("Загрузка списка выпусков "+source.label+"…",false,()->FirmwareLibrary.versions(source),
                versions->{if(factoryScreen())FirmwareLibraryDialogs.showUsbCatalog(this,versions,source,checkedDeviceForSelection());});
            return;
        }
        if(mode()!=3){ask("catalog");return;}
        DfuBoard board=selectedDfuBoard();
        if(board!=null)loadReleases(FirmwareReleases.Target.uf2(board));
    }
    boolean externalFirmwareScreen(){return !busy&&!isDestroyed();}

    CatalogDownload externalCatalogContext(){return new CatalogDownload(null);}

    private CatalogDownload attachedExternalUsb;
    private Uri attachedExternalUsbFile;

    private boolean checkAttachedExternalUsb(){
        if(!Objects.equals(file,attachedExternalUsbFile)||attachedExternalUsb==null||attachedExternalUsb.current())return true;
        line("Выбранный USB-порт сменился. Скачайте или выберите файл заново.");
        return false;
    }

    private CatalogDownload attachedExternalNrf;
    private Uri attachedExternalNrfFile;

    private boolean checkAttachedExternalNrf(){
        if(!Objects.equals(file,attachedExternalNrfFile)||attachedExternalNrf==null)return true;
        if(attachedExternalNrf.current())return true;
        line("Загрузчик сменился. Скачайте файл заново для выбранной платы.");
        return false;
    }

    void downloadExternal(ExternalFirmware.FileEntry asset,ExternalFirmware.NrfTarget nrf,CatalogDownload shown){
        if(!externalFirmwareScreen())return;
        CatalogDownload request=new CatalogDownload(null);
        Ota.Device esp=factoryScreen()?checkedDeviceForSelection():null;
        ExternalFirmware.NrfTarget exact=(mode()==0||mode()==3)&&nrf!=null&&shown.current()&&request.nrfFamily().equals(nrf.family)?nrf:null;
        withDownloadsAccess(()->{
            if(!request.current()||!externalFirmwareScreen())return;
            libraryWork("Скачивание из "+asset.source.label,true,"Файл сохранён",
                ()->ExternalFirmware.saveForUsb(this,asset,esp,exact,reportProgress()),
                saved->{
                    line("Файл сохранён: "+saved.path);
                    if(saved.ready==null){line("Файл не выбран. "+saved.issue);return;}
                    if(!request.current()||!externalFirmwareScreen()){line("Порт или режим изменились. Файл не выбран.");return;}
                    file=Uri.fromFile(saved.ready);
                    boolean isNrf=ExternalFirmware.hasExactNrfTarget(asset,exact);
                    attachedExternalNrf=isNrf?request:null;
                    attachedExternalNrfFile=isNrf?file:null;
                    attachedExternalUsb=isNrf?null:request;
                    attachedExternalUsbFile=isNrf?null:file;
                    attachedCatalog=request.active==null?null:new CatalogSelection(request.active,file);
                    showFile();controls();
                    line("Совместимый файл выбран для "+(isNrf?"загрузчика nRF52":"USB")+". Запись не выполнялась.");
                });
        });
    }

    void loadReleases(FirmwareReleases.Target target){
        FirmwareReleases.Source source=catalogSource;
        DeviceFirmware requestedDevice=target.uf2||target.webRepeater||target.factory?null:currentFirmware();
        String selectedEndpoint=endpoint();
        int diskGeneration=usbDiskGeneration;
        stopScan();busy=true;controls();line("Загрузка выпусков для "+target.model+"…");
        beginProgress("Загрузка списка выпусков");
        new Thread(()->{
            try{
                FirmwareReleases.Catalog catalog=FirmwareReleases.load(target,source);
                runOnUiThread(()->{
                    if(isDestroyed())return;
                    clearProgress();
                    idle();
                    boolean changed=target.uf2?mode()==0&&usbDiskGeneration!=diskGeneration:
                        !Objects.equals(selectedEndpoint,endpoint());
                    if(changed||target.factory&&!factoryScreen()||(requestedDevice!=null&&!sameFirmware(requestedDevice))){
                        noticeFirmware("Устройство сменилось. Снова нажмите «Из GitHub».");
                        return;
                    }
                    DeviceFirmware confirmed=!target.uf2&&sameFirmware(requestedDevice)?requestedDevice:null;
                    if(confirmed!=null){
                        catalogDevice=confirmed;catalogTarget=target;deviceCatalog=catalog;deviceCatalogSource=source;
                        renderDeviceCatalog();
                    }
                    new ReleasePicker(this,target,catalog,source,confirmed,asset->{
                        if(!target.factory||factoryScreen())downloadRelease(asset,target);
                    }).show();
                });
            }catch(Exception e){line("Каталог GitHub: "+e.getMessage());runOnUiThread(()->{if(!isDestroyed()){failProgress();idle();}});}
        },"Firmware-releases").start();
    }
    void downloadRelease(FirmwareReleases.Asset asset){downloadRelease(asset,null);}

    final class CatalogDownload {
        final FirmwareReleases.Target expected;
        final DeviceFirmware active=currentFirmware();
        final Ota.Device usbDetected=mode()==0?checkedDeviceForSelection():null;
        final int transport=mode(),generation=usbDiskGeneration;
        final boolean web=isWifiWeb();
        final int board=web?webBoard():0;
        final DfuBoard loader=transport==3?selectedDfuBoard():uf2Drive==null?null:uf2Drive.info.board;
        final String endpoint=MainActivity.this.endpoint();
        final String usbPort=usbSelectionKey(selectedUsbDevice());
        final boolean uf2Mode=transport==0&&usesUf2Drive();
        final Uf2Drive disk=uf2Mode?uf2Drive:null;
        final int bleEpoch=bleDiscoveryEpoch;
        final BleTarget bleLoader=transport==3?selectedBleTarget():null;

        String nrfFamily(){
            if(bleLoader!=null&&bleLoader.kind==BleDiscovery.Kind.DFU&&bleLoader.board!=null)
                return ExternalFirmware.nrfFamily(bleLoader.board,null);
            if(disk==null)return "";
            try{disk.info.checkFirmwareName("");}catch(IOException incompatible){return "";}
            return ExternalFirmware.nrfFamily(disk.info.board,disk.info);
        }

        CatalogDownload(FirmwareReleases.Target expected){this.expected=expected;}

        private boolean sameBleLoader(){
            BleTarget now=selectedBleTarget();
            return bleLoader==null?now==null:now!=null&&now.device.equals(bleLoader.device)&&
                now.board==bleLoader.board&&now.kind==bleLoader.kind;
        }

        boolean current(){
            return transport==mode()&&web==isWifiWeb()&&(!web||webBoard()==board)&&
                (transport!=0||uf2Mode==usesUf2Drive()&&generation==usbDiskGeneration&&
                    Objects.equals(usbPort,usbSelectionKey(selectedUsbDevice())))&&
                (disk==null||usesUf2Drive()&&uf2Drive!=null&&disk.tree.equals(uf2Drive.tree)&&disk.info.sameAs(uf2Drive.info))&&
                (transport!=3||loader==selectedDfuBoard()&&bleEpoch==bleDiscoveryEpoch&&sameBleLoader())&&Objects.equals(endpoint,MainActivity.this.endpoint())&&
                (active==null||sameFirmware(active));
        }
    }

    private void downloadRelease(FirmwareReleases.Asset asset,FirmwareReleases.Target expected){
        if(busy)return;
        CatalogDownload context=new CatalogDownload(expected);
        withDownloadsAccess(()->downloadReleaseReady(asset,context));
    }

    private ReadyForDevice checkDownloadedAttachment(FirmwareReleases.Asset asset,CatalogDownload context,File downloaded)throws Exception{
        FirmwareReleases.Target target=context.expected;
        if(asset.source==FirmwareReleases.Source.OMCASM&&asset.format==FirmwareFormat.BIN){
            Ota.need(FirmwareLibrary.canSelectOmcasmEspBin(asset.source,asset.format,asset.board,
                context.transport,context.uf2Mode,context.web),
                "BIN приложения ESP можно выбрать только в USB, не в режиме диска UF2.");
            EspInstall.inspectBin(asset.name,readFile(Uri.fromFile(downloaded),16));
            return new ReadyForDevice(downloaded,null,asset.tag);
        }
        Ota.need(asset.format.supportsMode(context.transport),"Формат не подходит для текущего подключения.");
        if(target!=null){
            Ota.need(FirmwareReleases.BOARDS[asset.board].equals(target.board)&&
                (target.uf2||asset.role==target.role),"Файл для другой платы или роли.");
        }
        Uri location=Uri.fromFile(downloaded);
        if(context.web){
            Ota.need(FirmwareReleases.webRepeaterAsset(asset,context.board),"Нужен полный образ выбранного репитера.");
            WifiOtaUpload.validate(readFile(location),context.board);
        }else if(asset.format==FirmwareFormat.UF2){
            Ota.need(context.loader!=null&&FirmwareReleases.BOARDS[asset.board].equals(context.loader.releaseName),
                "Сначала укажите совместимый nRF-загрузчик.");
        }else if(target!=null&&target.factory){
            Ota.need(context.active==null||context.active.device.board==asset.board&&context.active.device.role==asset.role,
                "Подтверждённая плата или роль отличается от выбранной.");
            EspInstall.requireManualTarget(readOtaFirmware(location,asset.format),asset.board,asset.role);
        }else if(context.active!=null){
            return validateForDevice(context.active,asset.format,asset.build,asset.base,downloaded,asset.tag);
        }else{
            // A full container may be prepared without discovering a USB board.
            // Do not assume compatibility of a delta, BLE file or bootloader image.
            Ota.need(context.transport==0&&asset.format==FirmwareFormat.MCFW,
                "Совместимость без проверки устройства не подтверждена.");
            FirmwareReleases.validateFirmware(asset.format,asset.board,asset.role,asset.build,
                readOtaFirmware(location,asset.format));
        }
        return new ReadyForDevice(downloaded,null,asset.tag);
    }

    private void downloadReleaseReady(FirmwareReleases.Asset asset,CatalogDownload context){
        if(busy||!context.current())return;
        busy=true;controls();line("Загрузка "+asset.name+"…");
        beginProgress("Подключение к GitHub");
        new Thread(()->{
            try{
                File downloaded=storeWithPublicCopy(asset,reportProgress());
                ReadyForDevice selected=null;
                String reason="";
                try{selected=checkDownloadedAttachment(asset,context,downloaded);}
                catch(Exception incompatible){reason=incompatible.getMessage()==null?"Совместимость не подтверждена.":incompatible.getMessage();}
                final ReadyForDevice ready=selected;
                final String issue=reason;
                runOnUiThread(()->{
                    if(isDestroyed())return;
                    finishProgress("Прошивка загружена");
                    if(!context.current()){
                        line("Файл сохранён. Плата или режим изменились, файл не выбран.");
                    }else if(ready==null){
                        line("Файл сохранён без выбора. "+issue);
                    }else{
                        file=Uri.fromFile(ready.file);
                        attachedCatalog=ready.image!=null&&context.active!=null?new CatalogSelection(context.active,file):null;
                        if(ready.image!=null&&(context.transport==1||context.transport==2)){
                            inspectedFile=file;inspectedImage=ready.image;inspectionError="";
                        }
                        showFile();
                        line("Файл выбран для текущего режима. Запись не выполнялась.");
                        if(FirmwareLibrary.isOmcasmEspBin(asset.source,asset.format,asset.board))
                            warnCatalogBinMismatch(context.usbDetected,asset.board,asset.role);
                    }
                    idle();
                });
            }catch(Exception e){line("Ошибка загрузки: "+e.getMessage());runOnUiThread(()->{if(!isDestroyed()){failProgress();idle();}});}
        },"Firmware-download").start();
    }

    private File firmwareDirectory(){return new File(getFilesDir(),"firmware");}

    private void withDownloadsAccess(Runnable task){
        if(!OperationLog.canSave(this)&&Build.VERSION.SDK_INT<29&&!askedForFirmwarePermission){
            askedForFirmwarePermission=true;
            pendingFirmwarePermission=task;
            requestPermissions(new String[]{Manifest.permission.WRITE_EXTERNAL_STORAGE},FIRMWARE_STORAGE_PERMISSION);
        }else if(pendingFirmwarePermission==null)task.run();
    }

    private File storeWithPublicCopy(FirmwareReleases.Asset asset,Ota.Progress progress)throws Exception{
        FirmwareLibrary.Result result=FirmwareLibrary.store(asset,firmwareDirectory(),progress);
        try{publishStoredAsset(asset,result);}
        catch(Exception error){
            line("Прошивка сохранена в офлайн-библиотеке, но не в «Загрузках»: "+error.getMessage());
        }
        return result.file;
    }

    private void publishStoredAsset(FirmwareReleases.Asset asset,FirmwareLibrary.Result result)throws Exception{
        FirmwareLibrary.Entry entry=FirmwareLibrary.readEntry(
            new File(result.file.getParentFile(),result.file.getName()+".json"),asset.source);
        if(entry==null)throw new IOException("Не найдена проверенная запись прошивки.");
        PublicFirmwareDownloads.copy(this,entry,firmwareDirectory());
    }

    private int mirrorSourceToDownloads(FirmwareReleases.Source source){
        int skipped=0;
        List<FirmwareLibrary.Entry> entries=FirmwareLibrary.entries(firmwareDirectory(),source);
        if(!OperationLog.canSave(this))return entries.size();
        for(FirmwareLibrary.Entry entry:entries){
            try{PublicFirmwareDownloads.copy(this,entry,firmwareDirectory());}
            catch(Exception unavailable){skipped++;}
        }
        return skipped;
    }

    void openFirmwareDownloads(FirmwareReleases.Source source){
        if(busy)return;
        try{
            startActivity(PublicFirmwareDownloads.folderIntent(source));
            return;
        }catch(RuntimeException unavailable){/* Some file managers reject folder intents. */}
        String path="Путь к прошивкам: "+PublicFirmwareDownloads.sourcePath(source)+".";
        appendJournalLine(path);
        Toast.makeText(this,path,Toast.LENGTH_LONG).show();
        try{startActivityForResult(PublicFirmwareDownloads.browseIntent(source),SELECT_FIRMWARE);}
        catch(RuntimeException unavailable){
            try{startActivity(new Intent(android.app.DownloadManager.ACTION_VIEW_DOWNLOADS));}
            catch(RuntimeException ignored){/* Path was shown; there may be no file manager. */}
        }
    }


    private interface LibraryResult<T>{void accept(T result);}

    private <T> void libraryWork(String caption,boolean transfer,java.util.concurrent.Callable<T> task,LibraryResult<T> result){
        libraryWork(caption,transfer,"Набор сохранён",task,result);
    }

    private <T> void libraryWork(String caption,boolean transfer,String success,
                                 java.util.concurrent.Callable<T> task,LibraryResult<T> result){
        if(busy)return;
        stopScan();busy=true;controls();startReport(caption);
        if(transfer)beginProgress(caption);
        new Thread(()->{
            try{
                T value=task.call();
                runOnUiThread(()->{
                    if(isDestroyed())return;
                    if(transfer)finishProgress(success);
                    idle();
                    result.accept(value);
                });
            }catch(Exception error){
                line("Библиотека прошивок. "+(error.getMessage()==null?error.toString():error.getMessage()));
                runOnUiThread(()->{if(!isDestroyed()){failProgress();idle();}});
            }
        },"Firmware-library").start();
    }

    void openLibrary(){
        if(busy)return;
        new AlertDialog.Builder(this).setTitle("Офлайн-библиотека")
            .setItems(FirmwareReleases.Source.labels(),
                (dialog,index)->openLibrary(FirmwareReleases.Source.values()[index]))
            .setNegativeButton("Закрыть",null).show();
    }

    private int libraryLoaderBoard(){
        DfuBoard model=mode()==3?selectedDfuBoard():
            mode()==0&&uf2Drive!=null&&usesUf2Drive()?uf2Drive.info.board:null;
        return model==null?0:Math.max(0,Arrays.asList(FirmwareReleases.BOARDS).indexOf(model.releaseName));
    }

    void openLibrary(FirmwareReleases.Source source){
        withDownloadsAccess(()->openLibraryReady(source));
    }

    private void openLibraryReady(FirmwareReleases.Source source){
        int mode=mode();
        boolean disk=mode==0&&uf2Drive!=null&&usesUf2Drive();
        boolean web=isWifiWeb();
        int board=web?webBoard():libraryLoaderBoard();
        Ota.Device device=mode!=3&&!disk&&!web&&Objects.equals(checkedEndpoint,endpoint())?checkedDevice:null;
        libraryWork("Чтение сохранённых прошивок…",false,
            ()->{
                int skipped=mirrorSourceToDownloads(source);
                if(skipped>0)line("Не скопировано в системные «Загрузки»: "+skipped+
                    ". Проверьте разрешение, свободное место и целостность файлов.");
                return FirmwareLibrary.saved(firmwareDirectory(),mode,disk,board,device,source,web);
            },
            saved->FirmwareLibraryDialogs.showSaved(this,saved,source));
    }

    void loadLibraryVersions(FirmwareReleases.Source source){
        if(source.external()){chooseReleaseFrom(source);return;}
        libraryWork("Загрузка списка выпусков "+source.label+"…",false,()->FirmwareLibrary.versions(source),
            versions->FirmwareLibraryDialogs.showVersions(this,versions,source));
    }

    void downloadLibrary(List<FirmwareReleases.Asset> files,FirmwareReleases.Source source){
        if(files.isEmpty())return;
        withDownloadsAccess(()->libraryWork("Загрузка офлайн-набора",true,()->{
            int[] skipped={0};
            int downloaded=FirmwareLibrary.sync(files,firmwareDirectory(),reportProgress(),(asset,stored)->{
                try{publishStoredAsset(asset,stored);}
                catch(Exception unavailable){skipped[0]++;}
            });
            if(skipped[0]>0)line("Офлайн-набор сохранён, но в «Загрузки» не скопировано: "+skipped[0]+".");
            return downloaded;
        },downloaded->{
            line("Скачано: "+downloaded+". Уже в библиотеке: "+(files.size()-downloaded)+".");
            openLibraryReady(source);
        }));
    }

    private void warnCatalogBinMismatch(Ota.Device detected,int board,int role){
        if(detected!=null&&!detected.textOnly&&
            (detected.board>0&&detected.board!=board||
             (detected.role==FirmwareReleases.REPEATER||detected.role==FirmwareReleases.COMPANION)&&detected.role!=role))
            line("Опрос показал другую модель или роль. Перед прошивкой сверьте маркировку платы и выбранный файл.");
    }

    void chooseSavedFirmware(FirmwareLibrary.Entry entry){
        if(!entry.enabled||busy)return;
        if(!entry.exportOnly&&isWifiWeb()&&(!WifiOtaPage.supportsBoard(webBoard())||entry.format!=FirmwareFormat.MCFW||
            entry.board!=webBoard()||entry.role!=FirmwareReleases.REPEATER)){
            noticeFirmware("Выберите полный .mcfw для указанной модели и роли «репитер».");return;
        }
        if(entry.exportOnly){
            pendingOfflineExport=entry;
            busy=true;controls();
            Intent output=new Intent(Intent.ACTION_CREATE_DOCUMENT).setType("application/octet-stream");
            output.addCategory(Intent.CATEGORY_OPENABLE);
            output.putExtra(Intent.EXTRA_TITLE,entry.file.getName());
            try{startActivityForResult(output,EXPORT_OFFLINE_FIRMWARE);}
            catch(RuntimeException error){pendingOfflineExport=null;line("Не удалось открыть выбор места сохранения.");idle();}
            return;
        }
        final CatalogDownload espBin=FirmwareLibrary.isOmcasmEspBin(entry.source,entry.format,entry.board)?
            new CatalogDownload(null):null;
        libraryWork("Проверка сохранённого файла…",false,()->FirmwareLibrary.verify(entry,firmwareDirectory()),saved->{
            if(espBin!=null&&(!espBin.current()||!FirmwareLibrary.canSelectOmcasmEspBin(entry.source,entry.format,
                entry.board,espBin.transport,espBin.uf2Mode,espBin.web))){
                noticeFirmware("Порт или режим изменились. Откройте библиотеку заново.");
                return;
            }
            if(entry.source==FirmwareReleases.Source.OMCASM&&entry.format==FirmwareFormat.UF2
                &&!FirmwareLibrary.canUseOmcasmUf2(entry,mode(),libraryLoaderBoard())){
                noticeFirmware("Загрузчик изменился. Откройте библиотеку заново, чтобы выбрать или экспортировать файл.");
                return;
            }
            file=Uri.fromFile(saved);showFile();controls();
            line("Выбрана сохранённая прошивка "+entry.file.getName()+".");
            if(espBin!=null)warnCatalogBinMismatch(espBin.usbDetected,entry.board,entry.role);
        });
    }

    @Override public void onBackPressed(){
        if(journal.isExpanded())journal.setExpanded(false);
        else if(busy)Toast.makeText(this,"Дождитесь завершения операции.",Toast.LENGTH_SHORT).show();
        else super.onBackPressed();
    }
    @Override protected void onStop(){
        cancelWifiDiscovery();
        super.onStop();
    }

    @Override protected void onDestroy(){
        discardEspBackup();
        if(console!=null)console.detach();
        cancelWifiDiscovery();
        stopScan();
        handler.removeCallbacksAndMessages(null);
        unregisterReceiver(permissionReceiver);unregisterReceiver(devicesReceiver);
        super.onDestroy();
    }
}

