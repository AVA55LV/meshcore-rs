package ru.ommesh.otg;

import android.content.Context;
import android.net.nsd.NsdManager;
import android.net.nsd.NsdServiceInfo;
import android.net.wifi.WifiManager;
import android.os.Handler;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

/** Bounded, foreground-only DNS-SD. Does not open TCP connections. */
final class CompanionDiscovery implements NsdManager.DiscoveryListener {
    interface Finished {void accept(List<CompanionAnnouncement> found,String issue);}
    private static final long SEARCH_MS=6500;
    private static final int SERVICE_LIMIT=24;
    private final NsdManager manager;
    private final WifiManager wifi;
    private final Handler ui;
    private final Finished result;
    private final Map<String,CompanionAnnouncement> found=new LinkedHashMap<>();
    private final Set<String> seen=new HashSet<>();
    private final Map<String,NsdServiceInfo> present=new LinkedHashMap<>();
    private final ArrayDeque<NsdServiceInfo> pending=new ArrayDeque<>();
    private WifiManager.MulticastLock multicast;
    private boolean running,resolving,submitted;
    private final Runnable timeout=()->finish("");

    CompanionDiscovery(Context app,Handler ui,Finished result){
        Context context=app.getApplicationContext();
        manager=(NsdManager)context.getSystemService(Context.NSD_SERVICE);
        wifi=(WifiManager)context.getSystemService(Context.WIFI_SERVICE);
        this.ui=ui;this.result=result;
    }

    void start(){
        running=true;
        if(manager==null){
            ui.post(()->finish("Поиск по DNS-SD недоступен. Введите адрес платы вручную."));
            return;
        }
        try{
            if(wifi!=null){
                multicast=wifi.createMulticastLock("ota-app-dns-sd");
                multicast.setReferenceCounted(false);
                multicast.acquire();
            }
            manager.discoverServices(CompanionAnnouncement.TYPE,NsdManager.PROTOCOL_DNS_SD,this);
            submitted=true;
            ui.postDelayed(timeout,SEARCH_MS);
        }catch(RuntimeException error){
            ui.post(()->finish("Не удалось начать поиск по DNS-SD. Введите адрес платы вручную."));
        }
    }

    void cancel(){
        if(!running)return;
        running=false;
        ui.removeCallbacks(timeout);
        pending.clear();
        stopDiscovery();
        if(multicast!=null){
            try{if(multicast.isHeld())multicast.release();}
            catch(RuntimeException ignored){}
            multicast=null;
        }
    }

    private void stopDiscovery(){
        if(submitted&&manager!=null)try{manager.stopServiceDiscovery(this);}catch(RuntimeException ignored){}
    }

    private void finish(String issue){
        if(!running)return;
        List<CompanionAnnouncement> list=new ArrayList<>(found.values());
        Collections.sort(list,(a,b)->{
            int order=String.CASE_INSENSITIVE_ORDER.compare(a.name,b.name);
            return order==0?a.endpoint.compareTo(b.endpoint):order;
        });
        cancel();
        result.accept(list,issue);
    }

    @Override public void onDiscoveryStarted(String type){
        ui.post(()->{if(!running)stopDiscovery();});
    }
    @Override public void onDiscoveryStopped(String type){ui.post(()->finish(""));}
    @Override public void onStartDiscoveryFailed(String type,int code){
        ui.post(()->finish("Телефон не запустил поиск по DNS-SD. Введите адрес платы вручную."));
    }
    @Override public void onStopDiscoveryFailed(String type,int code){
        ui.post(()->finish("Телефон не завершил поиск по DNS-SD. Введите адрес платы вручную."));
    }
    @Override public void onServiceFound(NsdServiceInfo info){
        ui.post(()->{
            String name=info.getServiceName();
            if(!running||!CompanionAnnouncement.acceptsType(info.getServiceType())||name==null||name.length()>255||
                !seen.contains(name)&&seen.size()>=SERVICE_LIMIT)return;
            seen.add(name);
            if(present.containsKey(name))return;
            present.put(name,info);
            pending.add(info);
            resolveNext();
        });
    }
    @Override public void onServiceLost(NsdServiceInfo info){
        ui.post(()->{
            if(!running||!CompanionAnnouncement.acceptsType(info.getServiceType()))return;
            String name=info.getServiceName();
            present.remove(name);
            found.remove(name);
            java.util.Iterator<NsdServiceInfo> items=pending.iterator();
            while(items.hasNext())if(java.util.Objects.equals(name,items.next().getServiceName()))items.remove();
        });
    }

    @SuppressWarnings("deprecation") // Legacy resolver is the compatible API 23+ path.
    private void resolveNext(){
        if(!running||resolving||pending.isEmpty())return;
        NsdServiceInfo announced=pending.remove();
        resolving=true;
        try{
            manager.resolveService(announced,new NsdManager.ResolveListener(){
                @Override public void onResolveFailed(NsdServiceInfo rejected,int code){
                    ui.post(()->resolved(announced,null));
                }
                @Override public void onServiceResolved(NsdServiceInfo detail){
                    ui.post(()->resolved(announced,CompanionAnnouncement.from(detail.getServiceName(),detail.getServiceType(),
                        detail.getHost(),detail.getPort())));
                }
            });
        }catch(RuntimeException error){
            ui.post(()->resolved(announced,null));
        }
    }

    private void resolved(NsdServiceInfo source,CompanionAnnouncement node){
        if(!running)return;
        resolving=false;
        String name=source.getServiceName();
        if(node!=null&&present.get(name)==source)found.put(name,node);
        resolveNext();
    }
}
