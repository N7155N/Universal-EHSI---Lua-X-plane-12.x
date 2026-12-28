"""Small isolated fixture verifying the mode boundary; no production files."""
import importlib.util, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import data_sources as d
p=Path(__file__).with_name("Universal_GA_EHSI_v0.7.4_External.py")
spec=importlib.util.spec_from_file_location("ehsi",p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class SourceModes(unittest.TestCase):
    def test_native_never_touches_external_providers(self):
        with tempfile.TemporaryDirectory() as tmp:
            a=SimpleNamespace(xplane_root=tmp,gpkg=None,geodata=None,openaip=None)
            # None of the production external constructors may be accessed.
            with patch.object(m,"Geography",side_effect=AssertionError("External geo touched")),patch.object(m,"IndexedGeography",side_effect=AssertionError("GeoData touched")),patch.object(m,"IndexedOpenAIP",side_effect=AssertionError("OpenAIP touched")),patch.object(m,"TerrainClient",side_effect=AssertionError("Sonny touched")),patch.object(m,"connect",side_effect=AssertionError("DB touched")):
                g,o,x,t=m.build_sources(a,d.DataChoice("native"))
                self.assertFalse(g.metadata()["available"]); self.assertFalse(o.metadata()["exists"]);self.assertFalse(x.nav_sources)
                self.assertIn("error",t.query(0,0,0,5))
                self.assertFalse(d.source_status(d.DataChoice("native"),g,o,x,t)["external_allowed"])
    def test_choice_persistence(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"choice.json"
            self.assertIsNone(d.load_choice(p))
            d.save_choice(p,d.DataChoice("hybrid",True))
            self.assertEqual(d.resolve_choice(path=p),d.DataChoice("hybrid",True))
            self.assertEqual(d.resolve_choice("native",path=p),d.DataChoice("native",False))
            self.assertEqual(d.load_choice(p),d.DataChoice("hybrid",True))
    def test_native_permission_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); p=root/"Custom Data/earth_nav.dat";p.parent.mkdir();p.write_text("synthetic")
            self.assertFalse(m.XPlaneNavOverlay(root).nav_sources)
            self.assertEqual(m.XPlaneNavOverlay(root,True).nav_sources,[p])
if __name__=="__main__":unittest.main()
