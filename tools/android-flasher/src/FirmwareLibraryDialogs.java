package ru.ommesh.otg;

import android.app.AlertDialog;
import android.view.View;
import android.view.Gravity;
import android.widget.AdapterView;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.LinearLayout;
import android.widget.ListView;
import android.widget.RadioGroup;
import android.widget.RadioButton;
import android.widget.Spinner;
import android.widget.TextView;
import java.util.*;

final class FirmwareLibraryDialogs {
    static void showSaved(MainActivity app,FirmwareLibrary.Saved data,FirmwareReleases.Source source){
        String project=source.label;
        AlertDialog.Builder builder=new AlertDialog.Builder(app)
            .setTitle(project+" · офлайн · "+data.total)
            .setNegativeButton("Закрыть",null);
        if(app.factoryScreen())builder.setNeutralButton("Репитер / Компаньон…",
            (dialog,which)->app.chooseFactoryModel(false));
        builder.setNeutralButton(source.external()?"Из GitHub…":"Скачать набор…",
                (dialog,button)->app.loadLibraryVersions(source));
        List<FirmwareLibrary.Entry> files=data.files;
        LinearLayout content=new LinearLayout(app);
        content.setOrientation(LinearLayout.VERTICAL);
        int action=app.getResources().getIdentifier("Action","style",app.getPackageName());
        Button open=new Button(app,null,0,action);
        open.setText("Открыть папку");
        open.setOnClickListener(v->app.openFirmwareDownloads(source));
        LinearLayout.LayoutParams folderButton=new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT,
            LinearLayout.LayoutParams.WRAP_CONTENT);
        folderButton.setMarginStart(app.dp(22));
        folderButton.setMarginEnd(app.dp(22));
        folderButton.topMargin=app.dp(8);
        content.addView(open,folderButton);
        if(files.isEmpty()){
            TextView empty=new TextView(app);
            empty.setPadding(app.dp(22),app.dp(10),app.dp(22),app.dp(18));
            empty.setText(data.total==0?
                "Скачайте набор заранее, чтобы прошивать без интернета.":
                "Нет сохранённых прошивок для выбранной платы или способа подключения.");
            content.addView(empty);
            AlertDialog dialog=builder.setView(content).show();
            NotoText.apply(dialog.getWindow().getDecorView());
            return;
        }
        List<FirmwareLibrary.Entry> deltas=new ArrayList<>();
        for(FirmwareLibrary.Entry entry:files)if(entry.format==FirmwareFormat.MCFD)deltas.add(entry);

