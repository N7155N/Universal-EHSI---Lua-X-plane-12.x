import unittest, tempfile, datetime as dt, json, threading, urllib.parse, shutil
from pathlib import Path
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import patch
import h5py,numpy as np
from pyproj import CRS,Transformer
import radar,fms

class RadarTests(unittest.TestCase):
    def fixture(self,p,stamp):
        crs=CRS.from_proj4("+proj=laea +lat_0=51.5 +lon_0=0 +datum=WGS84 +units=m")
        t=Transformer.from_crs(crs,"EPSG:4326",always_xy=True)
        with h5py.File(p,"w") as f:
            f.create_group("what").attrs.update({"object":"COMP","date":stamp.strftime("%Y%m%d"),"time":stamp.strftime("%H%M%S")})
            where=f.create_group("where");where.attrs.update({"projdef":crs.to_proj4(),"xsize":64,"ysize":64,"xscale":1000,"yscale":1000})
            for k,x,y in [("UL",-32000,32000),("UR",32000,32000),("LL",-32000,-32000),("LR",32000,-32000)]:
                lon,lat=t.transform(x,y);where.attrs[k+"_lon"]=lon;where.attrs[k+"_lat"]=lat
            d=f.create_group("dataset1");d.create_group("what").attrs.update({"product":"MAX","prodname":"synthetic"})
            g=d.create_group("data1");g.create_group("what").attrs.update({"quantity":"DBZH","gain":.5,"offset":-32,"nodata":255,"undetect":0})
            raw=np.full((64,64),100,dtype=np.uint8);raw[:,:16]=255;raw[:,16:32]=0;g.create_dataset("data",data=raw)
    def test_geometry_scale_and_masks(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"test.h5";now=radar.utcnow().replace(microsecond=0);self.fixture(p,now)
            f=radar.read_odim(p);self.assertEqual(f.stamp,now);self.assertTrue(np.isnan(f.values[0,0]));self.assertTrue(np.isneginf(f.values[0,20]));self.assertEqual(f.values[0,40],18)
            im,m=radar.render(f,51.5,0,10,128);self.assertGreater(m["dry_pct"],0);self.assertGreater(m["echo_pct"],0);self.assertEqual(im.size,(128,128))
            _,outside=radar.render(f,0,0,10,128);self.assertEqual(outside["coverage_pct"],0)
            with h5py.File(p,"r+") as h:h["where"].attrs["xscale"]=2000
            with self.assertRaises(ValueError):radar.read_odim(p)
    def test_link_and_cache(self):
        n=radar.utcnow().replace(second=0,microsecond=0);stamp=n.strftime("%Y%m%dT%H%M");name=f"OPERA@{stamp}@0@DBZH.h5";url=f"https://{radar.S3}/openradar-24h/{n:%Y/%m/%d}/OPERA/COMP/{name}"
        payload={"links":[{"href":url},{"href":url.replace(radar.S3,"wrong.example")},{"href":url+"?apikey=bad"}]}
        self.assertEqual(len(radar.select_links(payload,n)),1)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"fixture.h5";self.fixture(p,n)
            c=radar.RadarClient(Path(d)/"cache");writes=[]
            def get(u,key="",limit=radar.MAX_BYTES):
                if u==url:writes.append(u);self.assertEqual(key,"");return p.read_bytes(),{}
                self.assertEqual(key,"secret");return json.dumps(payload).encode(),{}
            with patch("radar.get",get):
                f,m=c.fetch("secret");self.assertEqual(m["status"],"LIVE");_,m=c.fetch("secret");self.assertEqual(m["download_ms"],0);self.assertEqual(len(writes),1)
            with patch("radar.get",side_effect=RuntimeError("network stopped secret")):
                _,m=c.fetch("secret");self.assertIn("RETAINED CACHE",m["status"]);self.assertNotIn("secret",m["error"])
            _,m=c.load_cached();self.assertIn("LOCAL CACHE",m["status"])
    def test_palette_boundaries(self):
        self.assertEqual(np.searchsorted(radar.EDGES,[-10,0,5,10,15,20,25,30,35,80],side="right").tolist(),[0,1,2,3,4,5,6,7,8,8])

class FMS(unittest.TestCase):
    def test_read_only_discovery_capture(self):
        rows=[{"id":1,"name":"AirbusFBW/UnknownEnum","value_type":"int"},{"id":2,"name":"laminar/B738/autopilot/lnav_status","value_type":"int"},{"id":3,"name":"sim/cockpit2/autopilot/gpss_status","value_type":"int"},{"id":4,"name":"other/ref","value_type":"float"}]
        requests=[]
        class H(BaseHTTPRequestHandler):
            def log_message(self,*a):pass
            def do_GET(self):
                requests.append(self.path);u=urllib.parse.urlsplit(self.path);q=urllib.parse.parse_qs(u.query)
                if u.path.endswith("/count"):data=len(rows)
                elif u.path.endswith("/datarefs"):data=[r for r in rows if r["name"] in q.get("filter[name]",[x["name"] for x in rows])]
                elif u.path.endswith("/value"):data=2
                else:self.send_error(404);return
                self.send_response(200);self.end_headers();self.wfile.write(json.dumps({"data":data}).encode())
        with HTTPServer(("127.0.0.1",0),H) as server:
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            try:
                i=fms.Inspector(server.server_port);refs,count=i.discover();self.assertEqual(count,4);self.assertEqual(len(refs),3)
                s=i.capture(refs,"NAV active");self.assertEqual(len(s["rows"]),3);self.assertTrue(all(r["value"]==2 for r in s["rows"]));self.assertTrue(all("semantics unverified" in r["status"] for r in s["rows"]))
                with tempfile.TemporaryDirectory() as d:
                    p=Path(d)/"out.json";fms.export(p,[s],refs);self.assertTrue(p.with_suffix(".csv").exists())
            finally:server.shutdown();thread.join()
if __name__=="__main__":unittest.main(verbosity=2)
