"""Frozen v1.0 source allocation; read-only provider boundaries and startup choice."""
from dataclasses import dataclass
from pathlib import Path
import json, os, sys, tempfile

@dataclass(frozen=True)
class DataChoice:
    mode: str
    native_radio_authorized: bool = False
    def __post_init__(self):
        if self.mode not in ("native","hybrid"): raise ValueError("Invalid data mode")
        if type(self.native_radio_authorized) is not bool: raise ValueError("Invalid licence setting")
    @property
    def external_allowed(self): return self.mode == "hybrid"
    @property
    def title(self): return "X-Plane Native" if self.mode=="native" else "Hybrid Data"

# This is the frozen target allocation, not a claim of all providers implemented.
ALLOCATION = {
    "airports_heliports_runways": ["X-Plane","OpenAIP"],
    "taxiways_aprons": ["X-Plane"],
    "radio_navaids": ["X-Plane","OpenAIP"],
    "ifr_waypoints_airways_procedures": ["X-Plane"],
    "vfr_reporting_points": ["OpenAIP"],
    "controlled_restricted_danger_airspace": ["OpenAIP","X-Plane"],
    "obstacles": ["OpenAIP"],
    "coastlines_lakes_rivers_roads_railways_settlements_boundaries": ["Natural Earth"],
    "terrain": ["Sonny Terrain","X-Plane"],
    "weather_traffic": ["X-Plane live telemetry"],
}
def profile_path():
    return Path(os.environ.get("LOCALAPPDATA",str(Path.home())))/"UniversalGAEHSI_v073"/"data_mode.json"
def load_choice(path):
    try:
        d=json.loads(Path(path).read_text(encoding="utf-8"))
        if d.get("schema")!=1: return None
        return DataChoice(d["mode"],d["native_radio_authorized"])
    except (OSError,ValueError,KeyError,TypeError,AttributeError): return None
def save_choice(path,choice):
    path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w",encoding="utf8",dir=path.parent,prefix=".data-mode-",delete=False) as f:
        tmp=Path(f.name)
        json.dump({"schema":1,"mode":choice.mode,"native_radio_authorized":choice.native_radio_authorized},f)
    try: os.replace(tmp,path)
    finally:
        if tmp.exists(): tmp.unlink()
def prompt_console(previous=None):
    if not sys.stdin.isatty(): raise RuntimeError("Choose --data-mode native or --data-mode hybrid for noninteractive startup.")
    print("\nUniversal GA EHSI — geographical data source\n1  X-Plane Native (no external DB; basemap and terrain unavailable in this build)\n2  Hybrid Data (existing Natural Earth, OpenAIP, Sonny + native airports)\nQ  Exit",flush=True)
    while True:
        s=input("Mode [1/2/Q]: ").strip().lower()
        if s=="q": raise InterruptedError("Startup cancelled")
        if s in ("1","2"): break
    radio=input("Do you have permission to display your installed native radio navigation data in this independent simulator display? [y/N]: ").strip().lower()=="y"
    return DataChoice("native" if s=="1" else "hybrid",radio)
def choose_gui(previous=None):
    try:
        import tkinter as tk
        root=tk.Tk()
    except Exception:
        return prompt_console(previous)
    root.title("Universal GA EHSI — Data source"); root.configure(bg="#101820"); root.resizable(True,False); root.geometry("720x480"); root.minsize(600,480)
    root.attributes("-topmost",True); root.after(400,lambda:root.attributes("-topmost",False))
    result=[]
    mode=tk.StringVar(value=previous.mode if previous else "hybrid")
    radio=tk.BooleanVar(value=previous.native_radio_authorized if previous else False)
    wrap=tk.Frame(root,bg="#101820",padx=25,pady=20); wrap.pack(fill="both",expand=True)
    tk.Label(wrap,text="UNIVERSAL GA EHSI",font=("Segoe UI",19,"bold"),fg="#65d5ea",bg="#101820").pack(anchor="w")
    tk.Label(wrap,text="Choose your geographical data source",font=("Segoe UI",11),fg="#c5d5de",bg="#101820").pack(anchor="w",pady=(3,14))
    for val,title,description in [
        ("native","X-Plane Native","Installed X-Plane airport data and permitted native radio data.\nNo external geographical databases. Native basemap, airspace and terrain are not yet available."),
        ("hybrid","Hybrid Data","Native airport infrastructure plus existing Natural Earth, OpenAIP and Sonny Terrain.\nNative terrain fallback is not yet active.")]:
        frame=tk.Frame(wrap,bg="#20323d",padx=12,pady=10,highlightthickness=1,highlightbackground="#44606c"); frame.pack(fill="x",pady=(0,9))
        tk.Radiobutton(frame,text=title,variable=mode,value=val,fg="#e8f4f7",bg="#20323d",selectcolor="#15313c",activebackground="#20323d",activeforeground="#65d5ea",font=("Segoe UI",13,"bold"),anchor="w").pack(fill="x")
        tk.Label(frame,text=description,bg="#20323d",fg="#c5d5de",font=("Segoe UI",10),justify="left",wraplength=575,anchor="w").pack(fill="x",padx=22)
    tk.Checkbutton(wrap,text="I have permission to display my installed native radio navigation data.",variable=radio,bg="#101820",fg="#dce8ed",selectcolor="#20323d",activebackground="#101820",activeforeground="#65d5ea",font=("Segoe UI",10),wraplength=610,justify="left").pack(anchor="w",pady=5)
    tk.Label(wrap,text="Simulation only. This choice does not grant third-party data licences.",bg="#101820",fg="#a6b9c4",font=("Segoe UI",9)).pack(anchor="w")
    bar=tk.Frame(wrap,bg="#101820");bar.pack(fill="x",pady=(12,0))
    def accept():
        result.append(DataChoice(mode.get(),radio.get()));root.destroy()
    tk.Button(bar,text="Continue",command=accept,bg="#65d5ea",fg="#102029",font=("Segoe UI",11,"bold"),padx=18,pady=5,relief="flat").pack(side="right")
    tk.Button(bar,text="Exit",command=root.destroy,bg="#20323d",fg="#e8f4f7",font=("Segoe UI",11),padx=16,pady=5,relief="flat").pack(side="right",padx=8)
    root.protocol("WM_DELETE_WINDOW",root.destroy);root.mainloop()
    if not result: raise InterruptedError("Startup cancelled")
    return result[0]
