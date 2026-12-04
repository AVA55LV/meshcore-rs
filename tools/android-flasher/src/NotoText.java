package ru.ommesh.otg;

import android.content.Context;
import android.graphics.Typeface;
import android.view.View;
import android.view.ViewGroup;
import android.widget.ArrayAdapter;
import android.widget.TextView;
import java.util.List;

/** Shared bundled faces for the app's own controls, including dynamically inflated rows. */
final class NotoText {
    private static volatile Typeface regular, bold;

    private static Typeface load(Context context,String file,Typeface fallback){
        try{return Typeface.createFromAsset(context.getAssets(),"fonts/"+file);}
        catch(RuntimeException missing){return fallback;}
    }

    private static synchronized void ensureLoaded(Context context){
        if(regular!=null&&bold!=null)return;
        regular=load(context,"NotoSans-Regular.ttf",Typeface.DEFAULT);
        bold=load(context,"NotoSans-Bold.ttf",Typeface.DEFAULT_BOLD);
    }

    static void apply(View view){
        if(view instanceof TextView){
            TextView text=(TextView)view;
            ensureLoaded(text.getContext());
            Typeface current=text.getTypeface();
            Typeface next=(current==bold||current!=null&&current.isBold())?bold:regular;
            if(current!=next)text.setTypeface(next);
        }
        if(view instanceof ViewGroup){
            ViewGroup group=(ViewGroup)view;
            for(int i=0;i<group.getChildCount();i++)apply(group.getChildAt(i));
        }
    }

    static <T> ArrayAdapter<T> adapter(Context context,int layout,List<T> values){
        return new ArrayAdapter<T>(context,layout,values){
            @Override public View getView(int index,View reusable,ViewGroup parent){
                View row=super.getView(index,reusable,parent);
                apply(row);
                return row;
            }
            @Override public View getDropDownView(int index,View reusable,ViewGroup parent){
                View row=super.getDropDownView(index,reusable,parent);
                apply(row);
                return row;
            }
        };
    }

    private NotoText(){}
}
