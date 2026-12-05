from pathlib import Path
import subprocess, sys
import tkinter as tk
from app import Flasher
directory=Path(sys.argv[1]).resolve()
directory.mkdir(parents=True,exist_ok=True)
root=tk.Tk()
f=Flasher(root)
root.geometry(f'{min(990, root.winfo_screenwidth()-60)}x{min(700,root.winfo_screenheight()-90)}+30+40')
root.update()
def save(win,name):
    win.update()
    if sys.platform == 'darwin':
        output = ['screencapture', '-x', '-R',
                  f'{win.winfo_rootx()},{win.winfo_rooty()},{win.winfo_width()},{win.winfo_height()}',
                  str(directory / name)]
    else:
        output = ['import', '-window', str(win.winfo_id()), str(directory / name)]
    subprocess.run(output, check=True, timeout=10)
    if (directory / name).stat().st_size < 2000:
        raise RuntimeError(f'Capture missing: {name}')
platform = 'macos' if sys.platform == 'darwin' else 'linux'
save(root,f'{platform}-usb.png')
catalog=f.show_usb_catalog({'source':'cm4ker/meshcore-rs','boards':{'2':'Heltec V4','4':'LilyGO T-Echo','9':'Heltec T096'},'versions':[{'tag':'v1.18.0-rs','prerelease':False,'assets':[{'tag':'v1.18.0-rs','board':k,'role':2,'format':ex,'name':n+ex} for k,n,ex in [(2,'heltec-v4-companion','.mcfw'),(4,'t-echo-companion','.uf2'),(9,'heltec-t096-companion','.uf2')]]}]})
catalog.geometry('+60+85')
save(catalog,f'{platform}-catalog-demo.png')
root.destroy()
