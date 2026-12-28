"""Experimental read-only terrain query engine, flight simulation only."""
import math, sqlite3, time
from collections import OrderedDict
from pathlib import Path
from contextlib import closing
import numpy as np
import rasterio
from rasterio.windows import Window

N=3601
VOID=-32768
FACTORS=(1,3,9,27,81)
EPS=1e-9
def snap(x): return round(x) if abs(x-round(x))<1e-7 else x

class Engine:
    def __init__(self, db, cache_mb=64, handles=16):
        self.db=Path(db).resolve()
        self.con=sqlite3.connect(self.db.as_uri()+'?mode=ro',uri=True)
        self.con.row_factory=sqlite3.Row
        self.con.execute('PRAGMA query_only=ON')
        self.env=rasterio.Env(GDAL_CACHEMAX=32*1024*1024)
        self.env.__enter__()
        self.handles=OrderedDict(); self.cache=OrderedDict()
        self.maxbytes=int(cache_mb*1024**2); self.limit=handles
        self.bytes=0; self.hits=0; self.misses=0; self.opens=0
        self.reads=0; self.sql=0
    def close(self):
        for ds in self.handles.values(): ds.close()
        self.handles.clear(); self.cache.clear(); self.bytes=0
        self.con.close(); self.env.__exit__(None,None,None)
    def __enter__(self): return self
    def __exit__(self,*_): self.close()
    def stats(self):
        return dict(cache_hits=self.hits,cache_misses=self.misses,cache_bytes=self.bytes,
                    open_handles=len(self.handles),raster_opens=self.opens,window_reads=self.reads,sql_queries=self.sql)
    def tiles(self,box):
        w,s,e,n=box; self.sql+=1
        return self.con.execute('''SELECT t.* FROM bounds b JOIN tiles t ON t.id=b.id
        WHERE b.west<=? AND b.east>=? AND b.south<=? AND b.north>=?
        ORDER BY t.id''',(e,w,n,s)).fetchall()
    def dataset(self,t,f):
        p=(self.db.parent/t['path']).resolve()
        if p.parent!=(self.db.parent/'Tiles').resolve(): raise ValueError('Unexpected raster path')
        if f!=1: p=p.with_name(p.stem+f'_max{f}.tif')
        key=str(p)
        if key in self.handles:
            self.handles.move_to_end(key); return key,self.handles[key]
        ds=rasterio.open(p,'r')
        dim=math.ceil(N/f)
        expected=(f/3600,0,t['west']-1/7200,0,-f/3600,t['north']+1/7200)
        if (ds.width,ds.height,ds.count)!=(dim,dim,1) or ds.crs is None or ds.crs.to_epsg()!=4326 or ds.nodata!=VOID or ds.dtypes!=('int16',) or any(abs(a-b)>1e-10 for a,b in zip(tuple(ds.transform)[:6],expected)):
            ds.close(); raise ValueError('Unexpected raster geometry: '+key)
        self.handles[key]=ds; self.opens+=1
        while len(self.handles)>self.limit: self.handles.popitem(last=False)[1].close()
        return key,ds
    def read(self,t,f,r0,r1,c0,c1):
        key,ds=self.dataset(t,f)
        result=np.empty((r1-r0,c1-c0),dtype=np.int16)
        # Fixed logical blocks, independent of on-disk strip/block layout.
        for br in range(r0//256,(r1-1)//256+1):
            for bc in range(c0//256,(c1-1)//256+1):
                rr,cc=br*256,bc*256; k=(key,br,bc)
                if k in self.cache:
                    a=self.cache[k]; self.cache.move_to_end(k); self.hits+=1
                else:
                    self.misses+=1; self.reads+=1
                    a=ds.read(1,window=Window(cc,rr,min(256,ds.width-cc),min(256,ds.height-rr)))
                    if a.nbytes<=self.maxbytes:
                        while self.cache and self.bytes+a.nbytes>self.maxbytes:
                            self.bytes-=self.cache.popitem(last=False)[1].nbytes
                        self.cache[k]=a; self.bytes+=a.nbytes
                y0,y1=max(rr,r0),min(rr+a.shape[0],r1)
                x0,x1=max(cc,c0),min(cc+a.shape[1],c1)
                result[y0-r0:y1-r0,x0-c0:x1-c0]=a[y0-rr:y1-rr,x0-cc:x1-cc]
        return result
    def point(self,lat,lon):
        # Nearest global HGT grid node; ties round toward positive infinity.
        x=math.floor(snap(lon*3600)+.5)/3600
        y=math.floor(snap(lat*3600)+.5)/3600
        candidates=self.tiles((x,y,x,y)); values=[]; unknown=not bool(self.tiles((lon,lat,lon,lat)))
        for t in candidates:
            i=round((t['north']-y)*3600); j=round((x-t['west'])*3600)
            if 0<=i<N and 0<=j<N:
                v=int(self.read(t,1,i,i+1,j,j+1)[0,0])
                if v==VOID: unknown=True
                else: values.append(v)
        # At a shared edge, absent adjacent tiles mean unverified surroundings.
        expected=(2 if abs(x-round(x))<EPS else 1)*(2 if abs(y-round(y))<EPS else 1)
        unknown |= len(candidates)<expected
        return dict(max_m=max(values) if values else None,complete=bool(values) and not unknown,
                    candidates=len(candidates),conflict=len(set(values))>1)
    @staticmethod
    def window(t,f,box):
        w,s,e,n=box; w=max(w,t['west']); e=min(e,t['east'])
        s=max(s,t['south']); n=min(n,t['north'])
        if w>e or s>n: return None
        # Include cells whose support touches the closed query rectangle.
        dim=math.ceil(N/f)
        def indices(a,b):
            return max(0,math.ceil(snap(a))-1),min(dim,math.floor(snap(b))+1)
        c0,c1=indices(((w-t['west'])*3600+.5)/f,((e-t['west'])*3600+.5)/f)
        r0,r1=indices(((t['north']-n)*3600+.5)/f,((t['north']-s)*3600+.5)/f)
        return r0,r1,c0,c1
    def area(self,box,f,view=False,size=256):
        if f not in FACTORS: raise ValueError('Invalid factor')
        w,s,e,n=box
        if not (-180<=w<e<=180 and -90<=s<n<=90): raise ValueError('Invalid bounding box')
        t0=time.perf_counter_ns(); tiles=self.tiles(box)
        lookup_ms=(time.perf_counter_ns()-t0)/1e6; extract_ms=0.; composite_ms=0.
        expected={(x,y) for x in range(math.floor(w),math.ceil(e)) for y in range(math.floor(s),math.ceil(n))}
        present={(int(t['west']),int(t['south'])) for t in tiles}
        missing=len(expected-present); void=False; vmax=None; cells=0
        # Viewport uses coarse cell sampling on lon/lat grid. Not a hazard raster.
        canvas=np.full((size,size),VOID,dtype=np.int16) if view else None
        if view:
            xs=w+(np.arange(size)+.5)*(e-w)/size
            ys=n-(np.arange(size)+.5)*(n-s)/size
        for t in tiles:
            z=self.window(t,f,box)
            if z is None: continue
            r0,r1,c0,c1=z
            t0=time.perf_counter_ns(); a=self.read(t,f,*z); cells+=a.size
            v=int(a.max())
            if v!=VOID: vmax=v if vmax is None else max(vmax,v)
            if (a==VOID).any(): void=True
            # Max pyramid hides sparse voids; inspect full contributing base-cell support.
            if f>1 and t['voids']:
                b=self.read(t,1,r0*f,min(N,r1*f),c0*f,min(N,c1*f))
                void |= bool((b==VOID).any())
            extract_ms+=(time.perf_counter_ns()-t0)/1e6
            if view:
                t0=time.perf_counter_ns(); ix=np.flatnonzero((xs>=t['west'])&(xs<=t['east']))
                iy=np.flatnonzero((ys>=t['south'])&(ys<=t['north']))
                if ix.size and iy.size:
                    rx=np.clip(np.floor(((xs[ix]-t['west'])*3600+.5)/f).astype(int)-c0,0,a.shape[1]-1)
                    ry=np.clip(np.floor(((t['north']-ys[iy])*3600+.5)/f).astype(int)-r0,0,a.shape[0]-1)
                    k=np.ix_(iy,ix); canvas[k]=np.maximum(canvas[k],a[np.ix_(ry,rx)])
                composite_ms+=(time.perf_counter_ns()-t0)/1e6
        result=dict(max_m=vmax,complete=missing==0 and not void and vmax is not None,
                    missing_tiles=missing,void_support=bool(void),cells=int(cells))
        if view:
            t0=time.perf_counter_ns()
            result['display_valid_pixels']=int(np.count_nonzero(canvas!=VOID))
            result['display_pixels']=size*size
            # Exercise CPU RGBA compositing; not EHSI palette/thresholds.
            rgba=np.zeros((size,size,4),dtype=np.uint8)
            mask=canvas!=VOID
            rgba[:,:,0]=np.clip(canvas.astype(np.int32)//20+80,0,255)
            rgba[:,:,1]=np.clip(canvas.astype(np.int32)//35+110,0,255)
            rgba[:,:,2]=90; rgba[:,:,3]=mask*255
            result['rgba_checksum']=int(rgba.sum(dtype=np.int64))
            composite_ms+=(time.perf_counter_ns()-t0)/1e6
        result.update(lookup_ms=lookup_ms,extraction_and_max_ms=extract_ms,display_sampling_and_composite_ms=composite_ms)
        return result

def rect(lat,lon,radius_nm):
    dy=radius_nm/60; dx=dy/math.cos(math.radians(lat))
    return lon-dx,lat-dy,lon+dx,lat+dy

def corridor(engine,lat,lon,track,gs,seconds,f=9,width_nm=0.5):
    # Straight route in local equirectangular coordinates. Union of closed segment
    # bounding rectangles expanded by half-width: conservative superset of this
    # synthetic corridor, not a geodesic or certified flight predictor.
    distance=gs*seconds/3600
    angle=math.radians(track); coslat=math.cos(math.radians(lat))
    segments=max(1,math.ceil(distance/2)); results=[]
    for k in range(segments):
        a,b=distance*k/segments,distance*(k+1)/segments
        xx=[lon+d*math.sin(angle)/(60*coslat) for d in (a,b)]
        yy=[lat+d*math.cos(angle)/60 for d in (a,b)]
        dx=width_nm/(60*coslat); dy=width_nm/60
        results.append(engine.area((min(xx)-dx,min(yy)-dy,max(xx)+dx,max(yy)+dy),f))
    vals=[r['max_m'] for r in results if r['max_m'] is not None]
    return dict(max_m=max(vals) if vals else None,complete=all(r['complete'] for r in results),
                segments=segments,missing_tile_segment_pairs=sum(r['missing_tiles'] for r in results),
                void_support=any(r['void_support'] for r in results),cells=sum(r['cells'] for r in results))
