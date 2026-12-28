"""Synthetic GeoTIFF + actual SQLite RTree integration tests; no production files."""
import hashlib, json, math, sqlite3, tempfile, subprocess, sys
from pathlib import Path
from contextlib import closing
import numpy as np
import rasterio
from rasterio.transform import from_origin
from terrain_engine import Engine,N,VOID,FACTORS,rect,corridor

def check(condition,label):
    if not condition: raise AssertionError(label)
    print('PASS:',label,flush=True)
def build(root):
    d=root/'Database'; (d/'Tiles').mkdir(parents=True); db=d/'terrain.sqlite3'
    with closing(sqlite3.connect(db)) as c:
        c.executescript('CREATE TABLE tiles(id INTEGER PRIMARY KEY,name TEXT UNIQUE,sha TEXT,path TEXT,west REAL,south REAL,east REAL,north REAL,voids INTEGER,min_m INTEGER,max_m INTEGER); CREATE VIRTUAL TABLE bounds USING rtree(id,west,east,south,north); CREATE TABLE metadata(key TEXT PRIMARY KEY,value TEXT); INSERT INTO metadata VALUES("vertical_datum","UNVERIFIED");')
        for i,(x,y,h) in enumerate([(-1,50,-20),(0,50,100),(-1,51,200),(0,51,300)],1):
            a=np.full((N,N),h,dtype=np.int16)
            if i==2: a[1800,1800]=VOID; a[1799,1801]=700
            if i==1: a[1800,3599]=1200
            name=f'N{y:02d}{"W" if x<0 else "E"}{abs(x):03d}'
            for f in FACTORS:
                b=a if f==1 else np.pad(a,((0,(-N)%f),(0,(-N)%f)),constant_values=VOID).reshape((N+f-1)//f,f,(N+f-1)//f,f).max(axis=(1,3))
                with rasterio.open(d/'Tiles'/(name+('' if f==1 else f'_max{f}')+'.tif'),'w',driver='GTiff',width=b.shape[1],height=b.shape[0],count=1,dtype='int16',crs='EPSG:4326',nodata=VOID,transform=from_origin(x-1/7200,y+1+1/7200,f/3600,f/3600),compress='deflate') as ds: ds.write(b,1)
            c.execute('INSERT INTO tiles VALUES(?,?,?,?,?,?,?,?,?,?,?)',(i,name+'.hgt','synthetic','Tiles/'+name+'.tif',x,y,x+1,y+1,int((a==VOID).sum()),int(a[a!=VOID].min()),int(a.max())))
            c.execute('INSERT INTO bounds VALUES(?,?,?,?,?)',(i,x,x+1,y,y+1))
        c.commit()
    return db
def run():
    from terrain_client import TerrainClient
    from test_terrain import frame
    from terrain_grid import world_y, PAD
    import base64
    with tempfile.TemporaryDirectory(prefix="ehsi_071_fixture_") as tmp:
        db=build(Path(tmp)); before=hashlib.sha256(db.read_bytes()).hexdigest()
        with Engine(db) as e:
            for r in (5,10,20,40,80,160):
                d,a,b=frame(e,50.5,.5,r,512)
                check(a.max()>=700 and b.any(),f"{r} NM: real GeoTIFF maximum and void support")
            d,a,b=frame(e,50.5,0,5,512)
            check(a.max()==1200,"real GeoTIFF seam peak")
            d,a,b=frame(e,50.5,1,5,512)
            check(b.any() and (a==VOID).any(),"missing coverage and nominal edge")
            check(e.stats()["cache_bytes"]<=64*1024**2 and e.stats()["open_handles"]<=16,"bounded real raster cache")
        c=TerrainClient(sys.executable,db)
        try:
            y=float(world_y(50.5));x=(180+.5)/360
            span=5/(21600*math.cos(math.radians(50.5)))*PAD
            d=c.query(x,y,span,5)
            check("error" not in d and d["alerts"] is False,"actual private subprocess protocol")
            a=np.frombuffer(base64.b64decode(d["maxima"]),dtype="<i2")
            check(a.max()==700,"worker preserves peak")
        finally:c.close()
        check(hashlib.sha256(db.read_bytes()).hexdigest()==before,"synthetic database unchanged")
    print("REAL RASTER SYNTHETIC TESTS PASSED; NOT PRODUCTION OR EHSI FPS TEST",flush=True)
if __name__=="__main__":run()
