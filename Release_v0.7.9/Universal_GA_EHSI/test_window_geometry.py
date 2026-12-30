"""Synthetic native host geometry tests, no Win32/WebView required."""
from test_source_modes import m
from types import SimpleNamespace
from unittest import TestCase,main
class WindowGeometry(TestCase):
 def test_minimum(self):
  self.assertEqual((m.WINDOW_MIN_WIDTH,m.WINDOW_MIN_HEIGHT),(500,521))
  q=SimpleNamespace(x=0,y=0,width=1920,height=1080)
  self.assertEqual(m.fit_window(dict(x=20,y=20,width=500,height=521),[q]),dict(x=20,y=20,width=500,height=521))
 def test_small_saved_window_and_negative_monitor(self):
  q=SimpleNamespace(x=-1280,y=0,width=1280,height=1024)
  g=m.fit_window(dict(x=-900,y=100,width=530,height=550),[q]);self.assertEqual(g['width'],530);self.assertLess(g['x'],0)
 def test_no_monitor(self):
  g=m.fit_window(dict(x=0,y=0,width=500,height=521),[]);self.assertEqual((g['width'],g['height']),(500,521))
if __name__=='__main__': main()
