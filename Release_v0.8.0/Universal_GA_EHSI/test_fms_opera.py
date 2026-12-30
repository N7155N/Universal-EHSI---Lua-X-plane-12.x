import base64,json,unittest,threading,tempfile,importlib.util
from pathlib import Path
from types import SimpleNamespace
from http.server import ThreadingHTTPServer
from urllib.request import urlopen
from urllib.error import HTTPError
from unittest.mock import Mock
from airbus_adapter import overlay,supported,PREFIX,guidance
from opera_client import OperaClient
def enc(x):return base64.b64encode(x.encode()).decode()
class FMS(unittest.TestCase):
    def test_nav_hdg_nav(self):
        native=dict(source='NAV1',power=1,heading=115,bug=80,course=80,lateral=True,cdi=1,dme=10)
        for mode,managed,fma in [(2,1,'NAV'),(101,0,'HDG'),(2,1,'NAV')]:
            d={PREFIX+'APLateralMode':mode,PREFIX+'HDGmanaged':managed,PREFIX+'FMA1g':enc(' SPEED ALT '+fma),PREFIX+'WPT_ID':enc('FIX01'),PREFIX+'WPT_Dist':20.94,PREFIX+'WPT_ID_FO':enc('FIX01'),PREFIX+'WPT_Dist_FO':20.92}
            for side in ('pilot','copilot'):
                out=overlay(native,dict(recognized=True,fresh=True,data=d),side)
                self.assertEqual((out['source'],out['fms_mode']),('FMS',fma));self.assertEqual(out['fms_waypoint'],'FIX01')
                self.assertFalse(out['lateral']);self.assertIsNone(out['course']);self.assertIsNone(out['dme']);self.assertIsNone(out['bug'])
                self.assertAlmostEqual(out['fms_distance_nm'],20.92 if side=='copilot' else 20.94)
        self.assertEqual(native['source'],'NAV1')
    def test_fail_closed(self):
        n=dict(source='NAV1',power=1,course=15,lateral=True,cdi=.3)
        self.assertEqual(overlay(n,dict(recognized=False)),n)
        a=overlay(n,dict(recognized=True,fresh=False))
        self.assertEqual(a['fms_mode'],'UNAVAIL');self.assertIsNone(a['cdi'])
        a=overlay(n,dict(recognized=True,fresh=True,data={PREFIX+'APLateralMode':2,PREFIX+'HDGmanaged':0,PREFIX+'FMA1g':enc('HDG')}))
        self.assertEqual(a['fms_mode'],'UNVERIFIED');self.assertIsNone(a['fms_distance_nm'])
        self.assertTrue(supported('Aircraft/ToLissA320_V1p3p2/a320.acf','A320'))
        self.assertFalse(supported('Aircraft/Other/a320.acf','A320'));self.assertFalse(supported('Aircraft/ToLissA321/a321.acf','A321'))
    def test_opera_gate(self):
        p=Path(__file__).with_name('Universal_GA_EHSI_v0.8.0_External.py')
        spec=importlib.util.spec_from_file_location('ehsi',p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
        with ThreadingHTTPServer(('127.0.0.1',0),m.Handler) as server:
            server.data_choice=SimpleNamespace(external_allowed=False);server.opera=Mock()
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            url=f'http://127.0.0.1:{server.server_port}/opera/.5/.3/.005'
            try:
                with self.assertRaises(HTTPError) as cm:urlopen(url)
                self.assertEqual(cm.exception.code,403);server.opera.query.assert_not_called()
                server.data_choice.external_allowed=True;server.opera.query.return_value={'coverage':0}
                with urlopen(url) as r:self.assertEqual(json.load(r),{'coverage':0})
                server.opera.query.assert_called_once_with(.5,.3,.005)
            finally:server.shutdown();thread.join()
        self.assertIn('error',OperaClient(False).query(.5,.3,.005))
if __name__=='__main__':unittest.main(verbosity=2)
