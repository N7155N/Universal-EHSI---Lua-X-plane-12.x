"""Universal GA EHSI external read-only instrument — v0.8.0 (Universal GA instrument housing).
Python 3 standard library core; optional isolated Windows WebView2 desktop presentation.
No simulator or database modification. Live Windows validation still required.
"""
import argparse
import functools
import statistics
import json
import math
import sqlite3
import socket
import struct
import threading
import time
import webbrowser
import os
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, urlencode
from http.client import HTTPConnection, HTTPException
from terrain_client import TerrainClient
from airbus_adapter import AirbusReceiver, overlay as airbus_overlay
from opera_client import OperaClient
from sigmet_client import SigmetClient
from data_sources import (resolve_choice, source_status, UnavailableGeography, UnavailableOverlay, UnavailableTerrain)

VERSION = "0.8.0"
DEFAULT_GPKG = r"D:\GeoData\Sources\NaturalEarth\natural_earth_vector.gpkg"
LEGACY_GPKG = r"K:\Downloads\NaturalEarth\packages\natural_earth_vector.gpkg"
SIZE = 512
CATEGORIES = {
    "land": ("land",),
    "urban": ("urban_areas",),
    "lakes": ("lakes",),
    "coastline": ("coastline",),
    "rivers": ("rivers_lake_centerlines",),
    "boundaries": ("admin_0_boundary_lines_land",),
    "railways": ("railroads",),
    "roads": ("roads",),
    "places": ("populated_places_simple", "populated_places"),
}

def quote(s):
    return '"' + s.replace('"', '""') + '"'

def connect(path):
    db = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)
    db.execute("PRAGMA query_only=ON")
    return db

def project(lon, lat):
    lat = math.radians(max(-85.05112878, min(85.05112878, lat)))
    return ((lon + 180.0) / 360.0, (1 - math.asinh(math.tan(lat)) / math.pi) / 2)

def unproject(x, y):
    return (x * 360 - 180, math.degrees(math.atan(math.sinh(math.pi * (1 - 2*y)))))

def gpkg_header(blob):
    if not blob or len(blob) < 8 or blob[:2] != b"GP" or blob[2] != 0:
        raise ValueError("Not standard GeoPackage geometry")
    flags = blob[3]
    envelope = (flags >> 1) & 7
    if flags & 32 or envelope > 4:
        raise ValueError("Unsupported extended geometry")
    end = "<" if flags & 1 else ">"
    count = (0, 4, 6, 6, 8)[envelope]
    srs = struct.unpack_from(end + "i", blob, 4)[0]
    if srs != 4326:
        raise ValueError(f"Expected WGS84 (4326), found {srs}")
    box = struct.unpack_from(end+"4d", blob, 8) if count else None
    return 8 + count*8, box, bool(flags & 16)

def wkb(blob):
    pos, box, empty = gpkg_header(blob)
    if empty:
        return ()
    def read(offset, depth=0):
        if depth > 20 or offset+5 > len(blob):
            raise ValueError("Invalid WKB")
        byte_order = blob[offset]
        if byte_order not in (0, 1):
            raise ValueError("Invalid WKB byte order")
        e = "<" if byte_order else ">"
        t = struct.unpack_from(e+"I",blob,offset+1)[0]
        offset += 5
        dims = 2
        if 1000 <= t < 4000:
            group,t=divmod(t,1000)
            dims = 4 if group==3 else 3
        def n():
            nonlocal offset
            value=struct.unpack_from(e+"I",blob,offset)[0]
            offset+=4
            if value>10_000_000: raise ValueError("Invalid WKB count")
            return value
        def coords(k):
            nonlocal offset
            end=offset+k*8*dims
            if end>len(blob): raise ValueError("Truncated WKB")
            points = tuple((p[0],p[1]) for p in struct.iter_unpack(e+("d"*dims),memoryview(blob)[offset:end]))
            offset=end
            return points
        if t==1:
            p=coords(1)[0]
            out=[("point",(p,))] if all(map(math.isfinite,p)) else []
        elif t==2:
            out=[("line",coords(n()))]
        elif t==3:
            out=[("polygon",tuple(coords(n()) for _ in range(n())))]
        elif t in (4,5,6,7):
            out=[]
            for _ in range(n()):
                child,offset=read(offset,depth+1);out.extend(child)
        else:
            raise ValueError(f"Unsupported WKB type {t}")
        return out,offset
    return tuple(read(pos)[0])

def bounds(path):
    return (min(p[0] for p in path), min(p[1] for p in path),
            max(p[0] for p in path), max(p[1] for p in path))

def overlaps(a,b):
    return a[0]<=b[2] and a[2]>=b[0] and a[1]<=b[3] and a[3]>=b[1]

def project_path(path):
    return tuple(project(x,y) for x,y in path if math.isfinite(x) and math.isfinite(y))

def clip_polygon(path,b):
    # Sutherland-Hodgman clipping of each ring; even-odd fill preserves holes.
    if len(path)<3: return []
    if path[0]==path[-1]: path=path[:-1]
    for axis,limit,sign in ((0,b[0],1),(0,b[2],-1),(1,b[1],1),(1,b[3],-1)):
        if not path: break
        out=[]
        prev=path[-1]
        prev_in=(prev[axis]-limit)*sign>=0
        for curr in path:
            curr_in=(curr[axis]-limit)*sign>=0
            if curr_in!=prev_in:
                t=(limit-prev[axis])/(curr[axis]-prev[axis])
                cross=[prev[0]+t*(curr[0]-prev[0]),prev[1]+t*(curr[1]-prev[1])]
                cross[axis]=limit
                out.append(tuple(cross))
            if curr_in: out.append(curr)
            prev,prev_in=curr,curr_in
        path=out
    return path if len(path)>=3 else []

def clip_segment(a,b,r):
    dx,dy=b[0]-a[0],b[1]-a[1];t0,t1=0.,1.
    for p,q in ((-dx,a[0]-r[0]),(dx,r[2]-a[0]),(-dy,a[1]-r[1]),(dy,r[3]-a[1])):
        if not p:
            if q<0:return None
        else:
            t=q/p
            if p<0:t0=max(t0,t)
            else:t1=min(t1,t)
            if t0>t1:return None
    return ((a[0]+dx*t0,a[1]+dy*t0),(a[0]+dx*t1,a[1]+dy*t1))

def clip_line(path,rect):
    chunks=[];current=[]
    for a,b in zip(path,path[1:]):
        seg=clip_segment(a,b,rect)
        if not seg:
            if len(current)>1:chunks.append(current)
            current=[];continue
        start,end=seg
        if not current or math.dist(current[-1],start)>1e-12:
            if len(current)>1:chunks.append(current)
            current=[start]
        current.append(end)
    if len(current)>1:chunks.append(current)
    return chunks

def decimate(points,tol,closed=False):
    if len(points)<3:return list(points)
    result=[points[0]]
    for p in points[1:-1]:
        if math.dist(p,result[-1])>=tol:result.append(p)
    result.append(points[-1])
    # Do not drop small polygons entirely or compromise their ring.
    return result if not closed or len(result)>=3 else list(points)

class Geography:
    def __init__(self,path):
        self.path=Path(path).resolve()
        self.layers={}
        with closing(connect(path)) as db:
            rows=db.execute("SELECT table_name,column_name,srs_id FROM gpkg_geometry_columns").fetchall()
            names={n.lower():(n,c,s) for n,c,s in rows}
            tables={r[0].lower() for r in db.execute("SELECT name FROM sqlite_master WHERE type IN ('table','view')")}
            for scale in ("10m","50m","110m"):
                for category,choices in CATEGORIES.items():
                    for suffix in choices:
                        candidate=names.get(f"ne_{scale}_{suffix}")
                        if not candidate:continue
                        table,col,srs=candidate
                        if srs!=4326:continue
                        info=db.execute(f"PRAGMA table_info({quote(table)})").fetchall()
                        pk=next((r[1] for r in info if r[5]==1),"rowid")
                        attrs={r[1].lower():r[1] for r in info}
                        index=f"rtree_{table}_{col}"
                        self.layers[(scale,category)]=(table,col,pk,index if index.lower() in tables else None,attrs)
                        break
        if not any(cat=="land" for scale,cat in self.layers):
            raise RuntimeError("No recognised Natural Earth WGS84 land layer in gpkg_geometry_columns")
        self.lock=threading.RLock()
        self.scans={}
        # Serialize tile build to avoid duplicate geometry work; browser fetch is async.
        self.build_lock=threading.Lock()
        self.tiles=functools.lru_cache(maxsize=128)(self._tile)
        self.shapes=functools.lru_cache(maxsize=384)(self._shapes)
        self.build_count=0
    def metadata(self):
        return {"version":VERSION,"source":"Natural Earth fallback","path":str(self.path),"layers":[{"scale":s,"kind":k,"table":v[0],"rtree":bool(v[3])} for (s,k),v in self.layers.items()],
                "tile_size":SIZE,"cache":str(self.tiles.cache_info()),"generated_tiles":self.build_count}
    def pick(self,scale,category):
        priorities={"110m":("110m","50m","10m"),"50m":("50m","110m","10m"),"10m":("10m","50m","110m")}[scale]
        return next((self.layers[(s,category)] for s in priorities if (s,category) in self.layers),None)
    def _select(self,db,layer,geo):
        table,col,pk,index,attrs=layer
        t,c,i=map(quote,(table,col,pk))
        columns=[]
        for opt in ("name_en","name","scalerank","pop_max","type"):
            columns.append("t."+quote(attrs[opt]) if opt in attrs else "NULL")
        header=f"SELECT t.{i},t.{c},"+",".join(columns)+f" FROM {t} AS t"
        w,s,e,n=geo
        if index:
            yield from db.execute(header+f" JOIN {quote(index)} AS r ON t.{i}=r.id WHERE r.maxx>=? AND r.minx<=? AND r.maxy>=? AND r.miny<=?",(w,e,s,n))
        else:
            # Read the envelope index once when a package lacks an RTree.
            scan=self.scans.get(table)
            if scan is None:
                scan=[]
                for ident,blob in db.execute(f"SELECT {i},{c} FROM {t}"):
                    if not blob:continue
                    _,envelope,empty=gpkg_header(blob)
                    if empty:continue
                    box=(envelope[0],envelope[2],envelope[1],envelope[3]) if envelope else (-180,-90,180,90)
                    scan.append((ident,box))
                self.scans[table]=scan
            ids=[ident for ident,box in scan if overlaps(box,geo)]
            for p in range(0,len(ids),400):
                sub=ids[p:p+400]
                yield from db.execute(header+f" WHERE t.{i} IN ("+",".join("?" for _ in sub)+")",sub)
    def _shapes(self,table,ident,blob):
        # Cache projected shapes so a large land polygon is decoded once.
        out=[]
        for typ,coords in wkb(blob):
            if typ=="point":
                p=project(*coords[0]);out.append((typ,(p,),(*p,*p)))
            elif typ=="line":
                path=project_path(coords)
                if len(path)>1:out.append((typ,path,bounds(path)))
            elif typ=="polygon":
                paths=tuple(project_path(p) for p in coords if len(p)>=3)
                if paths and paths[0]:
                    out.append((typ,paths,bounds(paths[0])))
        return tuple(out)
    def tile(self,detail,z,x,y):
        if detail not in ("10m","50m","110m") or not (1<=z<=12 and 0<=x<2**z and 0<=y<2**z):
            raise ValueError("Invalid tile")
        with self.build_lock:
            return self.tiles(detail,z,x,y)
    def _tile(self,detail,z,x,y):
        start=time.perf_counter()
        n=2**z
        # Include two-pixel overlap to avoid antialias seams after rotation.
        margin=2/(n*SIZE)
        rect=(max(0,x/n-margin),max(0,y/n-margin),min(1,(x+1)/n+margin),min(1,(y+1)/n+margin))
        west,north=unproject(rect[0],rect[1]);east,south=unproject(rect[2],rect[3])
        geo=(west,south,east,north)
        result={"polygons":[],"lines":[],"places":[]}
        def local(p):return [round((p[0]*n-x)*SIZE,2),round((p[1]*n-y)*SIZE,2)]
        def localpath(p,closed=False):return [local(pt) for pt in decimate(p,0.4/(n*SIZE),closed)]
        with closing(connect(self.path)) as db:
            for cat in CATEGORIES:
                if cat=="roads" and (detail!="10m" or z<7):continue
                if cat=="railways" and (detail!="10m" or z<8):continue
                if cat=="urban" and (detail=="110m" or z<5):continue
                layer=self.pick(detail,cat)
                if not layer:continue
                for ident,blob,name_en,name,rank,pop,road_type in self._select(db,layer,geo):
                    if not blob:continue
                    if cat=="places":
                        if rank is not None and isinstance(rank,(int,float)) and rank > (3 if z<=5 else 6 if z<=8 else 8):continue
                    if cat=="roads":
                        rt=str(road_type or "").lower()
                        major=any(k in rt for k in ("major","highway","motorway","primary","trunk")) and "secondary" not in rt
                        if not major and z<9:continue
                        if not major and rank is not None and isinstance(rank,(int,float)) and rank>7:continue
                    if cat=="railways" and z<10 and isinstance(rank,(int,float)) and rank>6:continue
                    for typ,points,box in self.shapes(layer[0],ident,blob):
                        if not overlaps(box,rect):continue
                        if typ=="point":
                            if cat=="places" and (name_en or name):
                                p=points[0]
                                if x/n<=p[0]<(x+1)/n and y/n<=p[1]<(y+1)/n:
                                    result["places"].append([*local(p),str(name_en or name)[:100],int(pop or 0)])
                        elif typ=="polygon" and cat in ("land","lakes","urban"):
                            outer=clip_polygon(points[0],rect)
                            if not outer:continue
                            rings=[localpath(outer,True)]
                            rings.extend(localpath(p,True) for ring in points[1:] if len(ring)>=3 and (p:=clip_polygon(ring,rect)))
                            result["polygons"].append([cat,rings])
                        elif typ=="line" and cat in ("rivers","boundaries","roads","coastline","railways"):
                            for chunk in clip_line(points,rect):
                                result["lines"].append(["roads_minor" if cat=="roads" and not major else cat,localpath(chunk)])
        result["places"].sort(key=lambda p:-p[3]);result["places"]=result["places"][:120]
        result["build_ms"]=round((time.perf_counter()-start)*1000,2)
        self.build_count+=1
        return json.dumps(result,separators=(",",":"),ensure_ascii=False).encode("utf-8")

DEFAULT_GEODATA = r"D:\GeoData\Database\geodata.sqlite3"
GEO_KIND={"land":"land","urban":"urban","lakes":"water_inland","coastline":"coastline","rivers":"river","boundaries":"border","railways":"railway","roads":"road","places":"settlement"}

class IndexedGeography(Geography):
    """Compatibility adapter to the existing cached tile and projection engine."""
    def __init__(self,path):
        self.path=Path(path).resolve(); self.layers={}
        with closing(connect(path)) as db:
            meta=dict(db.execute("SELECT key,value FROM metadata"))
            if meta.get("schema_version")!="1" or meta.get("crs")!="EPSG:4326":
                raise ValueError("Unsupported GeoData schema or CRS")
            db.execute("SELECT f.wkb,r.minx FROM feature_rtree r JOIN features f ON f.id=r.id LIMIT 1").fetchone()
            self.datasets=[r[0] for r in db.execute("SELECT dataset FROM datasets")]
            for kind,scale in db.execute("SELECT DISTINCT layer,scale FROM features WHERE scale IN (10,50,110)"):
                for cat,k in GEO_KIND.items():
                    if kind==k:self.layers[(str(scale)+"m",cat)]=(kind,scale,None,"feature_rtree",{})
        if not self.pick("10m","land"):raise ValueError("GeoData land layer unavailable")
        self.lock=threading.RLock();self.build_lock=threading.Lock();self.scans={}
        self.tiles=functools.lru_cache(maxsize=128)(self._tile)
        self.shapes=functools.lru_cache(maxsize=384)(self._shapes); self.build_count=0
    def metadata(self):
        return {**super().metadata(),"source":"GeoData","path":str(self.path),"datasets":self.datasets}
    def pick(self,scale,category):
        if category in ("roads","railways","urban"):
            if category!="urban" and scale!="10m":return None
            return self.layers.get((scale,category))
        return super().pick(scale,category)
    def _select(self,db,layer,geo):
        kind,scale=layer[:2];w,s,e,n=geo
        sql="""SELECT f.id,f.wkb,f.name,f.kind,f.properties
               FROM feature_rtree r CROSS JOIN features f ON f.id=r.id
               WHERE r.maxx>=? AND r.minx<=? AND r.maxy>=? AND r.miny<=? AND f.layer=? AND f.scale=?"""
        for ident,blob,name,tag,raw in db.execute(sql,(w,e,s,n,kind,scale)):
            try:p=json.loads(raw)
            except (ValueError,TypeError):p={}
            # The old decoder expects a GeoPackage header; raw WKB stays unchanged.
            yield ident,b"GP\x00\x01"+struct.pack("<i",4326)+blob,p.get("name_en"),name,p.get("scalerank"),p.get("pop_max"),tag

SOURCES = {0:"NAV1",1:"NAV2",2:"GPS1",3:"GPS2"}
FIELDS = {'heading': ('f', 'sim/cockpit2/gauges/indicators/heading_AHARS_deg_mag_{side}'), 'bug': ('f', 'sim/cockpit2/autopilot/heading_dial_deg_mag_{side}'), 'source': ('i', 'sim/cockpit2/radios/actuators/HSI_source_select_{side}'), 'course': ('f', 'sim/cockpit2/radios/actuators/hsi_obs_deg_mag_{side}'), 'obs_nav1': ('f', 'sim/cockpit2/radios/actuators/nav1_obs_deg_mag_{side}'), 'obs_nav2': ('f', 'sim/cockpit2/radios/actuators/nav2_obs_deg_mag_{side}'), 'obs_nav1_legacy': ('f', 'sim/cockpit/radios/nav1_obs_degm{suffix}'), 'obs_nav2_legacy': ('f', 'sim/cockpit/radios/nav2_obs_degm{suffix}'), 'gps1_sequencing': ('i', 'sim/cockpit/radios/gps_sequencing'), 'gps2_sequencing': ('i', 'sim/cockpit/radios/gps2_sequencing'), 'course_nav1': ('f', 'sim/cockpit2/radios/actuators/nav1_course_deg_mag_{side}'), 'course_nav2': ('f', 'sim/cockpit2/radios/actuators/nav2_course_deg_mag_{side}'), 'course_gps1': ('f', 'sim/cockpit/radios/gps_course_degtm{suffix}'), 'course_gps2': ('f', 'sim/cockpit/radios/gps2_course_degtm{suffix}'), 'horizontal': ('i', 'sim/cockpit2/radios/indicators/hsi_display_horizontal_{side}'), 'vertical': ('i', 'sim/cockpit2/radios/indicators/hsi_display_vertical_{side}'), 'cdi': ('f', 'sim/cockpit2/radios/indicators/hsi_hdef_dots_{side}'), 'vdi': ('f', 'sim/cockpit2/radios/indicators/hsi_vdef_dots_{side}'), 'to_from': ('i', 'sim/cockpit2/radios/indicators/hsi_flag_from_to_{side}'), 'gs_flag': ('i', 'sim/cockpit2/radios/indicators/hsi_flag_glideslope_{side}'), 'dme_valid': ('i', 'sim/cockpit2/radios/indicators/hsi_has_dme_{side}'), 'dme': ('f', 'sim/cockpit2/radios/indicators/hsi_dme_distance_nm_{side}'), 'power': ('i', 'sim/cockpit2/switches/avionics_power_on')}

def finite(v):
    return isinstance(v, (int, float)) and math.isfinite(v)

def angle(v):
    return v % 360 if finite(v) else None

def clamp(v, lo=-2.5, hi=2.5):
    return min(hi, max(lo, v))

def model(raw):
    """No fallback to another radio or to zero on missing/invalid data."""
    source = raw.get("source")
    power = raw.get("power")
    powered = power != 0
    hdg = angle(raw.get("heading")) if powered else None
    # A localizer's actual front course need not equal the selected OBS.
    # The manual course pointer follows the selected radio's OBS, not the
    # fixed localizer course. Keep the receiver course separately for comparison.
    course = nav_reference = None
    course_kind = "COURSE"
    if powered and source in (0, 1):
        radio = "nav1" if source == 0 else "nav2"
        nav_reference = angle(raw.get("course_" + radio))
        for key, label in (("obs_" + radio, "OBS"),
                           ("obs_" + radio + "_legacy", "OBS"),
                           ("course", "HSI OBS")):
            if finite(raw.get(key)):
                course, course_kind = angle(raw[key]), label
                break
    elif powered and source in (2, 3):
        gps = "gps1" if source == 2 else "gps2"
        # In GPS mode the analog course pointer tracks the real OBS.
        # The navigator's desired course is displayed separately; no sync writes.
        nav_reference = angle(raw.get("course_" + gps))
        if finite(raw.get("course")):
            course, course_kind = angle(raw["course"]), "GPS OBS" if raw.get(gps+"_sequencing")==1 else "OBS"
    mismatch = (nav_reference is not None and course is not None
                and abs((nav_reference-course+180)%360-180)>1.0)
    lateral = (powered and source in SOURCES and raw.get("horizontal") == 1
               and finite(raw.get("cdi")) and course is not None
               and (source not in (2,3) or raw.get("to_from") in (1,2)))
    vertical = (powered and source in SOURCES and raw.get("vertical") == 1
                and raw.get("gs_flag") != 1 and finite(raw.get("vdi")))
    dme = raw.get("dme")
    return dict(power=power, heading=hdg, bug=angle(raw.get("bug")) if powered else None,
                course=course, course_kind=course_kind, nav_reference=nav_reference, course_mismatch=mismatch, source=SOURCES.get(source, "UNKNOWN"), gps=source in (2,3),
                lateral=lateral, vertical=vertical,
                cdi=raw["cdi"] if lateral else None, vdi=raw["vdi"] if vertical else None,
                direction={1:"TO",2:"FROM"}.get(raw.get("to_from"), ""),
                dme=dme if powered and source in SOURCES and raw.get("dme_valid")==1
                        and finite(dme) and dme>=0 and (source not in (2,3) or raw.get("to_from") in (1,2)) else None,
                gs_flag=raw.get("gs_flag")==1)

# Additive SDP1 input only. No UDP send, no simulator dataref or command writes.
TELEMETRY_PORT=49103
STALE_SECONDS=1.0

def decode_packet(payload):
    if len(payload)>8192:
        raise ValueError("Oversized packet")
    text=payload.decode("ascii","strict").strip()
    p=text.split(",")
    if len(p)<12 or p[:3]!=["SDP1","EHSI","1"] or p[3] not in ("pilot","copilot"):
        raise ValueError("Not SDP1 EHSI v1")
    side=p[3]
    seq=int(p[4]); lat,lon,psi,alt,gs,vs=map(float,p[5:11]);ground=int(p[11])
    if not all(map(math.isfinite,(lat,lon,psi,alt,gs,vs))) or not (-90<=lat<=90 and -180<=lon<=180 and 0<=gs<=10000 and 0<=seq<1000000000 and ground in (0,1)):
        raise ValueError("Invalid position or status")
    raw={}
    optional={"true_hdg":"f","mag_hdg":"f","track":"f"}
    for item in p[12:]:
        key,sep,val=item.partition("=")
        if not sep or key not in FIELDS and key not in optional:continue
        if key in raw:raise ValueError("Duplicate field")
        number=float(val)
        if not math.isfinite(number) or abs(number)>=1e8:continue
        kind=FIELDS[key][0] if key in FIELDS else optional[key]
        if kind=="i":
            if not number.is_integer():continue
            number=int(number)
        raw[key]=number
    nav=model(raw)
    true_hdg=angle(raw.get("true_hdg"))
    if true_hdg is None:true_hdg=psi%360
    mag_hdg=angle(raw.get("mag_hdg"))
    variation=(true_hdg-mag_hdg+180)%360-180 if mag_hdg is not None else None
    return {"side":side,"seq":seq,"lat":lat,"lon":lon,"true_heading":true_hdg,"variation":variation,
            "track":angle(raw.get("track")),"alt_ft":alt,"gs_kt":gs,"vs_fpm":vs,"ground":ground,
            "raw":raw,"nav":nav}

class TelemetryReceiver:
    def __init__(self,port=TELEMETRY_PORT):
        self.port=port;self.lock=threading.Lock();self.latest={};self.good=0;self.bad=0;self.old=0;self.side_counts={};self.gaps={};self.stop=threading.Event()
        self.sock=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
        # Exclusive (Windows); never share an existing receive port.
        if hasattr(socket,"SO_EXCLUSIVEADDRUSE"):self.sock.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
        try:self.sock.bind(("127.0.0.1",port))
        except OSError:
            self.sock.close();raise
        self.port=self.sock.getsockname()[1]
        self.sock.settimeout(.25)
        self.thread=threading.Thread(target=self.run,name="EHSI-telemetry",daemon=True)
        self.thread.start()
    def run(self):
        while not self.stop.is_set():
            try:data,addr=self.sock.recvfrom(8193)
            except socket.timeout:continue
            except OSError:break
            try:
                packet=decode_packet(data)
            except (ValueError,UnicodeError,OverflowError):
                with self.lock:self.bad+=1
                continue
            now=time.monotonic()
            with self.lock:
                side=packet["side"]
                previous=self.latest.get(side)
                # A duplicate or reordered datagram must not keep a dead stream fresh.
                # A stale gap permits a bridge/X-Plane restart with a reset sequence.
                if previous and now-previous[0]<STALE_SECONDS:
                    delta=(packet["seq"]-previous[1]["seq"])%1000000000
                    if not 0<delta<500000000:
                        self.old+=1;continue
                    self.gaps[side]=self.gaps.get(side,0)+delta-1
                self.latest[side]=(now,packet)
                self.side_counts[side]=self.side_counts.get(side,0)+1
                self.good+=1
    def snapshot(self):
        now=time.monotonic()
        with self.lock:
            out={"enabled":True,"port":self.port,"packets":self.good,"invalid_packets":self.bad,"duplicate_or_old_packets":self.old,"side_packets":dict(self.side_counts),"sequence_gaps":dict(self.gaps),"sides":{}}
            for side,(stamp,data) in self.latest.items():
                age=max(0,now-stamp);out["sides"][side]={**data,"age_ms":round(age*1000,1),"fresh":age<STALE_SECONDS}
            return out
    def close(self):
        self.stop.set();self.sock.close();self.thread.join(timeout=1)



DEFAULT_OPENAIP = r"D:\OpenAIP\Database\openaip.sqlite3"
LEGACY_OPENAIP = r"H:\X-Plane 12 LAB\Output\UniversalGAEHSI\openaip.sqlite3"
OPENAIP_CATEGORIES = ("airspaces", "reporting-points")

class OpenAIPOverlay:
    """Read-only local DB, lazy one-time spatial index, bounded decoded tile cache.

    Geometry is projected once at index time. No database queries in paint callbacks,
    no external network, and no edits/creation of the supplied database.
    The existing downloader's schema is country,category,id,name,geometry,properties,fetched.
    """
    GRID = 64
    MAX_FEATURES = 30000
    MAX_VERTICES = 2000000
    def __init__(self,path):
        self.path=Path(path).resolve()
        self.lock=threading.RLock()
        self.ready=False
        self.error=None
        self.skipped=0
        self.total=0
        self.vertices=0
        self.counts={cat:0 for cat in OPENAIP_CATEGORIES}
        self.countries=set()
        self.updated=None
        self.rows=[]
        self.buckets={}
        self.tiles=functools.lru_cache(maxsize=128)(self._tile)
    def metadata(self):
        with self.lock:
            return {"exists":self.path.is_file(),"loaded":self.ready,"error":self.error,
                    "counts":dict(self.counts),"source_rows":self.total,"skipped":self.skipped,
                    "countries":sorted(self.countries),"updated_utc":self.updated,
                    "vertices":self.vertices,"cache":str(self.tiles.cache_info()),
                    "attribution":"openAIP https://www.openaip.net/","source":"OpenAIP legacy"}
    @staticmethod
    def point(value):
        if not isinstance(value,(tuple,list)) or len(value)<2 or not all(finite(v) for v in value[:2]):
            raise ValueError("Invalid GeoJSON coordinate")
        lon,lat=value[:2]
        if not (-180<=lon<=180 and -85.05112878<=lat<=85.05112878):
            raise ValueError("Coordinate outside Mercator coverage")
        return project(lon,lat)
    @classmethod
    def ring(cls,coords):
        if not isinstance(coords,list) or len(coords)<4:
            raise ValueError("Invalid airspace ring")
        out=[]
        for value in coords:
            x,y=cls.point(value)
            if out:
                # Unwrap neighbouring vertices across the antimeridian.
                x+=round(out[-1][0]-x)
            out.append((x,y))
        if math.dist(out[0],out[-1])>1e-10:
            out.append(out[0])
        return tuple(out)
    @classmethod
    def geometry(cls,category,geom):
        typ=geom.get("type"); coords=geom.get("coordinates")
        if category=="reporting-points" and typ=="Point":
            return ((cls.point(coords),),)
        if category!="airspaces" or typ not in ("Polygon","MultiPolygon"):
            raise ValueError("Unexpected geometry")
        polygons=[coords] if typ=="Polygon" else coords
        if not polygons:raise ValueError("Empty airspace")
        return tuple(cls.ring(ring) for polygon in polygons for ring in polygon)
    def _cells(self,box):
        left,top,right,bottom=box
        xs=range(math.floor(left*self.GRID),math.floor(right*self.GRID)+1)
        ys=range(max(0,math.floor(top*self.GRID)),min(self.GRID-1,math.floor(bottom*self.GRID))+1)
        return {(x%self.GRID,y) for x in xs for y in ys}
    def load(self):
        with self.lock:
            if self.ready:return
            if self.error:raise RuntimeError(self.error)
            if not self.path.is_file():
                raise FileNotFoundError("OpenAIP database not found; Natural Earth remains available")
            try:
                with closing(connect(self.path)) as db:
                    self.total=db.execute("SELECT count(*) FROM features WHERE category IN (?,?)",OPENAIP_CATEGORIES).fetchone()[0]
                    if self.total>self.MAX_FEATURES:raise ValueError("OpenAIP index exceeds supported feature limit")
                    for country,cat,ident,name,raw,stamp in db.execute(
                            "SELECT country,category,id,name,geometry,fetched FROM features WHERE category IN (?,?)",
                            OPENAIP_CATEGORIES):
                        try:
                            paths=self.geometry(cat,json.loads(raw))
                            if not paths:raise ValueError("Empty geometry")
                            verts=sum(map(len,paths))
                            if self.vertices+verts>self.MAX_VERTICES:
                                raise OverflowError("OpenAIP index exceeds supported vertex limit")
                            prepared=[]
                            for path in paths:
                                box=bounds(path)
                                if box[2]-box[0]>1:raise ValueError("Invalid wrapped geometry")
                                prepared.append((cat,str(ident),str(name or "")[:100],path,box))
                            self.vertices+=verts
                            self.countries.add(country)
                            if isinstance(stamp,str) and (self.updated is None or stamp<self.updated):self.updated=stamp
                            self.counts[cat]+=1
                            for row in prepared:
                                idx=len(self.rows);self.rows.append(row)
                                for key in self._cells(row[-1]):self.buckets.setdefault(key,set()).add(idx)
                        except (ValueError,TypeError,KeyError,AttributeError):
                            self.skipped+=1
                    self.ready=True
            except Exception as e:
                self.error=str(e);self.rows.clear();self.buckets.clear()
                raise RuntimeError(self.error) from e
    def tile(self,z,x,y):
        if not (1<=z<=12 and 0<=x<2**z and 0<=y<2**z):raise ValueError("Invalid overlay tile")
        self.load()
        with self.lock:return self.tiles(z,x,y)
    def _tile(self,z,x,y):
        t0=time.perf_counter();n=2**z
        rect=(x/n,y/n,(x+1)/n,(y+1)/n)
        inds=set()
        for cell in self._cells(rect):inds.update(self.buckets.get(cell,()))
        lines=[];points=[]
        def local(p):return [round((p[0]*n-x)*SIZE,2),round((p[1]*n-y)*SIZE,2)]
        for ix in sorted(inds):
            cat,ident,name,path,box=self.rows[ix]
            # Shift continuous unwrapped rings into the requested wrapped tile.
            base=round((rect[0]+rect[2]-box[0]-box[2])/2)
            for shift in (base-1,base,base+1):
                b=(box[0]+shift,box[1],box[2]+shift,box[3])
                if not overlaps(b,rect):continue
                if cat=="reporting-points":
                    pt=(path[0][0]+shift,path[0][1])
                    if rect[0]<=pt[0]<rect[2] and rect[1]<=pt[1]<rect[3]:
                        points.append([*local(pt),name,ident])
                else:
                    shifted=tuple((px+shift,py) for px,py in path)
                    # Clip true boundaries, not polygon fills; no artificial edges at tile seams.
                    for chunk in clip_line(shifted,rect):
                        # Preserve boundaries, tolerance at most a quarter of a tile pixel.
                        line=[local(pt) for pt in decimate(chunk,.25/(n*SIZE))]
                        if len(line)>1:lines.append(line)
        return json.dumps({"lines":lines,"points":points,"build_ms":round((time.perf_counter()-t0)*1000,2),
                           "meta":self.metadata()},separators=(",",":"),ensure_ascii=False).encode()


