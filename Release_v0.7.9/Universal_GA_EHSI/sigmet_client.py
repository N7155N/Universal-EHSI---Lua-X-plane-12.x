"""NOAA AWC combined current SIGMET GeoJSON; public read-only feed, simulation only."""
import datetime as dt
import json, math, threading, time, urllib.request
URL="https://aviationweather.gov/api/data/sigmet?format=geojson"
MAX_BYTES=4*1024*1024
MAX_FEATURES=1000
INTERVAL=60
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None
def utc_seconds(value):
    if not isinstance(value,str):raise ValueError("Expected ISO UTC timestamp")
    v=dt.datetime.fromisoformat(value.replace("Z","+00:00"))
    if v.tzinfo is None:raise ValueError("Missing timezone")
    return v.timestamp()
def numeric(v):
    return isinstance(v,(float,int)) and not isinstance(v,bool) and math.isfinite(v)
def ft(v):
    return v if numeric(v) and -2000<=v<=100000 else None
def short(v,n=40):
    return v[:n] if isinstance(v,str) else ""
def geometry(g):
    if not isinstance(g,dict):raise ValueError("No geometry")
    kind=g.get("type");coords=g.get("coordinates")
    polygons=[coords] if kind=="Polygon" else coords if kind=="MultiPolygon" else None
    if not isinstance(polygons,list) or not 1<=len(polygons)<=64:raise ValueError("Unsupported geometry")
    out=[];total=0
    for poly in polygons:
        if not isinstance(poly,list) or not 1<=len(poly)<=64:raise ValueError("Invalid polygon")
        rings=[]
        for ring in poly:
            if not isinstance(ring,list) or not 4<=len(ring)<=4096:raise ValueError("Invalid ring")
            total+=len(ring)
            if total>20000:raise ValueError("Geometry too large")
            pts=[]
            for pt in ring:
                if not isinstance(pt,list) or len(pt)<2 or not all(numeric(x) for x in pt[:2]) or not -360<=pt[0]<=360 or not -90<=pt[1]<=90:raise ValueError("Invalid coordinate")
                pts.append([((pt[0]+180)%360)-180,pt[1]])  # NOAA may emit 0..360 longitude near dateline
            if pts[0]!=pts[-1] or len({tuple(x) for x in pts[:-1]})<3:raise ValueError("Invalid closed ring")
            rings.append(pts)
        out.append(rings)
    return out
def parse(doc,now):
    if not isinstance(doc,dict) or doc.get("type")!="FeatureCollection" or not isinstance(doc.get("features"),list) or len(doc["features"])>MAX_FEATURES:raise ValueError("Invalid NOAA FeatureCollection")
    rows=[];bad=0;seen=set()
    for f in doc["features"]:
        if not isinstance(f,dict) or f.get("type")!="Feature" or not isinstance(f.get("properties"),dict):
            bad+=1;continue
        p=f["properties"];hazard=p.get("hazard")
        if hazard not in ("TS","CONV"):continue
        try:
            start,end=utc_seconds(p["validTimeFrom"]),utc_seconds(p["validTimeTo"])
            if start>=end:raise ValueError("Invalid validity")
            if not start<=now<end:continue
            # An active snapshot replaces prior records. Explicit cancellation is not a polygon.
            if str(p.get("status","")).upper() in ("CANCEL","CNL","CANCELLATION","CANCELLED") or str(p.get("sigmetType","")).upper() in ("CNL","CANCEL"):continue
            polygons=geometry(f.get("geometry"))
            base,top=ft(p.get("base")),ft(p.get("top"))
            if base is not None and top is not None and base>top:base=top=None
            key=(short(p.get("icaoId")),short(p.get("firId")),short(p.get("seriesId")),start,end,hazard,short(p.get("qualifier")),base,top,short(p.get("sigmetType")),json.dumps(polygons,separators=(",",":")))
            if key in seen:continue
            seen.add(key)
            rows.append(dict(hazard=hazard,qualifier=short(p.get("qualifier"),12),kind=short(p.get("sigmetType"),8),fir=short(p.get("firId"),12),series=short(p.get("seriesId"),20),start=start,end=end,base=base,top=top,direction=short(p.get("dir"),8),speed=short(str(p["spd"]) if p.get("spd") is not None else "",12),polygons=polygons))
        except (ValueError,TypeError,KeyError,OverflowError):bad+=1
    return rows,bad
def download():
    req=urllib.request.Request(URL,headers={"User-Agent":"Universal-GA-EHSI/0.7.9 (flight simulation)","Accept":"application/geo+json, application/json"},method="GET")
    with urllib.request.build_opener(NoRedirect()).open(req,timeout=12) as response:
        if response.status==204:return {"type":"FeatureCollection","features":[]}
        data=response.read(MAX_BYTES+1)
        if len(data)>MAX_BYTES:raise ValueError("SIGMET response too large")
        return json.loads(data)
class SigmetClient:
    """One shared 60-second request budget. On failed refresh, withhold previous polygons."""
    def __init__(self,enabled,fetch=download,clock=time.time,mono=time.monotonic):
        self.enabled=enabled;self.fetch=fetch;self.clock=clock;self.mono=mono;self.lock=threading.Lock();self.due=0;self.snapshot=None
    def query(self):
        if not self.enabled:return {"state":"excluded","features":[]}
        with self.lock:
            now=self.clock()
            if self.snapshot is None or self.mono()>=self.due:
                self.due=self.mono()+INTERVAL
                try:
                    doc=self.fetch();now=self.clock();rows,bad=parse(doc,now)
                    self.snapshot=dict(state="partial" if bad else "current",features=rows,bad=bad,checked=now)
                except Exception:
                    self.snapshot=dict(state="unavailable",features=[],bad=0,checked=now)
            current=self.snapshot
            return {**current,"features":[f for f in current["features"] if f["start"]<=now<f["end"]],"age_s":max(0,now-current["checked"])}
