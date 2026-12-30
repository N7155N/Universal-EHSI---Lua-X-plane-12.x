"""Projection and RGBA fixture, with real pyproj and Pillow. No network."""
import base64,io,unittest,math
import numpy as np
from PIL import Image
from pyproj import CRS, Transformer
from opera_radar import Frame, utcnow, COLORS
from opera_worker import texture
class Texture(unittest.TestCase):
    def test_north_up_and_coverage(self):
        # 64 km fixture centred on London, four north-up vertical stripes.
        crs=CRS.from_proj4('+proj=laea +lat_0=51.5 +lon_0=0 +datum=WGS84 +units=m')
        vals=np.full((64,64),18,np.float32);vals[:,:16]=np.nan;vals[:,16:32]=-np.inf;vals[:32,48:]=32
        frame=Frame(utcnow(),vals,crs,-32000,32000,1000,1000,'fixture','synthetic')
        cy=(1-math.asinh(math.tan(math.radians(51.5)))/math.pi)/2
        out=texture(frame,.5,cy,.001,128)
        def pixels(k):return np.array(Image.open(io.BytesIO(base64.b64decode(out[k]))))
        rgba,mask=pixels('png'),pixels('mask')
        self.assertEqual(rgba.shape,(128,128,4))
        self.assertGreater(np.count_nonzero(mask[:,:,3]),0)
        self.assertGreater(np.count_nonzero((rgba[:,:,3]==0)&(mask[:,:,3]==0)),0)
        self.assertTrue((rgba[:,:,:3]==COLORS[4]).all(axis=2).any())
        self.assertTrue((rgba[:64,:,:3]==COLORS[7]).all(axis=2).any())
        self.assertFalse((rgba[64:,:,:3]==COLORS[7]).all(axis=2).any())
        self.assertEqual(texture(frame,.1,.5,.001,128)['coverage'],0)
        self.assertTrue(0<out['coverage']<1)
        self.assertFalse(np.any((rgba[:,:,3]>0)&(mask[:,:,3]>0)))
        with self.assertRaises(ValueError):texture(frame,.5,.5,1)
if __name__=='__main__':unittest.main(verbosity=2)