# OpenAIP v1.0.2 manager schema. Unknown type/class/unit combinations remain explicit.
AIRSPACE_TYPES={0:"OTHER",1:"R",2:"D",3:"P",4:"CTR",5:"TMZ",6:"RMZ",7:"TMA",8:"TRA",9:"TSA",10:"FIR",11:"UIR",12:"ADIZ",13:"ATZ",14:"MATZ",15:"AWY",16:"MTR",17:"ALERT",18:"WARNING",19:"PROTECTED",20:"HTZ",21:"GLIDING",22:"TRP",23:"TIZ",24:"TIA",25:"MTA",26:"CTA",27:"ACC",28:"SPORT",29:"LOW OVERFLIGHT"}
def airspace_style(t,c):
    if t in (1,2,3):return "restricted"
    if t==14 or c==0:return "magenta"
    if t==13:return "atz"
    if t in (5,6,8,9,16,17,18,19,20,21,22,23,24,25,28,29):return "advisory"
    if c in (1,2,3,4):return "blue"
    if t in (10,11,12,27):return "region"
    return "other"
def airspace_display_range(t,style,extent):
    """AUTO display threshold in NM; never changes geometry or navigation data."""
    if style=="restricted":return 1280 if extent>=100 else 320 if extent>=45 else 160 if extent>=22 else 80 if extent>=8 else 40
    if style=="atz":return 40 if extent>=10 else 20
    if t==14:return 80 if extent>=25 else 40
    if t==4:return 160 if extent>=45 else 80 if extent>=20 else 40
    if style in ("magenta","blue"):return 1280 if extent>=260 else 320 if extent>=100 else 160 if extent>=55 else 80 if extent>=25 else 40
    if style=="advisory":return 40 if extent>=20 else 20
    if style=="region":return 1280
    return 40 if extent>=30 else 20

def airspace_extent_nm(box):
    w,n=unproject(box[0],box[1]);e,s=unproject(box[2],box[3])
    return max(abs(n-s)*60,abs(e-w)*60*max(.01,math.cos(math.radians((n+s)/2))))

def fmt_limit(v):
    if not isinstance(v,dict):return "?"
    val,u,d=v.get("value"),v.get("unit"),v.get("referenceDatum")
    if not finite(val):return "?"
    if u==6 and d==2:return "FL"+str(int(val)).zfill(3) if val==int(val) else "FL"+str(val)
    if u in (0,1) and d in (0,1):
        if val==0 and d==0:return "SFC"
        return f"{val:g}"+("m" if u==0 else "ft")+(" AGL" if d==0 else " AMSL")
    return "?"
class IndexedOpenAIP(OpenAIPOverlay):
    """Query manager-owned RTree; do not build a continent-wide Python geometry index."""
    def __init__(self,path):
        super().__init__(path);self.all_counts={};self.started=False
    def metadata(self):
        return {**super().metadata(),"source":"OpenAIP indexed","path":str(self.path),"database_counts":dict(self.all_counts)}
    def load(self):
        with self.lock:
            if self.ready:return
            if self.error:raise RuntimeError(self.error)
            try:
                with closing(connect(self.path)) as db:
                    db.execute("SELECT b.fid,r.min_lon,f.geometry FROM feature_rtree r JOIN feature_bounds b ON b.fid=r.fid JOIN features f ON f.country=b.country AND f.category=b.category AND f.id=b.id LIMIT 1").fetchone()
                    self.all_counts=dict(db.execute("SELECT category,count(*) FROM features GROUP BY category"))
                    self.counts={k:self.all_counts.get(k,0) for k in OPENAIP_CATEGORIES}
                    self.total=sum(self.counts.values())
                    self.countries={r[0] for r in db.execute("SELECT DISTINCT country FROM features")}
                    self.updated=db.execute("SELECT min(fetched) FROM features").fetchone()[0]
                self.ready=True
            except Exception as e:self.error=str(e);raise RuntimeError(self.error) from e
    def _tile(self,z,x,y):
        t0=time.perf_counter();n=2**z;rect=(x/n,y/n,(x+1)/n,(y+1)/n)
        w,nt=unproject(rect[0],rect[1]);e,s=unproject(rect[2],rect[3])
        def local(p):return [round((p[0]*n-x)*SIZE,2),round((p[1]*n-y)*SIZE,2)]
        styled=[];points=[];labels=[];bands=[]
        sql="""SELECT f.country,f.category,f.id,f.name,f.geometry,f.properties
                FROM feature_rtree r CROSS JOIN feature_bounds b ON b.fid=r.fid
                JOIN features f ON f.country=b.country AND f.category=b.category AND f.id=b.id
                WHERE r.max_lon>=? AND r.min_lon<=? AND r.max_lat>=? AND r.min_lat<=?
                AND f.category IN ('airspaces','reporting-points')"""
        with closing(connect(self.path)) as db:
            for country,cat,ident,name,raw,prop in db.execute(sql,(w,e,s,nt)):
                try:
                    g=json.loads(raw);p=json.loads(prop);key=country+":"+ident
                    if cat=="reporting-points":
                        if z<6:continue
                        pt=self.point(g["coordinates"])
                        if rect[0]<=pt[0]<rect[2] and rect[1]<=pt[1]<rect[3]:
                            points.append([*local(pt),name,key,p.get("compulsory") is True])
                        continue
                    t,c=p.get("type"),p.get("icaoClass");style=airspace_style(t,c)
                    if z<=4 and style not in ("magenta","blue","restricted","region"):continue
                    polys=[g["coordinates"]] if g["type"]=="Polygon" else g["coordinates"] if g["type"]=="MultiPolygon" else []
                    best=None
                    for poly in polys:
                        for ri,coords in enumerate(poly):
                            ring=self.ring(coords);box=bounds(ring)
                            if ri==0: display_range=airspace_display_range(t,style,airspace_extent_nm(box))
                            base=round((rect[0]+rect[2]-box[0]-box[2])/2)
                            for shift in (base-1,base,base+1):
                                if not overlaps((box[0]+shift,box[1],box[2]+shift,box[3]),rect):continue
                                path=tuple((a+shift,b) for a,b in ring)
                                # Interior is the side determined by original ring orientation;
                                # reverse for holes, not inferred from clip polygon edges.
                                area=sum(a[0]*b[1]-b[0]*a[1] for a,b in zip(path,path[1:]))
                                normal=(1 if area>=0 else -1)*(-1 if ri else 1)
                                for chunk in clip_line(path,rect):
                                    line=[local(pt) for pt in decimate(chunk,.25/(n*SIZE))]
                                    if len(line)<2:continue
                                    styled.append([style,line,display_range])
                                    for a,b in zip(line,line[1:]):
                                        length=math.hypot(b[0]-a[0],b[1]-a[1])
                                        if length<.1:continue
                                        if best is None or length>best[0]:best=(length,(a[0]+b[0])/2,(a[1]+b[1])/2,display_range)
                                        if style in ("magenta","blue"):
                                            dx=-(b[1]-a[1])*normal*3/length;dy=(b[0]-a[0])*normal*3/length
                                            bands.append([style,[a,b,[b[0]+dx,b[1]+dy],[a[0]+dx,a[1]+dy]],display_range])
                    if best and best[0]>14:
                        label=(str(name or AIRSPACE_TYPES.get(t,"TYPE "+str(t)))[:70])
                        cls=chr(65+c) if type(c) is int and 0<=c<=6 else ""
                        if cls:label+=" ["+cls+"]"
                        if p.get("byNotam") or p.get("onDemand") or p.get("onRequest"):label+=" *"
                        limits=fmt_limit(p.get("lowerLimit"))+"–"+fmt_limit(p.get("upperLimit"))
                        labels.append([best[1],best[2],label,limits,key,style,round(best[0],1),best[3]])
                except (ValueError,TypeError,KeyError,IndexError,AttributeError):self.skipped+=1
        return json.dumps({"lines":[],"styled":styled,"bands":bands,"labels":labels,"points":points,"build_ms":round((time.perf_counter()-t0)*1000,2),"meta":self.metadata()},separators=(",",":"),ensure_ascii=False).encode()

# X-Plane's native airport and radio-navigation data, local read-only.
DEFAULT_XPLANE_ROOT = r"H:\X-Plane 12 LAB"
XNAV_TYPES = ("airport","heliport","seaplane","VOR","VOR/DME","VORTAC","TACAN","NDB","DME","ILS","LOC")

def re_runway(value):
    import re
    return re.fullmatch(r"(?:0[1-9]|[12][0-9]|3[0-6])[LCR]?",value.upper()) is not None

def xnav_xy(lat,lon):
    lat,lon=float(lat),float(lon)
    if not (math.isfinite(lat) and math.isfinite(lon) and -85.05112878<=lat<=85.05112878 and -180<=lon<=180):
        raise ValueError("Invalid map coordinate")
    x,y=project((lon+180)%360-180,lat)
    return x,max(0,min(1-1e-14,y))

def xnav_midpoint(a,b):
    # x is wrapped so a runway crossing the date line is still local.
    return ((a[0]+((b[0]-a[0]+.5)%1-.5)/2)%1,(a[1]+b[1])/2)

def xnav_distance(a,b):
    l1,p1=map(math.radians,unproject(*a[:2]));l2,p2=map(math.radians,unproject(*b[:2]))
    h=math.sin((p2-p1)/2)**2+math.cos(p1)*math.cos(p2)*math.sin((l2-l1)/2)**2
    return 2*6371000*math.asin(math.sqrt(max(0,min(1,h))))

def xnav_bearing(a,b):
    l1,p1=map(math.radians,unproject(*a[:2]));l2,p2=map(math.radians,unproject(*b[:2]))
    return math.degrees(math.atan2(math.sin(l2-l1)*math.cos(p2),math.cos(p1)*math.sin(p2)-math.sin(p1)*math.cos(p2)*math.cos(l2-l1)))%360

class XPlaneNavOverlay:
    """Background one-time index, bounded local tile cache; never writes X-Plane data."""
    GRID=128
    LIMIT=300000
    # Each point is (world x, world y, type, display ident, name, frequency,
    # runway metres, true runway/localizer bearing, priority, airport/internal identity,
    # optional localizer runway designator and encoded magnetic front course).
    def __init__(self,root,radio_authorized=False):
        self.root=Path(root).resolve()
        self.lock=threading.RLock();self.state="waiting";self.error=None;self.warnings=[]
        self.counts={k:0 for k in XNAV_TYPES};self.sources=[];self.buckets={};self.skipped=0
        self.airport_sources=self._airport_sources()
        self.nav_sources=[]
        self.radio_authorized=radio_authorized
        if radio_authorized:
            custom=self.root/"Custom Data"
            default=self.root/"Resources"/"default data"/"earth_nav.dat"
            base=custom/"earth_nav.dat"
            self.nav_sources=[base if base.is_file() else default]
            self.nav_sources += [self.root/"Global Scenery"/"Global Airports"/"Earth nav data"/"earth_nav.dat",
                                 custom/"user_nav.dat"]
            self.nav_sources=[p for p in self.nav_sources if p.is_file()]
        else:
            self.warnings.append("Native radio chart data disabled: permission not confirmed")
        # A correction/user file alone may be usable; report precisely which files were read.
        if not self.airport_sources and not self.nav_sources:self.state="unavailable"
        self.tiles=functools.lru_cache(maxsize=128)(self._tile)
    def _airport_sources(self):
        root=self.root
        globalapt=root/"Global Scenery"/"Global Airports"/"Earth nav data"/"apt.dat"
        oldapt=root/"Custom Scenery"/"Global Airports"/"Earth nav data"/"apt.dat"
        default=root/"Resources"/"default scenery"/"default apt dat"/"Earth nav data"/"apt.dat"
        files=[]
        ini=root/"Custom Scenery"/"scenery_packs.ini"
        if ini.is_file():
            try:
                for line in ini.read_text(encoding="utf-8-sig",errors="replace").splitlines():
                    if not line.startswith("SCENERY_PACK "):continue
                    pack=line[len("SCENERY_PACK "):].strip().strip('"')
                    if pack=="*GLOBAL_AIRPORTS*":files.append(globalapt);continue
                    files.append(root/pack/"Earth nav data"/"apt.dat")
            except OSError as e:self.warnings.append("Scenery priority list unreadable: "+str(e))
        # The global apt is the XP12 GPS base; an enabled custom airport may override it.
        # An old XP11-style path is only a fallback, not a second global database.
        files.append(globalapt if globalapt.is_file() else oldapt if oldapt.is_file() else default)
        found=[];seen=set()
        for p in files:
            try:
                p=p.resolve()
                if p.is_file() and p not in seen:found.append(p);seen.add(p)
            except OSError:continue
        return found
    def metadata(self):
        with self.lock:
            return {"available":bool(self.airport_sources or self.nav_sources),"state":self.state,
                    "airport_available":bool(self.airport_sources),"radio_available":bool(self.nav_sources),
                    "counts":dict(self.counts),"sources":list(self.sources),"warnings":list(self.warnings),
                    "skipped":self.skipped,"error":self.error,"cache":str(self.tiles.cache_info()),
                    "root":str(self.root)}
    def start(self):
        with self.lock:
            if self.state!="waiting":return
            self.state="loading"
        threading.Thread(target=self._load,name="EHSI-XPlane-nav-index",daemon=True).start()
    def load(self):
        # Synchronous inspection/testing only; live server calls start().
        with self.lock:
            if self.state!="waiting":return
            self.state="loading"
        self._load()
    def _load_military(self):
        self.military={}
        path=getattr(self,"enrichment_path",None)
        if not path or not Path(path).is_file():return
        try:
            with closing(connect(path)) as db:
                for raw,geom in db.execute("SELECT properties,geometry FROM features WHERE category='airports'"):
                    try:
                        p=json.loads(raw);g=json.loads(geom);ident=p.get("icaoCode")
                        if p.get("type") not in (4,5) or not isinstance(ident,str) or g.get("type")!="Point":continue
                        lon,lat=g["coordinates"][:2];pt=xnav_xy(lat,lon)
                        self.military.setdefault(ident.upper(),[]).append(pt)
                    except (ValueError,TypeError,IndexError,KeyError,AttributeError):continue
        except (sqlite3.Error,OSError) as e:self.warnings.append("Airport classification unavailable: "+str(e))
    def _airport_rows(self,source):
        airport=None
        def finish(a):
            if not a:return None
            if a["arp"].keys()>={"datum_lat","datum_lon"}:
                try:pt=xnav_xy(a["arp"]["datum_lat"],a["arp"]["datum_lon"])
                except ValueError:pt=None
            else:pt=None
            longest=max(a["runways"],key=lambda r:r[2],default=None)
            if pt is None:
                if longest:pt=xnav_midpoint(longest[0],longest[1])
                elif a["pads"]:pt=a["pads"][0]
                else:return (a["key"],None)
            kind=a["kind"]
            ident=a["arp"].get("icao_code") or a["arp"].get("faa_code") or a["arp"].get("local_code") or a["key"]
            length=round(longest[2]) if longest else 0
            bearing=round(xnav_bearing(longest[0],longest[1]),2) if longest else None
            priority=4 if length>=2000 else 3 if length>=1000 else 2 if kind=="airport" else 1
            military=any(xnav_distance(pt,m)<=1852 for m in getattr(self,"military",{}).get(ident.upper(),[]))
            return (a["key"],(*pt,kind,ident[:12],a["name"][:100],"",length,bearing,priority,a["key"],military))
        with source.open("rb") as f:
            for raw in f:
                row=raw.lstrip()
                # Avoid decoding millions of unrelated taxiway, pavement and scenery rows.
                code=row.split(None,1)[0] if row.strip() else b""
                if code not in (b"1",b"16",b"17",b"100",b"101",b"102",b"1302",b"99"):continue
                p=row.decode("utf-8","replace").split()
                try:
                    if code in (b"1",b"16",b"17",b"99"):
                        result=finish(airport)
                        if result:yield result
                        airport=None
                        if code==b"99":break
                        if len(p)<6:continue
                        airport={"key":p[4].upper(),"name":" ".join(p[5:]),
                                 "kind":{b"1":"airport",b"16":"seaplane",b"17":"heliport"}[code],
                                 "arp":{},"runways":[],"pads":[]}
                    elif airport:
                        if code==b"1302" and len(p)>=3 and p[1] in ("datum_lat","datum_lon","icao_code","faa_code","local_code"):
                            airport["arp"][p[1]]=p[2].upper()
                        elif code==b"100":
                            a=xnav_xy(p[9],p[10]);b=xnav_xy(p[18],p[19]);airport["runways"].append((a,b,xnav_distance(a,b)))
                        elif code==b"101":
                            a=xnav_xy(p[4],p[5]);b=xnav_xy(p[7],p[8]);airport["runways"].append((a,b,xnav_distance(a,b)))
                        elif code==b"102":airport["pads"].append(xnav_xy(p[2],p[3]))
                except (ValueError,IndexError,OverflowError):continue
            result=finish(airport)
            if result:yield result
    def _nav_rows(self,source):
        # XPNAV1100/1200 typed rows; terminal parent and region are part of identity.
        with source.open("r",encoding="utf-8-sig",errors="replace") as f:
            for line in f:
                p=line.split()
                if not p or p[0] not in ("2","3","4","5","12","13"):continue
                try:
                    code=int(p[0]);pt=xnav_xy(p[1],p[2]);freq=int(p[4])
                    ident,terminal,region=p[7].upper(),p[8].upper(),p[9].upper()
                    if not ident or not region or not (0<freq<=20000):continue
                    name=" ".join(p[10:])[:100]
                    if code==2:kind="NDB"
                    elif code==3:
                        u=name.upper()
                        kind="VORTAC" if "VORTAC" in u else "TACAN" if "TACAN" in u else "VOR/DME" if "VOR/DME" in u or "VOR-DME" in u else "VOR"
                    elif code in (4,5):kind="ILS" if code==4 else "LOC"
                    else:kind="DME"
                    # Row 12 is a co-component; duplicate standalone symbols are removed later.
                    key=(code,ident,terminal,region,p[10] if code in (4,5) and len(p)>10 else "")
                    frequency=f"{freq} kHz" if code==2 else '' if code==12 or kind=='TACAN' else f"{freq/100:.2f}"
                    priority=3 if code==3 else 2 if code in (2,12,13) else 1
                    bearing=runway=mag_course=None
                    if code in (4,5):
                        # XP NAV1150/1200 encodes magnetic course * 360 + true course.
                        # Direction on the geographic map is the true remainder only.
                        # Keep invalid/missing courses as point-only localizers.
                        runway=p[10].upper() if len(p)>10 and re_runway(p[10]) else None
                        try:
                            packed=float(p[6])
                            if math.isfinite(packed) and 0<=packed<360*361:
                                bearing=round(packed%360,3)%360
                                if packed>=360:mag_course=int(packed//360)%360
                        except (ValueError,OverflowError):pass
                        priority=3
                    yield key,(*pt,kind,ident[:12],name,frequency,0,bearing,priority,terminal,runway,mag_course)
                except (ValueError,IndexError,OverflowError):continue
    def _load(self):
        points=[];seen=set();radio={};warnings=[];sources=[];skipped=0
        try:
            self._load_military()
            for file in self.airport_sources:
                try:
                    count=0
                    for key,point in self._airport_rows(file):
                        if key in seen:continue
                        seen.add(key)
                        if point is None:skipped+=1;continue
                        points.append(point);count+=1
                        if len(points)>self.LIMIT:raise OverflowError("Airport index limit exceeded")
                    sources.append({"kind":"airport","path":str(file),"accepted":count})
                except OSError as e:warnings.append(str(e))
            for file in self.nav_sources:
                try:
                    count=0
                    for key,point in self._nav_rows(file):
                        radio[key]=point;count+=1
                        if len(radio)>self.LIMIT:raise OverflowError("Radio navaid index limit exceeded")
                    sources.append({"kind":"radio","path":str(file),"accepted":count})
                except OSError as e:warnings.append(str(e))
            # A VOR/DME often has a separate DME component with the same regional ID.
            # Merge only matching, nearby components and do not plot terminal ILS-DMEs as separate stations.
            for key,p in list(radio.items()):
                code,idn,term,region,_=key
                if code not in (12,13):continue
                vor=(3,idn,term,region,"")
                if vor in radio and xnav_distance(p,radio[vor])<=3704:
                    v=radio[vor]
                    if v[2]=="VOR":radio[vor]=(*v[:2],"VOR/DME",*v[3:])
                    del radio[key]
                elif code==12 and term!="ENRT":del radio[key]
            points.extend(radio.values())
            if len(points)>self.LIMIT:raise OverflowError("Combined airport/navaid index limit exceeded")
            buckets={};counts={k:0 for k in XNAV_TYPES}
            for p in points:
                x,y=p[:2];cell=(min(self.GRID-1,int(x*self.GRID)),min(self.GRID-1,int(y*self.GRID)))
                buckets.setdefault(cell,[]).append(p);counts[p[2]]+=1
            if (self.root/"Custom Data"/"FAACIFP18").is_file():
                warnings.append("FAACIFP18 terminal overrides are not parsed by this display.")
            with self.lock:
                self.buckets=buckets;self.counts=counts;self.sources=sources;self.warnings.extend(warnings);self.skipped=skipped
                self.state="ready" if points else "unavailable"
        except Exception as e:
            with self.lock:self.error=str(e);self.state="error"
    def tile(self,z,x,y):
        if not (1<=z<=12 and 0<=x<2**z and 0<=y<2**z):raise ValueError("Invalid navigation tile")
        if self.state!="ready":raise RuntimeError("Navigation index "+self.state)
        with self.lock:return self.tiles(z,x,y)
    def _tile(self,z,x,y):
        t0=time.perf_counter();n=2**z;l,t,r,b=x/n,y/n,(x+1)/n,(y+1)/n
        found=[]
        for gy in range(int(t*self.GRID),min(self.GRID-1,int(b*self.GRID))+1):
            for gx in range(int(l*self.GRID),min(self.GRID-1,int(r*self.GRID))+1):
                for p in self.buckets.get((gx,gy),()):
                    if not(l<=p[0]<r and t<=p[1]<b):continue
                    kind=p[2]
                    # Scale-dependent data reduction; fine zoom includes smaller strips.
                    if kind=="airport" and ((z<=4 and p[6]<2200) or (z<=6 and p[6]<1000)):continue
                    if kind in ("heliport","seaplane") and z<9:continue
                    if kind in ("ILS","LOC") and z<8:continue
                    if kind in ("NDB","DME") and z<6:continue
                    found.append(p)
        # Separate quotas so dense airport regions cannot starve radio aids.
        groups=[[p for p in found if p[2] in kinds] for kinds in
                [("airport","heliport","seaplane"),("VOR","VOR/DME","VORTAC","TACAN","NDB","DME"),("ILS","LOC")]]
        out=[];limited=0
        for group in groups:
            group.sort(key=lambda p:(-p[8],-p[6],(p[0]-(l+r)/2)**2+(p[1]-(t+b)/2)**2,p[3]))
            limited+=max(0,len(group)-120)
            for p in group[:120]:out.append([round((p[0]*n-x)*SIZE,3),round((p[1]*n-y)*SIZE,3),*p[2:]])
        return json.dumps({"points":out,"limited":limited,"build_ms":round((time.perf_counter()-t0)*1000,2)},
                          separators=(",",":"),ensure_ascii=False).encode()


class WeatherReceiver:
    """Private UDP subscription, leased by visible WX clients; no bridge changes."""
    def __init__(self, port, enabled=True):
        self.port=port; self.enabled=enabled; self.lock=threading.Lock()
        self.points={}; self.lease=0; self.anchor=None; self.rate=0; self.burst_bins=set(); self.burst_reason="idle"; self.last=0; self.errors=0; self.stop=threading.Event()
        self.thread=threading.Thread(target=self.run,daemon=True); self.thread.start()
    @staticmethod
    def decode_full(packet):
        if packet[:4]!=b"RADR" or len(packet)<29 or (len(packet)-5)%24: raise ValueError("RADR format")
        for lon,lat,base,top,cloud,precip in struct.iter_unpack('<6f',packet[5:]):
            if all(map(math.isfinite,(lon,lat,base,top,cloud,precip))) and -180<=lon<=180 and -90<=lat<=90 and 0<=cloud<=1 and 0<=precip<=1:
                yield lon,lat,precip,base,top,cloud
    @staticmethod
    def decode(packet):
        for x,y,p,*_ in WeatherReceiver.decode_full(packet):yield x,y,p
    def run(self):
        while not self.stop.wait(.2):
            if not self.enabled or time.monotonic()>self.lease: continue
            try:
                with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as sock:
                    sock.bind(('127.0.0.1',0)); sock.settimeout(.5)
                    target=('127.0.0.1',self.port)
                    sock.setsockopt(socket.SOL_SOCKET,socket.SO_RCVBUF,4*1024*1024)
                    def rate(n):
                        sock.sendto(struct.pack('<4sx10s',b'RADR',str(n).encode()),target)
                        self.rate=n
                    def fps_request(n):
                        sock.sendto(struct.pack('<4sxii400s',b'RREF',n,47969,b'sim/time/framerate_period'),target)
                    baseline=[]; recent=[]; started=time.monotonic(); burst_start=None; reduced_at=None
                    self.burst_bins=set(); self.burst_reason='measuring baseline'
                    anchor=self.anchor
                    fps_request(2); rate(0)
                    try:
                        while not self.stop.is_set() and time.monotonic()<self.lease:
                            now=time.monotonic()
                            if burst_start is None and now-started>=1.6:
                                burst_start=now; rate(100 if len(baseline)>=2 else 10)
                                self.burst_reason='startup burst' if self.rate==100 else 'FPS baseline unavailable'
                            if self.rate>10 and burst_start is not None:
                                if len(self.burst_bins)>=1600 or now-burst_start>=15:
                                    self.burst_reason='local bins complete' if len(self.burst_bins)>=1600 else 'burst timeout'; rate(10)
                                elif len(recent)>=4 and statistics.median(recent[-4:])>statistics.median(baseline)/.95:
                                    if self.rate==100:
                                        rate(50); reduced_at=now; recent=[]; self.burst_reason='FPS fallback'
                                    elif reduced_at is not None and now-reduced_at>=2:
                                        rate(10); self.burst_reason='FPS protection'
                            try: packet,addr=sock.recvfrom(65535)
                            except socket.timeout: continue
                            if addr[0]!='127.0.0.1': continue
                            if packet[:4]==b'RREF':
                                if (len(packet)-5)%8==0:
                                    for idx,v in struct.iter_unpack('<if',packet[5:]):
                                        if idx==47969 and math.isfinite(v) and v>0:
                                            (baseline if burst_start is None else recent).append(v)
                                            recent=recent[-8:]
                                continue
                            try: rows=list(self.decode_full(packet))
                            except ValueError: self.errors+=1; continue
                            now=time.monotonic()
                            with self.lock:
                                if rows:self.last=now
                                for lon,lat,p,base,top,cloud in rows:
                                    self.points[(round(lon,5),round(lat,5))]=(lon,lat,p,now,base,top,cloud)
                                    if anchor and self.rate>10:
                                        ay,ax=anchor; x=((lon-ax+180)%360-180)*60*math.cos(math.radians(ay)); y=(lat-ay)*60
                                        if -20<=x<20 and -20<=y<20:self.burst_bins.add((math.floor(x),math.floor(y)))
                                while len(self.points)>150000:self.points.pop(next(iter(self.points)))
                    finally:
                        try: rate(0)
                        finally: fps_request(0)
            except OSError: self.errors+=1; self.stop.wait(1)
    def snapshot(self,lat,lon,radius):
        now=time.monotonic()
        if not all(map(math.isfinite,(lat,lon,radius))) or not -90<=lat<=90 or not -180<=lon<=180:
            raise ValueError("Invalid WX request")
        self.anchor=(lat,lon)
        self.lease=now+75
        radius=max(2,min(180,radius)); dy=radius/60+1/60; dx=(radius/60+1/60)/max(.15,math.cos(math.radians(lat)))
        with self.lock:
            points=tuple(self.points.values())
            age=now-self.last if self.last else None
        rows=[(x,y,p,round(max(0,now-t),1)) for x,y,p,t,*_ in points if now-t<120 and abs(y-lat)<=dy and abs((x-lon+180)%360-180)<=dx]
        convective=[]  # retired speculative detector; SIGMET is independent
        return {'rows':rows,'convective':convective,'age':max(0,age) if age is not None else None,'errors':self.errors,'enabled':self.enabled,'ttl':120,'lease_seconds':75,'burst_rate':self.rate,'burst_bins':len(self.burst_bins),'burst_reason':self.burst_reason}
    def close(self):
        self.stop.set(); self.thread.join(2)

class TrafficReceiver:
    """Read-only TCAS data via X-Plane local Web API. No simulator writes."""
    PREFIX="sim/cockpit2/tcas/"
    NAMES={"id":"targets/modeS_id","mode":"targets/ssr_mode","lat":"targets/position/lat",
           "lon":"targets/position/lon","vs":"targets/position/vertical_speed",
           "alt":"indicators/relative_altitude_mtrs"}
    def __init__(self,port,enabled=True):
        self.port=port;self.enabled=enabled;self.lease=0;self.stop=threading.Event()
        self.lock=threading.Lock();self.ids={};self.targets=[];self.last=0;self.error=None;self.scan_info={}
        self.thread=threading.Thread(target=self.run,daemon=True);self.thread.start()
    def get(self,path):
        with closing(HTTPConnection("127.0.0.1",self.port,timeout=.6)) as conn:
            conn.request("GET",path,headers={"Accept":"application/json"})
            response=conn.getresponse()
            if response.status!=200:raise OSError("X-Plane Web API HTTP "+str(response.status))
            return json.loads(response.read(262145))["data"]
    def scan(self):
        if not self.ids:
            names={self.PREFIX+v:k for k,v in self.NAMES.items()}
            data=self.get("/api/v1/datarefs?"+urlencode([("filter[name]",n) for n in names]))
            self.ids={names[d["name"]]:int(d["id"]) for d in data if d.get("name") in names}
            for name,k in names.items():
                if k not in self.ids:
                    data=self.get("/api/v1/datarefs?"+urlencode({"filter[name]":name}))
                    for item in data:
                        if item.get("name")==name:self.ids[k]=int(item["id"])
            if not all(k in self.ids for k in ("id","mode","lat","lon")):raise ValueError("TCAS datarefs unavailable")
        arrays={k:self.get("/api/v1/datarefs/"+str(i)+"/value") for k,i in self.ids.items()}
        self.scan_info={"array_lengths":{k:len(v) if isinstance(v,list) else None for k,v in arrays.items()},"raw_nonzero_ids":sum(isinstance(v,(int,float)) and v>0 for v in arrays.get("id",[])),"modes":sorted({str(v) for v in arrays.get("mode",[])})}
        return self.parse(arrays)
    @staticmethod
    def parse(a):
        def val(k,i):
            try:
                v=a[k][i]
                return v if isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v) else None
            except (KeyError,IndexError,TypeError):return None
        out=[];seen=set()
        for i in range(1,64):
            ident,mode,lat,lon=(val(k,i) for k in ("id","mode","lat","lon"))
            if ident is None or not 0<ident<=16777215 or ident%1 or ident in seen or mode not in (2,3,5,6,7) or lat is None or lon is None or not -90<=lat<=90 or not -180<=lon<=180:continue
            seen.add(ident)
            alt=val("alt",i) if mode!=2 else None
            vs=val("vs",i) if mode!=2 else None
            out.append(dict(id=int(ident),lat=lat,lon=lon,alt_ft=round(alt*3.28084) if alt is not None and abs(alt)<30000 else None,vs_fpm=round(vs) if vs is not None and abs(vs)<20000 else None))
        return out
    def run(self):
        while not self.stop.wait(.2):
            if not self.enabled or time.monotonic()>self.lease:continue
            try:
                start=time.monotonic(); targets=self.scan()
                if time.monotonic()-start>2:raise OSError("TCAS scan too slow")
                with self.lock:self.targets=targets;self.last=start;self.error=None
                self.stop.wait(.3)
            except (OSError,ValueError,KeyError,TypeError,HTTPException) as e:
                self.ids={}
                with self.lock:self.targets=[];self.last=0;self.error=str(e)
                self.stop.wait(3)
    def snapshot(self):
        now=time.monotonic();self.lease=now+10
        with self.lock:
            age=now-self.last if self.last else None
            return dict(enabled=self.enabled,age=age,targets=self.targets if age is not None and age<2.5 else [],error=self.error,diagnostics=self.scan_info)
    def close(self):
        self.stop.set();self.thread.join(2)

