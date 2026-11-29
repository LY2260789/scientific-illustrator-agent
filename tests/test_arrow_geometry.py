"""Geometry invariants independent of the COM bridge and desktop Illustrator."""
import math
from pathlib import Path
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'src'),str(ROOT/'examples')]
from layout.arrow_geometry import build_arrow
from swarm_primitives import installation_script
from test_arrow_pixels import gallery,tip_pixels
from PIL import Image, ImageDraw


class ArrowGeometryTests(unittest.TestCase):
    def test_rotation_and_shoulder_dimensions(self):
        for angle in range(0,360,11):
            u=(math.cos(math.radians(angle)),math.sin(math.radians(angle)))
            n=(-u[1],u[0])
            def xy(t,s):
                return (14+t*u[0]+s*n[0],26+t*u[1]+s*n[1])
            knots=build_arrow([xy(0,0),xy(30,0),xy(100,0)],8,end=(24,13))['outline']
            actual=[k['anchor'] for k in knots]
            for t,s in [(0,4),(76,4),(76,13),(100,0),(76,-13),(76,-4),(0,-4)]:
                self.assertTrue(any(math.dist(xy(t,s),p)<1e-7 for p in actual))
            self.assertEqual(len(actual),7)

    def test_polyline_join_and_double_outline(self):
        knots=build_arrow([(0,0),(70,0),(70,80)],4,(10,6),(18,8))['outline']
        self.assertEqual(len(knots),12)
        for point in [(0,0),(70,80),(68,2),(72,-2)]:
            self.assertTrue(any(math.dist(point,k['anchor'])<1e-7 for k in knots))

    def test_short_double_and_extended_head(self):
        for length in (1,3,8,15):
            knots=build_arrow([(0,0),(length,0)],3,(8,5),(8,5))['outline']
            self.assertTrue(all(0<=k['anchor'][0]<=length for k in knots))
            self.assertEqual(len(knots),10)
        knots=build_arrow([(0,0),(10,0)],4,end=(8,5),extend=True)['outline']
        self.assertIn((18,0),[k['anchor'] for k in knots])

    def test_curve_has_native_handles_and_trimmed_dashed_endpoint(self):
        handles=[dict(right=(10,60)),dict(left=(72,30))]
        geom=build_arrow([(0,0),(100,0)],5,end=(16,8),handles=handles,dashed=True)
        base=geom['shaft'][-1]['anchor']
        tip=geom['heads'][0][1]
        target=(28,-30)
        self.assertAlmostEqual(math.dist(base,tip),16)
        self.assertAlmostEqual((tip[0]-base[0])*target[1]-(tip[1]-base[1])*target[0],0)
        self.assertTrue(any(k['anchor']!=k['right'] for k in geom['shaft']))

    def test_no_action_in_generated_command(self):
        scene,_=gallery()
        script=installation_script(scene,'TEST')
        for command in ('app.doScript','app.loadAction','app.unloadAction'):
            self.assertNotIn(command,script)

    def test_pixel_oracle_rejects_rectangular_shaft_to_tip(self):
        _,probes=gallery()
        probe=probes[0]
        image=Image.new('RGB',(624*6,448*6),'black')
        draw=ImageDraw.Draw(image)
        x,y=probe['tip']; t=probe['depth']; r=probe['radius']; w=probe['width']/2
        draw.polygon([(int(a*6),int(b*6)) for a,b in [(x,y),(x-t,y-r),(x-t,y+r)]],fill='white')
        draw.rectangle((int(probe['tail'][0]*6),int((y-w)*6),int(x*6),int((y+w)*6)),fill='white')
        self.assertFalse(all(tip_pixels(image,probe)))