def resolve_choice(explicit=None,choose=False,radio=False,path=None):
    path=Path(path or profile_path())
    if explicit:
        if choose: raise ValueError("Use --data-mode or --choose-data-mode, not both.")
        return DataChoice(explicit,radio)
    saved=load_choice(path)
    if saved and not choose:
        return DataChoice(saved.mode,saved.native_radio_authorized or radio)
    c=choose_gui(saved)
    try: save_choice(path,c)
    except OSError as e: print("Mode preference could not be saved:",e,flush=True)
    return c

class UnavailableGeography:
    """Neutral background, not a fabricated land/ocean layer."""
    def __init__(self,reason):
        self.reason=reason; self.path=None
    def metadata(self):
        return {"source":"Basemap unavailable","layers":[],"available":False,"reason":self.reason,"tile_size":512,"generated_tiles":0}
    def tile(self,detail,z,x,y):
        if detail not in ("10m","50m","110m") or not (1<=z<=12 and 0<=x<2**z and 0<=y<2**z): raise ValueError("Invalid tile")
        return b'{"polygons":[],"lines":[],"places":[],"build_ms":0,"available":false}'

class UnavailableOverlay:
    def __init__(self,reason):
        self.reason=reason;self.error=None
    def metadata(self):
        return {"exists":False,"loaded":False,"error":None,"reason":self.reason,"counts":{"airspaces":0,"reporting-points":0},"countries":[],"source":"Unavailable","skipped":0}
    def tile(self,z,x,y):
        if not (1<=z<=12 and 0<=x<2**z and 0<=y<2**z):raise ValueError("Invalid overlay tile")
        return json.dumps({"lines":[],"points":[],"build_ms":0,"meta":self.metadata()}).encode()

class UnavailableTerrain:
    def __init__(self,reason):self.reason=reason
    def query(self,*_):return {"error":self.reason,"alerts":False}
    def close(self):pass

def source_status(choice,geo,aip,xnav,terrain):
    g=geo.metadata(); a=aip.metadata(); x=xnav.metadata()
    t=not isinstance(terrain,UnavailableTerrain)
    return {"mode":choice.mode,"title":choice.title,"external_allowed":choice.external_allowed,
            "native_radio_authorized":choice.native_radio_authorized,
            "geography_available":g.get("available",True),
            "geography_source":g.get("source"),"geography_reason":g.get("reason"),
            "airspace_source":"OpenAIP" if a["exists"] and not a.get("error") else "Unavailable",
            "airspace_reason":a.get("reason") or a.get("error"),
            "terrain_available":t,"terrain_source":"Sonny Terrain" if t else "Unavailable",
            "terrain_reason":None if t else terrain.reason,
            "native_terrain_fallback":"Not implemented: native raster georeferencing and vertical datum not verified",
            "native_airspace_fallback":"Not implemented",
            "airport_source":"X-Plane" if x["airport_available"] else "Unavailable","native_index_state":x["state"],
            "radio_source":"X-Plane" if x["radio_available"] else "Unavailable",
            "planned_allocation":ALLOCATION}
