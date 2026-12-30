"""Read-only OPERA CIRRUS acquisition and geographic preview; simulation only."""
from __future__ import annotations
import datetime as dt, json, re, time, urllib.request, urllib.parse, urllib.error, math, os, tempfile
from pathlib import Path
from dataclasses import dataclass
import numpy as np
from pyproj import CRS, Transformer
from PIL import Image

BASE = "https://api.meteogate.eu/eu-eumetnet-weather-radar"
S3 = "s3.r1.cloud.eumetsat.int"
UTC = dt.timezone.utc
PAT = re.compile(r"^/openradar-24h/(\d{4})/(\d{2})/(\d{2})/OPERA/COMP/(OPERA@(\d{8}T\d{4})@0@DBZH\.h5)$")
# Display bins only: not Laminar native thresholds or operational severity.
EDGES = [0,5,10,15,20,25,30,35]
COLORS = np.array([[188,228,237],[0,229,255],[100,149,237],[16,0,245],[0,237,0],[85,165,0],[52,124,0],[255,240,0],[255,204,0]], dtype=np.uint8)
DRY = [18,35,45]
NODATA = [91,105,113]
MAX_BYTES = 100 * 1024 * 1024

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None

OPENER=urllib.request.build_opener(NoRedirect())
def utcnow(): return dt.datetime.now(UTC)
def iso(t): return t.strftime("%Y-%m-%dT%H:%M:%SZ")
def get(url,key="",limit=MAX_BYTES):
    u=urllib.parse.urlsplit(url)
    if u.scheme!="https" or u.hostname not in ("api.meteogate.eu",S3) or u.port not in (None,443) or u.username or u.password:
        raise ValueError("Unexpected radar host")
    headers={"User-Agent":"UniversalGAEHSI/0.7.8","Accept":"*/*"}
    if key and u.hostname=="api.meteogate.eu": headers["apikey"]=key
    req=urllib.request.Request(url,headers=headers,method="GET")
    with OPENER.open(req,timeout=25) as r:
        if r.status==204:return b"",dict(r.headers)
        payload=r.read(limit+1)
        if len(payload)>limit:raise ValueError("Response exceeds size limit")
        return payload,dict(r.headers)

def query_url(now):
    q=urllib.parse.urlencode({"datetime":iso(now-dt.timedelta(minutes=45))+"/"+iso(now),"f":"CoverageJSON","standard_name":"DBZH","format":"ODIM","method":"comp"})
    return BASE+"/collections/observations/locations/0-20010-0-OPERA?"+q

def link_record(href):
    u=urllib.parse.urlsplit(href)
    if u.scheme!="https" or u.netloc!=S3 or u.query or u.fragment:return None
    m=PAT.fullmatch(u.path)
    if not m:return None
    stamp=dt.datetime.strptime(m[5],"%Y%m%dT%H%M").replace(tzinfo=UTC)
    if stamp.strftime("%Y/%m/%d")!="/".join(m.group(i) for i in (1,2,3)):return None
    return stamp,m[4],href

def select_links(payload,now):
    out=[]
    for x in payload.get("links",[]):
        if not isinstance(x,dict):continue
        try: r=link_record(x.get("href",""))
        except (ValueError,TypeError,AttributeError):continue
        if r and r[0]<=now+dt.timedelta(seconds=60):out.append(r)
    return sorted(set(out),reverse=True)

def txt(v):return v.decode("utf-8") if isinstance(v,bytes) else str(v)

@dataclass
class Frame:
    stamp: dt.datetime
    values: np.ndarray   # dBZ, NaN missing, -inf undetect
    crs: CRS
    left: float
    top: float
    dx: float
    dy: float
    product: str
    source: str

