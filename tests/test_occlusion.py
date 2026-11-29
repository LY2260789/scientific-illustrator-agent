"""Spatial constraints, conservative completion and reference landmark checks."""
import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'src'), str(ROOT/'examples')]
from layout.occlusion import compile_spatial
from renderer.reference_checks import compare_reference
from swarm_primitives import validate_scene, plan_primitive_waves, write_commands
from PIL import Image

FIXTURE = ROOT/'examples/specs/occluded_prism.json'
REFERENCE = FIXTURE.with_name('occluded_prism_reference.png')


class SpatialTests(unittest.TestCase):
    def setUp(self):
        self.scene = json.loads(FIXTURE.read_text(encoding='utf8'))
        self.items = {item['id']:item for item in self.scene['items']}
        self.flow = self.items['horizontal_flow']

    def test_plan_preserves_identity_inputs_and_is_repeatable(self):
        before = copy.deepcopy(self.scene)
        result = compile_spatial(self.scene)
        self.assertEqual(self.scene, before)
        self.assertEqual(compile_spatial(result), result)
        self.assertEqual([i['id'] for i in result['items']], list(self.items))
        ordered = [result['items'][i]['id'] for i in result['stack_order']]
        for rel in self.scene['occlusions']:
            self.assertLess(ordered.index(rel['back']),ordered.index(rel['front']))
        self.assertEqual(next(i for i in result['items'] if i['id']=='horizontal_flow')['points'],
                         [[25,120],[130,120],[272,120],[369,120]])
        validate_scene(result)

    def test_same_plan_applies_to_spatial_waves_and_command_replay(self):
        result = compile_spatial(self.scene)
        waves = plan_primitive_waves(self.scene, 4)
        ids = [i for w in waves for job in w for i in job['indices']]
        self.assertEqual(sorted(ids),list(range(len(self.items))))
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp)/'commands.jsx'
            write_commands(self.scene,file,4,2)
            self.assertIn('"stack_order": '+json.dumps(result['stack_order']),file.read_text(encoding='utf8'))

    def test_missing_self_and_cyclic_relations(self):
        for back,front in [('no-such-id','particle'),('particle','particle'),('particle','field')]:
            with self.subTest(back=back,front=front):
                scene=copy.deepcopy(self.scene)
                scene['occlusions'].append(dict(back=back,front=front))
                with self.assertRaises(ValueError):compile_spatial(scene)

    def test_cycle_between_containers_even_when_leaf_graph_is_acyclic(self):
        self.scene['occlusions']=[dict(back='rising_flow',front='front_face'),dict(back='side_face',front='horizontal_flow')]
        with self.assertRaisesRegex(ValueError,'Incompatible stacking'):
            compile_spatial(self.scene)

    def test_unsupported_translucent_missing_and_narrow_cover(self):
        for change in [dict(opacity=70),dict(fill=None),dict(radius=20),dict(height=3,y=119)]:
            scene=copy.deepcopy(self.scene)
            next(i for i in scene['items'] if i['id']=='front_face').update(change)
            with self.subTest(change=change),self.assertRaisesRegex(ValueError,'Unproven'):
                compile_spatial(scene)

    def test_gap_between_two_opaque_faces(self):
        self.items['front_face']['width']-=2
        with self.assertRaisesRegex(ValueError,'Unproven'):compile_spatial(self.scene)

    def test_ambiguous_or_reversed_evidence_is_rejected(self):
        for runs in [[[[25,120],[130,120]],[[272,126],[369,120]]],
                     [[[130,120],[25,120]],[[272,120],[369,120]]]]:
            self.flow['completion']['visible_runs']=runs
            with self.assertRaisesRegex(ValueError,'collinear'):compile_spatial(self.scene)
        self.flow['completion']['evidence']=None
        with self.assertRaisesRegex(ValueError,'evidence'):compile_spatial(self.scene)

    def test_closed_or_mismatched_geometry_is_rejected(self):
        self.flow['points']=[[25,120],[369,120]]
        with self.assertRaisesRegex(ValueError,'disagree'):compile_spatial(self.scene)
        self.flow['closed']=True
        with self.assertRaisesRegex(ValueError,'open stroked'):compile_spatial(self.scene)

    def test_ellipse_accepts_interior_bridge_but_not_bounding_box_corner(self):
        self.scene['occlusions']=[dict(back='horizontal_flow',front='particle')]
        self.flow['completion']['visible_runs']=[[[30,122],[216,122]],[[249,122],[369,122]]]
        compile_spatial(self.scene)
        self.flow['completion']['visible_runs']=[[[30,102],[216,102]],[[249,102],[369,102]]]
        with self.assertRaisesRegex(ValueError,'Unproven'):compile_spatial(self.scene)

    def test_legacy_scene_is_unchanged(self):
        scene=json.loads((ROOT/'examples/soc_graphical_abstract/scene.json').read_text(encoding='utf8'))
        self.assertIs(compile_spatial(scene),scene)

    def test_reference_check_detects_wrong_crossing(self):
        with tempfile.TemporaryDirectory() as tmp:
            output=Path(tmp)/'wrong.png'
            with Image.open(REFERENCE) as im:
                im.putpixel((83,120),(255,255,255));im.save(output)
            checks=compare_reference(self.scene,output,REFERENCE)
            self.assertEqual([c['label'] for c in checks if not c['passed']],['crossing foreground arrow'])

if __name__=='__main__':
    unittest.main()
