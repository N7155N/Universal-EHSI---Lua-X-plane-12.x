"""Synthetic tests; no production files opened."""
import base64, math, tempfile, pathlib, unittest, sys, json
import numpy as np
from terrain_grid import max_grid, world_y, LEVELS, VOID, PAD
from terrain_client import TerrainClient

class Fixture:
    def __init__(self,tiles,peaks=(),voids=()):
        self.rows=[dict(west=x,south=y,east=x+1,north=y+1,voids=int(bool(voids))) for x,y in tiles]
        self.peaks=peaks;self.voids=voids
    def tiles(self,box):
        w,s,e,n=box
        return [t for t in self.rows if t['west']<=e and t['east']>=w and t['south']<=n and t['north']>=s]
    def read(self,t,f,r0,r1,c0,c1):
        x,y=t['west'],t['south']
        a=np.full((r1-r0,c1-c0),-35,dtype=np.int16)
        for xx,yy,r,c,v in self.peaks:
            if (xx,yy)==(x,y) and r0<=r//f<r1 and c0<=c//f<c1:a[r//f-r0,c//f-c0]=v
        if f==1:
            for xx,yy,r,c in self.voids:
                if (xx,yy)==(x,y) and r0<=r<r1 and c0<=c<c1:a[r-r0,c-c0]=VOID
        return a

def frame(e,lat,lon,r,size=48):
    cx=(lon+180)/360;cy=float(world_y(lat));span=r/(21600*max(.15,math.cos(math.radians(lat))))*PAD
    d=max_grid(e,cx,cy,span,r,size)
    a=np.frombuffer(base64.b64decode(d['maxima']),dtype='<i2').reshape(size,size)
    b=np.frombuffer(base64.b64decode(d['unknown']),dtype='uint8').reshape(size,size)
    return d,a,b

class Tests(unittest.TestCase):
    def test_all_supported_levels_peak_and_hidden_void(self):
        tiles=[(x,y) for x in range(-5,1) for y in range(48,54)]
        for r,f in LEVELS.items():
            d,a,b=frame(Fixture(tiles,[(-2,50,1800,1800,2400)],[(-2,50,1802,1802)]),50.5,-1.5,r)
            self.assertEqual(d['factor'],f);self.assertEqual(a.max(),2400);self.assertTrue(b.any())
            self.assertFalse(d['alerts']);self.assertEqual(d['datum'],'UNVERIFIED')
    def test_missing_and_negative(self):
        d,a,b=frame(Fixture([(-2,50)]),50.5,-1.5,5)
        self.assertTrue((a==-35).all());self.assertFalse(b.any())
        d,a,b=frame(Fixture([]),50.5,-1.5,5)
        self.assertTrue((a==VOID).all());self.assertTrue(b.all())
    def test_seam_takes_higher(self):
        e=Fixture([(-2,50),(-1,50)],[(-2,50,1800,3600,61),(-1,50,1800,0,99)])
        d,a,b=frame(e,50.5,-1,5)
        self.assertEqual(a.max(),99);self.assertFalse(b.any())
        d,a,b=frame(Fixture([(-2,50)],[(-2,50,1800,3600,61)]),50.5,-1,5)
        self.assertEqual(a.max(),61);self.assertTrue(b.any())
    def test_unsupported_and_missing_runtime(self):
        with self.assertRaises(ValueError):max_grid(Fixture([]),.5,.5,.01,160)
        c=TerrainClient(pathlib.Path('nonexistent-python'),pathlib.Path('nonexistent-db'))
        self.assertIn('error',c.query(.5,.5,.01,5));c.close()
    def test_four_tile_corner(self):
        e=Fixture([(-2,50),(-1,50),(-2,51),(-1,51)],
          [(-2,50,0,3600,20),(-1,50,0,0,30),(-2,51,3600,3600,40),(-1,51,3600,0,55)])
        d,a,b=frame(e,51,-1,5)
        self.assertEqual(a.max(),55);self.assertFalse(b.any())
    def test_clipped_padding(self):
        # At edge of nominal tile, no coverage is invented from padded MAX cells.
        e=Fixture([(-2,50)],[(-2,50,1800,3600,150)])
        d,a,b=frame(e,50.5,-1,10)
        self.assertTrue((a[:,-1]==VOID).all());self.assertTrue(b[:,-1].all())
    def test_full_size(self):
        d,a,b=frame(Fixture([(-2,50)],[(-2,50,1800,1800,100)]),50.5,-1.5,5,512)
        self.assertEqual(a.shape,(512,512));self.assertEqual(a.max(),100);self.assertFalse(b.any())
if __name__=='__main__':unittest.main(verbosity=2)
