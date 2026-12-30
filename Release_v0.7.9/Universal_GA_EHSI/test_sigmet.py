import unittest, time, json, threading, importlib.util
from pathlib import Path
from types import SimpleNamespace
from http.server import ThreadingHTTPServer
from urllib.request import urlopen
from urllib.error import HTTPError
from unittest.mock import Mock
from sigmet_client import parse,SigmetClient,utc_seconds,geometry
START='2026-12-30T10:00:00Z';END='2026-12-30T12:00:00Z';NOW=utc_seconds('2026-12-30T11:00:00Z')
def feature(hazard='TS',**props):
    return dict(type='Feature',properties=dict(hazard=hazard,icaoId='TEST',firId='TEST',seriesId='1',sigmetType='OBS',qualifier='EMBD',validTimeFrom=START,validTimeTo=END,**props),geometry=dict(type='Polygon',coordinates=[[[1,45],[2,45],[2,46],[1,45]]]))
def doc(*items):return dict(type='FeatureCollection',features=list(items))
class Tests(unittest.TestCase):
    def test_parse(self):
        f=feature(top=30000);r,b=parse(doc(f,f,feature('TURB'),feature('CONV',top=40000)),NOW)
        self.assertEqual(len(r),2);self.assertEqual(b,0);self.assertIsNone(r[0]['base']);self.assertEqual(r[0]['top'],30000)
        self.assertEqual(parse(doc(f),utc_seconds(END))[0],[])
        f['geometry']['coordinates'][0][0]=[999,45];self.assertEqual(parse(doc(f),NOW),([],1))
        with self.assertRaises(ValueError):parse({'status':'error'},NOW)
    def test_multipolygon(self):
        f=feature();f['geometry']={'type':'MultiPolygon','coordinates':[[[[179,1],[181,1],[181,2],[179,1]]],[[[1,45],[2,45],[2,46],[1,45]]]]}
        self.assertEqual(len(parse(doc(f),NOW)[0][0]['polygons']),2)
    def test_cache_and_failure(self):
        mono=[0];clock=[NOW];fetch=Mock(side_effect=[doc(feature()),doc(),OSError()])
        c=SigmetClient(True,fetch,lambda:clock[0],lambda:mono[0])
        self.assertEqual(len(c.query()['features']),1);mono[0]=59;c.query();self.assertEqual(fetch.call_count,1)
        mono[0]=60;self.assertEqual(c.query()['features'],[]);mono[0]=120;self.assertEqual(c.query()['state'],'unavailable');self.assertEqual(c.query()['features'],[])
        c=SigmetClient(False,fetch);self.assertEqual(c.query()['state'],'excluded');self.assertEqual(fetch.call_count,3)
    def test_route_gate(self):
        p=Path(__file__).with_name('Universal_GA_EHSI_v0.7.9_External.py')
        spec=importlib.util.spec_from_file_location('ehsi',p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
        with ThreadingHTTPServer(('127.0.0.1',0),m.Handler) as server:
            server.data_choice=SimpleNamespace(external_allowed=False);server.sigmet=Mock()
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            url=f'http://127.0.0.1:{server.server_port}/sigmet'
            try:
                with self.assertRaises(HTTPError) as cm:urlopen(url)
                self.assertEqual(cm.exception.code,403);server.sigmet.query.assert_not_called()
                server.data_choice.external_allowed=True;server.sigmet.query.return_value={'state':'current','features':[]}
                with urlopen(url) as r:self.assertEqual(json.load(r)['state'],'current')
            finally:server.shutdown();thread.join()
if __name__=='__main__':unittest.main(verbosity=2)
