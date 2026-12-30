"""Read-only, geographically anchored maximum display grid. Simulation only."""
import base64
import math
import time
import numpy as np

N=3601
VOID=-32768
SIZE=512
LEVELS={5:1,10:3,20:9,40:27,80:27,160:81}
PAD=1.20

def world_y(lat):
    return (1-np.arcsinh(np.tan(np.radians(lat)))/np.pi)/2

def latitude(y):
    return np.degrees(np.arctan(np.sinh(np.pi*(1-2*y))))

def snap(v):
    return np.where(np.abs(v-np.rint(v))<1e-7,np.rint(v),v)

def spans(edges, origin, factor, dim):
    x=snap((edges-origin)*3600/factor+0.5/factor)
    lo=np.clip(np.ceil(np.minimum(x[:-1],x[1:])).astype(int)-1,0,dim-1)
    hi=np.clip(np.floor(np.maximum(x[:-1],x[1:])).astype(int)+1,1,dim)
    return lo,hi

def max_grid(engine,cx,cy,span,range_nm,size=SIZE):
    start=time.perf_counter()
    if range_nm not in LEVELS or not all(map(math.isfinite,(cx,cy,span))) or not (0<span<.05 and 0<=cx<=1 and 0<=cy<=1):
        raise ValueError("Unsupported viewport")
    # Bound the requested footprint to the frozen map camera scale.
    lat=float(latitude(cy))
    expected=range_nm/(21600*max(.15,math.cos(math.radians(lat))))*PAD
    if abs(span-expected)>expected*0.001: raise ValueError("Unexpected viewport span")
    f=LEVELS[range_nm]
    xe=(np.linspace(cx-span,cx+span,size+1)*360-180)
    ye=latitude(np.linspace(cy-span,cy+span,size+1))
    box=(float(xe[0]),float(ye[-1]),float(xe[-1]),float(ye[0]))
    w,s,e,n=box
    if w< -180 or e>180 or s< -85 or n>85: raise ValueError("Outside supported terrain projection")
    result=np.full((size,size),VOID,dtype=np.int16)
    unknown=np.zeros((size,size),dtype=bool)
    tiles={(int(t['west']),int(t['south'])):t for t in engine.tiles(box)}
    # Include touching tile boundaries: maximum of both duplicated seam samples.
    for y in range(math.ceil(s)-1,math.floor(n)+1):
        iy=np.flatnonzero((ye[:-1]>=y)&(ye[1:]<=y+1))
        if not iy.size: continue
        for x in range(math.ceil(w)-1,math.floor(e)+1):
            ix=np.flatnonzero((xe[1:]>=x)&(xe[:-1]<=x+1))
            if not ix.size: continue
            k=np.ix_(iy,ix)
            t=tiles.get((x,y))
            if t is None:
                unknown[k]=True
                continue
            # Clip support to nominal tile, not padded pyramid footprint.
            xx=np.clip(xe[ix[0]:ix[-1]+2],x,x+1)
            yy=np.clip(ye[iy[0]:iy[-1]+2],y,y+1)
            dim=math.ceil(N/f)
            cl,ch=spans(xx,x,f,dim)
            rl,rh=spans(-yy,-(y+1),f,dim)
            c0,c1=int(cl.min()),int(ch.max())
            r0,r1=int(rl.min()),int(rh.max())
            a=engine.read(t,f,r0,r1,c0,c1)
            bad=a==VOID
            if f>1 and t['voids']:
                # Preserve sparse base voids concealed by MAX reduction, per contributing cell.
                b=engine.read(t,1,r0*f,min(N,r1*f),c0*f,min(N,c1*f))
                v=np.ones((a.shape[0]*f,a.shape[1]*f),dtype=bool)
                v[:]=False
                v[:b.shape[0],:b.shape[1]]=b==VOID
                bad |= v.reshape(a.shape[0],f,a.shape[1],f).any(axis=(1,3))
            # Separable maximum over every source cell intersecting a screen pixel.
            h=np.stack([a[:,lo-c0:hi-c0].max(axis=1) for lo,hi in zip(cl,ch)],axis=1)
            hb=np.stack([bad[:,lo-c0:hi-c0].any(axis=1) for lo,hi in zip(cl,ch)],axis=1)
            m=np.stack([h[lo-r0:hi-r0].max(axis=0) for lo,hi in zip(rl,rh)])
            mb=np.stack([hb[lo-r0:hi-r0].any(axis=0) for lo,hi in zip(rl,rh)])
            result[k]=np.maximum(result[k],m)
            unknown[k]|=mb
    unknown |= result==VOID
    return {"cx":cx,"cy":cy,"span":span,"range_nm":range_nm,"size":size,"factor":f,
            "maxima":base64.b64encode(result.astype("<i2").tobytes()).decode("ascii"),
            "unknown":base64.b64encode(unknown.astype("uint8").tobytes()).decode("ascii"),
            "complete_pct":float(100*(~unknown).mean()),"elapsed_ms":round((time.perf_counter()-start)*1000,2),
            "datum":"UNVERIFIED","alerts":False}
