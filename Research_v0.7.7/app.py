"""Universal GA EHSI v0.7.7 — standalone diagnostic lab; not an instrument."""
from __future__ import annotations
import os, json, queue, threading, time, datetime as dt, tkinter as tk
from tkinter import ttk, filedialog, messagebox
from pathlib import Path
from PIL import ImageTk
from pyproj import Geod
import radar, fms

STATE=Path(os.environ.get("LOCALAPPDATA",str(Path.home()/".local/share")))/"UniversalGAEHSI"/"Research077"
CACHE=STATE/"radar_cache"
DARK="#101b24"; PANEL="#172631"; FG="#dce9ef"; CYAN="#82d8e8"; AMBER="#ffc879"
SERVICE="UniversalGAEHSI.MeteoGate"
class App:
    def __init__(self,root):
        self.root=root;root.title("Universal GA EHSI v0.7.7 · Research Lab");root.geometry("1120x780");root.minsize(880,650);root.configure(bg=DARK)
        self.queue=queue.Queue();self.busy=set();self.frame=None;self.metrics={};self.render_metrics={};self.refs=[];self.inspector=None;self.snapshots=[];self.photo=None;self.radar_due=0;self.view=None
        self.client=radar.RadarClient(CACHE)
        style=ttk.Style(root);style.theme_use("clam")
        style.configure(".",background=PANEL,foreground=FG,fieldbackground="#203340",font=("Segoe UI",10))
        style.configure("TNotebook",background=DARK);style.configure("TNotebook.Tab",padding=(18,9));style.map("TNotebook.Tab",background=[("selected","#294653")],foreground=[("selected",CYAN)])
        style.configure("TButton",padding=6);style.map("TButton",background=[("active","#345565")]);style.configure("Treeview",background="#111f29",foreground=FG,fieldbackground="#111f29",rowheight=24);style.map("Treeview",background=[("selected","#315674")])
        bar=tk.Frame(root,bg=DARK);bar.pack(fill="x",padx=14,pady=10)
        tk.Label(bar,text="UNIVERSAL GA EHSI",font=("Segoe UI",18,"bold"),fg=FG,bg=DARK).pack(side="left")
        tk.Label(bar,text="v0.7.7   |   RESEARCH LAB   |   READ ONLY",fg=CYAN,bg=DARK).pack(side="right")
        tabs=ttk.Notebook(root);tabs.pack(fill="both",expand=True,padx=12,pady=(0,12));self.wx=ttk.Frame(tabs,padding=12);self.nav=ttk.Frame(tabs,padding=12);tabs.add(self.wx,text="EXTERNAL WX · OPERA");tabs.add(self.nav,text="FMS DATAREF INSPECTOR")
        self.build_weather();self.build_nav();root.after(100,self.tick)
    def label(self,parent,text,**kw):
        return ttk.Label(parent,text=text,**kw)
    def var(self,value=""):return tk.StringVar(value=value)
    def start(self,name,fn,done):
        if name in self.busy:return
        self.busy.add(name)
        def work():
            try:self.queue.put((name,done,fn(),None))
            except Exception as e:self.queue.put((name,done,None,str(e)))
        threading.Thread(target=work,daemon=True).start()
    def tick(self):
        while True:
            try:name,done,result,error=self.queue.get_nowait()
            except queue.Empty:break
            self.busy.discard(name)
            try:done(result,error)
            except Exception as e:messagebox.showerror("Display error",str(e))
        if self.auto.get() and time.monotonic()>=self.radar_due and "wx" not in self.busy:self.fetch()
        if self.frame:
            age=(radar.utcnow()-self.frame.stamp).total_seconds()
            self.age.set(f"OBS {radar.iso(self.frame.stamp)}   ·   AGE {max(0,age)/60:.1f} min   ·   "+("STALE" if age>900 else "FUTURE / INVALID" if age<-60 else "CURRENT WINDOW"))
        self.root.after(150,self.tick)
    def entry(self,parent,var,width=10,**kw):
        return ttk.Entry(parent,textvariable=var,width=width,**kw)
    def build_weather(self):
        self.key=self.var(os.environ.get("METEOGATE_API_KEY",""));self.auto=tk.BooleanVar(value=False);self.lat=self.var("51.50");self.lon=self.var("-0.12");self.range=self.var("80")
        self.status=self.var("No radar file loaded");self.age=self.var("NO OBSERVATION");self.stats=self.var("Query / download / decode / render: —")
        head=ttk.Frame(self.wx);head.pack(fill="x")
        self.label(head,"API key (optional)").pack(side="left");self.entry(head,self.key,25,show="•").pack(side="left",padx=6)
        ttk.Button(head,text="Remember locally",command=self.remember).pack(side="left");ttk.Button(head,text="Load saved key",command=self.load_key).pack(side="left",padx=3);ttk.Button(head,text="Forget key",command=self.forget).pack(side="left")
        ttk.Checkbutton(head,text="Auto check (30 s)",variable=self.auto).pack(side="right")
        ctrl=ttk.Frame(self.wx);ctrl.pack(fill="x",pady=9)
        for name,var in (("Latitude",self.lat),("Longitude",self.lon)):
            self.label(ctrl,name).pack(side="left");self.entry(ctrl,var,10).pack(side="left",padx=5)
        self.label(ctrl,"Radius NM").pack(side="left");r=ttk.Combobox(ctrl,textvariable=self.range,values=[5,10,20,40,80,160,320],width=6,state="readonly");r.pack(side="left",padx=5);r.bind("<<ComboboxSelected>>",lambda e:self.preview())
        ttk.Button(ctrl,text="Redraw",command=self.preview).pack(side="left",padx=3);ttk.Button(ctrl,text="Fetch latest",command=self.fetch).pack(side="left",padx=3);ttk.Button(ctrl,text="Cached",command=self.load_cache).pack(side="left",padx=3);ttk.Button(ctrl,text="Open ODIM",command=self.open_file).pack(side="left",padx=3);ttk.Button(ctrl,text="Aircraft position",command=self.use_aircraft).pack(side="left",padx=3)
        content=ttk.Frame(self.wx);content.pack(fill="both",expand=True)
        self.canvas=tk.Canvas(content,bg="#09131b",highlightthickness=1,highlightbackground="#36515e",width=512,height=512);self.canvas.pack(side="left",fill="both",expand=True);self.canvas.bind("<Configure>",lambda e:self.draw());self.canvas.bind("<Button-1>",self.recentre)
        info=ttk.Frame(content,padding=(14,0,0,0));info.pack(side="right",fill="y")
        self.label(info,"REAL-WORLD MAX REFLECTIVITY",foreground=CYAN,font=("Segoe UI",11,"bold")).pack(anchor="w")
        self.label(info,"Not simulated weather / onboard WXR",wraplength=270).pack(anchor="w",pady=(0,10))
        for i,(c,label) in enumerate(zip(radar.COLORS,["< 0 dBZ","0–<5","5–<10","10–<15","15–<20","20–<25","25–<30","30–<35","≥ 35 dBZ"])):
            row=ttk.Frame(info);row.pack(fill="x",pady=1);tk.Label(row,bg="#%02x%02x%02x"%tuple(c),width=6).pack(side="left");self.label(row,label).pack(side="left",padx=6)
        for c,label in (("#12232d","Undetect / no detected echo"),("#5b6971","Missing / unobserved")):
            row=ttk.Frame(info);row.pack(fill="x",pady=1);tk.Label(row,bg=c,width=6).pack(side="left");self.label(row,label).pack(side="left",padx=6)
        self.label(info,"Numeric dBZ from ODIM metadata; colour cuts are provisional display choices, not native-map or hazard thresholds.",wraplength=280).pack(anchor="w",pady=8)
        self.label(info,"North-up · click map to recenter\nGrid only: no terrain or nav overlay",wraplength=280).pack(anchor="w")
        self.label(info,"Source: EUMETNET OPERA / Meteo France\nCC BY 4.0 · modified colours / projection",wraplength=280).pack(anchor="w",pady=10)
        ttk.Button(info,text="Export WX diagnostics",command=self.export_wx).pack(anchor="w")
        self.label(self.wx,"",textvariable=self.age,foreground=AMBER).pack(anchor="w",pady=(7,0))
        self.label(self.wx,"",textvariable=self.status,wraplength=1000).pack(anchor="w")
        self.label(self.wx,"",textvariable=self.stats,foreground=CYAN,wraplength=1000).pack(anchor="w")
    def credential(self):
        if os.name!="nt":raise RuntimeError("System credential storage is Windows-only; use session field or environment.")
        from keyring.backends.Windows import WinVaultKeyring
        return WinVaultKeyring()
    def remember(self):
        try:
            if not self.key.get():raise ValueError("Enter a key first")
            self.credential().set_password(SERVICE,"api_key",self.key.get());self.status.set("Key stored in Windows Credential Manager.")
        except Exception as e:messagebox.showerror("Credential storage",str(e))
    def load_key(self):
        try:self.key.set(self.credential().get_password(SERVICE,"api_key") or "")
        except Exception as e:messagebox.showerror("Credential storage",str(e))
    def forget(self):
        self.key.set("")
        try:
            store=self.credential()
            if store.get_password(SERVICE,"api_key"):store.delete_password(SERVICE,"api_key")
            self.status.set("Saved key removed.")
        except Exception as e:messagebox.showerror("Credential storage",str(e))
    def fetch(self):
        if "wx" in self.busy:return
        key=self.key.get().strip();self.radar_due=time.monotonic()+30;self.status.set("Checking MeteoGate for latest OPERA composite…")
        def done(result,error):
            if error:self.status.set("FETCH FAILED · "+error);self.radar_due=time.monotonic()+30;return
            self.frame,self.metrics=result;self.status.set(self.metrics["status"]+" · "+self.frame.product+(" · "+self.metrics["error"] if self.metrics.get("error") else ""));self.radar_due=time.monotonic()+30;self.preview()
        self.start("wx",lambda:self.client.fetch(key),done)
    def load_cache(self):
        def done(result,error):
            if error:self.status.set("CACHE UNAVAILABLE · "+error);return
            self.frame,self.metrics=result;self.status.set(self.metrics["status"]);self.preview()
        self.start("wx",self.client.load_cached,done)
    def open_file(self):
        if "wx" in self.busy:return
        p=filedialog.askopenfilename(filetypes=[("ODIM HDF5","*.h5 *.hdf5"),("All","*")])
        if not p:return
        def done(result,error):
            if error:self.status.set("IMPORT FAILED · "+error);return
            self.frame=result;self.metrics={"status":"LOCAL FILE"};self.status.set("LOCAL FILE · "+self.frame.product);self.preview()
        self.start("wx",lambda:radar.read_odim(p),done)
    def preview(self):
        if not self.frame:return
        try:lat,lon,nm=float(self.lat.get()),float(self.lon.get()),float(self.range.get())
        except ValueError:self.status.set("Invalid coordinates/range");return
        self.render_pending=(self.frame,lat,lon,nm)
        if "render" in self.busy:return
        f,lat,lon,nm=self.render_pending;self.render_pending=None
        def done(result,error):
            if error:self.status.set("RENDER FAILED · "+error)
            else:
                im,self.render_metrics=result;self.image=im;self.view=(lat,lon,nm);self.draw()
                self.stats.set("  ·  ".join(f"{k.replace('_',' ')} {v}" for k,v in {**self.metrics,**self.render_metrics}.items() if k not in ("status","error")))
            if self.render_pending:self.preview()
        self.start("render",lambda:radar.render(f,lat,lon,nm),done)
    def draw(self):
        c=self.canvas;c.delete("all")
        if not self.view or not hasattr(self,"image"):
            c.create_text(max(10,c.winfo_width()/2),max(10,c.winfo_height()/2),text="FETCH LATEST OR OPEN ODIM",fill=CYAN,font=("Segoe UI",12));return
        from PIL import Image
        size=max(16,min(c.winfo_width(),c.winfo_height())-18);cx=c.winfo_width()/2;cy=c.winfo_height()/2;rr=size/2
        self.photo=ImageTk.PhotoImage(self.image.resize((size,size),Image.Resampling.NEAREST));c.create_image(cx,cy,image=self.photo)
        for fraction in (0.25,.5,.75,1):
            r=rr*fraction;c.create_oval(cx-r,cy-r,cx+r,cy+r,outline="#8eacb7",dash=(2,4) if fraction<1 else (),width=1)
            c.create_text(cx+5,cy-r+9,text=f"{self.view[2]*fraction:g} NM",anchor="w",fill=FG)
        for dx,dy,text in ((0,-1,"N"),(1,0,"E"),(0,1,"S"),(-1,0,"W")):
            c.create_text(cx+dx*(rr-11),cy+dy*(rr-11),text=text,fill="#ffffff",font=("Segoe UI",11,"bold"))
        c.create_line(cx-8,cy,cx+8,cy,fill="white",width=2);c.create_line(cx,cy-8,cx,cy+8,fill="white",width=2)
        self.plot=(cx,cy,rr)
    def recentre(self,event):
        if not self.view or not hasattr(self,"plot"):return
        cx,cy,rr=self.plot;x=(event.x-cx)/rr;y=(cy-event.y)/rr;d=(x*x+y*y)**.5
        if d>1:return
        import math
        lat,lon,nm=self.view;nl,na,_=Geod(ellps="WGS84").fwd(lon,lat,math.degrees(math.atan2(x,y)),d*nm*1852)
        self.lat.set(f"{na:.5f}");self.lon.set(f"{nl:.5f}");self.preview()
    def use_aircraft(self):
        try:port=int(self.port.get())
        except ValueError:return
        def run():
            i=fms.Inspector(port);refs,_=i.discover();r=i.capture([x for x in refs if x["name"] in ("sim/flightmodel/position/latitude","sim/flightmodel/position/longitude")],"position");return {x["name"].rsplit("/",1)[-1]:x["value"] for x in r["rows"]}
        def done(res,err):
            if err:self.status.set("POSITION UNAVAILABLE · "+err);return
            if not isinstance(res.get("latitude"),(int,float)) or not isinstance(res.get("longitude"),(int,float)):self.status.set("POSITION UNAVAILABLE");return
            self.lat.set(str(res["latitude"]));self.lon.set(str(res["longitude"]));self.preview()
        self.start("position",run,done)
    def export_wx(self):
        if not self.frame:return
        p=filedialog.asksaveasfilename(defaultextension=".json",initialfile="WX_Diagnostics.json")
        if p:Path(p).write_text(json.dumps({"observation":radar.iso(self.frame.stamp),"source":self.frame.source,"product":self.frame.product,"grid":list(self.frame.values.shape),"resolution_m":[self.frame.dx,self.frame.dy],"view":self.view,"metrics":self.metrics,"render":self.render_metrics},indent=2),encoding="utf-8")
    def build_nav(self):
        self.port=self.var("8086");self.filter=self.var("");self.state=self.var("MANAGED NAV / LNAV");self.nstatus=self.var("Load aircraft, then discover registered references.")
        row=ttk.Frame(self.nav);row.pack(fill="x");self.label(row,"X-Plane Web API port").pack(side="left");self.entry(row,self.port,8).pack(side="left",padx=5);ttk.Button(row,text="Discover",command=self.discover).pack(side="left");self.label(row,"Filter").pack(side="left",padx=(12,2));self.entry(row,self.filter,26).pack(side="left");self.filter.trace_add("write",lambda *_:self.show_refs())
        self.label(self.nav,"Select candidate rows (Ctrl/Shift), label actual cockpit FMA state, then capture. No custom enum assumptions; no simulator writes.",wraplength=1000).pack(anchor="w",pady=8)
        box=ttk.Frame(self.nav);box.pack(fill="both",expand=True)
        self.tree=ttk.Treeview(box,columns=("name","type","value"),show="headings",selectmode="extended")
        for c,t,w in (("name","Dataref",540),("type","Type",100),("value","Last captured value",300)):self.tree.heading(c,text=t);self.tree.column(c,width=w)
        sc=ttk.Scrollbar(box,orient="vertical",command=self.tree.yview);self.tree.configure(yscrollcommand=sc.set);self.tree.pack(side="left",fill="both",expand=True);sc.pack(side="right",fill="y")
        row=ttk.Frame(self.nav);row.pack(fill="x",pady=8);self.label(row,"Actual FMA / scenario").pack(side="left");self.entry(row,self.state,32).pack(side="left",padx=5);ttk.Button(row,text="Select visible (max 120)",command=lambda:self.tree.selection_set(self.tree.get_children()[:120])).pack(side="left");ttk.Button(row,text="Capture selected",command=self.capture).pack(side="left",padx=5);ttk.Button(row,text="Export JSON + CSV",command=self.export_nav).pack(side="left")
        self.label(self.nav,"",textvariable=self.nstatus,foreground=CYAN,wraplength=1000).pack(anchor="w")
        self.label(self.nav,"Namespace presence is not proof of the active aircraft: reload/discover for each aircraft, validate against cockpit. FMS route, units and mode meanings not inferred.",wraplength=1000).pack(anchor="w")
    def discover(self):
        if "nav" in self.busy:return
        try:i=fms.Inspector(int(self.port.get()))
        except ValueError as e:self.nstatus.set(str(e));return
        self.nstatus.set("Scanning X-Plane registry…")
        def done(res,err):
            if err:self.nstatus.set("DISCOVERY FAILED · "+err);return
            self.refs,count=res;self.inspector=i;self.show_refs()
            a=sum(x["name"].startswith("AirbusFBW/") for x in self.refs);z=sum(x["name"].startswith("laminar/B738/") for x in self.refs)
            self.nstatus.set(f"API {i.version} · registry {count} · candidates {len(self.refs)} · AirbusFBW {a} · B738 {z} · presence only")
        self.start("nav",i.discover,done)
    def show_refs(self):
        if not hasattr(self,"tree"):return
        self.tree.delete(*self.tree.get_children());q=self.filter.get().lower()
        last={r["name"]:r["value"] for r in self.snapshots[-1]["rows"]} if self.snapshots else {}
        for idx,r in enumerate(self.refs):
            if q in r["name"].lower():
                v=last.get(r["name"]);self.tree.insert("","end",iid=str(idx),values=(r["name"],r.get("value_type",""),str(v)[:220] if v is not None else ""))
    def capture(self):
        if not self.inspector or "nav" in self.busy:return
        selected=[self.refs[int(x)] for x in self.tree.selection()]
        if not 1<=len(selected)<=120:self.nstatus.set("Select 1–120 candidate rows.");return
        label=self.state.get().strip() or "unlabelled";i=self.inspector;self.nstatus.set(f"Reading {len(selected)} candidates sequentially…")
        def done(res,err):
            if err:self.nstatus.set("CAPTURE FAILED · "+err);return
            self.snapshots.append(res);self.show_refs();self.nstatus.set(f"Captured {len(res['rows'])} values · {len(self.snapshots)} snapshots · compare across cockpit states.")
        self.start("nav",lambda:i.capture(selected,label),done)
    def export_nav(self):
        if not self.refs:return
        p=filedialog.asksaveasfilename(defaultextension=".json",initialfile="FMS_Inspector.json")
        if p:fms.export(p,self.snapshots,self.refs);self.nstatus.set("JSON and CSV exported.")
if __name__=="__main__":
    root=tk.Tk();App(root);root.mainloop()
