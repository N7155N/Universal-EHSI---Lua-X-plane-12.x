"""Private stdio worker in existing research runtime; OPERA maximum reflectivity."""
import base64, io, json, math, os, sys, time
from pathlib import Path
import numpy as np
from PIL import Image
from pyproj import Transformer
import opera_radar as radar

def texture(frame,cx,cy,span,n=384):
    if not all(isinstance(v,(float,int)) and math.isfinite(v) for v in (cx,cy,span)) or not 0<=cx<=1 or not 0<=cy<=1 or not 0<span<=.12:raise ValueError('Invalid Mercator bounds')
    a=(np.arange(n)+.5)*2*span/n-span
    x,y=np.meshgrid(cx+a,cy+a)
    lon=(x*360)%360-180
    lat=np.degrees(np.arctan(np.sinh(np.pi*(1-2*y))))
    sx,sy=Transformer.from_crs('EPSG:4326',frame.crs,always_xy=True).transform(lon,lat)
    valid=np.isfinite(sx)&np.isfinite(sy)&(y>=0)&(y<=1)
    col=np.floor(np.where(valid,(sx-frame.left)/frame.dx,-1)).astype(np.int64)
    row=np.floor(np.where(valid,(frame.top-sy)/frame.dy,-1)).astype(np.int64)
    valid &= (col>=0)&(row>=0)&(col<frame.values.shape[1])&(row<frame.values.shape[0])
    v=np.full((n,n),np.nan,np.float32);v[valid]=frame.values[row[valid],col[valid]]
    missing=np.isnan(v);wet=np.isfinite(v)
    rgba=np.zeros((n,n,4),np.uint8);rgba[wet,:3]=radar.COLORS[np.searchsorted(radar.EDGES,v[wet],side='right')];rgba[wet,3]=255
    mask=np.zeros_like(rgba);mask[missing]=[91,105,113,235];mask[missing&((np.indices((n,n)).sum(axis=0)%12)<3)]=[116,127,133,255]
    def png(a):
        b=io.BytesIO();Image.fromarray(a).save(b,format='PNG');return base64.b64encode(b.getvalue()).decode('ascii')
    return dict(png=png(rgba),mask=png(mask),coverage=round(float(np.mean(~missing)),4),echo=round(float(np.mean(wet)),4),cx=cx,cy=cy,span=span)

def key():
    if os.environ.get("METEOGATE_API_KEY"):return os.environ["METEOGATE_API_KEY"]
    try:
        from keyring.backends.Windows import WinVaultKeyring
        return WinVaultKeyring().get_password('UniversalGAEHSI.MeteoGate','api_key') or ''
    except Exception:return ''

def main():
    state=Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'UniversalGAEHSI'/'Opera078'
    client=radar.RadarClient(state/'radar_cache');frame=None;meta={};due=0
    for line in sys.stdin:
        try:
            q=json.loads(line)
            if time.monotonic()>=due:
                try:frame,meta=client.fetch(key())
                except Exception:
                    meta={'status':'FETCH FAILED; retained' if frame is not None else 'FETCH FAILED'}
                due=time.monotonic()+30
            if frame is None:raise RuntimeError('OPERA product unavailable; check network and saved API key')
            age=(radar.utcnow()-frame.stamp).total_seconds()
            out={**texture(frame,q['cx'],q['cy'],q['span']), 'age_s':max(0,age),'stamp':radar.iso(frame.stamp),'status':meta.get('status','UNKNOWN'),'source':'OPERA / Meteo France · CC BY 4.0','stale':age>900 or age< -60 or 'FAILED' in meta.get('status','').upper()}
        except Exception as e:out={'error':str(e) if isinstance(e,(ValueError,RuntimeError)) else type(e).__name__}
        print(json.dumps(out,allow_nan=False,separators=(',',':')),flush=True)
if __name__=='__main__':main()