def read_odim(path):
    import h5py
    with h5py.File(path,"r") as f:
        w=f["what"].attrs; g=f["where"].attrs
        if txt(w["object"])!="COMP":raise ValueError("Not an ODIM composite")
        stamp=dt.datetime.strptime(txt(w["date"])+txt(w["time"]),"%Y%m%d%H%M%S").replace(tzinfo=UTC)
        ds=f["dataset1"]; product=txt(ds["what"].attrs.get("prodname",""))
        if txt(ds["what"].attrs.get("product",""))!="MAX":raise ValueError("Not maximum reflectivity")
        field=next((ds[x] for x in ds if x.startswith("data") and "what" in ds[x] and txt(ds[x]["what"].attrs.get("quantity",""))=="DBZH"),None)
        if field is None:raise ValueError("DBZH quantity missing")
        a=field["what"].attrs; raw=field["data"]; nx,ny=int(g["xsize"]),int(g["ysize"])
        if raw.shape!=(ny,nx) or nx*ny>25_000_000:raise ValueError("Unexpected dimensions")
        dx,dy=float(g["xscale"]),float(g["yscale"])
        if not (math.isfinite(dx) and math.isfinite(dy) and dx>0 and dy>0):raise ValueError("Invalid grid spacing")
        gain,offset,nodata,undetect=(float(a[k]) for k in ("gain","offset","nodata","undetect"))
        if not all(map(math.isfinite,[gain,offset,nodata,undetect])) or gain<=0 or nodata==undetect:raise ValueError("Invalid scaling")
        crs=CRS.from_user_input(txt(g["projdef"]))
        if not crs.is_projected or any(abs(axis.unit_conversion_factor-1)>1e-9 for axis in crs.axis_info[:2]):raise ValueError("Non-metric grid")
        t=Transformer.from_crs("EPSG:4326",crs,always_xy=True)
        corners={k:t.transform(float(g[k+"_lon"]),float(g[k+"_lat"])) for k in ("LL","LR","UL","UR")}
        left,top=corners["UL"]; exp={"LL":(left,top-ny*dy),"LR":(left+nx*dx,top-ny*dy),"UR":(left+nx*dx,top)}
        for k,(x,y) in exp.items():
            if not all(map(math.isfinite,(*corners[k],x,y))) or math.hypot(corners[k][0]-x,corners[k][1]-y)>max(dx,dy)*.6:
                raise ValueError("Grid corner/spacing mismatch")
        r=raw[:]; missing=(r==nodata)|~np.isfinite(r); dry=(r==undetect)&~missing
        vals=(r*gain+offset).astype(np.float32); vals[missing]=np.nan; vals[dry]=-np.inf
        vals[(~missing)&(~dry)&((vals<-100)|(vals>100))]=np.nan
    return Frame(stamp,vals,crs,left,top,dx,dy,product,"EUMETNET OPERA / Meteo France · CC BY 4.0")

def validate_timestamp(frame,stamp):
    if abs((frame.stamp-stamp).total_seconds())>60:raise ValueError("File timestamp does not match advertised product")

def render(frame,lat,lon,radius_nm,n=512):
    if not (-85<=lat<=85 and -180<=lon<=180 and 5<=radius_nm<=320 and 64<=n<=1024):raise ValueError("Invalid preview centre/range")
    start=time.perf_counter()
    local=CRS.from_proj4(f"+proj=aeqd +lat_0={lat} +lon_0={lon} +datum=WGS84 +units=m +no_defs")
    t=Transformer.from_crs(local,frame.crs,always_xy=True)
    a=(np.arange(n)+.5-n/2)*(2*radius_nm*1852/n); xx,yy=np.meshgrid(a,-a)
    sx,sy=t.transform(xx,yy); valid=np.isfinite(sx)&np.isfinite(sy)
    col=np.floor(np.where(valid,(sx-frame.left)/frame.dx,-1)).astype(np.int64)
    row=np.floor(np.where(valid,(frame.top-sy)/frame.dy,-1)).astype(np.int64)
    valid &= (row>=0)&(col>=0)&(row<frame.values.shape[0])&(col<frame.values.shape[1])
    v=np.full((n,n),np.nan,dtype=np.float32);v[valid]=frame.values[row[valid],col[valid]]
    circle=(xx*xx+yy*yy)<=(radius_nm*1852)**2
    missing=np.isnan(v); dry=np.isneginf(v); wet=np.isfinite(v)
    rgb=np.full((n,n,3),DRY,np.uint8); rgb[missing]=NODATA
    hatch=missing&((np.indices((n,n)).sum(axis=0)%12)<3);rgb[hatch]=[116,127,133]
    rgb[wet]=COLORS[np.searchsorted(EDGES,v[wet],side="right")];rgb[~circle]=[9,19,27]
    metrics={"coverage_pct":float(round(100*np.count_nonzero(circle&~missing)/np.count_nonzero(circle),2)),"echo_pct":float(round(100*np.count_nonzero(circle&wet)/np.count_nonzero(circle),2)),"dry_pct":float(round(100*np.count_nonzero(circle&dry)/np.count_nonzero(circle),2)),"render_ms":round((time.perf_counter()-start)*1000,1)}
    return Image.fromarray(rgb),metrics