class Handler(BaseHTTPRequestHandler):
    def send(self,content,kind,status=200):
        self.send_response(status)
        self.send_header("Content-Type",kind)
        self.send_header("Content-Length",str(len(content)))
        self.send_header("Cache-Control","no-store")
        self.end_headers()
        try:self.wfile.write(content)
        except (BrokenPipeError,ConnectionResetError):pass
    def do_GET(self):
        route=urlsplit(self.path).path
        try:
            if route=="/":self.send(HTML.encode(),"text/html; charset=utf-8")
            elif route=="/meta":
                self.send(json.dumps({**self.server.geography.metadata(),"live":self.server.receiver is not None,"openaip":self.server.openaip.metadata(),"xnav":self.server.xnav.metadata(),"data_sources":source_status(self.server.data_choice,self.server.geography,self.server.openaip,self.server.xnav,self.server.terrain)}).encode(),"application/json")
            elif route.startswith("/terrain/"):
                _,_,cx,cy,span,r=route.split("/")
                value=self.server.terrain.query(float(cx),float(cy),float(span),int(r))
                self.send(json.dumps(value,separators=(",",":"),allow_nan=False).encode(),"application/json")
            elif route=="/traffic":
                self.send(json.dumps(self.server.traffic.snapshot(),separators=(",",":"),allow_nan=False).encode(),"application/json")
            elif route=="/sigmet":
                if not self.server.data_choice.external_allowed:
                    self.send(b'{"state":"excluded","features":[]}',"application/json",403);return
                self.send(json.dumps(self.server.sigmet.query(),allow_nan=False,separators=(",",":")).encode(),"application/json")
            elif route.startswith("/opera/"):
                _,_,cx,cy,span=route.split("/")
                if not self.server.data_choice.external_allowed:
                    self.send(b'{"error":"OPERA excluded in Native mode"}',"application/json",403);return
                values=tuple(map(float,(cx,cy,span)))
                if not all(map(math.isfinite,values)) or not 0<=values[0]<=1 or not 0<=values[1]<=1 or not 0<values[2]<=.12:
                    raise ValueError("Invalid OPERA bounds")
                self.send(json.dumps(self.server.opera.query(*values),allow_nan=False).encode(),"application/json")
            elif route=="/wx/release":
                self.server.weather.lease=0
                self.send(b'{"released":true}',"application/json")
            elif route.startswith("/wx/"):
                _,_,lat,lon,radius=route.split("/")
                self.send(json.dumps(self.server.weather.snapshot(float(lat),float(lon),float(radius)),separators=(",",":"),allow_nan=False).encode(),"application/json")
            elif route=="/telemetry":
                value=self.server.receiver.snapshot() if self.server.receiver else {"enabled":False,"sides":{}}
                obs=self.server.airbus.snapshot()
                for side,packet in value["sides"].items():
                    packet["nav"]=airbus_overlay(packet["nav"],obs,side)
                self.send(json.dumps(value,separators=(",",":"),allow_nan=False).encode(),"application/json")
            elif route=="/xnav/meta":
                self.send(json.dumps(self.server.xnav.metadata()).encode(),"application/json")
            elif route.startswith("/xnav/tile/"):
                _,_,_,z,x,y=route.split("/")
                tile=self.server.xnav.tile(int(z),int(x),int(y))
                self.send(tile,"application/json; charset=utf-8")
            elif route=="/openaip/meta":
                self.send(json.dumps(self.server.openaip.metadata()).encode(),"application/json")
            elif route.startswith("/openaip/tile/"):
                _,_,_,z,x,y=route.split("/")
                tile=self.server.openaip.tile(int(z),int(x),int(y))
                self.send(tile,"application/json; charset=utf-8")
            elif route.startswith("/tile/"):
                _,_,scale,z,x,y=route.split("/")
                tile=self.server.geography.tile(scale,int(z),int(x),int(y))
                self.send(tile,"application/json; charset=utf-8")
            elif route=="/favicon.ico":self.send(b"","image/x-icon",404)
            else:self.send(b"Not found","text/plain",404)
        except (ValueError,IndexError) as e:
            self.send(str(e).encode(),"text/plain",400)
        except Exception as e:
            print("Tile error:",repr(e),flush=True)
            self.send(str(e).encode(),"text/plain",500)
    def log_message(self,fmt,*args):
        if not self.path.startswith(("/tile/","/openaip/tile/","/xnav/tile/","/xnav/meta","/wx/","/terrain/","/opera/")) and self.path not in ("/telemetry","/traffic"):super().log_message(fmt,*args)

def resolve_gpkg(explicit=None):
    if explicit is not None:
        path=Path(explicit)
        if not path.is_file():
            raise FileNotFoundError(f"Specified Natural Earth GeoPackage not found: {path}")
        return path
    for candidate in (DEFAULT_GPKG,LEGACY_GPKG):
        path=Path(candidate)
        if path.is_file():return path
    raise FileNotFoundError(f"Natural Earth GeoPackage not found. Checked: {DEFAULT_GPKG}; {LEGACY_GPKG}. Use --gpkg with the actual source GeoPackage path.")

def desktop_profile():
    return Path(os.environ.get("LOCALAPPDATA",str(Path.home()))) / "UniversalGAEHSI_v072"


WINDOW_MIN_WIDTH=500
WINDOW_MIN_HEIGHT=521

def fit_window(saved, screens):
    """Coordinates in the desktop host's screen units, including negative monitor origins."""
    try:
        x,y,w,h=(int(saved[k]) for k in ("x","y","width","height"))
        if not (WINDOW_MIN_WIDTH<=w<=10000 and WINDOW_MIN_HEIGHT<=h<=10000):raise ValueError()
    except (KeyError,TypeError,ValueError,OverflowError):
        x,y,w,h=60,60,800,835
    # Screen coordinates provided by host. If unavailable, allow its default placement.
    usable=[]
    for q in screens:
        try:
            a,b,c,d=int(q.x),int(q.y),int(q.width),int(q.height)
            if c>=WINDOW_MIN_WIDTH and d>=WINDOW_MIN_HEIGHT:usable.append((a,b,c,d))
        except (AttributeError,TypeError,ValueError):continue
    if not usable:return dict(width=max(WINDOW_MIN_WIDTH,min(w,960)),height=max(WINDOW_MIN_HEIGHT,min(h,850)),x=None,y=None)
    # Require a visible title/drag region, not just a sliver of the display.
    match=next((q for q in usable if q[0]<=x<=q[0]+q[2]-160 and q[1]<=y<=q[1]+q[3]-42),usable[0])
    a,b,c,d=match; w=min(max(w,WINDOW_MIN_WIDTH),c);h=min(max(h,WINDOW_MIN_HEIGHT),d)
    return dict(width=w,height=h,x=max(a,min(x,a+c-w)),y=max(b,min(y,b+d-h)))


def run_desktop(server,url,framed=False):
    """Thin UI-only host; no simulator commands, no alternate renderer, no extra HTTP service."""
    try:
        import webview
        profile=desktop_profile();profile.mkdir(parents=True,exist_ok=True)
        state=profile/"window_geometry.json"
        try:saved=json.loads(state.read_text(encoding="utf-8"))
        except (OSError,ValueError):saved={}
        try:screens=webview.screens
        except Exception:screens=[]
        geometry=fit_window(saved,screens)
        webview.settings["ALLOW_DOWNLOADS"]=True
        webview.settings["ALLOW_FILE_URLS"]=False
        webview.settings["DRAG_REGION_DIRECT_TARGET_ONLY"]=False
        # Expose only the close action, no simulator or filesystem API.
        # Dedicated drag region excludes controls.
        gesture_lock=threading.Lock()
        class WindowActions:
            def gesture(self, edge):
                # Native physical-pixel coordinates avoid WebView CSS/DPI mismatches.
                if framed or edge not in ('move','n','s','e','w','ne','nw','se','sw'):return False
                if not gesture_lock.acquire(False):return False
                def track():
                    try:
                        import ctypes
                        from ctypes import wintypes
                        u=ctypes.windll.user32
                        u.FindWindowW.restype=wintypes.HWND
                        u.GetWindowRect.argtypes=[wintypes.HWND,ctypes.POINTER(wintypes.RECT)]
                        if hasattr(u,'GetDpiForWindow'):
                            u.GetDpiForWindow.argtypes=[wintypes.HWND]
                            u.GetDpiForWindow.restype=ctypes.c_uint
                        u.SetWindowPos.argtypes=[wintypes.HWND,wintypes.HWND,ctypes.c_int,ctypes.c_int,ctypes.c_int,ctypes.c_int,ctypes.c_uint]
                        hwnd=u.FindWindowW(None,'Universal GA EHSI')
                        if not hwnd:return
                        r=wintypes.RECT(); q=wintypes.POINT()
                        if not u.GetWindowRect(hwnd,ctypes.byref(r)) or not u.GetCursorPos(ctypes.byref(q)):return
                        x,y,w,h=r.left,r.top,r.right-r.left,r.bottom-r.top
                        sx,sy=q.x,q.y
                        while u.GetAsyncKeyState(1)&0x8000:
                            u.GetCursorPos(ctypes.byref(q));dx,dy=q.x-sx,q.y-sy
                            if edge=='move':nx,ny,nw,nh=x+dx,y+dy,w,h
                            else:
                                dw=dx if 'e' in edge else -dx if 'w' in edge else 0
                                dh=dy if 's' in edge else -dy if 'n' in edge else 0
                                delta=dw if abs(dw)>=abs(dh*w/h) else dh*w/h
                                dpi=(u.GetDpiForWindow(hwnd) or 96) if hasattr(u,'GetDpiForWindow') else 96
                                minimum=round(WINDOW_MIN_WIDTH*dpi/96)
                                nw=max(minimum,min(4000,round(w+delta)));nh=round(nw*25/24)
                                nx=x+w-nw if 'w' in edge else x if 'e' in edge else x+(w-nw)//2
                                ny=y+h-nh if 'n' in edge else y if 's' in edge else y+(h-nh)//2
                            u.SetWindowPos(hwnd,None,nx,ny,nw,nh,0x0014)
                            time.sleep(.016)
                    finally:gesture_lock.release()
                threading.Thread(target=track,daemon=True).start();return True
            def close_instrument(self):
                window.destroy()
        window=webview.create_window("Universal GA EHSI",url,
            js_api=WindowActions(),frameless=not framed,easy_drag=False,resizable=True,
            min_size=(WINDOW_MIN_WIDTH,WINDOW_MIN_HEIGHT),background_color="#17191b",**geometry)
        # Screen/position persistence independent from webview local storage.
        def save_geometry(*_):
            try:
                values=dict(x=window.x,y=window.y,width=window.width,height=window.height)
                temp=state.with_suffix(".tmp")
                temp.write_text(json.dumps(values),encoding="utf-8");temp.replace(state)
            except (OSError,TypeError,ValueError,AttributeError):pass
        window.events.closing+=save_geometry
        rejected=[False]
        def check_renderer(renderer):
            if renderer!="edgechromium":
                rejected[0]=True
                return False
        window.events.initialized+=check_renderer
        # Ensure the JS library's drag selector is enabled while excluding the controls.
        # The API documents easy_drag=False as allowing explicit drag regions.
        worker=threading.Thread(target=server.serve_forever,daemon=True)
        worker.start()
        print("Universal GA desktop host (WebView2).",flush=True)
        try:
            webview.start(gui="edgechromium",private_mode=False,storage_path=str(profile/"WebView2"),debug=False)
        except KeyboardInterrupt:
            save_geometry()
        finally:
            server.shutdown();worker.join(timeout=5)
        if rejected[0]:
            print("WebView2 runtime not available; using browser housing.",flush=True)
            return False
        return True
    except (ImportError,ModuleNotFoundError) as e:
        print("Desktop support not installed; using browser housing. Run Start_EHSI_v0.8.0.cmd --setup-desktop.",flush=True)
        return False
    except Exception as e:
        print("Desktop host unavailable:",repr(e),". Falling back to standard browser.",flush=True)
        return False


def build_sources(args,choice):
    """Single mode boundary. Do not construct, stat or query external sources in Native."""
    xnav=XPlaneNavOverlay(args.xplane_root,radio_authorized=choice.native_radio_authorized)
    if not choice.external_allowed:
        return (UnavailableGeography("Native cartographic geometry is not yet implemented"),
                UnavailableOverlay("Native airspace / VFR overlays not yet implemented; OpenAIP excluded"),
                xnav,UnavailableTerrain("Native DSF terrain provider not yet enabled; raster orientation and datum unresolved"))
    # Hybrid preserves the supplied v0.7.2 adapters. Basemap failure remains visible.
    try:
        if args.gpkg is not None and args.geodata is not None:raise ValueError("Select --gpkg or --geodata, not both")
        index=Path(args.geodata or DEFAULT_GEODATA)
        if args.gpkg is not None:geo=Geography(resolve_gpkg(args.gpkg))
        elif index.is_file() or args.geodata is not None:geo=IndexedGeography(index)
        else:
            print("Indexed GeoData missing; using Natural Earth fallback.",flush=True)
            geo=Geography(resolve_gpkg())
    except (OSError,sqlite3.Error,RuntimeError,ValueError) as err:
        geo=UnavailableGeography("Natural Earth unavailable: "+str(err))
    aip_path=Path(args.openaip or DEFAULT_OPENAIP)
    if args.openaip is None and not aip_path.is_file() and Path(LEGACY_OPENAIP).is_file():
        print("Indexed OpenAIP missing; using previous local UK database.",flush=True)
        aip_path=Path(LEGACY_OPENAIP)
    overlay=IndexedOpenAIP(aip_path)
    if aip_path.is_file():
        try:
            with closing(connect(aip_path)) as db:
                indexed=db.execute("SELECT 1 FROM sqlite_master WHERE name='feature_rtree'").fetchone()
            if not indexed:overlay=OpenAIPOverlay(aip_path)
            else:overlay.load()
        except (RuntimeError,sqlite3.Error,OSError) as err:
            overlay.error=str(err);print("OpenAIP unavailable:",err,flush=True)
        xnav.enrichment_path=aip_path
    else:
        overlay=UnavailableOverlay("OpenAIP database unavailable; native airspace fallback not enabled")
    terrain=TerrainClient()
    if not terrain.runtime.is_file() or not terrain.database.is_file():
        terrain=UnavailableTerrain("Sonny runtime or database unavailable; native terrain fallback not enabled")
    return geo,overlay,xnav,terrain

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-mode",choices=("native","hybrid"),help="Select mode for this launch, without changing saved choice")
    parser.add_argument("--choose-data-mode",action="store_true",help="Open startup mode selection again")
    parser.add_argument("--allow-native-radio",action="store_true",help="Explicit confirmation of permission for native radio chart display")
    parser.add_argument("--gpkg",default=None,help="Natural Earth source GeoPackage (default: "+DEFAULT_GPKG+"; legacy fallback if missing)")
    parser.add_argument("--geodata",default=None,help="Indexed GeoData SQLite database (read-only); defaults to "+DEFAULT_GEODATA)
    parser.add_argument("--openaip",default=None,help="Indexed OpenAIP database (read-only); defaults to "+DEFAULT_OPENAIP)
    parser.add_argument("--xplane-root",default=DEFAULT_XPLANE_ROOT,help="X-Plane installation containing Global Scenery and Custom Data")
    parser.add_argument("--port",type=int,default=8768)
    parser.add_argument("--inspect",action="store_true",help="List detected layers and exit")
    parser.add_argument("--no-browser",action="store_true")
    parser.add_argument("--framed",action="store_true",help="Native Windows title bar and resize fallback")
    parser.add_argument("--browser",action="store_true",help="Use the ordinary browser instead of the optional Windows desktop host")
    parser.add_argument("--udp-port",type=int,default=TELEMETRY_PORT)
    parser.add_argument("--traffic-port",type=int,default=8086,help="X-Plane local Web API port (read-only TCAS)")
    parser.add_argument("--demo",action="store_true",help="Offline demonstration; does not bind UDP")
    args=parser.parse_args()
    try:
        choice=resolve_choice(args.data_mode,args.choose_data_mode,args.allow_native_radio)
    except InterruptedError:
        print("Startup cancelled",flush=True); return
    except (ValueError,RuntimeError,OSError) as err:
        parser.error(str(err))
    if not choice.external_allowed and any(v is not None for v in (args.gpkg,args.geodata,args.openaip)):
        parser.error("Native mode does not accept external database paths.")
    geo,overlay,xnav,terrain=build_sources(args,choice)
    if args.inspect:
        xnav.load()
        if choice.external_allowed and overlay.metadata().get("exists"):
            try:overlay.load()
            except Exception as e:print("OpenAIP:",str(e),flush=True)
    print(json.dumps({**geo.metadata(),"openaip":overlay.metadata(),"xnav":xnav.metadata(),"data_sources":source_status(choice,geo,overlay,xnav,terrain)},indent=2),flush=True)
    if args.inspect:terrain.close();return
    if not args.demo and args.udp_port in (49000,49003,49005):
        parser.error("Reserved existing telemetry/command port; use 49103")
    receiver=None if args.demo else TelemetryReceiver(args.udp_port)
    prefs=Path(args.xplane_root)/"Output"/"preferences"/"X-Plane.prf"
    settings={}
    if prefs.is_file():
        for line in prefs.read_text(errors="replace").splitlines():
            parts=line.split()
            if len(parts)==2:settings[parts[0]]=parts[1]
    weather=WeatherReceiver(int(settings.get("_rcv_port",49000)),not args.demo and settings.get("_disable_incoming_networking","0")=="0")
    traffic=TrafficReceiver(args.traffic_port,not args.demo)
    airbus=AirbusReceiver(args.traffic_port,not args.demo)
    opera=OperaClient(choice.external_allowed and not args.demo)
    sigmet=SigmetClient(choice.external_allowed and not args.demo)
    try:
        with ThreadingHTTPServer(("127.0.0.1",args.port),Handler) as server:
            server.weather=weather
            server.airbus=airbus
            server.opera=opera
            server.sigmet=sigmet
            server.traffic=traffic
            server.terrain=terrain
            server.geography=geo
            server.data_choice=choice
            server.openaip=overlay
            server.xnav=xnav
            xnav.start()
            server.receiver=receiver
            url=f"http://127.0.0.1:{args.port}/"
            print("External EHSI:",url,"(Ctrl+C to stop)",flush=True)
            print("UDP receive only:",receiver.port if receiver else "demo mode",flush=True)
            if not args.no_browser and not args.browser and os.name=="nt":
                if run_desktop(server,url,args.framed):return
            if not args.no_browser:webbrowser.open(url)
            try:server.serve_forever()
            except KeyboardInterrupt:pass
    finally:
        terrain.close()
        traffic.close()
        airbus.close()
        opera.close()
        weather.close()
        if receiver:receiver.close()