        CheckBox onlyDelta=new CheckBox(app);
        onlyDelta.setText("Только дельты .mcfd ("+deltas.size()+")");
        onlyDelta.setEnabled(!deltas.isEmpty());
        onlyDelta.setPadding(app.dp(16),0,app.dp(16),0);
        if(!deltas.isEmpty())content.addView(onlyDelta);
        ListView list=new ListView(app);
        list.setChoiceMode(ListView.CHOICE_MODE_SINGLE);
        int rows=Math.min(5,Math.max(1,files.size()));
        int height=Math.max(app.dp(60),Math.min(app.dp(66*rows),app.getResources().getDisplayMetrics().heightPixels/3));
        content.addView(list,new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT,height));

        FirmwareLibrary.Entry[] selected={files.get(0)};
        AlertDialog dialog=builder.setView(content).setPositiveButton("Выбрать",(window,button)->
            app.chooseSavedFirmware(selected[0])).show();
        NotoText.apply(dialog.getWindow().getDecorView());
        Button use=dialog.getButton(AlertDialog.BUTTON_POSITIVE);
        list.setOnItemClickListener((parent,view,position,id)->{
            List<FirmwareLibrary.Entry> shown=onlyDelta.isChecked()?deltas:files;
            selected[0]=shown.get(position);
            use.setEnabled(selected[0].enabled);
            use.setText(selected[0].exportOnly?"Экспортировать":"Выбрать");
        });
        Runnable refresh=()->{
            List<FirmwareLibrary.Entry> shown=onlyDelta.isChecked()?deltas:files;
            List<String> labels=new ArrayList<>();
            for(FirmwareLibrary.Entry entry:shown){
                String label=entry.label();
                if(!entry.issue.isEmpty())label+="\n"+(entry.enabled&&!entry.exportOnly?"Только через USB-загрузчик · ":"")+entry.issue;
                labels.add(label);
            }
            int index=Math.max(0,shown.indexOf(selected[0]));
            selected[0]=shown.get(index);
            list.clearChoices();
            list.setAdapter(NotoText.adapter(app,android.R.layout.simple_list_item_single_choice,labels));
            list.setItemChecked(index,true);
            list.setSelection(index);
            use.setEnabled(selected[0].enabled);
            use.setText(selected[0].exportOnly?"Экспортировать":"Выбрать");
        };
        onlyDelta.setOnCheckedChangeListener((button,checked)->refresh.run());
        refresh.run();
    }

    static void showVersions(MainActivity app,List<FirmwareLibrary.Version> versions,FirmwareReleases.Source source){
        String project=source.label;
        if(versions.isEmpty()){
            new AlertDialog.Builder(app).setTitle(project+" · скачать набор")
                .setMessage("В выпусках GitHub нет файлов для офлайн-набора.")
                .setNegativeButton("Назад",(dialog,button)->app.openLibrary(source)).show();
            return;
        }
        LinearLayout content=new LinearLayout(app);
        content.setOrientation(LinearLayout.VERTICAL);
        content.setPadding(app.dp(22),app.dp(8),app.dp(22),app.dp(8));
        List<String> labels=new ArrayList<>();
        for(FirmwareLibrary.Version release:versions)
            labels.add(release.tag+(release.prerelease?" · предварительный":""));
        Spinner release=option(app,content,"Выпуск",labels);
        Spinner model=option(app,content,"Модель",Arrays.asList(FirmwareLibrary.MODELS));
        Spinner role=option(app,content,"Роль",Arrays.asList("Обе роли","Компаньон","Репитер"));
        int[] roles={0,FirmwareReleases.COMPANION,FirmwareReleases.REPEATER};
        TextView summary=new TextView(app);
        summary.setPadding(0,app.dp(10),0,app.dp(6));
        content.addView(summary);
        AlertDialog dialog=new AlertDialog.Builder(app)
            .setTitle(project+" · скачать набор")
            .setView(content)
            .setNegativeButton("Назад",(window,button)->app.openLibrary(source))
            .setPositiveButton("Скачать",(window,button)->{
                FirmwareLibrary.Version selected=versions.get(release.getSelectedItemPosition());
                app.downloadLibrary(selected.select(model.getSelectedItemPosition(),roles[role.getSelectedItemPosition()]),source);
            }).show();
        NotoText.apply(dialog.getWindow().getDecorView());
        Button download=dialog.getButton(AlertDialog.BUTTON_POSITIVE);
        Runnable update=()->{
            int versionIndex=release.getSelectedItemPosition(), boardIndex=model.getSelectedItemPosition(), roleIndex=role.getSelectedItemPosition();
            if(versionIndex<0||boardIndex<0||roleIndex<0){download.setEnabled(false);return;}
            List<FirmwareReleases.Asset> plan=versions.get(versionIndex).select(boardIndex,roles[roleIndex]);
            long bytes=0;
            for(FirmwareReleases.Asset item:plan)bytes+=item.size;
            summary.setText(plan.isEmpty()?"Для выбранной модели и роли файлов нет.":
                String.format(Locale.getDefault(),"Файлов: %d · %.1f МиБ",plan.size(),bytes/1048576.0));
            download.setEnabled(!plan.isEmpty());
        };
        AdapterView.OnItemSelectedListener listener=new AdapterView.OnItemSelectedListener(){
            public void onItemSelected(AdapterView<?> parent,View view,int position,long id){update.run();}
            public void onNothingSelected(AdapterView<?> parent){download.setEnabled(false);}
        };
        release.setOnItemSelectedListener(listener);
        model.setOnItemSelectedListener(listener);
        role.setOnItemSelectedListener(listener);
        update.run();
    }

    static void showUsbCatalog(MainActivity app,List<FirmwareLibrary.Version> versions,
                               FirmwareReleases.Source source,Ota.Device device){
        LinearLayout body=new LinearLayout(app);
        body.setOrientation(LinearLayout.VERTICAL);
        body.setPadding(app.dp(20),app.dp(7),app.dp(20),app.dp(8));
        TextView note=new TextView(app);
        note.setText("Можно скачать без подключения платы. Выбор файла не запускает прошивку.");
        body.addView(note);
        TextView roleTitle=new TextView(app);
        roleTitle.setText("Роль");
        roleTitle.setPadding(0,app.dp(10),0,app.dp(5));
        body.addView(roleTitle);
        boolean omcasm=source==FirmwareReleases.Source.OMCASM;
        RadioGroup role=omcasm?toggle(app,body,"Все","Компаньон","Репитер"):toggle(app,body,"Компаньон","Репитер");
        if(device!=null&&device.role==FirmwareReleases.REPEATER)role.check(role.getChildAt(1).getId());
        Spinner model=option(app,body,"Модель",Arrays.asList(FirmwareLibrary.MODELS));
        int board=device==null?0:device.board;
        if(device!=null&&device.textOnly){
            if(Arrays.asList("Heltec V4","Heltec V4 OLED","Heltec V4.3 OLED").contains(device.model))board=1;
            else {board=Arrays.asList(FirmwareLibrary.MODELS).indexOf(device.model);}
        }
        model.setSelection(Math.max(0,Math.min(board,FirmwareLibrary.MODELS.length-1)));
        RadioGroup channel=toggle(app,body,"Релизные","Тестовые");
        boolean hasStable=false;
        for(FirmwareLibrary.Version version:versions)if(!version.prerelease)hasStable=true;
        if(omcasm&&!hasStable)channel.check(channel.getChildAt(1).getId());
        DeviceFirmware confirmed=app.catalogRecommendationContext();
        CheckBox recommendations=new CheckBox(app);
        recommendations.setText("Рекомендации");
        recommendations.setChecked(app.recommendationsEnabled(source));
        body.addView(recommendations);
        TextView summary=new TextView(app);
        summary.setPadding(0,app.dp(5),0,app.dp(5));
        body.addView(summary);
        ListView files=new ListView(app);
        files.setChoiceMode(ListView.CHOICE_MODE_SINGLE);
        body.addView(files,new LinearLayout.LayoutParams(-1,Math.min(app.dp(230),app.getResources().getDisplayMetrics().heightPixels/3)));
        List<FirmwareReleases.Asset> shown=new ArrayList<>();
        FirmwareReleases.Asset[] selected={null};
        AlertDialog.Builder builder=new AlertDialog.Builder(app).setTitle(source.label+" · Прошивки из GitHub")
            .setView(body).setNegativeButton("Закрыть",null)
            .setPositiveButton("Скачать",(dialog,which)->{
                if(selected[0]!=null&&app.externalFirmwareScreen())app.downloadRelease(selected[0]);
            });

        AlertDialog dialog=builder.show();
        NotoText.apply(dialog.getWindow().getDecorView());
        Button download=dialog.getButton(AlertDialog.BUTTON_POSITIVE);
        Runnable refresh=()->{
            shown.clear();
            int wantBoard=Math.max(0,model.getSelectedItemPosition());
            int currentRole=role.getCheckedRadioButtonId();
            int wantRole=omcasm?(currentRole==role.getChildAt(0).getId()?0:
                currentRole==role.getChildAt(1).getId()?2:1):(currentRole==role.getChildAt(1).getId()?1:2);
            boolean testing=channel.getCheckedRadioButtonId()==channel.getChildAt(1).getId();
            List<String> labels=new ArrayList<>();
            FirmwareReleases.Asset recommended=null;
            if(confirmed!=null&&recommendations.isChecked()&&!testing&&wantBoard==confirmed.device.board&&
                wantRole==confirmed.device.role){
                List<FirmwareReleases.Asset> candidates=new ArrayList<>();
                for(FirmwareLibrary.Version version:versions)if(!version.prerelease)candidates.addAll(version.assets);
                recommended=confirmed.stableRecommendation(candidates,source);
                if(recommended!=null){
                    shown.add(recommended);
                    labels.add("Рекомендуем · "+recommended.tag+" · "+ReleasePicker.details(recommended));
                }
            }
            for(FirmwareLibrary.Version version:versions)if(version.prerelease==testing)
                for(FirmwareReleases.Asset asset:version.select(wantBoard,wantRole))
                    if(asset!=recommended&&(omcasm||asset.format==FirmwareFormat.MCFW||asset.format==FirmwareFormat.UF2)){
                        shown.add(asset);
                        labels.add(asset.tag+" · "+asset.name);
                    }
            files.clearChoices();
            files.setAdapter(NotoText.adapter(app,android.R.layout.simple_list_item_single_choice,labels));
            selected[0]=shown.isEmpty()?null:shown.get(0);
            if(selected[0]!=null)files.setItemChecked(0,true);
            download.setEnabled(selected[0]!=null);
            summary.setText(shown.isEmpty()?(testing?"Нет тестовых файлов для выбранных фильтров.":
                "Нет релизных файлов. Можно посмотреть вкладку «Тестовые»."):
                "Файлов: "+shown.size()+(omcasm?" · BIN можно скачать, но не выбрать для записи автоматически":
                    recommended==null?" · Полные образы":""));
        };
        files.setOnItemClickListener((parent,view,at,id)->{
            if(at>=0&&at<shown.size())selected[0]=shown.get(at);
        });
        role.setOnCheckedChangeListener((group,id)->refresh.run());
        channel.setOnCheckedChangeListener((group,id)->refresh.run());
        recommendations.setOnCheckedChangeListener((button,on)->{
            app.setRecommendations(source,on); refresh.run();
        });
        model.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener(){
            public void onItemSelected(AdapterView<?> parent,View view,int at,long id){refresh.run();}
            public void onNothingSelected(AdapterView<?> parent){refresh.run();}
        });
        refresh.run();
    }

    static void showExternal(MainActivity app,List<ExternalFirmware.FileEntry> entries,FirmwareReleases.Source source){
        LinearLayout body=new LinearLayout(app);
        body.setOrientation(LinearLayout.VERTICAL);
        body.setPadding(app.dp(20),app.dp(7),app.dp(20),app.dp(8));
        MainActivity.CatalogDownload context=app.externalCatalogContext();
        String family=context.nrfFamily();
        boolean nrf=!family.isEmpty()&&source==FirmwareReleases.Source.OFFICIAL;
        TextView note=new TextView(app);
        note.setText(nrf?"Для выбора UF2 укажите точный вариант платы и назначение прошивки. Не для MeshCore-RS OTA.":
            "Не для MeshCore-RS OTA. Для выбора UF2 сначала подключите и проверьте загрузчик nRF52.");
        body.addView(note);
        List<String> roles=nrf?Arrays.asList("Все варианты","Компаньон (BLE)","Компаньон (USB)","Репитер","Сервер комнат"):
            source==FirmwareReleases.Source.YAZI?Collections.singletonList("SmartUI"):
            Arrays.asList("Компаньон","Репитер","Сервер комнат");
        Spinner role=option(app,body,"Роль",roles);
        int[] roleIds={2,1,3};
        String[] profiles={"","companion_radio_ble","companion_radio_usb","repeater","room_server"};
        DeviceFirmware confirmed=app.catalogRecommendationContext();
        if(!nrf&&confirmed!=null&&source!=FirmwareReleases.Source.YAZI&&confirmed.device.role==1)role.setSelection(1);
        Set<String> names=new TreeSet<>(String.CASE_INSENSITIVE_ORDER);
        for(ExternalFirmware.FileEntry a:entries)names.add(a.model);
        List<String> models=new ArrayList<>();
        models.add("Все модели");models.addAll(names);
        Spinner model=option(app,body,"Модель",models);
        if(!nrf&&confirmed!=null)
            for(int i=1;i<models.size();i++)if(models.get(i).equalsIgnoreCase(confirmed.device.model)){model.setSelection(i);break;}
        RadioGroup channel=toggle(app,body,"Релизные","Тестовые");
        CheckBox recommendations=new CheckBox(app);
        recommendations.setText("Рекомендации");
        recommendations.setChecked(app.recommendationsEnabled(source));
        body.addView(recommendations);
        TextView status=new TextView(app);
        body.addView(status);
        ListView list=new ListView(app);
        list.setChoiceMode(ListView.CHOICE_MODE_SINGLE);
        body.addView(list,new LinearLayout.LayoutParams(-1,Math.min(app.dp(193),app.getResources().getDisplayMetrics().heightPixels/4)));
        List<ExternalFirmware.FileEntry> visible=new ArrayList<>();
        ExternalFirmware.FileEntry[] chosen={null};
        AlertDialog dialog=new AlertDialog.Builder(app).setTitle(source.label).setView(body)
            .setNegativeButton("Закрыть",null).setPositiveButton("Скачать",(w,b)->{
                if(chosen[0]!=null&&app.externalFirmwareScreen()){
                    int variant=model.getSelectedItemPosition(),what=role.getSelectedItemPosition();
                    ExternalFirmware.NrfTarget target=nrf&&variant>0&&what>0?
                        new ExternalFirmware.NrfTarget(family,models.get(variant),profiles[what]):null;
                    app.downloadExternal(chosen[0],target,context);
                }
            }).show();
        NotoText.apply(dialog.getWindow().getDecorView());
        Button download=dialog.getButton(AlertDialog.BUTTON_POSITIVE);
        Runnable refresh=()->{
            int what=Math.max(0,role.getSelectedItemPosition());
            int wanted=nrf?0:roleIds[what];
            int board=Math.max(0,model.getSelectedItemPosition());
            ExternalFirmware.NrfTarget nrfTarget=nrf&&board>0&&what>0?
                new ExternalFirmware.NrfTarget(family,models.get(board),profiles[what]):null;
            boolean testing=channel.getCheckedRadioButtonId()==channel.getChildAt(1).getId();
            visible.clear();
            List<String> labels=new ArrayList<>();
            ExternalFirmware.FileEntry recommended=null;
            for(ExternalFirmware.FileEntry file:entries)
                if(file.source==source&&(nrf?what==0||file.profile.equals(profiles[what]):file.role==wanted)&&file.test==testing&&
                    (board==0||models.get(board).equalsIgnoreCase(file.model))){
                    visible.add(file);
                    if(recommended==null&&recommendations.isChecked()&&!testing&&
                        (nrf?ExternalFirmware.hasExactNrfTarget(file,nrfTarget):
                            confirmed!=null&&ExternalFirmware.hasExactUsbTarget(file,confirmed.device)))recommended=file;
                }
            if(recommended!=null){visible.remove(recommended);visible.add(0,recommended);}
            for(ExternalFirmware.FileEntry f:visible)
                labels.add((f==recommended?(nrf?"Для загрузчика nRF52 · ":"Для USB · "):"")+f.tag+" · "+f.name);
            list.clearChoices();
            list.setAdapter(NotoText.adapter(app,android.R.layout.simple_list_item_single_choice,labels));
            chosen[0]=visible.isEmpty()?null:visible.get(0);
            if(chosen[0]!=null)list.setItemChecked(0,true);
            download.setEnabled(chosen[0]!=null);
            status.setText(visible.isEmpty()?"Для выбранных фильтров нет файлов с SHA-256.":"Файлов: "+visible.size());
        };
        list.setOnItemClickListener((parent,view,at,id)->{if(at>=0&&at<visible.size())chosen[0]=visible.get(at);});
        AdapterView.OnItemSelectedListener listen=new AdapterView.OnItemSelectedListener(){
            public void onItemSelected(AdapterView<?> parent,View view,int at,long id){refresh.run();}
            public void onNothingSelected(AdapterView<?> parent){refresh.run();}
        };
        role.setOnItemSelectedListener(listen);model.setOnItemSelectedListener(listen);
        channel.setOnCheckedChangeListener((group,id)->refresh.run());
        recommendations.setOnCheckedChangeListener((button,on)->{app.setRecommendations(source,on);refresh.run();});
        refresh.run();
    }

    private static RadioGroup toggle(MainActivity app,LinearLayout content,String... options){
        RadioGroup group=new RadioGroup(app);
        group.setOrientation(RadioGroup.HORIZONTAL);
        for(String label:options){
            RadioButton button=new RadioButton(app);
            button.setId(View.generateViewId());
            button.setText(label);
            button.setButtonDrawable((android.graphics.drawable.Drawable)null);
            button.setGravity(Gravity.CENTER);
            button.setMinHeight(app.dp(42));
            button.setAllCaps(false);
            int shape=app.getResources().getIdentifier("connection_mode","drawable",app.getPackageName());
            int text=app.getResources().getIdentifier("connection_mode_text","color",app.getPackageName());
            button.setBackgroundResource(shape);
            button.setTextColor(app.getColorStateList(text));
            RadioGroup.LayoutParams inset=new RadioGroup.LayoutParams(0,-2,1);
            if(group.getChildCount()>0)inset.setMarginStart(app.dp(6));
            group.addView(button,inset);
        }
        group.check(group.getChildAt(0).getId());
        content.addView(group);
        return group;
    }

    private static Spinner option(MainActivity app,LinearLayout content,String caption,List<String> labels){
        TextView title=new TextView(app);
        title.setText(caption);
        title.setPadding(0,app.dp(8),0,0);
        content.addView(title);
        Spinner selector=new Spinner(app);
        selector.setAdapter(app.choices(labels));
        selector.setContentDescription(caption);
        selector.setMinimumHeight(app.dp(48));
        content.addView(selector,new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT,
            LinearLayout.LayoutParams.WRAP_CONTENT));
        return selector;
    }
}