class RadarClient:
    def __init__(self,cache):self.cache=Path(cache);self.cache.mkdir(parents=True,exist_ok=True);self.current=None
    def cached(self):
        out=[]
        for path in self.cache.glob("OPERA@*@0@DBZH.h5"):
            try:
                stamp=dt.datetime.strptime(path.name[6:19],"%Y%m%dT%H%M").replace(tzinfo=UTC)
                if stamp<=utcnow()+dt.timedelta(seconds=60):out.append((stamp,path))
            except ValueError:pass
        return sorted(out,reverse=True)
    def prune(self):
        for _,p in self.cached()[6:]:
            try:p.unlink()
            except OSError:pass
    def load_cached(self):
        start=time.perf_counter()
        for stamp,p in self.cached():
            try:
                frame=self.current if self.current is not None and self.current.stamp==stamp else read_odim(p)
                validate_timestamp(frame,stamp);self.current=frame
                return frame,{"status":"LOCAL CACHE · not checked online","total_ms":round((time.perf_counter()-start)*1000,1),"bytes":p.stat().st_size,"download_ms":0}
            except Exception:continue
        raise RuntimeError("No valid cached radar files")
    def fetch(self,key=""):
        start=time.perf_counter(); now=utcnow(); meta={}; status="LIVE"; error=None
        try:
            body,headers=get(query_url(now),key,5*1024*1024)
            meta["query_ms"]=round((time.perf_counter()-start)*1000,1)
            meta["rate_remaining"]=next((v for k,v in headers.items() if k.lower()=="x-ratelimit-remaining"),None)
            rows=select_links(json.loads(body) if body else {},now)
            if not rows:raise ValueError("No current OPERA DBZH product links")
            stamp,name,url=rows[0];p=self.cache/name
            if p.exists():
                try:
                    t=time.perf_counter(); frame=self.current if self.current is not None and self.current.stamp==stamp else read_odim(p);validate_timestamp(frame,stamp);self.current=frame;meta["decode_ms"]=round((time.perf_counter()-t)*1000,1)
                    status="CACHE HIT (latest advertised)";meta["download_ms"]=0;meta["bytes"]=p.stat().st_size
                    return frame,{**meta,"status":status,"total_ms":round((time.perf_counter()-start)*1000,1)}
                except Exception:p.unlink()
            t=time.perf_counter(); blob,_=get(url);meta["download_ms"]=round((time.perf_counter()-t)*1000,1);meta["bytes"]=len(blob)
            if not blob.startswith(b"\x89HDF\r\n\x1a\n"):raise ValueError("Download was not HDF5")
            with tempfile.NamedTemporaryFile(dir=self.cache,suffix=".part",delete=False) as tmp:tmp.write(blob);tmp_path=Path(tmp.name)
            try:
                t=time.perf_counter();frame=read_odim(tmp_path);validate_timestamp(frame,stamp);meta["decode_ms"]=round((time.perf_counter()-t)*1000,1)
                os.replace(tmp_path,p)
            finally:tmp_path.unlink(missing_ok=True)
            self.prune()
        except Exception as e:
            error=f"HTTP {e.code}" if isinstance(e,urllib.error.HTTPError) else type(e).__name__+": "+str(e)
            # Never expose request URLs, response bodies or credentials.
            if key:error=error.replace(key,"[redacted]")
            for stamp,p in self.cached():
                try:frame=read_odim(p);validate_timestamp(frame,stamp);status="RETAINED CACHE · fetch failed";break
                except Exception:continue
            else:raise RuntimeError(error) from None
        self.current=frame
        return frame,{**meta,"status":status,"error":error,"total_ms":round((time.perf_counter()-start)*1000,1)}
