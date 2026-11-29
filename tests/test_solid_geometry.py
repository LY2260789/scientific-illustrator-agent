"""Regression cases for 3D topology, camera geometry and the Artwork compiler."""
from collections import Counter
import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'src'), str(ROOT/'examples')]
from layout.occlusion import compile_spatial
from layout.solid_geometry import Camera, _arrow_profile, _extrusion, _face_order, _visible_faces
from swarm_primitives import plan_primitive_waves, validate_scene


def fixture():
    return json.loads((ROOT/'examples/specs/projected_solids.json').read_text(encoding='utf-8'))


class SolidGeometryTests(unittest.TestCase):
    def test_camera_foreshortens_in_perspective_and_preserves_scale_in_ortho(self):
        spec = dict(eye=[0, 0, 0], target=[0, 0, 1], center=[100, 50], scale=20)
        ortho = Camera.from_spec(dict(spec, up=[0, 1, 0]))
        perspective = Camera.from_spec(dict(spec, up=[0, 1, 0], projection='perspective'))
        near, far = (1, 2, 10), (1, 2, 20)
        self.assertEqual(ortho.project(ortho.to_view(near)), [80, 10])
        self.assertEqual(ortho.project(ortho.to_view(near)), ortho.project(ortho.to_view(far)))
        self.assertEqual(perspective.project(perspective.to_view(near)), [98, 46])
        self.assertEqual(perspective.project(perspective.to_view(far)), [99, 48])

    def test_welded_arrow_tip_and_closed_manifold(self):
        solid = dict(fixture()['solids'][0], origin=[0, 0, 0], axis=[0, 2, 0])
        vertices, faces = _extrusion(solid)
        self.assertEqual(vertices[10], (0, 220, 5.5))
        self.assertEqual(vertices[3], (0, 220, -5.5))
        self.assertEqual(len(faces['top']), 7)
        edges = Counter(tuple(sorted((a, b))) for face in faces.values()
                        for a, b in zip(face, face[1:]+face[:1]))
        self.assertTrue(all(count == 2 for count in edges.values()))
        self.assertEqual(len(vertices) - len(edges) + len(faces), 2)

    def test_curved_shaft_has_a_welded_head_tangent_and_mirrors(self):
        # Quarter-circle centerline with radius 40. Its neck is (40, 40)
        # and its head extends along the positive y tangent.
        import math
        length = math.pi*20 + 23
        left = _arrow_profile(length, 4, 23, 9, 90)
        right = _arrow_profile(length, 4, 23, 9, -90)
        tip = len(left)//2
        self.assertAlmostEqual(left[tip][0], 40)
        self.assertAlmostEqual(left[tip][1], 63)
        for (x, y), (mirrored_x, mirrored_y) in zip(left, reversed(right)):
            self.assertAlmostEqual(x, mirrored_x)
            self.assertAlmostEqual(y, -mirrored_y)
        scene = json.loads((ROOT/'examples/specs/projected_curved_arrow.json').read_text(encoding='utf-8'))
        validate_scene(scene)
        compiled = compile_spatial(scene)
        self.assertTrue(any(item['id']=='Arc__top' and len(item['points'])>25 for item in compiled['items']))
        scene['solids'][0].update(length=65, turn_degrees=150)
        with self.assertRaisesRegex(ValueError, 'bend radius'):
            validate_scene(scene)

    def test_visibility_reverses_cap_and_orders_overlapping_shoulder(self):
        scene = fixture()
        arrow = scene['solids'][0]
        spec = scene['camera']
        above = Camera.from_spec(spec)
        below = Camera.from_spec(dict(spec, eye=[165, -310, -220]))
        self.assertIn('top', {f.name for f in _visible_faces(arrow, above)})
        self.assertNotIn('bottom', {f.name for f in _visible_faces(arrow, above)})
        self.assertIn('bottom', {f.name for f in _visible_faces(arrow, below)})
        # Looking from the tail with the eye inside the extrusion's height
        # hides both caps, and part of the shaft falls over a shoulder.
        shoulder = Camera.from_spec(dict(spec, eye=[-400, -130, 2], projection='perspective'))
        faces = _visible_faces(arrow, shoulder)
        self.assertTrue(all(face.name.startswith('side_') for face in faces))
        self.assertIn(('side_4', 'side_0'), list(_face_order(faces, shoulder)))

    def test_compiler_keeps_complete_faces_and_semantic_group_order(self):
        scene = fixture()
        source = copy.deepcopy(scene)
        planned = compile_spatial(scene)
        self.assertEqual(scene, source)
        self.assertEqual(compile_spatial(planned), planned)
        validate_scene(scene)
        faces = [item for item in planned['items'] if item.get('group') == 'Solid_Flow']
        cap = next(face for face in faces if face['id'] == 'Flow__top')
        self.assertEqual(len(cap['points']), 7)
        self.assertTrue(all('stroke' not in face and face['closed'] for face in faces))
        ordered = [planned['items'][i]['id'] for i in planned['stack_order']]
        self.assertLess(max(ordered.index(face['id']) for face in faces),
                        min(i for i, item in enumerate(ordered) if item.startswith('Block__')))
        waves = plan_primitive_waves(scene, 4)
        self.assertEqual(sorted(i for wave in waves for job in wave for i in job['indices']),
                         list(range(len(planned['items']))))

    def test_invalid_pose_dimensions_perspective_and_relations_are_rejected(self):
        for field, value in [('normal', [1, 0, 0]), ('length', 44), ('head_width', 19),
                             ('origin', [0, False, 0])]:
            with self.subTest(field=field):
                scene = fixture()
                scene['solids'][0][field] = value
                with self.assertRaises(ValueError):
                    validate_scene(scene)
        scene = fixture()
        scene['camera'].update(projection='perspective', eye=[0, 0, 5], up=[0, 1, 0])
        with self.assertRaisesRegex(ValueError, 'near plane'):
            validate_scene(scene)
        scene = fixture()
        scene['occlusions'].append(dict(back='Block', front='Flow'))
        with self.assertRaisesRegex(ValueError, 'Incompatible stacking'):
            validate_scene(scene)

    def test_bad_text_layout_fails_before_com(self):
        for key, value in [('text', ['Recycled', 'nutrients']), ('leading', 0), ('paragraph_align', 'middle')]:
            scene = fixture()
            scene['items'][0][key] = value
            with self.assertRaises(ValueError):
                validate_scene(scene)
