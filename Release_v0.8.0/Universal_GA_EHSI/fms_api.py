"""Read-only X-Plane Web API inventory and manually labelled value snapshots."""
from __future__ import annotations
import datetime as dt, urllib.request, urllib.error, json, re, time, base64, csv
from pathlib import Path

PREFIXES=("AirbusFBW/","laminar/B738/","sim/cockpit2/radios/","sim/cockpit2/autopilot/","sim/cockpit2/indicators/","sim/cockpit/radios/","sim/cockpit/autopilot/","sim/flightmodel/position/","sim/aircraft/view/")
KEYWORDS=re.compile(r"fms|fmgs|fmc|mcdu|lnav|gpss|gps|nav|loc|glide|approach|fma|waypoint|wpt|xtrack|cross.?track|course|dtk|hsi|cdi|bearing|distance|lateral|managed|mode|heading",re.I)
EXACT={"sim/flightmodel/position/latitude","sim/flightmodel/position/longitude","sim/aircraft/view/acf_ICAO","sim/aircraft/view/acf_descrip","sim/aircraft/view/acf_relative_path","sim/cockpit2/autopilot/gpss_status","sim/cockpit2/radios/actuators/HSI_source_select_pilot","sim/cockpit2/radios/actuators/HSI_source_select_copilot"}
def relevant(name):
    return name.startswith(("AirbusFBW/","laminar/B738/")) or name in EXACT or (name.startswith(PREFIXES) and bool(KEYWORDS.search(name)))
def utc():return dt.datetime.now(dt.timezone.utc).isoformat()
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None
class Inspector:
    def __init__(self,port=8086):
        if not 1<=int(port)<=65535:raise ValueError("Invalid Web API port")
        self.base=f"http://127.0.0.1:{int(port)}/api";self.version=None
        self.opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    def get(self,path,ver=None):
        url=self.base+"/"+(ver or self.version)+path
        with self.opener.open(urllib.request.Request(url,method="GET"),timeout=6) as r:
            data=r.read(16*1024*1024+1)
            if len(data)>16*1024*1024:raise ValueError("X-Plane response too large")
            return json.loads(data)["data"]
    def discover(self):
        for ver in ("v3","v2","v1"):
            try:count=self.get("/datarefs/count",ver);self.version=ver;break
            except urllib.error.HTTPError as e:
                if e.code not in (400,404):raise
        else:raise RuntimeError("No supported X-Plane Web API")
        if not isinstance(count,int) or not 0<count<=100000:raise RuntimeError("No aircraft loaded or unsupported registry count")
        found=[]
        for i in range(0,count,1000):
            page=self.get(f"/datarefs?start={i}&limit={min(1000,count-i)}")
            if not isinstance(page,list) or len(page)!=min(1000,count-i):raise RuntimeError("Registry changed during discovery; retry")
            found.extend(page)
        if len({r["id"] for r in found})!=count:raise RuntimeError("Registry changed during discovery; retry")
        return [r for r in found if relevant(r["name"])],count
    def capture(self,refs,label):
        if not refs or len(refs)>120:raise ValueError("Select 1–120 candidate references")
        rows=[]
        for ref in refs:
            try:
                # Re-resolve exact name for a new snapshot (IDs may change on restart).
                from urllib.parse import urlencode
                current=self.get("/datarefs?"+urlencode({"filter[name]":ref["name"]}))
                hit=next((x for x in current if x["name"]==ref["name"]),None)
                if hit is None:raise ValueError("Reference not registered")
                val=self.get("/datarefs/"+str(int(hit["id"]))+"/value")
                if hit.get("value_type")=="data" and isinstance(val,str):
                    try:val={"base64":val[:4096],"text":base64.b64decode(val,validate=True)[:2048].decode("utf-8","replace").rstrip("\0")}
                    except Exception:val={"base64":val[:4096]}
                if isinstance(val,list) and len(val)>512:val={"first_512":val[:512],"length":len(val)}
                rows.append({"name":ref["name"],"value_type":hit.get("value_type"),"value":val,"read_utc":utc(),"status":"read; semantics unverified"})
            except Exception as e:rows.append({"name":ref["name"],"value":None,"read_utc":utc(),"status":"unavailable: "+type(e).__name__})
        return {"label":label,"utc":utc(),"api":self.version,"rows":rows,"scope":"Read-only; namespace presence is not proof of active aircraft/mode; manual FMA label."}

def export(path,snapshots,inventory):
    path=Path(path);path.write_text(json.dumps({"snapshots":snapshots,"inventory":inventory},indent=2),encoding="utf-8")
    with path.with_suffix(".csv").open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.writer(f);w.writerow(["snapshot","utc","name","value_type","value","status"])
        for s in snapshots:
            for r in s["rows"]:
                w.writerow([s["label"],r["read_utc"],r["name"],r.get("value_type",""),json.dumps(r["value"],ensure_ascii=False),r["status"]])
