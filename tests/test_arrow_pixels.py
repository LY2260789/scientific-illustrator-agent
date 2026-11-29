"""Opt-in Illustrator pixel, native geometry, reopening and occluder-toggle regressions."""
import json
import math
import os
from pathlib import Path
import sys
import tempfile
import unittest
import uuid

from PIL import Image

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'src'),str(ROOT/'examples')]
from illustrator.com_client import jsx_literal
from illustrator.guarded_client import GuardedIllustratorClient
from layout.occlusion import compile_spatial
from progressive_svg import export_png
from renderer.reference_checks import compare_reference
from swarm_primitives import (draw_primitive_wave, initialize_scene, plan_primitive_waves,
                              validate_scene, verify_scene)


def gallery():
    # (angle, length, width, scale, double-ended, extends past endpoint, curved)
    cases=[(0,90,8,45,0,0,0),(180,98,5,75,0,0,0),(90,75,6,55,0,0,0),(-90,78,3,90,0,0,0),
           (32,94,7,42,0,0,0),(-43,88,4,65,0,0,0),(139,90,2,90,0,0,0),(-151,82,9,40,0,0,0),
           (0,20,6,100,0,0,0),(15,95,4,65,1,0,0),(-18,66,5,45,0,1,0),(180,96,9,18,0,0,0),
           (0,89,5,40,0,0,1),(180,90,6,42,1,0,1),(0,92,3,56,0,0,2),(-10,78,4,45,0,0,3)]
    items=[dict(id='ground',kind='rect',layer='Background',x=0,y=0,width=624,height=448,fill='#314755')]
    probes=[]
    for i,(angle,length,width,scale,double,extend,curve) in enumerate(cases):
        x=78+156*(i%4); y=56+112*(i//4)
        u=(math.cos(math.radians(angle)),math.sin(math.radians(angle)))
        normal=(-u[1],u[0])
        def pt(a,b=0):
            return [x+a*u[0]+b*normal[0],y+a*u[1]+b*normal[1]]
        tail,tip=pt(-length/2),pt(length/2)
        item=dict(id='arrow_%02d'%i,kind='arrow',layer='Arrows',points=[tail,tip],
                  stroke='#F3F5F0',stroke_width=width,arrowheads=dict(start=7 if double else 0,
                  end=7,end_scale=scale,start_scale=scale,align=extend))
        if curve in (1,2):
            if curve==1:
                item['handles']=[dict(right=pt(-length/2,48)),dict(left=pt(length/2-30,-20))]
                v=(30*u[0]+20*normal[0],30*u[1]+20*normal[1])
            else:
                item['points']=[tail,pt(0,18),tip]
                item['handles']=[dict(right=pt(-38,-36)),dict(left=pt(-20,18),right=pt(18,18)),dict(left=pt(length/2,29))]
                v=(-normal[0],-normal[1])
            v=tuple(k/math.hypot(*v) for k in v)
        else:
            v=u
        if curve==3:
            item['dash']=[7,3]
        depth=width*8*scale/100
        full_width=width*8*scale/100
        if i in (3,4):
            depth,full_width=(14,17) if i==3 else (24,14)
            item['arrowheads'].update(end_length=depth,end_width=full_width)
        if extend:
            tip=[tip[0]+v[0]*depth,tip[1]+v[1]*depth]
        head_depth=min(depth,length*.75) if not extend else depth
        radius=max(width*.55,full_width/2*(head_depth/depth))
        probes.append(dict(id=item['id'],tip=tip,axis=v,depth=head_depth,radius=radius,width=width,
                           curve=curve,length=length,tail=tail,double=double,extend=extend))
        if double:
            direction=(-u[0],-u[1]) if curve==0 else (-normal[0],-normal[1])
            start_probe=dict(probes[-1],id=item['id']+'_start',tip=tail,axis=direction)
            if curve==1:
                # Independent analytic projection for this cubic in its local frame.
                # From (0,0), controls (0,48), (L-30,-20), and endpoint (L,0).
                # Locate the 60-degree turn that bounds a tip-aligned start head.
                lo,hi=0.,.5
                for _ in range(48):
                    t=(lo+hi)/2
                    dx=6*(1-t)*t*(length-30)+90*t*t
                    dy=144*(1-t)**2-408*(1-t)*t+60*t*t
                    if dy/math.hypot(dx,dy)>.5: lo=t
                    else: hi=t
                reach=144*lo*(1-lo)**2-60*(1-lo)*lo**2
                capped=min(depth,.75*reach)
                start_probe.update(depth=capped,radius=max(width*.55,radius*capped/depth))
            probes.append(start_probe)
        items.append(item)
    return dict(width=624,height=448,items=items),probes


def tip_pixels(image,probe):
    # An independent wedge oracle with a 0.3 pt margin for antialiasing.
    # The outside samples in the final 6% catch the old rectangular shaft overrun.
    tip=probe['tip']; ux,uy=probe['axis']; depth=probe['depth']; radius=probe['radius']
    scale=image.width/624
    def ink(axial,lateral):
        x=tip[0]-ux*axial-uy*lateral
        y=tip[1]-uy*axial+ux*lateral
        return image.getpixel((int(x*scale),int(y*scale)))[0]>148
    checks=[]
    for fraction in (.055,.16,.35,.60,.85):
        half=radius*fraction
        for sign in (-1,1):
            checks.append(not ink(depth*fraction,sign*(half+.38)))
            if half>.55:
                checks.append(ink(depth*fraction,sign*(half-.38)))
        if depth*fraction>.4:
            checks.append(ink(depth*fraction,0))
    checks.append(not ink(-.6,0))
    if probe['curve']!=3:  # Dashes intentionally contain gaps.
        for delta in (-.48,0,.48):
            for side in (-.25,0,.25):
                checks.append(ink(depth+delta,side*probe['width']))
    return checks


@unittest.skipUnless(os.environ.get('ILLUSTRATOR_INTEGRATION')=='1','Requires desktop Illustrator')
class ArrowPixelTests(unittest.TestCase):
    def setUp(self):
        parent=os.environ.get('ARROW_QA_DIR')
        self.folder=(Path(parent).resolve() if parent else Path(tempfile.gettempdir()))/('arrow-qa-'+uuid.uuid4().hex[:8])
        self.folder.mkdir(parents=True)
        self.report={}

    def build(self,c,scene,key):
        validate_scene(scene)
        c.create_document(scene['width'],scene['height'])
        initialize_scene(c,scene,key)
        waves=plan_primitive_waves(scene,4)
        completed=0
        for jobs in waves:
            ids=[i for job in jobs for i in job['indices']]
            completed+=len(ids)
            draw_primitive_wave(c,scene,key,ids,completed,0)
        c.execute_jsx('$.global['+jsx_literal(key)+'].releaseArrows(); delete $.global['+jsx_literal(key)+']; "done";')
        return len(waves),verify_scene(c,scene)

    def reopen(self,c,path):
        key=jsx_literal('QA_'+uuid.uuid4().hex)
        c.execute_jsx("app.activeDocument.close(SaveOptions.DONOTSAVECHANGES); 'closed';")
        c.execute_jsx("$.global["+key+"]=app.open(new File("+jsx_literal(path.as_posix())+")); 'opened';",owned_document=False)
        class Reopened:
            def execute_jsx(self,script):
                return c.execute_jsx('$.global['+key+'].activate();\n'+script,owned_document=False)
            def close(self):
                return c.execute_jsx('$.global['+key+'].close(SaveOptions.DONOTSAVECHANGES);'
                                     'delete $.global['+key+']; "closed";',owned_document=False)
        return Reopened()

    def test_batch_tips_and_reopened_geometry(self):
        scene,probes=gallery()
        with GuardedIllustratorClient() as c:
            self.report['illustrator']=c.get_version()
            waves,counts=self.build(c,scene,'GEOMETRY_QA')
            self.assertEqual(counts['geometric_arrows'],len(scene['items'])-1)
            ai=c.save_document(self.folder/'arrows.ai')
            export_png(c,self.folder/'arrows.png')
            reopened=self.reopen(c,ai)
            try:
                self.assertEqual(verify_scene(reopened,scene),counts)
                target=self.folder/'arrows-6x.png'
                reopened.execute_jsx("""(function(f){var o=new ExportOptionsPNG24();
                    o.artBoardClipping=true;o.antiAliasing=true;o.transparency=false;
                    o.horizontalScale=o.verticalScale=600;
                    app.activeDocument.exportFile(new File(f),ExportType.PNG24,o);return 'ok';})("""+jsx_literal(target.as_posix())+');')
                rows=[]
                with Image.open(target) as img:
                    pixels=img.convert('RGB')
                    for probe in probes:
                        checks=tip_pixels(pixels,probe)
                        rows.append(dict(id=probe['id'],checks=len(checks),passed=sum(checks)))
                self.report.update(counts=counts,waves=waves,arrows=rows,reopened=True)
                (self.folder/'report.json').write_text(json.dumps(self.report,indent=2))
                self.assertEqual([r for r in rows if r['checks']!=r['passed']],[])
            finally:
                if c.available:
                    reopened.close()

    def test_prism_hide_restore(self):
        fixture=ROOT/'examples/specs/occluded_prism.json'
        scene=compile_spatial(json.loads(fixture.read_text()))
        with GuardedIllustratorClient() as c:
            waves,counts=self.build(c,scene,'PRISM_QA')
            ai=c.save_document(self.folder/'prism.ai')
            reopened=self.reopen(c,ai)
            try:
                self.assertEqual(verify_scene(reopened,scene),counts)
                def capture(name):
                    path=self.folder/name
                    export_png(reopened,path)
                    return path
                original=capture('prism.png')
                checks=compare_reference(scene,original,fixture.with_name('occluded_prism_reference.png'))
                self.assertTrue(all(row['passed'] for row in checks))
                def toggle(hidden):
                    return reopened.execute_jsx("""(function(h){var d=app.activeDocument;
                        d.groupItems.getByName('SCI_GROUP_Prism').hidden=h;
                        d.pathItems.getByName('SCI_PATH_particle').hidden=h;
                        return d.pathItems.getByName('SCI_PATH_horizontal_flow').uuid;})("""+hidden+');')
                identity=toggle('true')
                exposed=capture('exposed.png')
                self.assertEqual(toggle('false'),identity)
                with Image.open(exposed) as img:
                    pixels=img.convert('RGB')
                    for x in range(135,271):
                        self.assertEqual(pixels.getpixel((x,120)),(243,245,240))
                self.assertEqual(verify_scene(reopened,scene),counts)
                restored=capture('restored.png')
                with Image.open(restored) as a, Image.open(original) as b:
                    self.assertEqual(a.tobytes(),b.tobytes())
                (self.folder/'report.json').write_text(json.dumps(dict(illustrator=c.get_version(),waves=waves,
                    counts=counts,reference=checks,occlusions=len(scene['occlusions']),same_uuid=identity,
                    exposed_pixels=136,restored_pixels_identical=True),indent=2))
            finally:
                if c.available:
                    reopened.close()