HTML = r'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Universal GA | External EHSI</title>
<style>
:root{color-scheme:dark;--text:#f1f2ef;--muted:#abb2b3;--lit:1;--lamp:#d8e7da;--brightness:1;--metal:#333638}
*{box-sizing:border-box}html,body{margin:0;width:100%;height:100%;overflow:hidden;font:13px/1.35 "Segoe UI",system-ui,sans-serif;color:var(--text);background:#17191b}
body{background:repeating-linear-gradient(103deg,#ffffff04 0 1px,#0000000b 1px 3px,transparent 3px 6px),linear-gradient(140deg,#424548,#202326 48%,#303336 78%,#191b1d);border:1px solid #53595a;border-radius:7px;box-shadow:inset 0 1px 2px #ffffff25,inset 0 -3px 5px #0009;display:flex;flex-direction:column;position:relative}
body.night{background:repeating-linear-gradient(103deg,#ffffff04 0 1px,transparent 1px 4px),linear-gradient(140deg,#2b2e30,#17191b 52%,#222426)}
header{height:43px;flex:none;display:flex;align-items:center;gap:12px;padding:0 12px;border-bottom:1px solid #0a0c0d;background:linear-gradient(#3b3e40,#272a2c);box-shadow:inset 0 1px 0 #ffffff20;user-select:none}
body.night header{background:linear-gradient(#292b2d,#1c1f20)}
.instrument-drag{display:flex;align-items:center;gap:11px;flex:1;height:100%;min-width:0;cursor:move}
h1{font-size:14px;letter-spacing:.15em;font-weight:650;margin:0;white-space:nowrap;color:#e8e9e5;text-shadow:0 1px 2px black}
.header-model{font-size:10px;color:#b3b7b5;letter-spacing:.14em;white-space:nowrap}
#closeInstrument{width:29px;height:27px;font-size:20px;line-height:1;padding:0;flex:none}
main{position:relative;display:grid;grid-template-columns:minmax(0,1fr) 220px;gap:9px;padding:10px;flex:1;min-height:0;min-width:0;overflow:hidden}
.display{min-width:0;min-height:0;container-type:size;display:grid;place-items:center;position:relative;border-radius:9px;padding:7px;background:linear-gradient(135deg,#080a0b,#2d3032 45%,#0b0d0e);border:1px solid #606466;box-shadow:0 1px 2px #000,inset 0 3px 7px #000,inset 0 -1px 1px #ffffff32}
.screen{width:min(100cqw,96cqh);aspect-ratio:24/25;position:relative;overflow:hidden;border-radius:4px;background:#0b171e;box-shadow:0 0 0 2px #080a0c,0 0 0 3px #393e40,0 2px 7px #000}
canvas{display:block;width:100%;height:auto;aspect-ratio:24/25;touch-action:none;filter:brightness(var(--brightness))}
.screen:after{content:"";position:absolute;inset:0;pointer-events:none;border-radius:inherit;box-shadow:inset 0 1px 4px #ffffff21,inset 0 -3px 6px #0005;background:linear-gradient(111deg,#d5e7fd08,transparent 25%,transparent 90%,#e3effb07)}
body.night .screen:after{background:linear-gradient(111deg,#d5e7fd04,transparent 24%,transparent 90%,#e3effb03)}
.deck{display:flex;flex-direction:column;gap:7px;min-height:0;min-width:0;overflow:auto;padding:7px;border-radius:6px;background:linear-gradient(160deg,#2f3234,#212426);box-shadow:inset 0 1px 2px #ffffff1a,inset 0 -2px 4px #0007;border:1px solid #45494b}
.deckgroup{padding:5px 4px;border-bottom:1px solid #151718;box-shadow:0 1px 0 #ffffff10;min-width:0}
.deckgroup:last-child{border-bottom:none;box-shadow:none}
.legend{font-size:10px;font-weight:600;letter-spacing:.12em;color:#b8bebc;margin:0 0 5px}
button,select,input{font:inherit;color:var(--text);min-width:0}
button,select{background:linear-gradient(#4a4d4f 0%,#35383a 16%,#232628 78%,#1b1d1f 100%);border:1px solid #111314;border-radius:5px;padding:7px 6px;box-shadow:inset 0 1px 1px #ffffff3b,inset 0 -2px 2px #0007,0 2px 2px #0008;text-shadow:0 1px 1px #000;font-size:11px;font-weight:650;letter-spacing:.035em;min-height:30px}
button{cursor:pointer;position:relative;white-space:nowrap}
button:hover:not(:disabled),select:hover{border-color:#777f80}
button:active:not(:disabled){box-shadow:inset 0 2px 4px #0009;transform:translateY(1px)}
button:focus-visible,select:focus-visible,input:focus-visible{outline:2px solid #9be0f0;outline-offset:2px}
button.active{color:white;border-color:#172b1d;box-shadow:inset 0 1px 1px #ffffff30,inset 0 -3px 0 #42e66b,0 2px 2px #0008}
button.active:after{position:absolute;content:"";height:2px;left:18%;right:18%;bottom:2px;background:#64ff83;box-shadow:0 0 5px #42e66b;border-radius:1px}
button:disabled,select:disabled{opacity:.45;cursor:default}
body.night button,body.night select{color:rgb(calc(245 * var(--lit)),calc(248 * var(--lit)),calc(244 * var(--lit)));text-shadow:0 0 4px #dcece85c}
body.night button.active:after{opacity:var(--lit)}
.buttons{display:flex;gap:5px;flex-wrap:wrap}.buttons>*{flex:1;min-width:0}
.field{display:grid;grid-template-columns:1fr 1fr;align-items:center;gap:5px;margin:5px 0}.field input,.field select{width:100%}
.knobs{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px;text-align:center}
.knobunit{min-width:0;display:flex;align-items:center;flex-direction:column;gap:4px}
.knoblabel{font-size:9px;letter-spacing:.1em;color:#d4d8d5}
body.night .knoblabel{opacity:var(--lit)}
.knob{--rotation:0deg;width:51px;height:51px;min-height:51px;padding:0;border-radius:50%;border:2px solid #080a0b;background:conic-gradient(from 9deg,#55585a,#222527 20%,#45484a 35%,#17191b 57%,#414547 83%,#55585a);box-shadow:0 0 0 3px #181b1d,0 0 0 4px #606264,0 3px 7px #000b;touch-action:none}
.knob:before{content:"";position:absolute;inset:4px;border-radius:50%;background:repeating-conic-gradient(#151719 0 5deg,#535759 5deg 8deg,#313436 8deg 12deg);box-shadow:inset 0 0 3px #000}
.knob:after{content:"";position:absolute;inset:11px;border-radius:50%;background:radial-gradient(circle at 35% 24%,#595c5f,#2d3032 65%,#1b1e20);box-shadow:0 1px 2px #000;transform:rotate(var(--rotation));border-top:3px solid #daddd7}
.knobvalue{font:10px/1.2 ui-monospace,Consolas,monospace;white-space:nowrap;color:#dce2df}
.range-select{font-size:11px;padding:4px;min-height:25px;width:100%;max-width:70px}
.readout{font-size:10px;color:#b8c4c3;overflow-wrap:anywhere;line-height:1.25}
aside{position:absolute;z-index:5;top:10px;right:10px;bottom:10px;width:min(365px,calc(100% - 20px));overflow:auto;padding:12px;display:flex;flex-direction:column;gap:11px;border:1px solid #71777a;border-radius:6px;background:#23282b;box-shadow:0 5px 20px #000b}
[hidden]{display:none!important}section{border:1px solid #41484b;border-radius:5px;background:#1c2225;padding:10px}h2{font-size:11px;letter-spacing:.10em;text-transform:uppercase;color:#c3cccf;margin:0 0 7px}
small,.hint,.metric,.muted{color:var(--muted);font-size:11px}.stats{display:grid;grid-template-columns:1fr 1fr;gap:9px}.stat{font-variant-numeric:tabular-nums;font-size:20px}.wide{width:100%;margin-top:6px}#recording{color:#f5ca72;font-size:11px}#error{color:#ffb3a1;overflow-wrap:anywhere;white-space:pre-wrap;font-size:11px}
#status{font-size:11px;color:#b8c4c3;overflow-wrap:anywhere}#diagnostics.active:after{background:#64ff83}
@media(max-aspect-ratio:1/1),(max-width:650px){main{grid-template-columns:minmax(0,1fr);grid-template-rows:minmax(0,1fr) auto;gap:7px;padding:7px}.deck{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:5px;padding:5px;max-height:44vh;overflow:auto}.deckgroup{padding:4px 3px;border:0;box-shadow:none}.knobs{gap:3px}.knob{width:40px;height:40px;min-height:40px}.knob:after{inset:9px}.legend{font-size:9px}.buttons{gap:3px}button,select{font-size:10px;padding:5px 4px;min-height:26px}.header-model{display:none}}
@media(max-width:440px){.deck{grid-template-columns:repeat(2,minmax(0,1fr));max-height:48vh}.knobs{gap:5px}header{height:37px;padding:0 8px}h1{font-size:12px}.display{padding:5px}}

/* All panel controls scale with the square instrument, not the desktop window. */
body{background:#181a1c;border:0;border-radius:0}
main{container-type:size;display:grid;grid-template-columns:1fr;grid-template-rows:1fr;place-items:center;padding:3px;gap:0}
.front{container-type:size;position:relative;display:grid;grid-template-columns:7.5% 85% 7.5%;grid-template-rows:4.5% 85% 10.5%;width:min(100cqw,96cqh);height:min(104.166667cqw,100cqh);aspect-ratio:24/25;min-width:0;min-height:0;border-radius:1.3%;border:1px solid #65696b;background:repeating-linear-gradient(103deg,#ffffff04 0 1px,transparent 1px 4px),linear-gradient(145deg,#3e4143,#202326 45%,#2e3133);box-shadow:inset 0 1px 2px #ffffff30,0 3px 8px #000}
.front header{grid-column:1/-1;height:100%;padding:0 2%;gap:1.5%;border-radius:6px 6px 0 0}
.front h1{letter-spacing:.12em}
.front .header-model{display:block;}
.front #closeInstrument{width:4.4cqw;height:3.4cqw;min-height:0;}
.front .display{grid-column:2;grid-row:2;padding:.55cqw;border-radius:.8cqw;min-width:0;min-height:0}
.front .screen{width:min(100cqw,96cqh);aspect-ratio:24/25}
.rail{display:flex;flex-direction:column;justify-content:space-evenly;align-items:stretch;gap:1cqw;padding:.65cqw .5cqw;min-width:0;min-height:0;grid-row:2}
.rail.left{grid-column:1}.rail.right{grid-column:3}
.rail button,.bottomkeys button{padding:0 .15cqw;min-height:0;height:5.2cqw;letter-spacing:0;border-radius:.55cqw;line-height:1}
.rail button.active:after,.bottomkeys button.active:after{height:1px;bottom:2px}
.bottom{grid-column:1/-1;grid-row:3;display:flex;align-items:center;justify-content:space-between;padding:0 1.5cqw;gap:1cqw}
.bottom .horizontal{display:flex;flex-direction:row;gap:1cqw;align-items:center;text-align:left}.bottom .reverse{flex-direction:row-reverse;text-align:right}
.bottom .knob{width:7.1cqw;height:7.1cqw;min-height:0;flex:none}.bottom .knob:before{inset:.65cqw}.bottom .knob:after{inset:1.5cqw;border-top-width:.45cqw}
.bottom .knoblabel,.bottom .knobvalue{display:block;white-space:nowrap}
.bottomkeys{display:flex;gap:.8cqw;align-items:center}.bottomkeys button{width:9cqw;height:4.4cqw}
body.night .front{background:linear-gradient(145deg,#2c2e30,#17191b 45%,#252729)}
aside{z-index:8}

/* v0.7.2: SN3308-inspired physical face; all dimensions relative to bezel. */
html,body,body.night{background:#090a0b;box-shadow:none}
main{padding:2px}
.front,body.night .front{isolation:isolate;border:0;border-radius:0;grid-template-columns:6.8% 86.4% 6.8%;grid-template-rows:5% 85% 10%;background:none;box-shadow:none}
.front::before,.front::after{content:"";position:absolute;pointer-events:none;clip-path:polygon(13% 0,87% 0,100% 13%,100% 87%,87% 100%,13% 100%,0 87%,0 13%)}
.front::before{inset:0;z-index:-2;background:linear-gradient(145deg,#77797a 0%,#292b2d 28%,#090a0b 57%,#484a4b 100%)}
.front::after{inset:.55cqw;z-index:-1;background:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='160' height='160'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='.83' numOctaves='3' stitchTiles='stitch'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23n)' opacity='.18'/%3E%3C/svg%3E"),linear-gradient(145deg,#393b3c,#202122 40%,#171819 70%,#303233);box-shadow:inset 0 0 1cqw #000}
.front header,body.night .front header{width:74%;justify-self:center;background:none;border:0;box-shadow:none;padding:0 .6cqw;gap:.8cqw}
.front h1{font-family:Arial,sans-serif;letter-spacing:.06em;font-weight:700;color:#deded9;text-shadow:0 .12cqw .1cqw #000}
.front .header-model{letter-spacing:.03em}
.front #closeInstrument{width:3.5cqw;height:3.1cqw;background:#222;border-color:#444}
.front .display{padding:.25cqw;border:0;border-radius:0;background:#050607;clip-path:polygon(8% 0,92% 0,100% 8%,100% 92%,92% 100%,8% 100%,0 92%,0 8%);box-shadow:inset 0 0 1cqw #000}
.front .screen{border-radius:0;box-shadow:0 0 .6cqw #000;}
.front .screen:after{background:linear-gradient(125deg,#dbeaff09,transparent 19%,transparent 88%,#dbeaff05);box-shadow:inset 0 0 .7cqw #0009}
.rail{padding:4.6cqw .55cqw 4.6cqw;gap:.5cqw;justify-content:space-evenly}
.rail button,.bottomkeys button{font-family:Arial,sans-serif;font-weight:800;color:#eee;letter-spacing:0;border-radius:.35cqw;border:.12cqw solid #101112;background:linear-gradient(115deg,#777879 0%,#4b4d4e 12%,#333536 22%,#292b2c 78%,#171819 100%);box-shadow:inset .12cqw .12cqw .18cqw #ffffff50,inset -.15cqw -.18cqw .2cqw #000b,0 .28cqw .35cqw #000c;text-shadow:0 .1cqw .12cqw #000;height:5.1cqw}
.rail button.active,.bottomkeys button.active{color:#fff;border-color:#202b24;box-shadow:inset .12cqw .12cqw .18cqw #ffffff40,inset 0 -.3cqw 0 #45c878,0 .25cqw .3cqw #000}
.rail button.active:after,.bottomkeys button.active:after{height:.18cqw;bottom:.28cqw;left:24%;right:24%}
.bottom{padding:0 8.3cqw;gap:.5cqw;align-items:center}
.bottom .knob{width:8.2cqw;height:8.2cqw;border:.25cqw solid #090a0a;background:conic-gradient(from 15deg,#626465,#242526 22%,#4e5051 38%,#151617 65%,#555758 90%,#626465);box-shadow:0 0 0 .3cqw #101112,0 .45cqw .6cqw #000c}
.bottom .knob:before{inset:.35cqw;background:repeating-conic-gradient(#161718 0 5deg,#656768 5deg 8deg,#303233 8deg 12deg);box-shadow:inset 0 0 .4cqw #000}
.bottom .knob:after{inset:1.25cqw;background:radial-gradient(circle at 32% 22%,#646666,#333536 55%,#171819 100%);border-top:.45cqw solid #eee;box-shadow:0 .2cqw .35cqw #000,inset 0 .12cqw .2cqw #ffffff30}
.bottom .horizontal{gap:.6cqw}.bottom .knoblabel,.bottom .knobvalue{font-family:Arial,sans-serif;font-weight:700}
.bottomkeys{gap:.6cqw}.bottomkeys button{width:7.1cqw;height:3.8cqw}


.resizeGrip{position:fixed;z-index:100;touch-action:none;display:none}
body.desktopHost .resizeGrip{display:block}
.resizeGrip[data-edge=n],.resizeGrip[data-edge=s]{left:18px;right:18px;height:7px;cursor:ns-resize}
.resizeGrip[data-edge=n]{top:0}.resizeGrip[data-edge=s]{bottom:0}
.resizeGrip[data-edge=e],.resizeGrip[data-edge=w]{top:18px;bottom:18px;width:7px;cursor:ew-resize}
.resizeGrip[data-edge=e]{right:0}.resizeGrip[data-edge=w]{left:0}
.resizeGrip[data-edge=ne],.resizeGrip[data-edge=nw],.resizeGrip[data-edge=se],.resizeGrip[data-edge=sw]{width:18px;height:18px}
.resizeGrip[data-edge=ne]{top:0;right:0;cursor:nesw-resize}.resizeGrip[data-edge=nw]{top:0;left:0;cursor:nwse-resize}
.resizeGrip[data-edge=se]{bottom:0;right:0;cursor:nwse-resize}.resizeGrip[data-edge=sw]{bottom:0;left:0;cursor:nesw-resize}
/* v0.7.2 typography: single final token source. Existing physical geometry retained. */
:root{--ui-font:"Segoe UI",system-ui,Arial,sans-serif;--bez-font:Arial,"Segoe UI",sans-serif;
 --ui-body:13px;--ui-ctrl:12px;--ui-hint:11px;--ui-stat:20px}
html,body{font:400 var(--ui-body)/1.35 var(--ui-font)}
canvas{width:100%;height:100%;aspect-ratio:24/25}
.front h1{font-family:var(--bez-font);font-weight:700;font-size:max(12px,2.15cqw)}
.front .header-model{font-family:var(--ui-font);font-weight:400;font-size:max(10px,1.3cqw)}
.front #closeInstrument{font-family:var(--ui-font);font-weight:400;font-size:max(14px,2.4cqw);line-height:1}
.rail button,.bottomkeys button{font-family:var(--bez-font);font-weight:800;font-size:max(10px,1.45cqw);line-height:1}
.rail button.active,.bottomkeys button.active{font-size:max(11px,1.45cqw)}
.bottom .knoblabel,.bottom .knobvalue{font-family:var(--bez-font);font-weight:700;font-size:max(10px,1.25cqw);line-height:1.2}
aside button,aside select,.range-select{font-size:var(--ui-ctrl)}
aside .readout,aside small,aside .hint,aside .metric,aside .muted,#recording,#error,#status{font-size:var(--ui-hint)}
aside .stat{font-size:var(--ui-stat)}
@container (max-width:740px){
 .front h1{font-size:max(10px,2.15cqw)}
 .front .header-model{font-size:max(8px,1.3cqw)}
 .front #closeInstrument{font-size:max(10px,2.4cqw)}
 .rail button,.bottomkeys button,.rail button.active,.bottomkeys button.active{font-size:max(8px,1.45cqw)}
 .bottom .knoblabel,.bottom .knobvalue{font-size:max(8px,1.25cqw)}
}
#typeGate{position:absolute;z-index:4;left:8%;right:8%;top:5%;max-height:85%;overflow:auto;
 background:#0b171ef5;border:1px solid #ffc36b;padding:8px;color:#ffc36b;font:600 12px/1.3 var(--ui-font);white-space:pre-wrap;overflow-wrap:anywhere;pointer-events:auto}
</style></head>
<body><main><div class="front">
<header><div class="instrument-drag" title="Drag instrument window"><h1>UNIVERSAL GA EHSI</h1></div><span class="header-model">v0.8.0</span><button id="closeInstrument" aria-label="Close EHSI" hidden>×</button></header>
<div class="rail left" aria-label="Display and navigation controls">
<button id="modeHSI">HSI</button><button id="modeMAP" class="active">MAP</button><button id="modeARC">ARC</button>
<button id="xnavAirports" aria-pressed="true" class="active">APT</button><button id="xnavRadio" aria-pressed="true" class="active">NAV</button><button id="xnavILS" aria-pressed="true" class="active">ILS</button>
</div>
<div class="display"><div class="screen"><canvas id="display" width="1920" height="2000" aria-label="Electronic horizontal situation indicator"></canvas><div id="typeGate" hidden role="status"></div></div></div>
<div class="rail right" aria-label="Map and hazard controls">
<button id="wx" aria-pressed="false">WX</button><button id="terr" aria-pressed="false" title="Experimental terrain proximity display">TERR</button><button id="conv" disabled aria-pressed="false" title="Published NOAA thunderstorm SIGMETs (Hybrid real-world advisory)">CONV</button><button id="traffic" aria-pressed="false" title="Traffic within 5 NM">TFC</button><button id="aipAir" aria-pressed="false" title="Airspace">AIR</button><button id="aipVfr" aria-pressed="false">VRP</button><button id="trend" class="active" aria-pressed="true" title="Position trend">TRND</button><button id="upKey" title="Cycle map orientation">HDG</button><button id="detailKey" title="Cycle declutter">AUTO</button>
</div>
<div class="bottom"><div class="knobunit horizontal"><button class="knob" id="rangeKnob" aria-label="Map range" role="slider" aria-valuemin="5" aria-valuemax="1280" aria-valuenow="20" title="Drag vertically or scroll; arrow keys adjust"></button><div><span class="knoblabel">RANGE</span><span id="rangeValue" class="knobvalue">20 NM</span></div></div>
<div class="bottomkeys"><button id="day" class="active">DAY</button><button id="night">NIGHT</button><button id="diagnostics" aria-expanded="false" title="Settings and performance diagnostics">SETUP</button></div>
<div class="knobunit horizontal reverse"><button id="brightnessKnob" class="knob" role="slider" aria-label="Display brightness" aria-valuemin="25" aria-valuemax="100" aria-valuenow="100"></button><div><span class="knoblabel">BRT</span><span id="brightnessValue" class="knobvalue">100%</span></div></div></div>
</div>
<aside id="setupPanel" hidden aria-label="Settings and performance diagnostics"><div class="buttons"><strong>SETUP / DIAGNOSTICS</strong><button id="closeSetup">CLOSE</button></div><span id="status">Loading database…</span><section><h2>Geographical data mode</h2><div class="hint" id="sourceMode">Loading source information…</div><small id="sourceDetails"></small><p><small>To change mode, close EHSI and use Start_EHSI_v0.8.0.cmd --choose-data-mode.</small></p></section><section><h2>Display settings</h2><div class="field"><label for="layerIsolation">Layer isolation</label><select id="layerIsolation"><option value="all">All layers</option><option value="weather">Weather only</option><option value="terrain">Terrain only</option><option value="traffic">Traffic only</option><option value="geo">Geography only</option></select></div><small>Flight instruments remain visible. Select MAP and enable WX/TFC for testing.</small><div class="field"><label for="range">Range NM</label><select class="range-select" id="range" aria-label="Range NM"><option>5</option><option>10</option><option selected>20</option><option>40</option><option>80</option><option>160</option><option>320</option><option>640</option><option>1280</option></select></div><div class="field"><label for="orientation">Orientation</label><select id="orientation"><option value="HDG">Heading up</option><option value="NORTH">North up</option><option value="TRK">Track up</option></select></div><div class="field"><label for="declutter">Detail</label><select id="declutter"><option value="FULL">FULL</option><option value="AUTO" selected>AUTO</option><option value="MIN">MIN</option></select></div><div class="knobunit"><span class="knoblabel">PANEL LIGHTING</span><button id="panelKnob" class="knob" role="slider" aria-label="Night button backlighting" aria-valuemin="30" aria-valuemax="100" aria-valuenow="85"></button><span id="panelValue" class="knobvalue">85%</span></div></section><section><h2>Traffic · 5 NM</h2><div class="hint" id="trafficStatus">TFC off</div><small>Simulator TCAS targets only; relative altitude in hundreds of feet. No collision advisories.</small></section><section><h2>CONV · thunderstorm SIGMET</h2><div class="hint" id="convStatus">Off</div><small>NOAA Aviation Weather Center · real-world advisories, independent of WX. Dashed amber polygons show published TS / CONV features, not all thunderstorms. Unavailable or expired polygons withheld. Hybrid mode only.</small><div class="hint" id="convDetails"></div></section><section><h2>OpenAIP · aeronautical overlays</h2><div class="hint" id="aipStatus">Both layers off · local indexed database</div><small>Source: openAIP · magenta class A/MATZ · blue controlled/ATZ · red restricted/danger/prohibited · muted advisory. * conditional; activation not verified · simulation only</small></section>
<section><h2>X-Plane · navigation overlays</h2><div class="hint" id="xnavStatus">Discovering local navdata…</div><div class="hint" id="xnavVisible">Visible: —</div><small>Blue: airport · magenta: matched military · purple: radio aid · amber: localizer approach axis (5 NM symbol, not coverage or guidance). Simulation only.</small></section>
<section><h2>Terrain proximity · TEST</h2><div class="hint" id="terrStatus">Off</div><small>Simulation only · vertical datum unverified · provisional bands: red ≤100 ft below aircraft (or above), yellow 101–1000 ft below; grey hatch = unknown coverage. No alerts. 5–160 NM (160 NM experimental). Datum warning retained pending local evidence.</small><div class="field" id="terrDemoField" hidden><label for="terrDemoAlt">Demo MSL ft</label><input type="number" id="terrDemoAlt" value="6000" min="-1000" max="50000" step="100"></div></section><section><h2>Vertical situation display · ARC</h2><div class="field"><label for="vsdEnabled">Show VSD in ARC</label><input type="checkbox" id="vsdEnabled" checked></div><div class="field"><label for="vsdDirection">Profile direction</label><select id="vsdDirection"><option value="TRK">Ground track</option><option value="HDG">True heading</option><option value="NAV" disabled>NAV · route geometry unavailable</option></select></div><div class="field"><label for="vsdWidth">Corridor half-width NM</label><select id="vsdWidth"><option>0.25</option><option selected>0.5</option><option>1</option></select></div><div class="hint" id="vsdStatus">ARC only</div><small>Sonny grid maxima; informational, not radar or clearance guidance. Cyan trend is 90 seconds of constant VS/GS in TRK only. Unknown elevations are hatched.</small></section><section><h2>Weather source</h2><div class="field"><label for="wxSource">WX data</label><select id="wxSource"><option value="native">X-Plane simulated</option><option value="opera" disabled>OPERA · real world (Hybrid)</option></select></div><div id="operaLegend" hidden><small>OPERA maximum reflectivity · EUMETNET / Meteo France · CC BY 4.0 · modified projection/colours. Not simulated weather. 30 s check, observation age shown. Provisional dBZ bands: &lt;0, 0–5, 5–10, 10–15, 15–20, 20–25, 25–30, 30–35, ≥35. No detected echo transparent; missing grey hatch. CONV uses the independent NOAA SIGMET layer.</small></div><div class="hint" id="fmsInfo">Native navigation or automatic ToLiss A320 FMGS.</div><small>FMS distance NM* inferred from live captures; no custom CDI, DTK, heading bug or approach guidance. Captain by default; FO when selected.</small><hr><div class="field"><label for="wxOpacity">WX opacity</label><input id="wxOpacity" type="range" min="20" max="100" value="85"></div><div class="hint" id="wxStatus">Off</div><div id="wxCompact" hidden></div><small id="nativeWxLegend">30 s refresh · grey hatch/grey = unobserved (independent of opacity) · amber WX STALE = retained old image. X-Plane map-style palette (PROVISIONAL, not native-calibrated; relative RADR ratio, not dBZ).</small><div id="nativeWxBands" role="img" aria-label="Provisional relative precipitation bands, lower to higher" style="display:flex;height:14px;margin:6px 0"><span title=">0–.1" style="flex:1;background:#bce4ed"></span><span title=".1–.2" style="flex:1;background:#00e5ff"></span><span title=".2–.3" style="flex:1;background:#6495ed"></span><span title=".3–.4" style="flex:1;background:#1000f5"></span><span title=".4–.5" style="flex:1;background:#00ed00"></span><span title=".5–.6" style="flex:1;background:#55a500"></span><span title=".6–.7" style="flex:1;background:#347c00"></span><span title=".7–.8" style="flex:1;background:#fff000"></span><span title=".8–1" style="flex:1;background:#ffcc00"></span></div><small id="nativeWxBandText">Lower → higher: 0.1 ratio steps to 0.8; highest band 0.8–1.0. Zero = transparent dry.</small></section><section id="livePanel"><h2>Live X-Plane telemetry</h2><div class="field"><label for="side">Receiver</label><select id="side"><option value="pilot">Pilot</option><option value="copilot">Copilot</option></select></div><div class="stats"><div><div class="stat" id="liveGS">—</div><div class="metric">GS · kt</div></div><div><div class="stat" id="liveAlt">—</div><div class="metric">Altitude · ft</div></div><div><div class="stat" id="liveAge">—</div><div class="metric">Packet age · ms</div></div><div><div class="stat" id="liveCount">0</div><div class="metric">Packets received</div></div></div><p class="hint" id="linkState">Waiting for SDP1 EHSI telemetry on UDP 49103.</p></section><section id="demoPanel" hidden><h2>Demo aircraft</h2><div class="field"><label for="lat">Latitude</label><input id="lat" type="number" min="-80" max="80" step=".001" value="51.151"></div><div class="field"><label for="lon">Longitude</label><input id="lon" type="number" min="-180" max="180" step=".001" value="0.190"></div><button class="wide" id="jump">Centre on coordinates</button>
<div class="field"><label for="heading">Heading °</label><input id="heading" type="number" min="0" max="359" step="1" value="224"></div><div class="field"><label for="speed">Groundspeed kt</label><input id="speed" type="number" min="0" max="6000" step="10" value="120"></div>
<div class="buttons"><button id="move">Start flight demo</button><button id="turn">Auto turn</button></div><p class="hint">Drag the map to reposition. Scroll to change range. Demo telemetry only — not connected to X-Plane.</p></section>
<section><h2>Rendering and buffer</h2><div class="stats"><div><div class="stat" id="fps">—</div><div class="metric">Paints/s (50 cap)</div></div><div><div class="stat" id="cpu">—</div><div class="metric">Mean paint CPU ms</div></div><div><div class="stat" id="cache">—</div><div class="metric">Buffered tiles</div></div><div><div class="stat" id="fetches">0</div><div class="metric">Local tile fetches</div></div><div><div class="stat" id="build">—</div><div class="metric">Last tile build ms</div></div><div><div class="stat" id="detail">—</div><div class="metric">Data resolution</div></div></div>
<div class="field"><label for="testNote">Test conditions</label><input id="testNote" placeholder="e.g. airborne / NAV1 / sim FPS"></div><button class="wide" id="record">Record 10 seconds</button><div class="buttons"><button id="typePerfStart">Typography 15 min</button><button id="typePerfStop" disabled>STOP / SAVE</button></div><div class="hint" id="typePerfStatus">Use active demo or live flight. Warm up before recording.</div><div id="recording"></div><div class="hint">Raw paint and animation timestamps are saved as JSON. These measure browser CPU submission, not X-Plane or GPU frame time.</div><div id="error" role="alert"></div></section>
<small id="sourceAttribution">Simulation only.</small></aside></main>
<script>
'use strict';
const $=id=>document.getElementById(id);
const W=1920,H=2000,CX=900,T=512;let CY=1010,R=700,displayMode="MAP";
const canvas=$('display'),output=canvas.getContext('2d',{alpha:false}); let ctx=output;
const surfaces={};
/* TYPOGRAPHY_HELPER */
const TYPE_RASTER_LAYERS=new Set(['base','weather','airspace']);
function layer(name){
 const [w,h]=TYPE_RASTER_LAYERS.has(name)?typeRaster:typeBacking;
 let c=surfaces[name];if(!c){c=document.createElement('canvas');surfaces[name]=c;c.width=w;c.height=h}
 ctx=c.getContext('2d');ctx.setTransform(1,0,0,1,0,0);ctx.clearRect(0,0,c.width,c.height);
 ctx.setTransform(c.width/W,0,0,c.height/H,0,0);return ctx;
}
function composite(){
 ctx=output;ctx.save();ctx.setTransform(1,0,0,1,0,0);ctx.globalAlpha=1;ctx.globalCompositeOperation='source-over';
 ctx.fillStyle='#0b171e';ctx.fillRect(0,0,canvas.width,canvas.height);
 let iso=$('layerIsolation').value;let order=iso==='all'?['base','weather','terrain','geographyLabels','convection','airspace','navigation','hazards','flight']:iso==='weather'?['weather','convection','flight']:iso==='terrain'?['terrain','flight']:iso==='traffic'?['hazards','flight']:['base','geographyLabels','flight'];
 for(let name of order)if(surfaces[name]){let source=surfaces[name];ctx.imageSmoothingEnabled=name!=='terrain'&&(source.width!==canvas.width||source.height!==canvas.height);ctx.drawImage(source,0,0,canvas.width,canvas.height)}
 ctx.restore();ctx.setTransform(canvas.width/W,0,0,canvas.height/H,0,0);
}
const palettes={
 day:{ocean:'#B8D2DF',land:'#F1F0E5',urban:'#E8DBAE',lakes:'#B8D2DF',coastline:'#7F9FAC',rivers:'#89AEBE',boundaries:'#B4ADA1',roads:'#C59A76',roads_minor:'#CFC0AD',railways:'#969186',text:'#435158',halo:'#F4F2E9',bg:'#0b171e',muted:'#9eb7c2'},
 night:{ocean:'#192B3A',land:'#263235',urban:'#484437',lakes:'#192B3A',coastline:'#476678',rivers:'#4F7384',boundaries:'#54645F',roads:'#8D7156',roads_minor:'#645B4D',railways:'#686D6D',text:'#ABC0C1',halo:'#152b28',bg:'#050b12',muted:'#78939d'}
};
let declutter='AUTO';
function geoLevel(){return declutter==='FULL'?2:declutter==='MIN'?0:range<=20?2:range<=40?1:0}
function labelBudget(kind){let tier=range<=10?0:range<=20?1:range<=40?2:range<=80?3:4;let t={geo:[18,12,8,5,3],air:[9,7,5,3,2],nav:[34,26,20,13,8],vfr:[24,15,8,3,0]}[kind];let count=declutter==='FULL'?Math.ceil(t[tier]*1.6):declutter==='MIN'?Math.floor(t[tier]*.45):t[tier];return typeCssWidth<640?Math.max(0,Math.floor(count*.7)):count}
let mode='day',lat=51.151,lon=.190,heading=224,speed=120,range=20,orientation='HDG',moving=false,turning=false;
let live=true,hasPosition=false,side='pilot',telemetry=null,telemetryBusy=false,latestReceipt=0,nextTelemetryPoll=0,liveCount=0,telemetryStats={};
let trueHeading=224,variation=null,track=null,nav=null;
function liveFresh(now=performance.now()){return !!(telemetry&&telemetry.fresh&&now-latestReceipt+(telemetry.age_ms||0)<1000)}
function usableNav(){return live&&liveFresh()&&nav&&nav.power!==0&&nav.heading!==null&&variation!==null}
function magneticReference(){return live&&variation!==null&&nav?.heading!==null&&nav?.heading!==undefined}
function compassVariation(){return magneticReference()?variation:0}
function compassHeading(){return live&&!magneticReference()?trueHeading:heading}
function orientationLocked(){return displayMode!=='MAP'}
function effectiveOrientation(){return orientationLocked()?'HDG':orientation}
function syncOrientationControls(){
 const locked=orientationLocked(),actual=effectiveOrientation();
 $('orientation').value=actual;$('orientation').disabled=locked;
 $('upKey').textContent=({NORTH:'N UP',TRK:'TRK',HDG:'HDG'})[actual];
 $('upKey').disabled=locked;
 const tip=locked?displayMode+' · Heading up locked':'Cycle map orientation';
 $('upKey').title=tip;$('orientation').title=tip;
}
function actualOrientation(){return effectiveOrientation()==='TRK'&&(track===null||speed<=4)?'HDG':effectiveOrientation()}
function orientationLabel(){return actualOrientation()==='NORTH'?'NORTH UP':actualOrientation()==='TRK'?'TRK UP':effectiveOrientation()==='TRK'?'HDG UP · TRK UNAVAIL':'HDG UP'}
function mapAllowed(){return displayMode!=='HSI'&&hasPosition&&!(live&&nav?.power===0)}
function applyTelemetry(d){
 liveCount=d.packets||0;telemetryStats={packets:liveCount,invalid_packets:d.invalid_packets||0,duplicate_or_old_packets:d.duplicate_or_old_packets||0,side_packets:d.side_packets||{},sequence_gaps:d.sequence_gaps||{}};const q=d.sides?.[side];
 if(!q||!q.fresh){telemetry=q||null;if(q)latestReceipt=performance.now();dirty=true;return}
 if(!nav||nav.source!==q.nav.source||nav.power!==q.nav.power)numericNav=null;telemetry=q;latestReceipt=performance.now();lat=clamp(q.lat,-85,85);lon=q.lon;speed=q.gs_kt;trueHeading=q.true_heading;variation=q.variation;track=q.track;nav=q.nav;
 heading=nav.heading===null?trueHeading:nav.heading;
 hasPosition=true;dirty=true;
}
function pollTelemetry(){
 if(!live||telemetryBusy)return;
 telemetryBusy=true;
 fetch('/telemetry').then(r=>{if(!r.ok)throw Error('Telemetry endpoint '+r.status);return r.json()}).then(applyTelemetry).catch(e=>{systemError=e.message;telemetry=null;dirty=true}).finally(()=>telemetryBusy=false)
}
function plotMode(m){
 if(m==='HSI'&&displayMode!=='HSI'&&wxOn){wxCancel();wxRelease();operaReset();wxNext=0}
 displayMode=m;syncOrientationControls();applyVsdLayout();
 for(let v of ['HSI','MAP','ARC'])$('mode'+v).classList.toggle('active',m===v);
 changed();
}
function plotClip(){
 ctx.beginPath();
 if(displayMode==='ARC'){ctx.moveTo(CX,CY);ctx.arc(CX,CY,R,-Math.PI/2-55*Math.PI/180,-Math.PI/2+55*Math.PI/180);ctx.closePath()}
 else ctx.arc(CX,CY,R,0,2*Math.PI);
 ctx.clip();
}

let dataCache=new Map(),rasterCache=new Map(),rasterQueue=new Map(),rasterPending=new Map(),rasterWorker=null,queued=new Map(),pending=new Map(),failures=new Map(),fetchCount=0,lastBuild=0,dirty=true,ready=false;
let dataSources=null,geoAvailable=false;let geoSource='Local geography';let renderMs=[],paintTimes=[],record=null,recordSeq=0,lastRAF=0,nextPaint=0,lastStats=0,nextNumeric=0,numericNav=null,systemError='',requestGeneration=0;
const ranges=[5,10,20,40,80,160,320,640,1280],MAX_RASTER=80,MAX_DATA=100;
const wrap=(v,m)=>((v%m)+m)%m;
const clamp=(v,a,b)=>Math.max(a,Math.min(b,v));
function world(lon,lat){let p=clamp(lat,-85.05112878,85.05112878)*Math.PI/180;return [(lon+180)/360,(1-Math.asinh(Math.tan(p))/Math.PI)/2]}
function coordinates(x,y){return [wrap(x*360,360)-180,Math.atan(Math.sinh(Math.PI*(1-2*y)))*180/Math.PI]}
function detailFor(r){return r<=40?'10m':r<=160?'50m':'110m'}
function camera(){let [wx,wy]=world(lon,lat);let scale=R*21600*Math.max(.15,Math.cos(lat*Math.PI/180))/range;let z=clamp(Math.ceil(Math.log2(scale/T)),2,12);return {wx,wy,scale,z,n:2**z,rotation:(actualOrientation()==='NORTH'?0:actualOrientation()==='TRK'?track:magneticReference()?heading+variation:live?trueHeading:heading)*Math.PI/180,detail:detailFor(range)}}
function touch(map,key,value){map.delete(key);map.set(key,value)}
function trim(map,max){while(map.size>max)map.delete(map.keys().next().value)}
function keyOf(c,x,y){return c.detail+'/'+c.z+'/'+wrap(x,c.n)+'/'+y}
function arcVisible(c,x,y){
 if(displayMode!=='ARC')return true;
 // Conservative wedge test in screen coordinates. Keep the full circular
 // prefetch buffer for turns, but do not submit tiles wholly behind the arc.
 let tangent=Math.tan(55*Math.PI/180),pts=[[x,y],[x+1,y],[x,y+1],[x+1,y+1]].map(p=>screen(c,p[0]/c.n,p[1]/c.n));
 return !pts.every(p=>p[1]-CY+(p[0]-CX)/tangent>0)&&!pts.every(p=>p[1]-CY-(p[0]-CX)/tangent>0);
}
function candidates(c,margin){
 let half=R/c.scale,n=c.n;
 let left=Math.floor((c.wx-half)*n)-margin,right=Math.floor((c.wx+half)*n)+margin;
 let top=Math.max(0,Math.floor((c.wy-half)*n)-margin),bottom=Math.min(n-1,Math.floor((c.wy+half)*n)+margin);
 let rows=[];
 for(let y=top;y<=bottom;y++)for(let x=left;x<=right;x++){
  let dx=Math.max(0,x/n-c.wx,c.wx-(x+1)/n),dy=Math.max(0,y/n-c.wy,c.wy-(y+1)/n);
  let dist=Math.hypot(dx,dy);
  // Visible circle and a one-tile border (preload all corners).
  let visible=dist<=half&&arcVisible(c,x,y);
  if(visible||(margin&&dist<=half+Math.SQRT2/n))rows.push({x,y,key:keyOf(c,x,y),dist,visible});
 }
 return rows.sort((a,b)=>Number(b.visible)-Number(a.visible)||a.dist-b.dist);
}
function queueTiles(c){
 if(!mapAllowed()||!geoAvailable){queued.clear();rasterQueue.clear();return}
 let rows=candidates(c,1);queued.clear();
 for(let row of rows)if(!dataCache.has(row.key)&&!pending.has(row.key)&&(failures.get(row.key)||0)<performance.now())queued.set(row.key,row);
 pump();queueRasters(c);
}
function pump(){
 if(!ready)return;
 while(pending.size<2&&pending.size+aipPending.size+xnavPending.size<3&&queued.size){
  let [key,row]=queued.entries().next().value;queued.delete(key);
  if(pending.has(key)||dataCache.has(key))continue;
  let t0=performance.now(),gen=requestGeneration;
  pending.set(key,t0);fetchCount++;let recordingId=record?.id;if(record){record.fetch_started++;record.requests.push({key,elapsed_ms:t0-record.start})}
  fetch('/tile/'+key).then(async r=>{if(!r.ok)throw Error((await r.text()).slice(0,240));return r.json()}).then(data=>{
   touch(dataCache,key,data);trim(dataCache,MAX_DATA);lastBuild=data.build_ms;failures.delete(key);queueRasters(camera());dirty=true;
   if(record)record.tile_events.push({key,elapsed_ms:performance.now()-record.start,fetch_ms:performance.now()-t0,build_ms:data.build_ms,started_during_record:record.id===recordingId,status:'ok'});
  }).catch(err=>{failures.set(key,performance.now()+5000);if(failures.size>200)failures.delete(failures.keys().next().value);systemError='Tile '+key+': '+err.message;dirty=true;if(record)record.tile_events.push({key,elapsed_ms:performance.now()-record.start,started_during_record:record.id===recordingId,status:'error',error:String(err)})}).finally(()=>{pending.delete(key);pump()})
 }
}
function path(c,p){if(!p.length)return;c.moveTo(p[0][0],p[0][1]);for(let i=1;i<p.length;i++)c.lineTo(p[i][0],p[i][1])}
function paintTile(data,p,cn){
 cn.width=T;cn.height=T;let c=cn.getContext('2d',{alpha:false});
 c.fillStyle=p.ocean;c.fillRect(0,0,T,T);
 for(let [cat,rings] of data.polygons){c.beginPath();for(let ring of rings){path(c,ring);c.closePath()}c.fillStyle=p[cat];c.fill('evenodd');if(cat==='urban'){c.strokeStyle=p.roads_minor;c.lineWidth=.35;c.stroke()}}
 for(let [cat,coords] of data.lines){if((p.geoLevel<2&&['roads_minor','railways'].includes(cat))||(p.geoLevel<1&&['roads','boundaries'].includes(cat)))continue;c.beginPath();path(c,coords);c.strokeStyle=p[cat];c.lineWidth=cat==='roads'?1.15:cat==='roads_minor'?.65:cat==='coastline'?1.05:cat==='rivers'?.8:.6;if(cat==='railways'){c.setLineDash([4,2]);c.lineWidth=.85}c.stroke();c.setLineDash([])}
 return cn;
}
function storeRaster(key,bitmap){
 touch(rasterCache,key,bitmap);
 while(rasterCache.size>MAX_RASTER){
  let [old,resource]=rasterCache.entries().next().value;rasterCache.delete(old);
  if(resource.close)resource.close();
 }
 rasterPending.delete(key);dirty=true;pumpRaster();
}
function createRasterWorker(){
 if(typeof Worker==='undefined'||typeof OffscreenCanvas==='undefined')return;
 try{
  const script='const T='+T+';'+path.toString()+';'+paintTile.toString()+';self.onmessage=e=>{let {key,data,p}=e.data;try{let c=paintTile(data,p,new OffscreenCanvas(T,T));let bitmap=c.transferToImageBitmap();self.postMessage({key,bitmap},[bitmap])}catch(err){self.postMessage({key,error:String(err)})}};';
  const url=URL.createObjectURL(new Blob([script],{type:'application/javascript'}));rasterWorker=new Worker(url);URL.revokeObjectURL(url);
  rasterWorker.onmessage=e=>{
   if(e.data.error){rasterPending.delete(e.data.key);systemError=e.data.error;fallBackRasterWorker();return}
   storeRaster(e.data.key,e.data.bitmap);
  };
  rasterWorker.onerror=()=>fallBackRasterWorker();
 }catch(e){rasterWorker=null;}
}
function fallBackRasterWorker(){
 if(rasterWorker)rasterWorker.terminate();rasterWorker=null;rasterPending.clear();queueRasters(camera());
}
function queueRasters(c){
 rasterQueue.clear();if(!mapAllowed()||!geoAvailable)return;
 for(let row of candidates(c,1)){
  let key=mode+'|'+geoLevel()+'|'+row.key;
  if(dataCache.has(row.key)&&!rasterCache.has(key)&&!rasterPending.has(key))rasterQueue.set(key,{data:dataCache.get(row.key),p:{...palettes[mode],geoLevel:geoLevel()}});
 }
 pumpRaster();
}
function pumpRaster(){
 while(rasterPending.size<(rasterWorker?2:1)&&rasterQueue.size){
  let [key,job]=rasterQueue.entries().next().value;rasterQueue.delete(key);
  if(rasterCache.has(key)||rasterPending.has(key))continue;
  rasterPending.set(key,true);
  if(rasterWorker)rasterWorker.postMessage({key,...job});
  else setTimeout(()=>{try{storeRaster(key,paintTile(job.data,job.p,document.createElement('canvas')))}catch(e){rasterPending.delete(key);systemError='Raster: '+e.message}},0);
 }
}
function raster(key,theme){
 let k=theme+'|'+geoLevel()+'|'+key,bitmap=rasterCache.get(k);
 if(bitmap)touch(rasterCache,k,bitmap);
 return bitmap||null;
}
function screen(c,wx,wy){
 let x=(wx-c.wx)*c.scale,y=(wy-c.wy)*c.scale,cos=Math.cos(c.rotation),sin=Math.sin(c.rotation);
 return [CX+x*cos+y*sin,CY-x*sin+y*cos];
}
// OpenAIP is an independent cached, transparent layer. No map tile or
// overlay requests in HSI. Path2D objects are constructed outside draw().
let aipAir=false,aipVfr=false,aipMeta=null,aipError='',nextAipCheck=0;
let aipCache=new Map(),aipQueue=new Map(),aipPending=new Map(),aipFailures=new Map();
let aipFetch=0,aipComplete=0;
const AIP_CACHE_MAX=100;
function aipEnabled(){return mapAllowed()&&(aipAir||aipVfr)&&aipMeta?.exists&&!aipMeta?.error}
function aipKey(c,row){return c.z+'/'+wrap(row.x,c.n)+'/'+row.y}
function updateAipStatus(){
 let msg=aipMeta&&!aipMeta.exists?(aipMeta.reason||'Local database unavailable'):aipMeta?.error?'Local database error · '+aipMeta.error:!(aipAir||aipVfr)?'Both layers off':!aipMeta?.exists?'Local database unavailable':aipError?'Overlay error · '+aipError:!aipMeta.loaded?'Loading local geometry…':(aipMeta.source==='OpenAIP legacy'?'Legacy unclassified · ':'')+aipMeta.countries.length+' countries · '+aipMeta.counts.airspaces+' airspaces · '+aipMeta.counts['reporting-points']+' VFR points'+(aipMeta.skipped?' · '+aipMeta.skipped+' invalid rows':'')+(aipPending.size?' · '+aipPending.size+' loading':'');
 $('aipStatus').textContent=msg;
 for(let [id,state] of [['aipAir',aipAir],['aipVfr',aipVfr]]){$(id).classList.toggle('active',state);$(id).setAttribute('aria-pressed',String(state));$(id).disabled=!!aipMeta&&(!aipMeta.exists||!!aipMeta.error)}
}
function setAip(which){
 if(which==='air')aipAir=!aipAir;else aipVfr=!aipVfr;
 aipError='';nextAipCheck=0;queueAip(camera());dirty=true;updateAipStatus()
}
$('aipAir').onclick=()=>setAip('air');$('aipVfr').onclick=()=>setAip('vfr');
const airOrder=['region','other','advisory','atz','blue','magenta','restricted'];
function airVisible(style,maxRange,r=range,detail=declutter){
 if(detail==='FULL')return true;
 if(style==='region')return r>=160&&detail!=='MIN';
 if(r>(maxRange??(style==='atz'?20:style==='advisory'||style==='other'?40:1280)))return false;
 if(detail==='MIN')return ['restricted','magenta','blue'].includes(style)||(style==='atz'&&r<=10);
 return true;
}
function airBandsEnabled(){return declutter==='FULL'?range<=160:declutter==='AUTO'&&range<=20}
function airPolicyKey(){return declutter+'|'+range}
function prepareAirTile(data){
 let policy=airPolicyKey();if(data.policy===policy)return;
 let groups={},bands={},seen=new Set(),bandSeen=new Set();
 const group=(o,k)=>o[k]||(o[k]=new Path2D());
 // Exact endpoints only (source tile precision); don't join nearby parallel airspace boundaries.
 const segmentKey=(a,b)=>{let x=a.join(','),y=b.join(',');return x<y?x+'|'+y:y+'|'+x};
 for(let style of [...airOrder].reverse()){
  for(let [key,line,maxRange] of data.rawLines){
   if(key!==style||!airVisible(key,maxRange))continue;
   let g=group(groups,style),started=false;
   for(let i=1;i<line.length;i++){let a=line[i-1],b=line[i],k=segmentKey(a,b);
    if(seen.has(k)){started=false;continue}seen.add(k);
    if(!started)g.moveTo(...a);g.lineTo(...b);started=true;
   }
  }
 }
 if(airBandsEnabled())for(let [style,ring,maxRange] of data.rawBands){
  if(!airVisible(style,maxRange))continue;let k=style+'|'+ring.map(p=>p.join(',')).sort().join('|');
  if(bandSeen.has(k))continue;bandSeen.add(k);let g=group(bands,style);path(g,ring);g.closePath()
 }
 data.groups=groups;data.bands=bands;data.visibleSegments=seen.size;data.policy=policy;
}
function queueAip(c){
 aipQueue.clear();
 if(!ready||!aipEnabled()){updateAipStatus();return}
 for(let row of candidates(c,1)){
  let k=aipKey(c,row);
  if(aipAir&&aipCache.has(k))prepareAirTile(aipCache.get(k));
  if(!aipCache.has(k)&&!aipPending.has(k)&&(aipFailures.get(k)||0)<performance.now())aipQueue.set(k,true)
 }
 pumpAip();
}
function pumpAip(){
 if(!aipEnabled()){aipQueue.clear();return}
 while(aipPending.size<1&&pending.size+aipPending.size+xnavPending.size<3&&aipQueue.size){
  let key=aipQueue.keys().next().value;aipQueue.delete(key);
  if(aipCache.has(key)||aipPending.has(key))continue;
  let t0=performance.now(),rid=record?.id;
  aipPending.set(key,t0);aipFetch++;
  if(record)record.overlay_requests.push({key,elapsed_ms:t0-record.start})
  fetch('/openaip/tile/'+key).then(async r=>{if(!r.ok)throw Error((await r.text()).slice(0,180));return r.json()}).then(data=>{
   let entry={rawLines:[...(data.styled||[]),...(data.lines||[]).map(l=>['other',l])],rawBands:data.bands||[],labels:data.labels||[],points:data.points,line_count:(data.styled||data.lines||[]).length};
   if(aipAir)prepareAirTile(entry);
   touch(aipCache,key,entry);trim(aipCache,AIP_CACHE_MAX);
   aipMeta=data.meta;aipComplete++;aipError='';aipFailures.delete(key);dirty=true;
   if(record)record.overlay_events.push({key,status:'ok',elapsed_ms:performance.now()-record.start,fetch_ms:performance.now()-t0,build_ms:data.build_ms,started_during_record:rid===record.id})
  }).catch(e=>{
   aipError=e.message;aipFailures.set(key,performance.now()+10000);if(aipFailures.size>200)aipFailures.delete(aipFailures.keys().next().value);
   if(record)record.overlay_events.push({key,status:'error',error:e.message,elapsed_ms:performance.now()-record.start,started_during_record:rid===record.id})
  }).finally(()=>{aipPending.delete(key);updateAipStatus();pumpAip()})
 }
 updateAipStatus()
}
function aipVisible(c){
 let missing=0,lines=0,points=0;
 if(aipEnabled())for(let row of candidates(c,0)){
  let data=aipCache.get(aipKey(c,row));if(!data){missing++;continue}
  if(aipAir)lines+=data.visibleSegments||0;if(aipVfr)points+=data.points.length
 }
 return {missing,lines,points,buffered:aipCache.size,pending:aipPending.size,requests:aipFetch,completions:aipComplete,available:!!aipMeta?.exists,error:aipError||null}
}
const airStyles={
 magenta:['#A13D8B','#DF8BCC',3,[]],blue:['#276FA2','#72BFF5',2.6,[]],atz:['#286C9F','#82C9FF',2.5,[2,6]],
 restricted:['#BA3F47','#FF9295',3,[10,6]],advisory:['#795C79','#BD9BC8',2,[8,5]],
 region:['#7F8586','#84959C',1.3,[12,8]],other:['#818080','#A6A9B5',1.4,[5,5]]
};
function airStyle(key){return airStyles[key]||airStyles.other}
function drawAirspace(c){
 if(!aipAir||!aipEnabled())return;
 let tilePx=c.scale/c.n,scale=tilePx/T;
 for(let row of candidates(c,0)){
  let key=aipKey(c,row),data=aipCache.get(key);if(!data||data.policy!==airPolicyKey())continue;
  touch(aipCache,key,data);ctx.save();ctx.translate((row.x/c.n-c.wx)*c.scale,(row.y/c.n-c.wy)*c.scale);ctx.scale(scale,scale);
  // Limit polygon band to tile interior to avoid double-opacity at seams.
  ctx.beginPath();ctx.rect(0,0,T,T);ctx.clip();
  for(let [style,g] of Object.entries(data.bands)){ctx.fillStyle=airStyle(style)[mode==='day'?0:1];ctx.globalAlpha=declutter==='FULL'?.15:.10;ctx.fill(g)}
  ctx.globalAlpha=1;ctx.lineJoin='round';for(let style of airOrder){
   let g=data.groups[style];if(!g)continue;
   let st=airStyle(style);ctx.strokeStyle=st[mode==='day'?0:1];ctx.globalAlpha=style==='restricted'?.92:declutter==='FULL'?.88:range<=20?.78:range<=40?.65:.52;ctx.lineWidth=st[2]*(range<=20?1:range<=40?.84:.68)/scale;ctx.setLineDash(st[3].map(x=>x/scale));ctx.stroke(g)
  }ctx.setLineDash([]);ctx.restore();
 }
}
function drawAirspaceLabels(c,occupied){
 if(!aipAir||!aipEnabled()||range>160)return;
 let all=[],seen=new Set();for(let row of candidates(c,0)){let d=aipCache.get(aipKey(c,row));for(let l of d?.labels||[]){if(!airVisible(l[5],l[7]))continue;let pt=screen(c,(row.x+l[0]/T)/c.n,(row.y+l[1]/T)/c.n);if(plotContains(...pt,28))all.push({l,pt})}}
 let rank={restricted:0,magenta:1,blue:2,atz:3,advisory:4,region:5,other:6};
 all.sort((a,b)=>(rank[a.l[5]]??7)-(rank[b.l[5]]??7)||b.l[6]-a.l[6]);
 let count=0;
 for(let {l,pt:[x,y]} of all){if(count>=labelBudget('air'))break;if(seen.has(l[4]))continue;
  let name=l[2].length>40?l[2].slice(0,37)+'…':l[2],limits=l[3],two=declutter==='FULL'?range<=40:declutter==='AUTO'&&range<=20;
  let q=typeMeasure('air.class',name),q2=two?typeMeasure('air.lim',limits):null,placed=false;
  let step=q2?Math.max(25,q.m.descent+q2.m.ascent+(q.s.halo+q2.s.halo)/2+4):0;
  for(let dy of [26,-26,52,-52]){let ly=y+dy,b=typeBox(q,x,ly,6);if(q2)b=typeUnion(b,typeBox(q2,x,ly+step,6));if(!typeFits(b,occupied))continue;
   let color=airStyle(l[5])[mode==='day'?0:1],halo=palettes[mode].halo;
   typePaint(q,x,ly,color,halo);if(q2)typePaint(q2,x,ly+step,color,halo);occupied.push(b);seen.add(l[4]);count++;placed=true;break
  }
  if(!placed)typeSkipped++;
 }
 ctx.textAlign='left';
}
function drawVfrPoints(c,occupied=[]){
 let protectedCount=occupied.length;
 if(!aipVfr||!aipEnabled()||range>=80||declutter==='MIN'&&range>20)return occupied;
 
 let symbols=0,labels=0;
 for(let row of candidates(c,0)){
  let key=aipKey(c,row),data=aipCache.get(key);if(!data)continue;touch(aipCache,key,data);
  for(let p of data.points){
   if(symbols>=(declutter==='FULL'?350:declutter==='MIN'?18:range<=20?65:30))break;
   let [sx,sy]=screen(c,(row.x+p[0]/T)/c.n,(row.y+p[1]/T)/c.n);
   if(Math.hypot(sx-CX,sy-CY)>R-30)continue;
   if(displayMode==='ARC'&&Math.abs(Math.atan2(sx-CX,CY-sy)*180/Math.PI)>55)continue;
   let symbolBox=[sx-11,sy-11,sx+11,sy+11];if(occupied.some((a,i)=>i<protectedCount&&overlapLabel(a,symbolBox)))continue;
   symbols++;ctx.strokeStyle=mode==='day'?'#173e75':'#8bd6ff';ctx.fillStyle=ctx.strokeStyle;ctx.lineWidth=3.5;
   ctx.beginPath();ctx.moveTo(sx,sy-10);ctx.lineTo(sx-10,sy+8);ctx.lineTo(sx+10,sy+8);ctx.closePath();if(p[4])ctx.fill();else ctx.stroke();
   if(!p[2]||labels>=labelBudget('vfr'))continue;
   let q=typeMeasure('nav.vfr',p[2]),b=typeBox(q,sx+16,sy,4);
   if(!typeFits(b,occupied)){typeSkipped++;continue}
   occupied.push(b);labels++;typePaint(q,sx+16,sy,ctx.fillStyle,mode==='day'?'#edf4e8':'#101b29')
  }
 }
 return occupied;
}

// Independent X-Plane navigation overlay. Fetch/index outside paint; no simulator writes.
let xnavAirports=true,xnavRadio=true,xnavILS=true,xnavMeta=null,xnavError='',nextXnavCheck=0,xnavMetaBusy=false;
let xnavCache=new Map(),xnavQueue=new Map(),xnavPending=new Map(),xnavFailures=new Map();
let xnavFetch=0,xnavComplete=0,xnavCandidates=[],xnavLastDraw={airports:0,radio:0,ils:0,labels:0,missing:0,limited:0};
const XNAV_CACHE_MAX=100;
// Shared geodesic projection: no simulator changes, no network or tile requests.
function projectedWorld(wx,wy,bearing,nm){
 let [lo,la]=coordinates(wx,wy), p=la*Math.PI/180,l=lo*Math.PI/180,h=bearing*Math.PI/180,d=nm/3440.065;
 let p2=Math.asin(clamp(Math.sin(p)*Math.cos(d)+Math.cos(p)*Math.sin(d)*Math.cos(h),-1,1));
 if(Math.abs(p2*180/Math.PI)>85.05112878)return null;
 let l2=l+Math.atan2(Math.sin(h)*Math.sin(d)*Math.cos(p),Math.cos(d)-Math.sin(p)*Math.sin(p2));
 let [x,y]=world(wrap(l2*180/Math.PI+180,360)-180,p2*180/Math.PI);
 return [wx+wrap(x-wx+.5,1)-.5,y];
}
let trendEnabled=true;
const TREND_SECONDS=[30,60,90];
function trendPoints(c){
 if(!trendEnabled||!mapAllowed()||!Number.isFinite(speed)||speed<=4)return [];
 if(live&&(!liveFresh()||telemetry?.ground===1||telemetry?.ground===true))return [];
 if(!live&&!moving)return [];
 let course=live?track:heading;
 if(!Number.isFinite(course))return [];
 let result=[];
 for(let seconds of TREND_SECONDS){
  let nm=speed*seconds/3600,pt=projectedWorld(c.wx,c.wy,course,nm);
  if(!pt)break;
  let [x,y]=screen(c,...pt);result.push({seconds,nm,x,y});
 }
 return result;
}
function plotContains(x,y,pad=0){
 if(Math.hypot(x-CX,y-CY)>R-pad)return false;
 if(displayMode!=='ARC')return true;
 let t=Math.tan(55*Math.PI/180),dy=CY-y;
 return dy*t-Math.abs(x-CX)>=pad*Math.sqrt(1+t*t);
}
function drawTrend(c,occupied){
 let points=trendPoints(c);
 if(!points.length)return;
 let color=mode==='day'?'#005a71':'#7ce7f3',halo=mode==='day'?'#e8f2dd':'#08151c';
 let first=points[0],dx=first.x-CX,dy=first.y-CY,spacing=Math.hypot(dx,dy);
 if(spacing<2)return;
 let ux=dx/spacing,uy=dy/spacing,nx=-uy,ny=ux;
 ctx.save();ctx.lineCap='round';ctx.lineJoin='round';ctx.beginPath();
 ctx.moveTo(CX,CY);for(let pt of points)ctx.lineTo(pt.x,pt.y);
 ctx.strokeStyle=halo;ctx.lineWidth=8;ctx.stroke();ctx.strokeStyle=color;ctx.lineWidth=4;ctx.stroke();
 
 for(let [i,pt] of points.entries()){
  if(!plotContains(pt.x,pt.y,7))continue;
  let tick=spacing>=12?9:3;
  ctx.beginPath();ctx.moveTo(pt.x-nx*tick,pt.y-ny*tick);ctx.lineTo(pt.x+nx*tick,pt.y+ny*tick);
  ctx.strokeStyle=halo;ctx.lineWidth=7;ctx.stroke();ctx.strokeStyle=color;ctx.lineWidth=4;ctx.stroke();
  // Do not enlarge time distances artificially; suppress labels that cannot fit.
  if(spacing<15)continue;
  let q=typeMeasure('trend.time',String(pt.seconds)+'s'),placed=false;
  for(let sign of [i%2===0?1:-1,i%2===0?-1:1]){
   let lx=pt.x+sign*nx*24-q.m.advance/2,ly=pt.y+sign*ny*24,b=typeBox(q,lx,ly,4);
   if(!typeFits(b,occupied))continue;
   typePaint(q,lx,ly,color,halo);occupied.push(b);placed=true;break;
  }
  if(!placed)typeSkipped++;
 }
 ctx.restore();
}
$('trend').onclick=()=>{trendEnabled=!trendEnabled;$('trend').classList.toggle('active',trendEnabled);$('trend').setAttribute('aria-pressed',String(trendEnabled));dirty=true};
function xnavGroup(kind){return ['airport','heliport','seaplane'].includes(kind)?'airport':['ILS','LOC'].includes(kind)?'ils':'radio'}
function xnavSelected(kind){let g=xnavGroup(kind);return g==='airport'?xnavAirports:g==='ils'?xnavILS:xnavRadio}
function xnavEnabled(){return mapAllowed()&&(xnavAirports||xnavRadio||xnavILS)&&xnavMeta?.state==='ready'}
function xnavKey(c,row){return c.z+'/'+wrap(row.x,c.n)+'/'+row.y}
function updateXnavStatus(){
 let m=xnavMeta,co=m?.counts||{},radio=['VOR','VOR/DME','VORTAC','TACAN','NDB','DME'].reduce((s,k)=>s+(co[k]||0),0);
 let msg=!m?'Discovering local navdata…':m.state==='loading'||m.state==='waiting'?'Indexing X-Plane scenery / navdata locally…':m.state==='unavailable'?'No usable local data · check X-Plane path':m.state==='error'?'Navigation index error · '+m.error:!(xnavAirports||xnavRadio||xnavILS)?'All layers off':(co.airport||0)+' airports · '+radio+' radio aids · '+((co.ILS||0)+(co.LOC||0))+' ILS/LOC';
 if(m?.state==='ready'&&m.warnings?.length)msg+=' · '+m.warnings.length+' source warning(s)';
 if(xnavError)msg+=' · '+xnavError;
 if(xnavILS&&range>20)msg+=' · ILS shown at 20 NM or less';
 $('xnavStatus').textContent=msg;
 for(let [id,state,available] of [['xnavAirports',xnavAirports,m?.airport_available],['xnavRadio',xnavRadio,m?.radio_available],['xnavILS',xnavILS,m?.radio_available]]){
  $(id).classList.toggle('active',state&&available!==false);$(id).setAttribute('aria-pressed',String(state&&available!==false));$(id).disabled=available===false
 }
}
function pollXnavMeta(){
 if(xnavMetaBusy||!xnavMeta||!['waiting','loading'].includes(xnavMeta.state))return;
 xnavMetaBusy=true;
 fetch('/xnav/meta').then(r=>{if(!r.ok)throw Error('Navigation metadata '+r.status);return r.json()}).then(m=>{xnavMeta=m;xnavError='';updateXnavStatus();queueXnav(camera());dirty=true}).catch(e=>{xnavError=e.message;updateXnavStatus()}).finally(()=>xnavMetaBusy=false);
}
function selectXnav(which){
 if(which==='airport')xnavAirports=!xnavAirports;
 else if(which==='radio')xnavRadio=!xnavRadio;
 else xnavILS=!xnavILS;
 queueXnav(camera());dirty=true;updateXnavStatus();
}
$('xnavAirports').onclick=()=>selectXnav('airport');$('xnavRadio').onclick=()=>selectXnav('radio');$('xnavILS').onclick=()=>selectXnav('ils');
function queueXnav(c){
 xnavQueue.clear();
 if(!ready||!xnavEnabled()){xnavCandidates=[];return}
 let rows=candidates(c,1);
 for(let row of rows){
  let key=xnavKey(c,row),data=xnavCache.get(key);
  if(data){touch(xnavCache,key,data);continue}
  if(!xnavPending.has(key)&&(xnavFailures.get(key)||0)<=performance.now())xnavQueue.set(key,true);
 }
 // Refresh candidate lists at five-hundred-millisecond intervals, not each paint.
 rebuildXnav(c,rows);pumpXnav();
}
function pumpXnav(){
 if(!xnavEnabled()){xnavQueue.clear();return}
 while(xnavPending.size<1&&pending.size+aipPending.size+xnavPending.size<3&&xnavQueue.size){
  let key=xnavQueue.keys().next().value;xnavQueue.delete(key);
  if(xnavCache.has(key)||xnavPending.has(key))continue;
  let t0=performance.now(),rid=record?.id;xnavPending.set(key,t0);xnavFetch++;
  if(record)record.xnav_requests.push({key,elapsed_ms:t0-record.start});
  fetch('/xnav/tile/'+key).then(async r=>{if(!r.ok)throw Error((await r.text()).slice(0,180));return r.json()}).then(d=>{
   touch(xnavCache,key,d);trim(xnavCache,XNAV_CACHE_MAX);xnavComplete++;xnavError='';xnavFailures.delete(key);dirty=true;
   if(record)record.xnav_events.push({key,status:'ok',elapsed_ms:performance.now()-record.start,fetch_ms:performance.now()-t0,build_ms:d.build_ms,started_during_record:rid===record.id})
  }).catch(e=>{
   xnavError=e.message;xnavFailures.set(key,performance.now()+10000);trim(xnavFailures,200);updateXnavStatus();
   if(record)record.xnav_events.push({key,status:'error',elapsed_ms:performance.now()-record.start,error:e.message})
  }).finally(()=>{xnavPending.delete(key);pumpXnav()})
 }
}
function rebuildXnav(c,rows){
 let points=[],half=R/c.scale;
 for(let row of rows){
  let d=xnavCache.get(xnavKey(c,row));if(!d)continue;
  for(let p of d.points){
   if(!xnavSelected(p[2]))continue;
   if(['ILS','LOC'].includes(p[2])&&range>20)continue;
   if(['heliport','seaplane'].includes(p[2])&&range>20)continue;
   let wx=(row.x+p[0]/T)/c.n,wy=(row.y+p[1]/T)/c.n,dist=Math.hypot(wx-c.wx,wy-c.wy);
   if(dist>half*1.25)continue;
   const loc=['ILS','LOC'].includes(p[2])&&Number.isFinite(p[7]);
   // Standard-length stylised approach axis extends from antenna on reciprocal.
   let end=loc?projectedWorld(wx,wy,wrap(p[7]+180,360),5):null;
   points.push({wx,wy,p,dist,end});
  }
 }
 // Only process a bounded set of candidates; prioritize nearest, and significant airports/VORs.
 points.sort((a,b)=>(Number(xnavGroup(b.p[2])==='ils')-Number(xnavGroup(a.p[2])==='ils'))||((a.dist/half)-.14*a.p[8])-((b.dist/half)-.14*b.p[8]));
 xnavCandidates=points.slice(0,800);
}
function overlapLabel(a,b){return a[0]<b[2]&&a[2]>b[0]&&a[1]<b[3]&&a[3]>b[1]}
function drawXnavIcon(x,y,p,c,color){
 let kind=p[2],r=15;
 ctx.lineWidth=4;ctx.strokeStyle=color;ctx.fillStyle=color;
 ctx.beginPath();
 if(kind==='airport'||kind==='heliport'||kind==='seaplane'){
  ctx.arc(x,y,r,0,Math.PI*2);ctx.stroke();
  if(kind==='airport'&&p[7]!==null){
   let a=p[7]*Math.PI/180-c.rotation;ctx.beginPath();ctx.moveTo(x-Math.sin(a)*12,y+Math.cos(a)*12);ctx.lineTo(x+Math.sin(a)*12,y-Math.cos(a)*12);ctx.stroke();
  }else if(kind==='heliport'){
   ctx.beginPath();ctx.moveTo(x-6,y-8);ctx.lineTo(x-6,y+8);ctx.moveTo(x+6,y-8);ctx.lineTo(x+6,y+8);ctx.moveTo(x-6,y);ctx.lineTo(x+6,y);ctx.stroke();
  }else if(kind==='seaplane'){
   ctx.beginPath();ctx.moveTo(x-9,y+4);ctx.lineTo(x+9,y+4);ctx.moveTo(x-7,y-4);ctx.lineTo(x+7,y-4);ctx.stroke();
  }
 }else if(kind==='NDB'){
  for(let i=0;i<10;i++){let a=i*Math.PI/5;ctx.moveTo(x+13*Math.cos(a)+2,y+13*Math.sin(a));ctx.arc(x+13*Math.cos(a),y+13*Math.sin(a),2,0,Math.PI*2)}ctx.fill();
 }else if(kind==='DME'){
  ctx.rect(x-12,y-12,24,24);ctx.stroke();
 }else if(kind==='ILS'||kind==='LOC'){
  // Antenna position remains a diamond. Directional axis is drawn separately.
  ctx.moveTo(x,y-14);ctx.lineTo(x+12,y);ctx.lineTo(x,y+14);ctx.lineTo(x-12,y);ctx.closePath();ctx.stroke();
 }else{
  for(let i=0;i<6;i++){let a=Math.PI/3*i;let sx=x+r*Math.cos(a),sy=y+r*Math.sin(a);if(!i)ctx.moveTo(sx,sy);else ctx.lineTo(sx,sy)}ctx.closePath();ctx.stroke();
  if(kind==='VOR/DME'){ctx.beginPath();ctx.rect(x-6,y-6,12,12);ctx.stroke()}else if(kind==='VORTAC'||kind==='TACAN'){ctx.beginPath();ctx.moveTo(x,y-8);ctx.lineTo(x+7,y+5);ctx.lineTo(x-7,y+5);ctx.closePath();ctx.stroke()}
 }
}
function labelInside(b){
 return [b[0],b[2]].every(x=>[b[1],b[3]].every(y=>plotContains(x,y,5)));
}
function xnavLabelRuns(p){
 const g=xnavGroup(p[2]),id=p[3];
 if(g==='airport'){
  let name=p[4]&&p[4].toUpperCase()!==id.toUpperCase()?p[4]:'';
  const primary=[['apt.ident',id]];
  return range<=10&&name?[[...primary,['apt.name',' · '+name.slice(0,27)]],primary]:[primary];
 }
 const run=(primary,secondary='')=>[['nav.pri',primary],...(secondary?[['nav.sec',secondary]]:[])];
 if(g==='ils'){
  let runway=p[10]?' RWY '+p[10]:'',term=p[9]&&p[9]!=='ENRT'?p[9]:'';
  let course=Number.isFinite(p[11])?' '+String(p[11]).padStart(3,'0')+'°M':'';
  let primary=p[2]+' '+id,secondary=(term?' '+term:'')+runway,frequency=p[5]?' '+p[5]:'';
  return [run(primary,secondary+frequency+(range<=10?course:'')),run(primary,secondary+frequency),run(primary,frequency),run(id)];
 }
 let name=p[2]+' '+id,frequency=p[5]?' '+p[5]:'';
 return range<=20?[run(name,frequency),run(id,frequency),run(id)]:range<=80?[run(id,frequency),run(id)]:[run(id)];
}
function xnavLabelOptions(p){return xnavLabelRuns(p).map(r=>r.map(q=>q[1]).join(''))}
function drawLocalizerAxis(c,sx,sy,end,color){
 if(!end)return;
 let [ex,ey]=screen(c,...end),dx=ex-sx,dy=ey-sy,n=Math.hypot(dx,dy);
 if(n<2)return;
 let ux=dx/n,uy=dy/n,nx=-uy,ny=ux,w=Math.min(27,n*.12);
 ctx.save();ctx.lineJoin='round';ctx.lineCap='round';
 // Narrow open feather with a centerline. Shape and length are symbolic only.
 ctx.beginPath();ctx.moveTo(ex+nx*w,ey+ny*w);ctx.lineTo(sx,sy);ctx.lineTo(ex-nx*w,ey-ny*w);
 ctx.moveTo(ex,ey);ctx.lineTo(sx,sy);
 ctx.strokeStyle=mode==='day'?'#e1ead7':'#091921';ctx.lineWidth=7;ctx.stroke();
 ctx.strokeStyle=color;ctx.lineWidth=3.5;ctx.stroke();ctx.restore();
}
function drawXnav(c,rows,protectedBoxes=[]){
 let occupied=protectedBoxes.slice(),symbols=[],counts={airports:0,radio:0,ils:0,ils_directional:0,labels:0,missing:0,limited:0};
 xnavLastDraw=counts;
 if(!xnavEnabled())return occupied;
 for(let row of rows){let d=xnavCache.get(xnavKey(c,row));if(!d)counts.missing++;else counts.limited+=d.limited||0}
 // First reserve real symbol locations. No text can hide an ILS or other symbol.
 for(let item of xnavCandidates){
  let {wx,wy,p,end}=item,kind=p[2],group=xnavGroup(kind);
  if(!xnavSelected(kind)||(group==='ils'&&range>20)||(range>=80&&['NDB','DME','heliport','seaplane'].includes(kind))||(group==='airport'&&range>=40&&p[6]<1000))continue;
  let [sx,sy]=screen(c,wx,wy);
  if(!plotContains(sx,sy,22))continue;
  if(declutter==='MIN'&&group==='airport'&&range>10&&p[6]<1500)continue;
  if(declutter==='MIN'&&group==='radio'&&range>20&&['NDB','DME'].includes(kind))continue;
  let pointBox=[sx-19,sy-19,sx+19,sy+19];
  // Allow a localizer and airport at the same location, but thin dense same-layer points.
  if(symbols.some(a=>a.group===group&&overlapLabel(a.box,pointBox)))continue;
  let color=group==='airport'?(p[10]===true?(mode==='day'?'#953B87':'#f2a8e0'):(mode==='day'?'#194B83':'#8dd9ff')):group==='ils'?(mode==='day'?'#9B5517':'#ffbf76'):(mode==='day'?'#603583':'#d7a6ff');
  symbols.push({sx,sy,p,end,group,box:pointBox,color});occupied.push(pointBox);
  if(group==='airport')counts.airports++;else if(group==='radio')counts.radio++;else counts.ils++;
  if(symbols.length>=(declutter==='FULL'?110:declutter==='MIN'?25:range<=20?60:range<=40?45:30))break;
 }
 // Course axes behind all icons; close-range direction cannot be obscured by an earlier label.
 for(let a of symbols)if(a.group==='ils'&&a.end){drawLocalizerAxis(c,a.sx,a.sy,a.end,a.color);counts.ils_directional++}
 for(let a of symbols)drawXnavIcon(a.sx,a.sy,a.p,c,a.color);
 // Priority: localizers, airport, then radio. Alternate placements and compact fallback.
 symbols.sort((a,b)=>(a.group==='ils'?0:a.group==='airport'?1:2)-(b.group==='ils'?0:b.group==='airport'?1:2));
 
 for(let a of symbols){
  if(counts.labels>=labelBudget('nav'))break;
  let {sx,sy,p,color}=a,placed=false;
  let tried=new Set();
  for(let runs of xnavLabelRuns(p)){
   let key=runs.map(q=>q[1]).join('');if(tried.has(key))continue;tried.add(key);
   let q=typeRuns(runs),w=q.advance;
   for(let [lx,ly] of [[sx+23,sy],[sx-w-23,sy],[sx-w/2,sy-35],[sx-w/2,sy+35]]){
    let b=typeRunBox(q,lx,ly);
    if(!typeFits(b,occupied))continue;
    typeRunPaint(q,lx,ly,color,mode==='day'?'#e1ead7':'#091921');occupied.push(b);counts.labels++;placed=true;break;
   }
   if(placed)break;
  }
  if(!placed)typeSkipped++;
 }
 return occupied;
}
function xnavVisible(){return {...xnavLastDraw,buffered:xnavCache.size,requests:xnavFetch,completions:xnavComplete,pending:xnavPending.size,state:xnavMeta?.state||'waiting',airport_enabled:xnavAirports,radio_enabled:xnavRadio,ils_enabled:xnavILS,error:xnavError||null}}

// Independent traffic and potential convection layers: no navigation / WX raster writes.
let tfcOn=false,tfcNext=0,tfcBusy=false,tfcGeneration=0,tfcData=null,tfcReceipt=0,convOn=false,convNext=0;
const tfcAllowed=()=>tfcOn&&live&&liveFresh()&&mapAllowed();
$('traffic').onclick=()=>{tfcOn=!tfcOn;tfcGeneration++;tfcNext=0;tfcData=null;$('traffic').classList.toggle('active',tfcOn);$('traffic').setAttribute('aria-pressed',String(tfcOn));$('trafficStatus').textContent=tfcOn?'Acquiring traffic':'TFC off';dirty=true};
let sigmetData=null,sigmetReceipt=0,sigmetBusy=false,sigmetNext=0,sigmetGeneration=0,sigmetVisible=0,sigmetDetails=[];
const sigmetAllowed=()=>convOn&&dataSources?.external_allowed===true&&live&&mapAllowed();
function sigmetState(now=performance.now()){
 if(!dataSources?.external_allowed)return 'EXCLUDED';
 if(!convOn)return 'OFF';
 if(!live||!mapAllowed()||!liveFresh())return 'NO MAP / LINK';
 if(!sigmetData)return 'ACQUIRING';
 if(sigmetData.state==='unavailable'||sigmetData.state==='excluded')return 'UNAVAIL';
 if(!Number.isFinite(sigmetData.age_s)||sigmetData.age_s+(now-sigmetReceipt)/1000>150)return 'STALE';
 return sigmetData.state==='partial'?'PARTIAL':'CURRENT';
}
function sigmetFeatures(now=performance.now()){
 if(!['CURRENT','PARTIAL'].includes(sigmetState(now)))return [];
 const clock=sigmetData.checked+sigmetData.age_s+Math.max(0,now-sigmetReceipt)/1000;
 return (sigmetData.features||[]).filter(f=>Number.isFinite(f.start)&&Number.isFinite(f.end)&&f.start<=clock&&clock<f.end);
}
$('conv').onclick=()=>{
 if(!dataSources?.external_allowed||!live)return;
 convOn=!convOn;sigmetGeneration++;sigmetNext=0;sigmetData=null;sigmetVisible=0;sigmetDetails=[];convState();dirty=true;
};
function convState(){
 const active=convOn&&dataSources?.external_allowed===true&&live;
 $('conv').disabled=!dataSources?.external_allowed||!live;$('conv').classList.toggle('active',active);$('conv').setAttribute('aria-pressed',String(active));
 const state=sigmetState(),valid=['CURRENT','PARTIAL'].includes(state);
 $('convStatus').textContent='SIGMET '+state+(valid?' · '+sigmetVisible+' near map · '+sigmetFeatures().length+' global':'')+' · REAL WX';
 $('convDetails').textContent=valid?sigmetDetails.slice(0,8).join(' | '):'';
}
function sigmetPoll(now){
 if(!sigmetAllowed()||!liveFresh()||sigmetBusy||now<sigmetNext)return;
 const gen=sigmetGeneration;sigmetBusy=true;sigmetNext=now+60000;
 fetch('/sigmet',{signal:AbortSignal.timeout(20000)}).then(r=>{if(!r.ok)throw Error('SIGMET HTTP '+r.status);return r.json()}).then(d=>{
  if(gen!==sigmetGeneration||!convOn)return;
  if(!['current','partial','unavailable'].includes(d.state)||!Array.isArray(d.features)||!Number.isFinite(d.checked)||!Number.isFinite(d.age_s))throw Error('Invalid SIGMET response');
  sigmetData=d;sigmetReceipt=performance.now();dirty=true;convState();
 }).catch(()=>{if(gen===sigmetGeneration){sigmetData={state:'unavailable',features:[]};sigmetReceipt=performance.now();dirty=true;convState()}}).finally(()=>sigmetBusy=false);
}
function trafficPoll(now){
 if(!tfcAllowed()){if(tfcOn)$('trafficStatus').textContent='No live map/telemetry';tfcData=null;return}
 if(tfcBusy||now<tfcNext)return;
 let gen=tfcGeneration;tfcNext=now+500;tfcBusy=true;
 fetch('/traffic',{signal:AbortSignal.timeout(4000)}).then(r=>{if(!r.ok)throw Error('Traffic HTTP '+r.status);return r.json()}).then(d=>{
  if(gen!==tfcGeneration||!tfcAllowed())return;
  tfcData=d;tfcReceipt=performance.now();
  $('trafficStatus').textContent=d.error?'Unavailable: '+d.error:d.age===null?'Awaiting simulator TCAS':'Live TCAS · '+d.targets.length+' detected / '+trafficTargets(tfcReceipt).length+' within 5 NM · raw IDs '+(d.diagnostics?.raw_nonzero_ids??'—')+' · modes '+(d.diagnostics?.modes||[]).join(',')+' · altitude '+d.targets.filter(t=>Number.isFinite(t.alt_ft)).length+'/'+d.targets.length+' · VS '+d.targets.filter(t=>Number.isFinite(t.vs_fpm)).length;
 }).catch(()=>{if(gen===tfcGeneration){tfcData=null;$('trafficStatus').textContent='Traffic connection unavailable'}}).finally(()=>{tfcBusy=false;dirty=true});
}
function distanceNM(a,b,x,y){
 let rad=Math.PI/180,dy=(y-b)*rad,dx=(x-a)*rad;
 let q=Math.sin(dy/2)**2+Math.cos(b*rad)*Math.cos(y*rad)*Math.sin(dx/2)**2;
 return 3440.065*2*Math.asin(Math.sqrt(Math.min(1,Math.max(0,q))));
}
function trafficTargets(now=performance.now()){
 if(!tfcAllowed()||!tfcData||!tfcData.enabled||!Number.isFinite(tfcData.age)||tfcData.age+(now-tfcReceipt)/1000>=2.5||!Array.isArray(tfcData.targets))return [];
 return tfcData.targets.filter(t=>Number.isFinite(t.lat)&&Number.isFinite(t.lon)&&distanceNM(lon,lat,t.lon,t.lat)<=5)
 .sort((a,b)=>distanceNM(lon,lat,a.lon,a.lat)-distanceNM(lon,lat,b.lon,b.lat));
}
function hazardScreen(c,x,y){let [wx,wy]=world(x,y);return screen(c,wx+Math.round(c.wx-wx),wy)}
function hazardLabel(x,y,msg,color,occupied,mandatory=false){
 let q=typeMeasure(mandatory?'trf.note':'wx.note',msg),w=q.m.advance;
 let options=[[x+34,y-35],[x+34,y+35],[x-w-34,y-35],[x-w-34,y+35],[x-w/2,y-58],[x-w/2,y+58],[x+42,y],[x-w-42,y]];
 if(mandatory){typeMandatory.push(msg);
  // Preserve existing placements first; bounded concentric search for a safe alternate.
  for(let r=76;r<=180;r+=26)for(let i=0;i<12;i++){let a=i*Math.PI/6;options.push([x+Math.cos(a)*r-w/2,y+Math.sin(a)*r])}
 }
 for(let [xx,yy] of options){let b=typeBox(q,xx,yy,4);if(!typeFits(b,occupied))continue;
  occupied.push(b);typePaint(q,xx,yy,color,'#101a21');return;
 }
 if(mandatory)typeFault('Traffic annotation cannot fit: '+msg);else typeSkipped++;
}
function drawHazards(c,occupied){
 if(!mapAllowed())return;
 const annotations=[];
 for(let t of trafficTargets()){
  let [x,y]=hazardScreen(c,t.lon,t.lat);if(!plotContains(x,y,18))continue;
  let color=mode==='night'?'#a8e9ff':'#e8f8ff',r=25;
  ctx.beginPath();ctx.moveTo(x,y-r);ctx.lineTo(x+r,y);ctx.lineTo(x,y+r);ctx.lineTo(x-r,y);ctx.closePath();
  ctx.strokeStyle='#10232f';ctx.lineWidth=12;ctx.stroke();ctx.strokeStyle=color;ctx.lineWidth=6;ctx.stroke();
  occupied.push([x-32,y-32,x+32,y+32]);
  let alt=Number.isFinite(t.alt_ft)?(t.alt_ft<0?'-':'+')+String(Math.round(Math.abs(t.alt_ft)/100)).padStart(2,'0'):'ALT?';
  annotations.push([x,y,alt+(Number.isFinite(t.vs_fpm)&&Math.abs(t.vs_fpm)>=500?(t.vs_fpm>0?' ↑':' ↓'):''),color]);
 }
 for(const [x,y,msg,color] of annotations)hazardLabel(x,y,msg,color,occupied,true);
}
// NOAA polygons share the map's Mercator projection and clip; unwrap dateline rings.
function sigmetRing(c,ring,anchor=null){
 let prev=anchor===null?c.wx:anchor;
 return ring.map(([lon,lat])=>{let [x,y]=world(lon,lat);x+=Math.round(prev-x);prev=x;return [x,y]});
}
function sigmetAltitude(v){return Number.isFinite(v)?Math.round(v)+'FT':'?'}
function drawConvection(c,occupied){
 sigmetVisible=0;sigmetDetails=[];
 if(!sigmetAllowed())return;
 for(const f of sigmetFeatures()){
  let near=false,label=null;
  for(const poly of f.polygons){
   const outer=sigmetRing(c,poly[0]),anchor=outer.reduce((a,p)=>a+p[0],0)/outer.length;
   // Shift the entire polygon together, including holes.
   const shift=Math.round(c.wx-anchor);
   const rings=[outer,...poly.slice(1).map(r=>sigmetRing(c,r,anchor))].map(r=>r.map(([x,y])=>screen(c,x+shift,y)));
   const points=rings[0];let minX=Infinity,minY=Infinity,maxX=-Infinity,maxY=-Infinity;
   for(const [x,y] of points){minX=Math.min(minX,x);minY=Math.min(minY,y);maxX=Math.max(maxX,x);maxY=Math.max(maxY,y)}
   if(maxX<CX-R||minX>CX+R||maxY<CY-R||minY>CY+R)continue;
   near=true;
   ctx.save();ctx.beginPath();for(const r of rings){ctx.moveTo(...r[0]);for(let i=1;i<r.length;i++)ctx.lineTo(...r[i]);ctx.closePath()}
   ctx.fillStyle='rgba(255,184,55,.10)';ctx.fill('evenodd');ctx.strokeStyle='#13202a';ctx.lineWidth=9;ctx.setLineDash([22,12]);ctx.stroke();
   ctx.strokeStyle='#ffd17a';ctx.lineWidth=4;ctx.stroke();ctx.restore();
   if(!label){const cx=(minX+maxX)/2,cy=(minY+maxY)/2;label=plotContains(cx,cy,60)?[cx,cy]:points.find(([x,y])=>plotContains(x,y,60))||null;}
  }
  if(near){
   sigmetVisible++;
   const msg=(f.qualifier?f.qualifier+' ':'')+(f.hazard==='CONV'?'TS':f.hazard)+' '+(f.kind||'');
   const band=sigmetAltitude(f.base)+'–'+sigmetAltitude(f.top);
   const validity=new Date(f.start*1000).toISOString().slice(11,16)+'–'+new Date(f.end*1000).toISOString().slice(11,16)+'Z';
   sigmetDetails.push(f.fir+' '+f.series+' '+msg+' '+band+' valid '+validity+(f.direction&&f.direction!=='-'?' MOV '+f.direction+' '+(f.speed||'?')+'KT':''));
   if(label)hazardLabel(label[0],label[1],msg.trim()+' '+band,'#ffd17a',occupied);
  }
 }
}

const WX_INTERVAL_MS=30000,WX_FRAME_TTL_MS=120000,WX_SAMPLE_TTL_S=85,WX_RASTER_SIZE=512;
let wxOpacity=0.85; $('wxOpacity').oninput=()=>{wxOpacity=Number($('wxOpacity').value)/100;dirty=true};
let wxAnchor=null,wxStage=0,wxAttempts=0,wxLocalBest=null,wxCacheLoaded=false;
const WX_CACHE_KEY='universal.ga.ehsi.weather.v076-native-provisional';
function wxLoadCache(){
 if(wxCacheLoaded)return;wxCacheLoaded=true;
 try{
  let d=JSON.parse(localStorage.getItem(WX_CACHE_KEY)||'null'),generation=wxGeneration;
  if(!d||!Number.isFinite(d.saved)||Date.now()-d.saved>86400000||Date.now()<d.saved||![d.cx,d.cy,d.span,d.coverage,d.sampleAge].every(Number.isFinite)||d.span<=0||typeof d.png!=='string'||typeof d.mask!=='string')return;
  const load=src=>new Promise((res,rej)=>{let im=new Image();im.onload=()=>res(im);im.onerror=rej;im.src=src});
  Promise.all([load(d.png),load(d.mask)]).then(([im,mi])=>{
   if(generation!==wxGeneration||!wxOn||wxRaster)return;
   let [cx,cy]=world(lon,lat);if(Math.abs(wrap(cx-d.cx+.5,1)-.5)>d.span||Math.abs(cy-d.cy)>d.span)return;
   let cn=document.createElement('canvas'),mask=document.createElement('canvas');
   for(let [canvas,img] of [[cn,im],[mask,mi]]){canvas.width=canvas.height=WX_RASTER_SIZE;canvas.getContext('2d').drawImage(img,0,0,canvas.width,canvas.height)}
   let now=performance.now();wxRaster={cn,mask,cx:d.cx,cy:d.cy,span:d.span,coverage:d.coverage,receipt:now,expiry:now+WX_FRAME_TTL_MS-Math.max(WX_FRAME_TTL_MS+1,Date.now()-d.saved+d.sampleAge*1000),cached:true};wxStatus('cached · stale');
  }).catch(()=>{});
 }catch(e){}
}
function wxSaveCache(r,age){try{localStorage.setItem(WX_CACHE_KEY,JSON.stringify({cx:r.cx,cy:r.cy,span:r.span,coverage:r.coverage,saved:Date.now(),sampleAge:age,png:r.cn.toDataURL('image/png'),mask:r.mask.toDataURL('image/png')}))}catch(e){}}
let wxOn=false,wxBusy=false,wxNext=0,wxRaster=null,wxInfo={state:'off'},wxGeneration=0,wxJob=null,wxLastStatus=0;
let wxCounters={requests:0,accepted:0,rejected:0,errors:0};
let wxSource='native',operaRaster=null,operaBusy=false,operaNext=0,operaGeneration=0,operaError='',operaInfo={};
function operaSelected(){return wxSource==='opera'}
function operaReset(){operaGeneration++;operaRaster=null;operaNext=0;operaError='';operaInfo={}}
function operaAge(now){return operaRaster?operaRaster.age+Math.max(0,now-operaRaster.receipt)/1000:null}
function operaStale(now){return !!operaRaster&&(operaRaster.stale||operaAge(now)>900||!liveFresh())}
function operaStatus(now){
 const age=operaAge(now), state=!wxOn?'OFF':!wxAllowed()?'UNAVAILABLE':range>320?'RANGE 5–320 NM':operaStale(now)?'STALE':operaError?'UNAVAILABLE':operaRaster?'REAL WX':'ACQUIRING';
 $('wxStatus').textContent='OPERA '+state+(age===null?'':' · obs '+Math.floor(age/60)+'m · '+Math.round(operaRaster.coverage*100)+'% observed')+(operaError?' · '+operaError:'')+(operaInfo.stamp?' · '+operaInfo.stamp:'');
 wxInfo={source:'OPERA real-world maximum reflectivity',...operaInfo,state,age_s:age,stale:operaStale(now),error:operaError};dirty=true;
}
function operaPoll(now){
 if(now-wxLastStatus>=1000){wxLastStatus=now;operaStatus(now)}
 if(!wxAllowed()||range>320||operaBusy||now<operaNext)return;
 const c=camera(),span=range/(21600*Math.max(.15,Math.cos(lat*Math.PI/180)))*1.35;
 if(operaRaster&&!operaError&&Math.abs(operaRaster.span-span)<span*.01&&Math.abs(c.wy-operaRaster.cy)<span*.08&&Math.abs(wrap(c.wx-operaRaster.cx+.5,1)-.5)<span*.08&&now-operaRaster.receipt<30000)return;
 const gen=operaGeneration;
 operaBusy=true;operaNext=now+2000;
 const decodeImage=b64=>new Promise((resolve,reject)=>{const img=new Image();img.onload=()=>resolve(img);img.onerror=reject;img.src='data:image/png;base64,'+b64});
 fetch('/opera/'+c.wx+'/'+c.wy+'/'+span).then(r=>r.json()).then(async d=>{
  if(gen!==operaGeneration||!operaSelected()||!wxOn)return;
  if(d.error)throw Error(d.error);
  const [cn,mask]=await Promise.all([decodeImage(d.png),decodeImage(d.mask)]);
  if(gen!==operaGeneration||!operaSelected()||!wxOn)return;
  operaRaster={cn,mask,cx:d.cx,cy:d.cy,span:d.span,coverage:d.coverage,age:d.age_s,receipt:performance.now(),stale:d.stale};
  operaInfo={stamp:d.stamp,coverage:d.coverage,provider_status:d.status};operaError='';operaStatus(performance.now());
 }).catch(e=>{if(gen===operaGeneration){operaError=String(e.message||e);if(operaRaster)operaRaster.stale=true;operaNext=performance.now()+5000;operaStatus(performance.now())}}).finally(()=>{operaBusy=false});
}
const WX_SOURCE_PREF='universal.ga.ehsi.wx.source.v079';
function savedWxSource(){try{return localStorage.getItem(WX_SOURCE_PREF)==='opera'?'opera':'native'}catch(e){return 'native'}}
function wxSelect(persist=true){
 if($('wxSource').value==='opera'&&!dataSources?.external_allowed){$('wxSource').value='native'}
 wxCancel();wxRelease();operaReset();wxRaster=null;wxAnchor=null;wxStage=0;wxAttempts=0;wxLocalBest=null;wxCacheLoaded=false;wxNext=0;wxInfo={state:'off'};
 wxSource=$('wxSource').value;
 $('operaLegend').hidden=!operaSelected();
 for(const id of ['nativeWxLegend','nativeWxBands','nativeWxBandText'])$(id).hidden=operaSelected();$('nativeWxBands').style.display=operaSelected()?'none':'flex';
 if(persist&&dataSources?.external_allowed){try{localStorage.setItem(WX_SOURCE_PREF,wxSource)}catch(e){}}convState();
 if(operaSelected())operaStatus(performance.now());else wxStatus(wxOn?'acquiring':'off');
}
$('wxSource').onchange=()=>wxSelect(true);
function wxAllowed(){return wxOn&&live&&liveFresh()&&mapAllowed()}
function wxAge(now=performance.now()){return wxRaster?Math.max(0,(now-wxRaster.receipt)/1000):null}
function wxFrameUsable(now=performance.now()){return !!wxRaster&&now<wxRaster.expiry}
function wxDataAge(now=performance.now()){return wxRaster?Math.max(0,(now-wxRaster.expiry+WX_FRAME_TTL_MS)/1000):null}
function wxRetainedStale(now=performance.now()){return !!wxRaster&&(!wxFrameUsable(now)||!liveFresh())}
function wxStaleReason(now=performance.now()){
 if(!wxRaster)return null;
 if(wxRaster.cached)return 'cached image (always stale)';
 if(!liveFresh())return 'telemetry not fresh';
 if(!wxFrameUsable(now))return 'oldest displayed sample expired';
 return null;
}
function wxStatus(state,extra={}){
 let retained=!!wxRaster,stale=wxRetainedStale();
 wxInfo={...wxInfo,...extra,state,palette:'XP_MAP_STYLE_PROVISIONAL_V076',stale_reason:wxStaleReason(),interval_s:WX_INTERVAL_MS/1000,frame_age_s:wxAge(),oldest_displayed_sample_age_s:wxDataAge(),frame_available:retained,frame_fresh:retained&&!stale,retained_stale:stale,accepted_frames:wxCounters.accepted,rejected_frames:wxCounters.rejected,requests:wxCounters.requests,fetch_errors:wxCounters.errors};
 let age=retained?' · oldest data '+Math.round(wxDataAge())+'s':'';
 let cov=retained?' · raster coverage '+Math.round(wxRaster.coverage*100)+'%':Number.isFinite(wxInfo.candidate_coverage)?' · candidate '+Math.round(wxInfo.candidate_coverage*100)+'%':'';
 $('wxStatus').textContent=(stale?'WX STALE · retained · '+state:'WX '+state)+age+cov+' · RADR '+(wxInfo.burst_rate??'—')+' pts/frame · zone '+([10,20,40,'regional'][wxStage])+' · samples '+(wxInfo.points??'—')+' · positive '+(wxInfo.positive_samples??'—')+' · raw max '+(Number.isFinite(wxInfo.raw_max)?wxInfo.raw_max.toFixed(3):'—')+' · wet pixels '+(wxInfo.wet_pixels??'—')+' / '+(wxInfo.total_pixels??'—')+' · provisional bands'+(wxInfo.band_counts?' '+wxInfo.band_counts.join('/'):'')+' · packet age '+(Number.isFinite(wxInfo.source_age_s)?wxInfo.source_age_s.toFixed(1)+'s':'—')+(wxInfo.stale_reason?' · stale reason: '+wxInfo.stale_reason:'')+(wxInfo.last_candidate?' · last candidate: '+wxInfo.last_candidate:'');dirty=true;
}
function wxCancel(){
 wxGeneration++;
 if(wxJob){wxJob.abort.abort();if(wxJob.worker)wxJob.worker.terminate();clearTimeout(wxJob.timer);wxJob=null}
 wxBusy=false;
}
function wxRelease(){fetch('/wx/release').catch(()=>{})}
$('wx').onclick=()=>{
 if(!wxOn&&terrOn)setTerrain(false);
 wxOn=!wxOn;operaReset();wxCancel();if(!wxOn)wxRelease();wxRaster=null;wxAnchor=null;wxStage=0;wxAttempts=0;wxLocalBest=null;wxCacheLoaded=false;wxNext=0;wxInfo={state:'off'};
 $('wx').classList.toggle('active',wxOn);$('wx').setAttribute('aria-pressed',String(wxOn));
 if(operaSelected())operaStatus(performance.now());else wxStatus(wxOn?'acquiring':'off');
 convState();
};
// Reconstruct actual scanline geometry; do not collapse moving sweeps onto a global lattice.
function wxBuildRaster(job){
 const {rows,cx,cy,span,n,maxAge}=job,start=performance.now(),center=cx*360-180,centerLat=Math.atan(Math.sinh(Math.PI*(1-2*cy)))*180/Math.PI;
 const stepY=1/60,base=1/60,physical=base/Math.max(.15,Math.cos(centerLat*Math.PI/180));
 const fresh=rows.filter(r=>r.length===4&&r.every(Number.isFinite)&&r[0]>=-180&&r[0]<=180&&r[1]>=-90&&r[1]<=90&&r[2]>=0&&r[2]<=1&&r[3]>=0&&r[3]<=maxAge).map(([lo,la,p,age])=>[lo+360*Math.round((center-lo)/360),la,p,age]).sort((a,b)=>a[1]-b[1]);
 const groups=[];let group=null;
 for(const r of fresh){if(!group||r[1]-group[0][1]>.000008){group=[];groups.push(group)}group.push(r)}
 const scanlines=[],steps=[];let dupes=0,offgrid=0,points=0;
 // Shape-preserving cubic Hermite interpolation; no overshoot and no newly invented wet/dry extremes.
 const slope=(a,b)=>a*b<=0?0:2*a*b/(a+b);
 function cubic(p0,a,b,p3,t){
  const d=b-a;
  if(d===0)return a;
  const m0=Number.isFinite(p0)?slope(a-p0,d):d,m1=Number.isFinite(p3)?slope(d,p3-b):d;
  const t2=t*t,t3=t2*t;
  return Math.max(Math.min(a,b),Math.min(Math.max(a,b),(2*t3-3*t2+1)*a+(t3-2*t2+t)*m0+(-2*t3+3*t2)*b+(t3-t2)*m1));
 }
 const coherent=(a,b,step)=>a&&b&&Math.abs((b[0]-a[0])/step-1)<=.12&&Math.abs(a[3]-b[3])<=2;
 const xs=Array.from({length:n},(_,i)=>(cx-span+(i+.5)*2*span/n)*360-180);
 const ys=Array.from({length:n},(_,j)=>Math.atan(Math.sinh(Math.PI*(1-2*(cy-span+(j+.5)*2*span/n))))*180/Math.PI);
 for(const g of groups){
  g.sort((a,b)=>a[3]-b[3]);let batches=[],b=null;
  for(const r of g){if(!b||r[3]-b[0][3]>2){b=[];batches.push(b)}b.push(r)}
  for(const batch of batches){
   const age=batch[Math.floor(batch.length/2)][3],y=batch.reduce((a,r)=>a+r[1],0)/batch.length;
   batch.sort((a,b)=>a[0]-b[0]);const v=[];
   for(const r of batch){let last=v[v.length-1];if(last&&r[0]-last[0]<.00005){dupes++;if(r[3]<last[3])v[v.length-1]=r}else v.push(r)}
   if(v.length<2){offgrid+=v.length;continue}
   let gaps=[];for(let k=1;k<v.length;k++){let d=v[k][0]-v[k-1][0];if([base,physical].some(s=>Math.abs(d/s-1)<=.18))gaps.push(d)}
   if(!gaps.length){offgrid+=v.length;continue}
   gaps.sort((a,b)=>a-b);let step=gaps[Math.floor(gaps.length/2)];steps.push(step);points+=v.length;
   const val=new Float32Array(n).fill(NaN),old=new Float32Array(n);let k=0;
   for(let i=0;i<n;i++){let x=xs[i];while(k+1<v.length&&v[k+1][0]<x)k++;if(k+1>=v.length)break;let a=v[k],b=v[k+1],d=b[0]-a[0];if(x<a[0]||x>b[0]||Math.abs(d/step-1)>.12||Math.abs(a[3]-b[3])>2)continue;
    let f=(x-a[0])/d,prev=v[k-1],next=v[k+2];
    const left=coherent(prev,a,step)&&Math.abs(prev[3]-b[3])<=2,right=coherent(b,next,step)&&Math.abs(next[3]-a[3])<=2;
    val[i]=cubic(left?prev[2]:NaN,a[2],b[2],right?next[2]:NaN,f);
    old[i]=Math.max(a[3],b[3],left?prev[3]:0,right?next[3]:0)}
   scanlines.push({y,age,val,old});
  }
 }
 scanlines.sort((a,b)=>a.y-b.y);
 const pairs=[];for(let k=0;k<scanlines.length;k++){let a=scanlines[k];for(let l=k+1;l<scanlines.length;l++){let b=scanlines[l],d=b.y-a.y;if(d>stepY*1.03)break;if(d<stepY*.97||Math.abs(a.age-b.age)>2.5)continue;pairs.push({a,b,age:Math.max(a.age,b.age),d})}}
 // Adjacent lines for the vertical cubic; use only geometrically and temporally coherent support.
 const previous=new Map(),following=new Map();
 for(const q of pairs){
  let p=previous.get(q.b)||[];p.push(q.a);previous.set(q.b,p);
  let f=following.get(q.a)||[];f.push(q.b);following.set(q.a,f);
 }
 for(const q of pairs){
  const pick=list=>list.filter(v=>Math.abs(v.age-q.a.age)<=2.5&&Math.abs(v.age-q.b.age)<=2.5).sort((a,b)=>a.age-b.age)[0];
  q.prev=pick(previous.get(q.a)||[]);q.next=pick(following.get(q.b)||[]);
 }
 // Prefer the newest coherent central pair, not an average of unrelated sweeps.
 pairs.sort((a,b)=>a.age-b.age);
 let pixels=new Uint8ClampedArray(n*n*4),field=new Float32Array(n*n).fill(NaN),ageField=new Float32Array(n*n),valid=0,wet=0,maxSampleAge=0,minSampleAge=Infinity;
 for(let j=0;j<n;j++){
  const y=ys[j],eligible=pairs.filter(q=>q.a.y<=y&&y<=q.b.y);
  for(let i=0;i<n;i++){let k=(j*n+i)*4,p=NaN,bestAge=Infinity;
   for(const q of eligible){
    let a=q.a.val[i],b=q.b.val[i];if(!Number.isFinite(a)||!Number.isFinite(b))continue;
    let f=(y-q.a.y)/q.d,age=Math.max(q.a.old[i],q.b.old[i]);
    if(age<bestAge){
     bestAge=age;
     const prev=q.prev?.val[i],next=q.next?.val[i];
     const left=Number.isFinite(prev)&&Math.abs(q.prev.old[i]-age)<=2.5,right=Number.isFinite(next)&&Math.abs(q.next.old[i]-age)<=2.5;
     p=cubic(left?prev:NaN,a,b,right?next:NaN,f);
     ageField[j*n+i]=Math.max(age,left?q.prev.old[i]:0,right?q.next.old[i]:0);
    }
   }
   if(!Number.isFinite(p))continue;
   field[j*n+i]=p;
   valid++;maxSampleAge=Math.max(maxSampleAge,ageField[j*n+i]);minSampleAge=Math.min(minSampleAge,bestAge);
  }
 }
 steps.sort((a,b)=>a-b);
 // A small physical-scale scalar filter, separable and bounded to observed contiguous support.
 // The input mask is immutable: no fabricated values in gaps; fully dry cells stay transparent.
 // Only nearby contemporaneous observations influence the smoothing, never pixels beyond gaps.
 const stepX=steps.length?steps[Math.floor(steps.length/2)]:physical;
 const hpx=stepX*n/(720*span),vpx=stepY/Math.max(.00000001,Math.abs(ys[0]-ys[n-1])/Math.max(1,n-1));
 const radius=px=>Math.min(24,Math.max(0,Math.round(px*.42)));
 function smooth(input,horizontal,rad){
  if(!rad)return input;
  const weights=Array.from({length:rad+1},(_,k)=>Math.exp(-.5*(k/Math.max(.5,rad*.55))**2));
  const out=new Float32Array(n*n).fill(NaN);
  for(let j=0;j<n;j++)for(let i=0;i<n;i++){
   const at=j*n+i,p=input[at];if(!Number.isFinite(p))continue;
   if(field[at]===0){out[at]=0;continue}
   let sum=p,total=1;
   for(const dir of [-1,1])for(let d=1;d<=rad;d++){
    const x=i+(horizontal?dir*d:0),y=j+(horizontal?0:dir*d);
    if(x<0||x>=n||y<0||y>=n)break;
    const k=y*n+x,v=input[k];if(!Number.isFinite(v)||Math.abs(ageField[k]-ageField[at])>2.5)break;
    sum+=weights[d]*v;total+=weights[d];
   }
   // A weak trace never gets amplified into a stronger echo by the contour filter.
   const avg=sum/total,t=Math.min(1,p/.06);
   out[at]=avg>p?p+(avg-p)*t*t*(3-2*t):avg;
  }
  return out;
 }
 const smoothed=smooth(smooth(field,true,radius(hpx)),false,radius(vpx));
 // Screenshot-inspired X-Plane map colours; provisional linear RADR ratio bins, NOT native calibrated thresholds or dBZ.
 const colors=[[188,228,237],[0,229,255],[100,149,237],[16,0,245],[0,237,0],[85,165,0],[52,124,0],[255,240,0],[255,204,0]];
 const thresholds=[.1,.2,.3,.4,.5,.6,.7,.8].map(Math.fround);
 const bandCounts=Array(colors.length).fill(0);
 const coverageMask=new Uint8ClampedArray(n*n*4);
 for(let j=0;j<n;j++)for(let i=0;i<n;i++){
  const at=j*n+i,k=at*4,p=smoothed[at];
  if(!Number.isFinite(p)){const stripe=(i+j)%16<4;coverageMask[k]=stripe?107:91;coverageMask[k+1]=stripe?119:105;coverageMask[k+2]=stripe?126:113;coverageMask[k+3]=stripe?245:210;continue}
  if(p<=0)continue;wet++;
  let band=0;while(band<thresholds.length&&p>=thresholds[band])band++;
  const col=colors[band];bandCounts[band]++;
  pixels[k]=col[0];pixels[k+1]=col[1];pixels[k+2]=col[2];pixels[k+3]=255;
 }
 return {pixels,coverageMask,n,palette:'XP_MAP_STYLE_PROVISIONAL_V076',band_counts:bandCounts,coverage:valid/(n*n),contour_model:"monotone-cubic",filter_radius_px:[radius(hpx),radius(vpx)],points,valid,wet,dupes,offgrid,raw_points:fresh.length,grid_spacing_deg:[steps.length?steps[Math.floor(steps.length/2)]:0,stepY],grid_support:[scanlines.length,pairs.length],scanlines:scanlines.length,coherent_pairs:pairs.length,oldest_sample_s:maxSampleAge,newest_sample_s:Number.isFinite(minSampleAge)?minSampleAge:null,build_ms:performance.now()-start};
}
function wxCandidateAllowed(next,old,now){
 if(!next.valid||next.coverage<.02)return false;
 if(!old)return true;
 const dx=Math.abs(((next.cx-old.cx+.5)%1+1)%1-.5);
 const comparable=Math.abs(next.span/old.span-1)<.03&&Math.hypot(dx,next.cy-old.cy)<old.span*.4;
 return !comparable||next.coverage>=old.coverage*(old.coverage<.90?1:.7);
}
function wxFinish(job){
 if(wxJob!==job)return;
 clearTimeout(job.timer);if(job.worker)job.worker.terminate();wxJob=null;wxBusy=false;
}
function wxFail(job,state,error){
 if(wxJob!==job)return;
 wxCounters.errors++;wxStatus(wxRaster?'holding · '+state:state,{error:String(error),last_candidate:state+': '+String(error)});
 wxFinish(job);
}
function wxPoll(now){
 if(operaSelected()){operaPoll(now);return}
 if(now-wxLastStatus>=1000){
  wxLastStatus=now;
  if(!wxOn){return}
  if(wxRaster&&!wxFrameUsable(now)){wxStatus(wxBusy?'refreshing':'holding')}
  else if(!wxAllowed()){wxStatus('unavailable')}
  else if(wxInfo.state==='unavailable'){wxStatus(wxRaster?'holding':'acquiring')}
  else wxStatus(wxInfo.state);
 }
 if(!wxAllowed()||wxBusy||now<wxNext)return;
 wxNext=now+(wxStage===3&&wxRaster&&wxRaster.coverage>=.90&&!wxRetainedStale()?WX_INTERVAL_MS:750);wxBusy=true;wxCounters.requests++;
 wxLoadCache();
 if(!wxAnchor||distanceNM(wxAnchor.lon,wxAnchor.lat,lon,lat)>5){wxAnchor={lat,lon};wxStage=0;wxAttempts=0;wxLocalBest=null}
 let center=wxAnchor, radius=[5,10,20,Math.max(20,Math.min(180,range*1.5))][wxStage], [cx,cy]=world(center.lon,center.lat),span=radius/21600/Math.max(.15,Math.cos(center.lat*Math.PI/180));
 wxAttempts++;let stage=wxStage; if(wxStage<3&&wxAttempts>=12){wxStage++;wxAttempts=0}else if(wxStage===3&&wxAttempts>=6&&(!wxRaster||wxRaster.coverage<.90||wxRetainedStale())){wxStage=0;wxAttempts=0}
 // Request a square with one-minute padding for the four interpolation vertices.
 let job={generation:wxGeneration,abort:new AbortController(),worker:null,timer:null,cx,cy,span,stage,radius,started:now};
 wxJob=job;
 job.timer=setTimeout(()=>{if(wxJob===job){job.abort.abort();wxFail(job,'timeout','Snapshot or worker exceeded 20 seconds')}},20000);
 wxStatus(wxRaster?'refreshing':'acquiring');
 fetch('/wx/'+center.lat+'/'+center.lon+'/'+radius,{signal:job.abort.signal}).then(r=>{if(!r.ok)throw Error('WX HTTP '+r.status);return r.json()}).then(d=>{
  if(wxJob!==job||job.generation!==wxGeneration)return;
  if(!d.enabled||d.age===null||d.age>10||!Array.isArray(d.rows)||!d.rows.length){
   wxCounters.rejected++;wxStatus(wxRaster?'holding · no fresh scan':!d.enabled?'disabled':d.age===null?'waiting':'stale',{source_age_s:d.age,points:d.rows?.length||0,last_candidate:!d.enabled?'disabled':d.age===null?'no RADR packet':d.age>10?'RADR packet too old':'empty snapshot'});
   wxFinish(job);return;
  }
  if(typeof Worker==='undefined')throw Error('Background weather worker unavailable');
  let url=URL.createObjectURL(new Blob([wxBuildRaster.toString()+';self.onmessage=e=>{try{let r=wxBuildRaster(e.data);self.postMessage(r,[r.pixels.buffer,r.coverageMask.buffer])}catch(err){self.postMessage({error:String(err)})}}'],{type:'application/javascript'}));
  try{job.worker=new Worker(url)}finally{URL.revokeObjectURL(url)}
  job.worker.onerror=e=>wxFail(job,'worker error',e.message||'worker failed');
  job.worker.onmessage=e=>{
   if(wxJob!==job||job.generation!==wxGeneration)return;
   let result=e.data;if(result.error){wxFail(job,'worker error',result.error);return}
   let t=performance.now(),candidate={...result,cx:job.cx,cy:job.cy,span:job.span};
   let rawMin=Infinity,rawMax=-Infinity,rawSum=0,positive=0;
   for(const r of d.rows){rawMin=Math.min(rawMin,r[2]);rawMax=Math.max(rawMax,r[2]);rawSum+=r[2];if(r[2]>0)positive++}
   let metrics={raw_min:rawMin,raw_max:rawMax,raw_mean:rawSum/d.rows.length,positive_samples:positive,band_counts:result.band_counts,wet_pixels:result.wet,total_pixels:result.n*result.n,points:result.points,burst_rate:d.burst_rate,burst_bins:d.burst_bins,burst_reason:d.burst_reason,source_age_s:d.age,candidate_coverage:result.coverage,contour_model:result.contour_model,filter_radius_px:result.filter_radius_px,worker_ms:result.build_ms,oldest_sample_s:result.oldest_sample_s,newest_sample_s:result.newest_sample_s,grid_spacing_deg:result.grid_spacing_deg,grid_support:result.grid_support,scanlines:result.scanlines,coherent_pairs:result.coherent_pairs,raw_points:result.raw_points,deduped:result.dupes,offgrid:result.offgrid};
   if((wxRaster&&wxRaster.expiry>t&&job.span<wxRaster.span*.9&&wxRaster.coverage>=.70)||!wxCandidateAllowed(candidate,wxRaster&&wxRaster.expiry>t?wxRaster:null,t)|| (wxRaster&&wxRaster.expiry>t&&job.span>wxRaster.span*1.1&&result.coverage<.70)){
    wxCounters.rejected++;wxStatus(wxRaster?'holding · incomplete scan':'insufficient coverage',{...metrics,last_candidate:'rejected: coverage/extent guard'});wxFinish(job);return;
   }
   try{
    let cn=document.createElement('canvas');cn.width=cn.height=result.n;
    let g=cn.getContext('2d'),im=g.createImageData(result.n,result.n);im.data.set(result.pixels);g.putImageData(im,0,0);
    const mask=document.createElement('canvas');mask.width=mask.height=result.n;const mg=mask.getContext('2d'),mi=mg.createImageData(result.n,result.n);mi.data.set(result.coverageMask);mg.putImageData(mi,0,0);
    // Only publish after the complete candidate texture is constructed.
    // Expiry is tied to the oldest included sample, not the next HTTP poll.
    const expiry=job.started+WX_FRAME_TTL_MS-(result.oldest_sample_s||0)*1000;
    if(expiry<=t){wxCounters.rejected++;wxStatus(wxRaster?'holding · stale scan':'stale',{...metrics,last_candidate:'rejected: oldest sample expired'});wxFinish(job);return}
    wxRaster={cn,mask,cx:job.cx,cy:job.cy,span:job.span,coverage:result.coverage,receipt:t,expiry};
    wxCounters.accepted++;if(job.stage===wxStage&&wxStage<3&&result.coverage>=.85){wxStage++;wxAttempts=0}wxNext=t+(wxStage===3&&job.stage===3&&result.coverage>=.90?WX_INTERVAL_MS:750);wxSaveCache(wxRaster,result.oldest_sample_s||0);wxStatus(result.coverage>=.90?'receiving':'partial scan',{...metrics,last_candidate:'accepted',error:null});wxFinish(job);
   }catch(err){wxFail(job,'texture error',err)}
  };
  job.worker.postMessage({rows:d.rows,cx:job.cx,cy:job.cy,span:job.span,n:WX_RASTER_SIZE,maxAge:WX_SAMPLE_TTL_S});
 }).catch(err=>wxFail(job,'connection error',err));
}
function drawWX(c){
 if(!wxOn||!live||!mapAllowed())return;
 let r=R;
 ctx.save();ctx.globalAlpha=1;
 // Unknown coverage is independent of precipitation opacity, including outside the retained raster.
 ctx.fillStyle='rgba(91,105,113,.82)';
 const raster=operaSelected()?(range<=320?operaRaster:null):wxRaster;
 if(!raster){ctx.fillRect(-r,-r,2*r,2*r);ctx.restore();return}
 let {cn,mask,cx,cy,span}=raster;let dx=wrap(cx-c.wx+.5,1)-.5;
 let x=(dx-span)*c.scale,y=(cy-c.wy-span)*c.scale,w=2*span*c.scale;
 let left=clamp(x,-r,r),right=clamp(x+w,-r,r),top=clamp(y,-r,r),bottom=clamp(y+w,-r,r);
 ctx.fillRect(-r,-r,2*r,top+r);ctx.fillRect(-r,bottom,2*r,r-bottom);
 if(bottom>top){ctx.fillRect(-r,top,left+r,bottom-top);ctx.fillRect(right,top,r-right,bottom-top)}
 ctx.imageSmoothingEnabled=false;ctx.drawImage(mask,x,y,w,w);ctx.globalAlpha=wxOpacity;ctx.imageSmoothingEnabled=false;if(mode==='night')ctx.filter='brightness(.68) saturate(1.15)';ctx.drawImage(cn,x,y,w,w);ctx.restore()
}
// Independent terrain proximity surface. No predictive alerts, no simulator writes.
// The raster is a north-up Mercator maximum grid; colour is relative to current MSL altitude.
let terrOn=false,terrFrame=null,terrBusy=false,terrNext=0,terrGeneration=0,terrError='',terrRequests=0,terrAccepted=0,terrFailed=0;
const TERR_RANGES=[5,10,20,40,80,160],TERR_PAD=1.20,TERR_INTERVAL=500;
function terrainAltitude(){
 if(!live){let a=Number($('terrDemoAlt').value);return $('terrDemoAlt').value!==''&&Number.isFinite(a)&&a>=-1000&&a<=50000?a:null}
 // Frozen bridge falls back to zero when elevation dataref unavailable: fail closed.
 return liveFresh()&&Number.isFinite(telemetry?.alt_ft)&&telemetry.alt_ft!==0?telemetry.alt_ft:null;
}
function terrainNeed(){return terrOn||vsdActive()}
function terrainReason(){return !mapAllowed()?'MAP / ARC REQUIRED':dataSources?.terrain_available!==true?'SOURCE UNAVAILABLE':!TERR_RANGES.includes(range)?'RANGE 5–160 NM':terrainAltitude()===null?'ALT / LINK UNAVAILABLE':null}
function terrainAllowed(){return terrainNeed()&&!terrainReason()}
function setTerrain(on){
 terrOn=on;terrGeneration++;terrFrame=null;terrNext=0;terrError='';if(!on)delete surfaces.terrain;
 $('terr').classList.toggle('active',on);$('terr').setAttribute('aria-pressed',String(on));
 $('terrStatus').textContent=on?'Waiting for terrain · datum unverified':'Off';dirty=true;
}
$('terr').onclick=()=>{if(dataSources?.terrain_available===false)return;if(!terrOn&&wxOn)$('wx').click();setTerrain(!terrOn)};
$('terrDemoAlt').oninput=()=>{terrNext=0;dirty=true};
function terrainInside(c,f,guard=1.0){
 let rad=R/c.scale;
 return f&&f.range_nm===range&&Math.abs(c.wx-f.cx)+rad*guard<=f.span&&Math.abs(c.wy-f.cy)+rad*guard<=f.span
}
function terrainDiagnostics(){return {enabled:terrOn,reason:terrainReason(),vsd:{enabled:vsdActive(),direction:$('vsdDirection').value,half_width_nm:Number($('vsdWidth').value),complete_bins:vsdCache?.bins.filter(b=>!b.unknown).length??null},alerts:false,datum:'UNVERIFIED',range_nm:range,factor:terrFrame?.factor??null,requests:terrRequests,accepted:terrAccepted,failed:terrFailed,buffer_complete_pct:terrFrame?.complete_pct??null,grid_ms:terrFrame?.elapsed_ms??null,error:terrError,cache:terrFrame?.cache??null}}
function terrainDecode(d){
 if(d.alerts!==false||d.datum!=='UNVERIFIED'||d.size!==512||!Number.isFinite(d.cx)||!Number.isFinite(d.cy)||!Number.isFinite(d.span)||d.span<=0)throw Error('Invalid terrain frame');
 let m=atob(d.maxima),u=atob(d.unknown),n=d.size*d.size;
 if(m.length!==2*n||u.length!==n)throw Error('Invalid terrain frame length');
 let v=new Int16Array(n),bad=new Uint8Array(n);
 for(let i=0;i<n;i++){v[i]=m.charCodeAt(2*i)+(m.charCodeAt(2*i+1)<<8);bad[i]=u.charCodeAt(i)}
 let cn=document.createElement('canvas');cn.width=cn.height=d.size;
 return {...d,maxima:undefined,unknown:undefined,v,bad,cn,painted:null,received:performance.now()}
}
function terrainColour(f,alt){
 if(f.painted===alt&&f.palette===mode)return;
 let g=f.cn.getContext('2d'),im=g.createImageData(f.size,f.size),p=im.data;
 for(let i=0;i<f.v.length;i++){
  let z=f.v[i],gap=alt-z*3.280839895,j=i*4,unknown=f.bad[i]!==0||z===-32768;
  // Colours are provisional visual bands, not Garmin-certified thresholds.
  if(z!==-32768&&gap<=100){p[j]=mode==='night'?190:224;p[j+1]=35;p[j+2]=40;p[j+3]=220}
  else if(z!==-32768&&gap<=1000){p[j]=mode==='night'?210:245;p[j+1]=mode==='night'?155:197;p[j+2]=25;p[j+3]=205}
  else if(unknown){p[j]=p[j+1]=p[j+2]=((i%f.size+Math.floor(i/f.size))%8<3?155:75);p[j+3]=140}
  if(unknown&&p[j+3]>200&&(i%f.size+Math.floor(i/f.size))%8<2){p[j]=190;p[j+1]=190;p[j+2]=190}
 }
 g.putImageData(im,0,0);f.painted=alt;f.palette=mode;
}
function terrainPoll(now){
 if(!terrainNeed()){vsdCache=null;return;}
 let msg=terrainReason();
 if(msg){$('terrStatus').textContent=msg+' · TEST';vsdCache=null;return}
 if(now<terrNext)return;
 terrNext=now+TERR_INTERVAL;
 let c=camera(),alt=terrainAltitude();
 if(terrFrame&&terrainInside(c,terrFrame)){if(terrOn)terrainColour(terrFrame,alt);if(vsdActive())updateVsd(c,now);dirty=true}
 if(terrFrame&&terrainInside(c,terrFrame,1.08)&&!terrError){$('terrStatus').textContent='TEST · '+(terrFrame.factor===1?'BASE':'MAX'+terrFrame.factor)+' · '+terrFrame.complete_pct.toFixed(1)+'% buffered coverage · datum unverified';return}
 if(terrBusy)return;
 terrBusy=true;terrRequests++;let gen=terrGeneration,span=R/c.scale*TERR_PAD,r=range;
 $('terrStatus').textContent='Loading terrain · TEST';
 fetch('/terrain/'+c.wx+'/'+c.wy+'/'+span+'/'+r,{signal:AbortSignal.timeout(10000)}).then(q=>{if(!q.ok)throw Error('Terrain HTTP '+q.status);return q.json()}).then(d=>{
  if(gen!==terrGeneration||!terrainNeed()||range!==r)return;
  if(d.error)throw Error(d.error);
  let f=terrainDecode(d);if(!terrainInside(camera(),f))return;
  terrFrame=f;terrError='';terrAccepted++;
  let a=terrainAltitude();if(a!==null&&terrOn)terrainColour(f,a);if(vsdActive())updateVsd(camera(),performance.now());
 }).catch(e=>{if(gen===terrGeneration){terrError=e.message;terrFrame=null;terrFailed++;$('terrStatus').textContent='Unavailable · '+terrError}}).finally(()=>{terrBusy=false;dirty=true});
}
function drawTerrain(c,now){
 if(!terrOn||!mapAllowed())return;
 // Unknown or stale inputs cannot be mistaken for clear terrain.
 if(!terrainAllowed()||!terrainInside(c,terrFrame)||terrError||terrFrame.painted===null||Math.abs(terrainAltitude()-terrFrame.painted)>100){
  ctx.fillStyle='rgba(95,100,105,.35)';ctx.fillRect(-R,-R,R*2,R*2);ctx.strokeStyle='rgba(170,175,180,.22)';ctx.lineWidth=4;ctx.beginPath();for(let i=-4*R;i<4*R;i+=45){ctx.moveTo(i,-R);ctx.lineTo(i+2*R,R)}ctx.stroke();return;
 }
 let f=terrFrame,w=2*f.span*c.scale,x=(f.cx-c.wx-f.span)*c.scale,y=(f.cy-c.wy-f.span)*c.scale;
 ctx.imageSmoothingEnabled=false;ctx.drawImage(f.cn,x,y,w,w);
}
// VSD uses the existing, north-up terrain max grid. No additional provider or network request.
let vsdCache=null,vsdAxis=null;
function vsdActive(){return displayMode==='ARC'&&$('vsdEnabled').checked}
function applyVsdLayout(){CY=displayMode==='ARC'?(vsdActive()?1070:1440):1010;R=displayMode==='ARC'?(vsdActive()?760:1040):700;vsdCache=null;vsdAxis=null}
$('vsdEnabled').onchange=()=>{applyVsdLayout();terrNext=0;changed()};
for(const id of ['vsdDirection','vsdWidth'])$(id).onchange=()=>{vsdCache=null;terrNext=0;dirty=true};
function vsdBearing(){
 if(live&&!liveFresh())return null;
 if($('vsdDirection').value==='HDG')return live?trueHeading:heading;
 return live?(speed>4&&Number.isFinite(track)?track:null):heading;
}
// Conservative bounding rectangle per projected segment, expanded by requested corridor.
// Each included grid cell contributes its maximum and unknown flag; diagonal envelopes may include extra terrain.
function vsdBins(f,c,bearing,nm,half,bins=64){
 const n=f.size,cell=2*f.span/n;
 const result=[];
 for(let i=0;i<bins;i++){
  const a=projectedWorld(c.wx,c.wy,bearing,nm*i/bins),b=projectedWorld(c.wx,c.wy,bearing,nm*(i+1)/bins);
  if(!a||!b){result.push({max:null,unknown:true});continue}
  const maxLat=Math.max(Math.abs(coordinates(...a)[1]),Math.abs(coordinates(...b)[1]));
  const pad=half/(21600*Math.max(.15,Math.cos(maxLat*Math.PI/180)));
  let x0=Math.floor((Math.min(a[0],b[0])-pad-(f.cx-f.span))/cell),x1=Math.floor((Math.max(a[0],b[0])+pad-(f.cx-f.span))/cell);
  let y0=Math.floor((Math.min(a[1],b[1])-pad-(f.cy-f.span))/cell),y1=Math.floor((Math.max(a[1],b[1])+pad-(f.cy-f.span))/cell);
  let unknown=x0<0||y0<0||x1>=n||y1>=n,max=null;
  for(let y=Math.max(0,y0);y<=Math.min(n-1,y1);y++)for(let x=Math.max(0,x0);x<=Math.min(n-1,x1);x++){
   let k=y*n+x,z=f.v[k];if(f.bad[k]||z===-32768)unknown=true;
   if(z!==-32768)max=max===null?z:Math.max(z,max);
  }
  result.push({max,unknown:unknown||max===null});
 }
 return result;
}
function updateVsd(c,now){
 const b=vsdBearing();
 if(!vsdActive()||b===null||!terrainInside(c,terrFrame)||terrainReason()||terrError){vsdCache=null;return}
 vsdCache={frame:terrFrame,wx:c.wx,wy:c.wy,bearing:b,range,half:Number($('vsdWidth').value),direction:$('vsdDirection').value,time:now,bins:vsdBins(terrFrame,c,b,range,Number($('vsdWidth').value))};
}
function vsdCurrent(c,now){
 const b=vsdBearing(),v=vsdCache;
 return v&&v.frame===terrFrame&&!terrainReason()&&!terrError&&terrainInside(c,terrFrame)&&b!==null&&v.range===range&&v.direction===$('vsdDirection').value&&v.half===Number($('vsdWidth').value)&&Math.abs(wrap(b-v.bearing+180,360)-180)<3&&Math.hypot(c.wx-v.wx,c.wy-v.wy)*21600*Math.max(.15,Math.cos(lat*Math.PI/180))<Math.max(.025,range/128)&&now-v.time<1500?v:null;
}
function vsdScale(alt,endAlt,valid,now){
 const minimum=Math.min(alt,endAlt,...valid),maximum=Math.max(0,alt,endAlt,...valid);
 const low=minimum<0?Math.floor(minimum/500)*500:0;
 const wanted=Math.max(2000,maximum+Math.max(250,maximum*.10));
 const step=[500,1000,2000,2500,5000,10000,15000,20000,25000,50000,100000].find(s=>wanted/s<=4)||100000;
 const high=Math.max(step*2,Math.ceil(wanted/step)*step);
 if(!vsdAxis||vsdAxis.low!==low||wanted>vsdAxis.high){vsdAxis={low,high,step,shrinkSince:null}}
 else if(high<vsdAxis.high){
  if(vsdAxis.shrinkSince===null)vsdAxis.shrinkSince=now;
  else if(now-vsdAxis.shrinkSince>=8000)vsdAxis={low,high,step,shrinkSince:null};
 }else vsdAxis.shrinkSince=null;
 const ticks=[vsdAxis.low];
 for(let z=0;z<=vsdAxis.high;z+=vsdAxis.step)if(z!==vsdAxis.low&&z-vsdAxis.low>=(vsdAxis.high-vsdAxis.low)*.13)ticks.push(z);
 if(ticks[ticks.length-1]!==vsdAxis.high)ticks.push(vsdAxis.high);
 return {...vsdAxis,ticks};
}
function drawVsd(c,now){
 const x=75,y=1190,w=1680,h=570,l=245,r=1705,t=1308,bot=1665;
 const v=vsdCurrent(c,now),alt=terrainAltitude(),b=vsdBearing();
 ctx.save();ctx.fillStyle=mode==='night'?'#0a151a':'#12232d';ctx.fillRect(x,y,w,h);ctx.strokeStyle='#344956';ctx.lineWidth=3;ctx.strokeRect(x,y,w,h);
 typeReserve(typeText('vsd.title','VSD · '+$('vsdDirection').value+(b===null?'':' '+String(Math.round(b)%360).padStart(3,'0')+'°T'),x+24,y+45,'#80dfea'),'VSD title');
 typeMandatory.push('VSD · DATUM UNVERIFIED');typeReserve(typeText('vsd.warning','DATUM UNVERIFIED',x+w-24,y+35,'#ffca76'),'VSD datum');
 const reason=terrainReason()||(b===null?'DIRECTION UNAVAILABLE':terrError?'TERRAIN READ ERROR':!v?'LOADING PROFILE':null);
 $('vsdStatus').textContent=reason||v.bins.filter(a=>!a.unknown).length+'/'+v.bins.length+' complete segments · grid MAX'+v.frame.factor+' · no alerts';
 if(reason||alt===null){
  typeMandatory.push(reason||'ALTITUDE UNAVAILABLE');typeText('sys.crit',reason||'ALTITUDE UNAVAILABLE',x+w/2,y+h/2,'#ffca76');ctx.restore();return;
 }
 const ft=v.bins.map(a=>a.max===null?null:a.max*3.280839895);
 const valid=ft.filter(Number.isFinite),vs=live?telemetry?.vs_fpm:0;
 // TRK and fresh in-flight telemetry only. Extrapolate for no more than 90 seconds.
 const horizon=v.direction==='TRK'&&live&&liveFresh()&&!telemetry?.ground&&speed>4&&Number.isFinite(vs)?Math.min(range,speed*90/3600):0;
 const endAlt=alt+(horizon?vs*horizon/speed*60:0);
 const {low,high,ticks}=vsdScale(alt,endAlt,valid,now);
 const py=z=>bot-(z-low)/(high-low)*(bot-t);
 ctx.save();ctx.beginPath();ctx.rect(l,t,r-l,bot-t);ctx.clip();
 const bw=(r-l)/v.bins.length;
 ctx.fillStyle=mode==='night'?'#626c58':'#89846b';
 for(let i=0;i<ft.length;){
  if(ft[i]===null){i++;continue}
  ctx.beginPath();ctx.moveTo(l+i*bw,bot);ctx.lineTo(l+i*bw,py(ft[i]));
  while(i<ft.length&&ft[i]!==null){ctx.lineTo(l+i*bw,py(ft[i]));ctx.lineTo(l+(i+1)*bw,py(ft[i]));i++}
  ctx.lineTo(l+i*bw,bot);ctx.closePath();ctx.fill();
 }
 ctx.strokeStyle='rgba(166,192,202,.22)';ctx.lineWidth=2;ctx.setLineDash([]);
 for(const z of ticks.slice(1)){let yy=py(z);ctx.beginPath();ctx.moveTo(l,yy);ctx.lineTo(r,yy);ctx.stroke()}
 if(low<0){ctx.strokeStyle='#77a7b7';ctx.beginPath();ctx.moveTo(l,py(0));ctx.lineTo(r,py(0));ctx.stroke()}
 for(let i=0;i<v.bins.length;i++){
  const a=v.bins[i],xx=l+i*bw,ww=bw;
  if(a.unknown){ctx.fillStyle='rgba(125,140,145,.24)';ctx.fillRect(xx,t,ww,bot-t);ctx.strokeStyle='#82939a';ctx.lineWidth=1;for(let yy=t;yy<bot;yy+=24){ctx.beginPath();ctx.moveTo(xx,yy);ctx.lineTo(xx+ww,yy+ww);ctx.stroke()}}
 }
 ctx.strokeStyle='#bcc9ca';ctx.lineWidth=2;ctx.setLineDash([10,8]);ctx.beginPath();ctx.moveTo(l,py(alt));ctx.lineTo(r,py(alt));ctx.stroke();
 if(horizon){ctx.strokeStyle='#6ce9f7';ctx.lineWidth=4;ctx.beginPath();ctx.moveTo(l,py(alt));ctx.lineTo(l+(r-l)*horizon/range,py(endAlt));ctx.stroke()}
 ctx.restore();
 ctx.strokeStyle='#647983';ctx.lineWidth=2;ctx.beginPath();ctx.moveTo(l,t);ctx.lineTo(l,bot);ctx.lineTo(r,bot);ctx.stroke();
 for(const z of ticks){const yy=py(z);typeReserve(typeText('vsd.axis',String(Math.round(z)),l-12,yy,'#b9d0d8',null,'right','middle'),'VSD altitude tick')}
 for(let i=0;i<=4;i++){const d=range*i/4;typeReserve(typeText('vsd.tick',String(d),l+(r-l)*i/4,bot+37,'#c1d2d7'),'VSD distance tick')}
 typeReserve(typeText('vsd.axis','FT MSL*',x+w/2,y+45,'#b9ccd3',null,'center'),'VSD units');
 typeReserve(typeText('vsd.axis','NM AHEAD · ±'+v.half+' NM · '+(horizon?'90s TREND':'LEVEL REF'),l,bot+82,'#9edce5'),'VSD footer');
 ctx.strokeStyle='#fff';ctx.lineWidth=5;ctx.beginPath();ctx.moveTo(l-18,py(alt));ctx.lineTo(l+26,py(alt));ctx.lineTo(l+38,py(alt)-15);ctx.moveTo(l-3,py(alt)-15);ctx.lineTo(l-3,py(alt)+15);ctx.stroke();
 ctx.restore();
}

function drawTerrainStatus(now){
 if(!terrOn||!mapAllowed())return;
 let status=terrainReason()|| (terrError?'READ ERROR':!terrainInside(camera(),terrFrame)||terrFrame.painted===null||Math.abs(terrainAltitude()-terrFrame.painted)>100?'LOADING':terrFrame.complete_pct<100?'PARTIAL':'TEST');
 ctx.save();typeStatus('terr.status','TERR '+status+' · DATUM UNVERIFIED',W-75,298,'#ffca76','#15212a');ctx.restore();
}

function draw(now){
 const t0=performance.now();typeBegin();layer('base');const c=camera(),p=palettes[mode],rows=mapAllowed()?candidates(c,0):[],tilePx=c.scale/c.n;
 ctx.fillStyle=p.bg;ctx.fillRect(0,0,W,H);
 ctx.save();plotClip();
 ctx.fillStyle=mapAllowed()?(geoAvailable?p.ocean:(mode==='day'?'#a8b0ac':'#29343a')):p.bg;ctx.fillRect(CX-R,CY-R,2*R,2*R);
 ctx.translate(CX,CY);ctx.rotate(-c.rotation);ctx.imageSmoothingEnabled=true;
 let labels=[],missing=0;
 for(let row of (geoAvailable?rows:[])){
  let tile=raster(row.key,mode),tx=(row.x/c.n-c.wx)*c.scale,ty=(row.y/c.n-c.wy)*c.scale;
  if(tile){
   ctx.drawImage(tile,tx,ty,tilePx+.55,tilePx+.55);
   const d=dataCache.get(row.key);if(d){touch(dataCache,row.key,d);for(let label of d.places)labels.push([row.x,row.y,label])}
  }else{
   missing++;
   ctx.fillStyle=mode==='day'?'#8ea7ad':'#142b3c';ctx.fillRect(tx,ty,tilePx+.55,tilePx+.55);
  }
 }
 ctx.restore();
 layer('weather');ctx.save();plotClip();ctx.translate(CX,CY);ctx.rotate(-c.rotation);drawWX(c);ctx.restore();
 if(terrOn){layer('terrain');ctx.save();plotClip();ctx.translate(CX,CY);ctx.rotate(-c.rotation);drawTerrain(c,now);ctx.restore()}
 layer('airspace');ctx.save();plotClip();ctx.translate(CX,CY);ctx.rotate(-c.rotation);drawAirspace(c);ctx.restore();
 layer('hazards');ctx.save();plotClip();let protectedBoxes=instrumentReservations(c);drawHazards(c,protectedBoxes);ctx.restore();
 layer('convection');ctx.save();plotClip();drawConvection(c,protectedBoxes);ctx.restore();
 layer('navigation');ctx.save();plotClip();
 ctx.strokeStyle=p.halo;ctx.fillStyle=p.text;
 labels.sort((a,b)=>b[2][3]-a[2][3]);let occupied=drawXnav(c,rows,protectedBoxes),nLabels=0;
 drawVfrPoints(c,occupied);drawAirspaceLabels(c,occupied);ctx.restore();
 layer('geographyLabels');ctx.save();plotClip();
 ctx.strokeStyle=p.halo;ctx.fillStyle=p.text;
 for(let [x,y,l] of labels){
  if(nLabels>=labelBudget('geo'))break;
  let [sx,sy]=screen(c,(x+l[0]/T)/c.n,(y+l[1]/T)/c.n);
  if(!plotContains(sx,sy,55))continue;
  let q=typeMeasure('geo.label',l[2]),b=typeUnion(typeBox(q,sx+10,sy,4),[sx-4,sy-4,sx+4,sy+4]);
  if(!typeFits(b,occupied)){typeSkipped++;continue}
  occupied.push(b);nLabels++;ctx.beginPath();ctx.arc(sx,sy,4,0,Math.PI*2);ctx.fill();
  typePaint(q,sx+10,sy,p.text,p.halo);
 }
 ctx.restore();
 layer('flight');ctx.save();plotClip();drawTrend(c,occupied);ctx.restore();ctx.strokeStyle='#91b3bc';ctx.lineWidth=3;ctx.beginPath();if(displayMode==='ARC')ctx.arc(CX,CY,R+2,-Math.PI/2-55*Math.PI/180,-Math.PI/2+55*Math.PI/180);else ctx.arc(CX,CY,R+2,0,2*Math.PI);ctx.stroke();
 for(let a=0;a<360;a+=5){
  if(live&&(!liveFresh()||nav?.power===0))break;
  const rad=(a+compassVariation())*Math.PI/180-c.rotation,major=a%30===0; if(displayMode==='ARC'&&Math.abs(wrap(rad*180/Math.PI+180,360)-180)>55)continue;
  let x=Math.sin(rad),y=-Math.cos(rad);ctx.strokeStyle='#142630';ctx.lineWidth=major?8:4;
  ctx.beginPath();ctx.moveTo(CX+x*(R-9),CY+y*(R-9));ctx.lineTo(CX+x*(R+(major?30:14)),CY+y*(R+(major?30:14)));ctx.stroke();ctx.strokeStyle=major?'#f5f8f8':'#91a4ab';ctx.lineWidth=major?5:2;ctx.stroke();
  if(major)typeText('cmp.numeral',({0:'N',90:'E',180:'S',270:'W'})[a]||String(a/10),CX+x*(R+62),CY+y*(R+62)+11,'#e9f3f3')
 }
 // Live CDI, VDI, course and heading bug are independent of map textures.
 if(usableNav()&&variation!==null){ctx.save();if(vsdActive()){ctx.beginPath();ctx.rect(0,0,W,1170);ctx.clip()}drawNav(c);ctx.restore();}
 if(!live||(liveFresh()&&nav?.power!==0)){
 ctx.save();ctx.translate(CX,CY);ctx.rotate(((live?trueHeading:heading)*Math.PI/180)-c.rotation);ctx.lineJoin='round';ctx.lineCap='round';
 ctx.beginPath();ctx.moveTo(0,-45);ctx.lineTo(0,42);ctx.moveTo(-65,1);ctx.lineTo(65,1);ctx.moveTo(-20,36);ctx.lineTo(20,36);ctx.strokeStyle='#10232f';ctx.lineWidth=18;ctx.stroke();ctx.strokeStyle='#fff';ctx.lineWidth=9;ctx.stroke();ctx.restore();}
 ctx.fillStyle='#72d8df';ctx.beginPath();ctx.moveTo(CX,CY-R-1);ctx.lineTo(CX-16,CY-R-28);ctx.lineTo(CX+16,CY-R-28);ctx.closePath();ctx.fill();
 typeReserve(typeText('hdr.mode','UNIVERSAL GA · '+displayMode,70,75,p.muted),'display mode');
 typeReserve(typeText('val.range',displayMode==='HSI'?'HSI':range+' NM',70,150,'#eff5f5'),'range');
 typeReserve(typeText('hdg.primary',live&&!liveFresh()?'---':live&&nav?.power===0?'OFF':String(Math.round(compassHeading())%360).padStart(3,'0')+'°',CX,153,'#eff5f5'),'heading');
 typeReserve(typeText('hdr.source',orientationLabel(),W-70,80,p.muted),'orientation');
 typeReserve(typeText('hdr.source',live&&usableNav()?nav.source:mode.toUpperCase(),W-70,150,p.muted),'nav source');
 ctx.strokeStyle='#344956';ctx.lineWidth=2;ctx.beginPath();ctx.moveTo(70,190);ctx.lineTo(W-70,190);ctx.stroke();
 if(live&&(!liveFresh()||nav?.power===0||nav?.heading===null||variation===null||nav?.power===null)){
  let message=!liveFresh()?(hasPosition?'TELEMETRY STALE · MAP FROZEN':'WAITING FOR X-PLANE'):nav?.power===0?'AVIONICS OFF':nav?.heading===null?'MAG HDG UNAVAILABLE · TRUE REFERENCE':variation===null?'MAG VAR UNAVAILABLE · TRUE REFERENCE':'AVIONICS POWER UNKNOWN';
  ctx.fillStyle='#0b171e';ctx.fillRect(150,208,W-300,58);typeStatus('sys.crit',message,W/2,248,'#ffc36b')
 }
 if(vsdActive())drawVsd(c,now);
 drawStatus(c,p,rows,missing);
 drawTerrainStatus(now);
 if(tfcOn&&mapAllowed()){
  ctx.save();
  let available=tfcAllowed()&&tfcData&&Number.isFinite(tfcData.age)&&tfcData.age+(now-tfcReceipt)/1000<2.5&&tfcData.enabled;
  typeStatus('trf.status',available?'TFC '+trafficTargets(now).length+' / 5 NM':'TFC UNAVAIL',70,298,available?'#a8e9ff':'#ffc36b');ctx.restore();
 }

 if(convOn&&mapAllowed()&&dataSources?.external_allowed){let state=sigmetState(now);typeStatus('trf.status',state==='CURRENT'?'SIGMET '+sigmetVisible+' NEAR':'SIGMET '+state,70,298,'#ffca76','#15212a');}
 if(wxOn&&mapAllowed()&&operaSelected()){
  let age=operaAge(now),message=range>320?'OPERA RANGE ≤320 NM':operaStale(now)?'OPERA STALE · '+Math.floor(age/60)+'m':operaError?'OPERA UNAVAIL':!operaRaster?'OPERA ACQUIRING':'OPERA REAL · '+Math.floor(age/60)+'m';
  if(operaRaster&&operaRaster.coverage<.95&&range<=320)message+=' · PARTIAL';
  typeStatus('wx.status',message,W-70,298,'#ffca76','#15212a');
 }else if(wxOn&&mapAllowed()&&wxRetainedStale(now)){
  let age=Math.floor(wxDataAge(now)),time=age>=60?Math.floor(age/60)+'m '+String(age%60).padStart(2,'0')+'s':age+'s';
  ctx.save();typeStatus('wx.status','WX STALE · '+time,W-70,298,'#ffca76','#15212a');ctx.restore()
 }else if(wxOn&&mapAllowed()&&(!wxRaster||wxRaster.coverage<.999)){
  ctx.save();typeStatus('wx.status',wxRaster?'WX PARTIAL SCAN':'WX NO SCAN',W-70,298,'#ffca76','#15212a');ctx.restore()
 }
 composite();drawGlass();typeEnd();
 const elapsed=performance.now()-t0;typePerfPaint(now,elapsed);renderMs.push(elapsed);paintTimes.push(now);
 if(record)record.paints.push({elapsed_ms:now-record.start,cpu_ms:elapsed,typography:typeDiagnostics(),visible:rows.length,missing,cache:dataCache.size,raster_cache:rasterCache.size,queued:queued.size,pending:pending.size,raster_pending:rasterPending.size,z:c.z,detail:c.detail,latitude:hasPosition?lat:null,longitude:hasPosition?lon:null,heading:live&&(!liveFresh()||nav?.power===0)?null:compassHeading(),heading_reference:live&&!liveFresh()?'STALE':magneticReference()?'MAG':'TRUE',mode,display_mode:displayMode,range_nm:range,declutter,orientation:actualOrientation(),requested_orientation:orientation,map_true_up:wrap(c.rotation*180/Math.PI,360),receiver:live?side:'demo',fresh:live?liveFresh():null,packet_age_ms:live&&telemetry?Math.max(0,telemetry.age_ms+performance.now()-latestReceipt):null,seq:live?telemetry?.seq??null:null,ground:live&&liveFresh()?telemetry.ground:null,gs_kt:!live||liveFresh()?speed:null,alt_ft:live&&liveFresh()?telemetry.alt_ft:null,true_heading:live&&liveFresh()?trueHeading:null,variation:live&&liveFresh()?variation:null,track:live&&liveFresh()?track:null,nav:live&&liveFresh()?nav:null,raw_nav:live&&liveFresh()?telemetry.raw:null,openaip:{airspace:aipAir,vfr:aipVfr,...aipVisible(c)},xnav:xnavVisible(),weather:{...wxInfo,enabled:wxOn,convective_enabled:convOn,sigmet_state:sigmetState(),sigmet_near:sigmetVisible},traffic:{enabled:tfcOn,within_5_nm:trafficTargets().length},trend_vector:{enabled:trendEnabled,points:trendPoints(c).map(({seconds,nm})=>({seconds,nm}))}});
}
// The glass pass is a subtle peripheral highlight only, never a tint over indications.
function drawGlass(){ctx.save();ctx.strokeStyle='rgba(209,236,246,0.13)';ctx.lineWidth=3;ctx.beginPath();if(displayMode==='ARC')ctx.arc(CX,CY,R-4,-Math.PI/2-55*Math.PI/180,-Math.PI/2+55*Math.PI/180);else ctx.arc(CX,CY,R-4,0,2*Math.PI);ctx.stroke();ctx.restore()}
function instrumentReservations(c){
 let boxes=[];if(!live||(liveFresh()&&nav?.power!==0))boxes.push([CX-96,CY-82,CX+96,CY+82]);
 if(usableNav()&&nav.course!==null&&variation!==null){
  let a=(nav.course+compassVariation())*Math.PI/180-c.rotation,shrink=displayMode==='ARC'?.45:1;
  let rot=(x,y)=>[CX+shrink*(x*Math.cos(a)+y*Math.sin(a)),CY+shrink*(x*Math.sin(a)-y*Math.cos(a))];
  for(let y=-450;y<=450;y+=35){if(Math.abs(y)<220&&!nav.lateral)continue;let dx=Math.abs(y)<220&&nav.cdi!==null?clamp(nav.cdi,-2.5,2.5)*80:0,[x,z]=rot(dx,y);boxes.push([x-24,z-24,x+24,z+24])}
  if(nav.lateral&&nav.cdi!==null&&nav.direction){let [x,y]=rot(72,285);boxes.push(typeBox(typeMeasure('nav.direction',nav.direction),x,y,5))}
 }
 return boxes;
}
function strokePath(points,color,width=5){ctx.save();ctx.lineJoin='round';ctx.lineCap='round';ctx.beginPath();path(ctx,points);ctx.strokeStyle='#142630';ctx.lineWidth=width+7;ctx.stroke();ctx.strokeStyle=color;ctx.lineWidth=width;ctx.stroke();ctx.restore()}
function drawNav(c){
 const n=nav, v=compassVariation(), shrink=displayMode==='ARC'?.45:1;
 const relative=a=>(a+v)*Math.PI/180-c.rotation;
 if(n.bug!==null){
  const a=relative(n.bug);if(displayMode!=='ARC'||Math.abs(wrap(a*180/Math.PI+180,360)-180)<=55){
   const polar=(r,da)=>[CX+Math.sin(a+da)*r,CY-Math.cos(a+da)*r];
   strokePath([polar(R,-.06),polar(R+25,-.06),polar(R+25,-.025),polar(R+8,0),polar(R+25,.025),polar(R+25,.06),polar(R,.06)],'#69d9ee',6);
  }
 }
 if(n.course!==null){
  const a=relative(n.course),sin=Math.sin(a),cos=Math.cos(a),rot=(x,y)=>[CX+shrink*(x*cos+y*sin),CY+shrink*(x*sin-y*cos)];
  const col=n.lateral?(n.gps?'#ff78d8':'#6eec9e'):'#b5c3c9';
  strokePath([rot(0,220),rot(0,450)],col,8);strokePath([rot(-30,410),rot(0,455),rot(30,410)],col,8);
  strokePath([rot(0,-220),rot(0,-450)],col,8);
  for(let i of [-2,-1,1,2]){let [x,y]=rot(i*80,0);ctx.beginPath();ctx.arc(x,y,12*shrink,0,Math.PI*2);ctx.strokeStyle='#142630';ctx.lineWidth=9;ctx.stroke();ctx.strokeStyle='#c2d0d5';ctx.lineWidth=4;ctx.stroke()}
  if(n.lateral&&n.cdi!==null){let dx=clamp(n.cdi,-2.5,2.5)*80;strokePath([rot(dx,-210),rot(dx,210)],col,13);
   if(n.direction){let [x,y]=rot(72,285);typeMandatory.push(n.direction);typeText('nav.direction',n.direction,x,y,col,'#142630')}
  }
 }
 let vx=1770,vy=vsdActive()?750:1010;ctx.strokeStyle='#6b8691';ctx.lineWidth=4;ctx.beginPath();ctx.moveTo(vx,vy-300);ctx.lineTo(vx,vy+300);ctx.stroke();
 typeText('nav.vert','VERT',vx,vy-350,'#9db3c0');
 for(let i=-2;i<=2;i++){ctx.beginPath();ctx.arc(vx,vy+i*120,12,0,2*Math.PI);ctx.stroke()}
 if(n.vertical&&n.vdi!==null){let yy=vy+clamp(n.vdi,-2.5,2.5)*120;ctx.beginPath();ctx.moveTo(vx-26,yy);ctx.lineTo(vx,yy-26);ctx.lineTo(vx+26,yy);ctx.lineTo(vx,yy+26);ctx.closePath();ctx.fillStyle=n.gps?'#ff78d8':'#6eec9e';ctx.fill()}
 else {let flag=n.gs_flag?'GS FLAG':'NO VDI';typeMandatory.push(flag);typeText('nav.vertflag',flag,vx,vy+360,'#9db3c0')}
}
function drawStatus(c,p,rows,missing){
 ctx.fillStyle='#12232d';ctx.fillRect(56,H-215,W-112,162);
 const n=usableNav()?numericNav:null;const fmt=a=>a===null||a===undefined?'---':String(Math.round(a)%360).padStart(3,'0');
 const values=n?.source==='FMS'?[['HDG BUG','---','#69d9ee'],['WPT',n.fms_waypoint||'---','#ff78d8'],['WPT NM*',Number.isFinite(n.fms_distance_nm)?n.fms_distance_nm.toFixed(1):'---','#e9f3f3'],['FMS MODE',n.fms_mode==='UNVERIFIED'?'UNVERIF':n.fms_mode,n.fms_mode==='NAV'?'#6eec9e':'#e7b86f']]:[['HDG BUG',fmt(n?.bug),'#69d9ee'],[n?.course_kind||'OBS',fmt(n?.course),n?.gps?'#ff78d8':'#6eec9e'],['DME (NM)',n?.dme===null||n?.dme===undefined?'---':n.dme.toFixed(1),'#e9f3f3'],['NAV',n?.lateral?'VALID':'NO CDI',n?.lateral?'#6eec9e':'#e7b86f']];
 values.forEach((v,i)=>{typeMandatory.push(v[0]+': '+v[1]);let x=85+i*440,b=typeText('val.caption',v[0],x,H-159,p.muted),a=typeText('val.readout',v[1],x,H-93,v[2]);if(Math.max(b[2],a[2])>x+425)typeFault('Readout exceeds its slot: '+v[0]);typeReserve(b,v[0]);typeReserve(a,v[1])});
 let left=(live?side.toUpperCase():'DEMO')+' · '+(live&&!liveFresh()?'STALE':magneticReference()?'MAG':'TRUE')+' · '+(mapAllowed()?c.detail+' Z'+c.z:'NO MAP');
 let right=(n?.nav_reference!==null&&n?.nav_reference!==undefined?(n.gps?'DTK ':'NAV CRS ')+fmt(n.nav_reference)+' · ':'')+(!geoAvailable&&mapAllowed()?'BASEMAP N/A':missing?missing+' LOADING':'READ ONLY');
 typeReserve(typeText('diag.sec',left,75,H-22,p.muted,null,'left'),left);
 typeReserve(typeText('diag.sec',right,W-75,H-22,p.muted,null,'right'),right);
}
function advance(dt){
 if(live)return;
 if(turning)heading=wrap(heading+dt*10,360);
 if(moving){let d=speed*dt/3600/3440.065, h=heading*Math.PI/180,p=lat*Math.PI/180,l=lon*Math.PI/180;
  let p2=Math.asin(clamp(Math.sin(p)*Math.cos(d)+Math.cos(p)*Math.sin(d)*Math.cos(h),-1,1));
  let l2=l+Math.atan2(Math.sin(h)*Math.sin(d)*Math.cos(p),Math.cos(d)-Math.sin(p)*Math.sin(p2));
  lat=clamp(p2*180/Math.PI,-80,80);lon=wrap(l2*180/Math.PI+180,360)-180;
 }
}
function liveNumbers(now){
 $('fmsInfo').textContent=nav?.source==='FMS'?'ToLiss FMGS · '+(nav.fms_mode||'UNAVAIL')+' · CDI/DTK withheld':'Native navigation or automatic ToLiss A320 FMGS';
 if(live){$('liveGS').textContent=liveFresh()?Math.round(speed):'—';$('liveAlt').textContent=liveFresh()?Math.round(telemetry.alt_ft):'—';$('liveAge').textContent=telemetry?Math.max(0,Math.round(telemetry.age_ms+now-latestReceipt)):'—';$('liveCount').textContent=liveCount;$('linkState').textContent=liveFresh()?'Live read-only telemetry · '+side:hasPosition?'Signal stale · last position retained':'Waiting for SDP1 EHSI telemetry on UDP 49103.'}
}
function stats(now){
 typeCheckDOM();
 while(paintTimes.length&&now-paintTimes[0]>1000){paintTimes.shift();renderMs.shift()}
 $('fps').textContent=paintTimes.length;$('cpu').textContent=renderMs.length?(renderMs.reduce((a,b)=>a+b,0)/renderMs.length).toFixed(2):'—';
 $('cache').textContent=dataCache.size+' / '+MAX_DATA;$('fetches').textContent=fetchCount;$('build').textContent=lastBuild.toFixed(1);$('detail').textContent=detailFor(range);

 $('status').textContent=ready?geoSource+' · '+pending.size+' loading · '+queued.size+' queued · '+rasterPending.size+' rasterising':'Loading database…';
 $('error').textContent=systemError;
 $('xnavVisible').textContent=xnavEnabled()?'Visible: '+xnavLastDraw.airports+' airfields · '+xnavLastDraw.radio+' radio aids · '+xnavLastDraw.ils+' ILS/LOC'+(xnavLastDraw.missing?' · '+xnavLastDraw.missing+' tiles loading':''):'Navigation layers hidden / not ready';
 if(moving||turning){$('lat').value=lat.toFixed(4);$('lon').value=lon.toFixed(4);$('heading').value=Math.floor(heading)}
}
function recordState(){return {data_sources:dataSources,typography:typeDiagnostics(),terrain:terrainDiagnostics(),display_mode:displayMode,lighting:mode,range_nm:range,declutter,orientation:actualOrientation(),side:live?side:'demo',telemetry:{...telemetryStats},data_cache:dataCache.size,raster_cache:rasterCache.size,pending:pending.size,raster_pending:rasterPending.size,viewport:[innerWidth,innerHeight],internal:[W,H],device_pixel_ratio:devicePixelRatio,openaip:{airspace:aipAir,vfr:aipVfr,...aipVisible(camera()),meta:aipMeta},xnav:{...xnavVisible(),meta:xnavMeta},weather:{...wxInfo,enabled:wxOn,convective_enabled:convOn,sigmet_state:sigmetState(),sigmet_near:sigmetVisible},traffic:{enabled:tfcOn,within_5_nm:trafficTargets().length},trend_vector:{enabled:trendEnabled,seconds:TREND_SECONDS}}}
function finishRecording(now){
 let r=record;record=null;$('record').disabled=false;
 let p=r.paints.map(x=>x.cpu_ms).sort((a,b)=>a-b);let sum=p.reduce((a,b)=>a+b,0);
 const duration=(now-r.start)/1000;
 const out={version:'0.8.0',data_sources:dataSources,terrain:terrainDiagnostics(),scope:'External browser Canvas CPU submission only; not GPU execution or X-Plane performance; telemetry '+(live?'enabled':'demo'),started_utc:r.started_utc,test_note:r.note,initial:r.initial,final:recordState(),target_hz:50,elapsed_seconds:duration,raf_callbacks:r.frames.length,paints:r.paints.length,actual_paint_hz:r.paints.length/duration,paint_cpu_mean_ms:p.length?sum/p.length:null,paint_cpu_p95_ms:p.length?p[Math.floor(.95*(p.length-1))]:null,paint_cpu_max_ms:p.length?p[p.length-1]:null,max_missing_visible:r.paints.length?Math.max(...r.paints.map(x=>x.missing)):null,tile_requests:r.fetch_started,tile_completions:r.tile_events.filter(x=>x.status==='ok').length,tile_errors:r.tile_events.filter(x=>x.status==='error').length,tile_request_events:r.requests,overlay_request_events:r.overlay_requests,overlay_tile_events:r.overlay_events,xnav_request_events:r.xnav_requests,xnav_tile_events:r.xnav_events,typography_callbacks:r.typeCallbacks||[],raw_frame_times_ms:r.frames,raw_paints:r.paints,tile_events:r.tile_events};
 const link=document.createElement('a');link.href=URL.createObjectURL(new Blob([JSON.stringify(out,null,2)],{type:'application/json'}));link.download='EHSI_Performance_v0.8.0_'+new Date().toISOString().replace(/[:.]/g,'-')+'.json';link.click();setTimeout(()=>URL.revokeObjectURL(link.href),1000);
 $('recording').textContent='Recorded '+r.paints.length+' paints; JSON downloaded.';
}
let nextTileCheck=0;
function frame(now){
 const callbackStart=performance.now();if((window.devicePixelRatio||1)!==typeDpr)typeMarkResize();
 let dt=lastRAF?Math.min(.1,(now-lastRAF)/1000):0;lastRAF=now;advance(dt);
 if(record){record.frames.push(now-record.start);$('recording').textContent='Recording '+Math.min(10,(now-record.start)/1000).toFixed(1)+' / 10 sec';if(now-record.start>=10000)finishRecording(now)}
 // 50 Hz elapsed-time schedule; no frame catch-up loops.
 if(now>=nextPaint){const slots=nextPaint?Math.floor((now-nextPaint)/20)+1:1;if(dirty||moving||turning||record||live){typeSlots+=slots;typeMissed+=slots-1;}nextPaint=nextPaint?nextPaint+20*slots:now+20;
  if(dirty||moving||turning||record||live){draw(now);dirty=false}
 }
 if(live&&now>=nextTelemetryPoll){nextTelemetryPoll=nextTelemetryPoll?nextTelemetryPoll+40*(Math.floor((now-nextTelemetryPoll)/40)+1):now+40;pollTelemetry()}
 wxPoll(now);trafficPoll(now);terrainPoll(now);
 if(now>=nextTileCheck){queueTiles(camera());nextTileCheck=now+200}
 if(now>=nextAipCheck){queueAip(camera());pollXnavMeta();nextAipCheck=now+1000}
 if(now>=nextXnavCheck){queueXnav(camera());nextXnavCheck=now+500}
 sigmetPoll(now);if(now>=convNext){convNext=now+1000;convState()}
 if(now>=nextNumeric){nextNumeric=now+100;numericNav=usableNav()?nav:null;liveNumbers(now)}
 if(now-lastStats>=1000){stats(now);lastStats=now}
 if(record){(record.typeCallbacks??=[]).push({elapsed_ms:now-record.start,cpu_ms:performance.now()-callbackStart})}
 typePerfCallback(now,performance.now()-callbackStart);
 requestAnimationFrame(frame);
}
function changed(){dirty=true;requestGeneration++;nextTileCheck=0;nextAipCheck=0;nextXnavCheck=0;queueTiles(camera());queueAip(camera());queueXnav(camera())}
$('declutter').onchange=()=>{let d=$('declutter').value;if(!['FULL','AUTO','MIN'].includes(d))return;declutter=d;changed()};
function setMode(m){mode=m;$('day').classList.toggle('active',m==='day');$('night').classList.toggle('active',m==='night');changed()}
for(let v of ['HSI','MAP','ARC'])$('mode'+v).onclick=()=>plotMode(v);
$('side').onchange=()=>{side=$('side').value;telemetry=null;nav=null;numericNav=null;variation=null;track=null;hasPosition=false;dirty=true;pollTelemetry()};
$('day').onclick=()=>setMode('day');$('night').onclick=()=>setMode('night');
$('range').onchange=()=>{range=Number($('range').value);updateXnavStatus();changed()};
$('orientation').onchange=()=>{const value=$('orientation').value;if(!orientationLocked()&&['HDG','NORTH','TRK'].includes(value)){orientation=value;changed()}syncOrientationControls()};
$('jump').onclick=()=>{const la=Number($('lat').value),lo=Number($('lon').value);if(!Number.isFinite(la)||!Number.isFinite(lo))return;lat=clamp(la,-80,80);lon=wrap(lo+180,360)-180;changed()};
$('heading').oninput=()=>{let h=Number($('heading').value);if(Number.isFinite(h)){heading=wrap(h,360);changed()}};
$('speed').oninput=()=>{let s=Number($('speed').value);if(Number.isFinite(s))speed=clamp(s,0,6000)};
$('move').onclick=()=>{moving=!moving;$('move').classList.toggle('active',moving);$('move').textContent=moving?'Stop flight demo':'Start flight demo';changed()};
$('turn').onclick=()=>{turning=!turning;$('turn').classList.toggle('active',turning);changed()};
$('record').onclick=()=>{if(record)return;record={id:++recordSeq,start:performance.now(),started_utc:new Date().toISOString(),note:$('testNote').value.slice(0,300),initial:recordState(),frames:[],paints:[],tile_events:[],requests:[],overlay_requests:[],overlay_events:[],xnav_requests:[],xnav_events:[],fetch_started:0};$('record').disabled=true;dirty=true};
canvas.addEventListener('wheel',e=>{e.preventDefault();range=ranges[clamp(ranges.indexOf(range)+(e.deltaY>0?1:-1),0,ranges.length-1)];$('range').value=range;updateXnavStatus();changed()},{passive:false});
let pointer=null;
canvas.addEventListener('pointerdown',e=>{if(live)return;canvas.setPointerCapture(e.pointerId);pointer=[e.clientX,e.clientY];moving=false;$('move').classList.remove('active');$('move').textContent='Start flight demo'});
canvas.addEventListener('pointermove',e=>{if(!pointer)return;let c=camera(),rect=canvas.getBoundingClientRect();let dx=(e.clientX-pointer[0])*W/rect.width,dy=(e.clientY-pointer[1])*H/rect.height;pointer=[e.clientX,e.clientY];let cos=Math.cos(c.rotation),sin=Math.sin(c.rotation);let pos=coordinates(c.wx-(cos*dx-sin*dy)/c.scale,c.wy-(sin*dx+cos*dy)/c.scale);lon=pos[0];lat=clamp(pos[1],-80,80);$('lat').value=lat.toFixed(4);$('lon').value=lon.toFixed(4);changed()});
for(let ev of ['pointerup','pointercancel','lostpointercapture'])canvas.addEventListener(ev,()=>pointer=null);
$('typePerfStart').onclick=()=>typePerfStart();$('typePerfStop').onclick=typePerfStop;
typeInstallResize();
createRasterWorker();
fetch('/meta').then(r=>r.json()).then(meta=>{ready=true;dataSources=meta.data_sources||null;$('wxSource').options[1].disabled=!dataSources?.external_allowed||!meta.live;$('wxSource').value=dataSources?.external_allowed&&meta.live?savedWxSource():'native';wxSelect(false);geoAvailable=dataSources?.geography_available!==false;geoSource=(dataSources?.title||'Data')+' · '+(meta.source||'Local geography');$('sourceMode').textContent=dataSources?.title||'Unknown';$('sourceDetails').textContent=[dataSources?.geography_reason||('Basemap: '+dataSources?.geography_source),dataSources?.airspace_reason||('Airspace: '+dataSources?.airspace_source),dataSources?.terrain_reason||('Terrain: '+dataSources?.terrain_source+' · native fallback unavailable'),dataSources?.native_radio_authorized?'Native radio display permitted by user':'Native radio map layer disabled (permission not confirmed)'].filter(Boolean).join(' · ');$('sourceAttribution').textContent=dataSources?.external_allowed?'Natural Earth · OpenAIP · Sonny Terrain · X-Plane. Simulation only.':'Local X-Plane data only. Simulation only.';if(dataSources?.terrain_available===false){$('terr').disabled=true;$('terr').title=dataSources.terrain_reason;$('terrStatus').textContent=dataSources.terrain_reason}aipMeta=meta.openaip;xnavMeta=meta.xnav||null;updateAipStatus();updateXnavStatus();live=meta.live!==false;$('terrDemoField').hidden=live;hasPosition=!live;$('livePanel').hidden=!live;$('demoPanel').hidden=live;if(live)pollTelemetry();$('status').textContent=geoSource+' · '+meta.layers.length+' layers';changed()}).catch(e=>{systemError=e.message;dirty=true});
requestAnimationFrame(frame);
</script>
<script>
(function(){
 'use strict';
 const get=id=>document.getElementById(id),body=document.body;
 const prefsKey='universal.ga.ehsi.housing.v072';
 let prefs={};try{prefs=JSON.parse(localStorage.getItem(prefsKey)||localStorage.getItem('universal.ga.ehsi.housing.v071')||localStorage.getItem('universal.ga.ehsi.housing')||'{}')||{}}catch(e){}
 const store=()=>{try{localStorage.setItem(prefsKey,JSON.stringify(prefs))}catch(e){}};
 const bound=(v,lo,hi)=>Math.max(lo,Math.min(hi,v));
 const val=(v,lo,hi,def)=>Number.isFinite(v)?bound(v,lo,hi):def;
 let brightness=val(prefs.brightness,25,100,100),panel=val(prefs.panel,30,100,85);
 function setup(open){get('setupPanel').hidden=!open;get('diagnostics').classList.toggle('active',open);get('diagnostics').setAttribute('aria-expanded',String(open))}
 get('layerIsolation').onchange=()=>{dirty=true};
 get('diagnostics').onclick=()=>setup(get('setupPanel').hidden);get('closeSetup').onclick=()=>setup(false);
 document.addEventListener('keydown',e=>{if(e.key==='Escape'&&!get('setupPanel').hidden)setup(false)});
 function updateMode(){body.classList.toggle('night',mode==='night');prefs.mode=mode;store()}
 get('day').addEventListener('click',updateMode);get('night').addEventListener('click',updateMode);
 if(prefs.mode==='night')get('night').click();
 function knobPaint(id,position,value,label){let el=get(id);el.style.setProperty('--rotation',(-135+position*270)+'deg');el.setAttribute('aria-valuenow',value);el.setAttribute('aria-valuetext',label)}
 function lightPaint(){
  body.style.setProperty('--brightness',String(brightness/100));body.style.setProperty('--lit',String(panel/100));
  get('brightnessValue').textContent=brightness+'%';get('panelValue').textContent=panel+'%';
  knobPaint('brightnessKnob',(brightness-25)/75,brightness,brightness+' percent');
  knobPaint('panelKnob',(panel-30)/70,panel,panel+' percent');
  prefs.brightness=brightness;prefs.panel=panel;store()
 }
 function rangePaint(){let i=ranges.indexOf(range);knobPaint('rangeKnob',Math.max(0,i)/(ranges.length-1),range,range+' nautical miles');get('rangeValue').textContent=range+' NM';prefs.range=range;store()}
 function rangeStep(d){let i=bound(ranges.indexOf(range)+d,0,ranges.length-1);get('range').value=String(ranges[i]);get('range').dispatchEvent(new Event('change'));rangePaint()}
 function attach(id,step){
  let el=get(id),last=null;
  el.addEventListener('wheel',e=>{e.preventDefault();step(e.deltaY<0?1:-1)},{passive:false});
  el.addEventListener('keydown',e=>{if(['ArrowUp','ArrowRight','ArrowDown','ArrowLeft'].includes(e.key)){e.preventDefault();step(['ArrowUp','ArrowRight'].includes(e.key)?1:-1)}});
  el.addEventListener('pointerdown',e=>{if(e.button!==0)return;last=e.clientY;el.setPointerCapture(e.pointerId)});
  el.addEventListener('pointermove',e=>{if(last===null)return;let d=Math.trunc((last-e.clientY)/12);if(d){last-=12*d;step(d)}});
  for(let event of ['pointerup','pointercancel','lostpointercapture'])el.addEventListener(event,()=>last=null)
 }
 attach('rangeKnob',rangeStep);attach('brightnessKnob',d=>{brightness=bound(brightness+5*d,25,100);lightPaint()});attach('panelKnob',d=>{panel=bound(panel+5*d,30,100);lightPaint()});
 get('range').addEventListener('change',rangePaint);get('display').addEventListener('wheel',rangePaint);
 if(ranges.includes(prefs.range)){get('range').value=String(prefs.range);get('range').dispatchEvent(new Event('change'))}
 if(['HDG','NORTH','TRK'].includes(prefs.mapOrientation))orientation=prefs.mapOrientation;
 syncOrientationControls();
 if(['HSI','MAP','ARC'].includes(prefs.displayMode))get('mode'+prefs.displayMode).click();
 for(let m of ['HSI','MAP','ARC'])get('mode'+m).addEventListener('click',()=>{prefs.displayMode=displayMode;store()});
 function cycle(id,values){let el=get(id);el.value=values[(values.indexOf(el.value)+1)%values.length];el.dispatchEvent(new Event('change'))}
 function softLabels(){syncOrientationControls();get('detailKey').textContent=get('declutter').value||'AUTO'}
 get('upKey').onclick=()=>{if(!orientationLocked())cycle('orientation',['HDG','NORTH','TRK'])};
 get('detailKey').onclick=()=>cycle('declutter',['AUTO','MIN','FULL']);
 get('orientation').addEventListener('change',()=>{if(!orientationLocked()){prefs.mapOrientation=orientation;store()}softLabels()});
 get('declutter').addEventListener('change',softLabels);
 for(let m of ['HSI','MAP','ARC'])get('mode'+m).addEventListener('click',softLabels);
 lightPaint();rangePaint();updateMode();softLabels();
 // Mirror the live WX status string (not a separate state machine).
 const syncWX=()=>{get('wxCompact').textContent=get('wxStatus').textContent};
 new MutationObserver(syncWX).observe(get('wxStatus'),{childList:true,characterData:true,subtree:true});syncWX();
 // Host-only close; no fake close control for ordinary browser tabs.
 function hostReady(){if(!window.pywebview?.api?.close_instrument)return;
 if(!body.classList.contains('desktopHost')){body.classList.add('desktopHost');
 const start=(e,edge)=>{if(e.button!==0)return;e.preventDefault();window.pywebview.api.gesture(edge).catch(console.error)};
 for(let edge of ['n','s','e','w','ne','nw','se','sw']){let el=document.createElement('div');el.className='resizeGrip';el.dataset.edge=edge;el.addEventListener('pointerdown',e=>start(e,edge));body.appendChild(el)}
 document.querySelector('.front').addEventListener('pointerdown',e=>{if(!e.target.closest('button,canvas,input,select,.display'))start(e,'move')});}
get('closeInstrument').hidden=false;get('closeInstrument').onclick=()=>window.pywebview.api.close_instrument()}
 window.addEventListener('pywebviewready',hostReady);hostReady();
})();
</script></body></html>
'''

HTML = HTML.replace("/* TYPOGRAPHY_HELPER */", (Path(__file__).resolve().parent / "typography.js").read_text(encoding="utf-8"))

if __name__ == '__main__':
    main()
