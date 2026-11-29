"""Project closed, opaque extrusions into editable Artwork faces."""
from __future__ import annotations

from dataclasses import dataclass
import math
import re

EPS = 1e-7


def _vec(value, size, name):
    if not isinstance(value, (list, tuple)) or len(value) != size:
        raise ValueError(f'{name} requires {size} coordinates')
    for coordinate in value:
        if type(coordinate) not in (int, float) or not math.isfinite(coordinate):
            raise ValueError(f'{name} requires finite numeric coordinates')
    return tuple(value)


def _sub(a, b):
    return tuple(x-y for x, y in zip(a, b))


def _dot(a, b):
    return sum(x*y for x, y in zip(a, b))


def _cross(a, b):
    x, y, z = a
    u, v, w = b
    return (y*w-z*v, z*u-x*w, x*v-y*u)


def _unit(a):
    length = math.hypot(*a)
    if length <= EPS:
        raise ValueError('Projection and solid axes must be nonzero and nonparallel')
    return tuple(x/length for x in a)


def _positive(value, name):
    value, = _vec([value], 1, name)
    if value <= EPS:
        raise ValueError(f'{name} must be positive')
    return value


def _arrow_profile(length, half_width, head, spread, turn):
    if head >= length or spread <= half_width:
        raise ValueError('The arrow needs a positive shaft length and a wider head')
    neck = length-head
    if not turn:
        return [(0, -half_width), (neck, -half_width), (neck, -spread), (length, 0),
                (neck, spread), (neck, half_width), (0, half_width)]
    angle = math.radians(abs(turn))
    direction = math.copysign(1, turn)
    radius = neck / angle
    if radius <= spread:
        raise ValueError('The bend radius must exceed half the head width')
    divisions = math.ceil(abs(turn)/5)

    def point(theta, offset):
        r = radius - direction*offset
        # Use a stable form of 1-cos(theta) for shallow bends.
        return (r*math.sin(theta), offset*math.cos(theta) + direction*2*radius*math.sin(theta/2)**2)

    x, y = point(angle, 0)
    tip = (x + head*math.cos(angle), y + head*direction*math.sin(angle))
    right = [point(angle*i/divisions, -half_width) for i in range(divisions+1)]
    left = [point(angle*i/divisions, half_width) for i in range(divisions, -1, -1)]
    return right + [point(angle, -spread), tip, point(angle, spread)] + left


@dataclass(frozen=True)
class Camera:
    eye: tuple
    axes: tuple
    center: tuple
    scale: float
    projection: str
    near: float

    @classmethod
    def from_spec(cls, spec):
        projection = spec.get('projection', 'orthographic')
        if projection not in ('orthographic', 'perspective'):
            raise ValueError('Use orthographic or perspective projection')
        eye = _vec(spec['eye'], 3, 'eye')
        forward = _unit(_sub(_vec(spec['target'], 3, 'target'), eye))
        right = _unit(_cross(forward, _vec(spec.get('up', [0, 0, 1]), 3, 'up')))
        down = _cross(forward, right)
        return cls(eye, (right, down, forward), _vec(spec['center'], 2, 'center'),
                   _positive(spec['scale'], 'scale'), projection,
                   _positive(spec.get('near', 0.01), 'near'))

    def to_view(self, point):
        return tuple(_dot(axis, _sub(point, self.eye)) for axis in self.axes)

    def project(self, point):
        x, y, z = point
        if self.projection == 'perspective' and z < self.near:
            raise ValueError('Solid crosses the perspective near plane')
        scale = self.scale/z if self.projection == 'perspective' else self.scale
        return [self.center[0] + x*scale, self.center[1] + y*scale]

    def depth(self, face, point):
        x, y = (v/self.scale for v in _sub(point, self.center))
        normal = face.normal
        plane = _dot(normal, face.vertices[0])
        if self.projection == 'perspective':
            return plane / _dot(normal, (x, y, 1))
        return (plane - _dot(normal, (x, y, 0))) / normal[2]


@dataclass(frozen=True)
class Face:
    name: str
    vertices: tuple
    normal: tuple
    points: list


def _extrusion(spec):
    """Create one welded perimeter; caps have no shaft-to-head seam."""
    kind = spec['kind']
    if kind not in ('arrow', 'cuboid'):
        raise ValueError('Supported solid kinds are arrow and cuboid')
    origin = _vec(spec['origin'], 3, 'origin')
    axis = _unit(_vec(spec['axis'], 3, 'axis'))
    side = _unit(_cross(_vec(spec['normal'], 3, 'normal'), axis))
    normal = _cross(axis, side)
    length = _positive(spec['length'], 'length')
    half_width = _positive(spec['width'], 'width') / 2
    thickness = _positive(spec['thickness'], 'thickness')
    if kind == 'arrow':
        head = _positive(spec['head_length'], 'head_length')
        spread = _positive(spec['head_width'], 'head_width') / 2
        turn, = _vec([spec.get('turn_degrees', 0)], 1, 'turn_degrees')
        if not -150 <= turn <= 150 or 0 < abs(turn) < 0.1:
            raise ValueError('Use zero or a turn from 0.1 to 150 degrees in either direction')
        profile = _arrow_profile(length, half_width, head, spread, turn)
    else:
        profile = [(0, -half_width), (length, -half_width), (length, half_width), (0, half_width)]

    def ring(height):
        return [tuple(p+x*a+y*s+height*n for p, a, s, n in zip(origin, axis, side, normal))
                for x, y in profile]

    vertices = ring(-thickness/2) + ring(thickness/2)
    count = len(profile)
    faces = {'bottom': tuple(reversed(range(count))), 'top': tuple(range(count, 2*count))}
    for i in range(count):
        j = (i+1) % count
        faces[f'side_{i}'] = (i, j, j+count, i+count)
    return vertices, faces


def _side_of(a, b, p):
    return (b[0]-a[0])*(p[1]-a[1]) - (b[1]-a[1])*(p[0]-a[0])


def _overlap(subject, clip):
    """Convex projected face intersection. Ignore a shared edge or vertex."""
    def area(points):
        return sum(_side_of(points[0], a, b) for a, b in zip(points[1:], points[2:]))

    if area(clip) < 0:
        clip = clip[::-1]
    result = subject
    for a, b in zip(clip, clip[1:]+clip[:1]):
        if not result:
            return []
        previous, result = result, []
        for p, q in zip(previous, previous[1:]+previous[:1]):
            dp, dq = _side_of(a, b, p), _side_of(a, b, q)
            if (dp >= 0) != (dq >= 0):
                t = dp/(dp-dq)
                result.append([p[0]+t*(q[0]-p[0]), p[1]+t*(q[1]-p[1])])
            if dq >= 0:
                result.append(q)
    return result if len(result) >= 3 and abs(area(result)) > EPS else []


def _visible_faces(spec, camera):
    world, indices = _extrusion(spec)
    view = [camera.to_view(point) for point in world]
    projected = [camera.project(point) for point in view]
    faces = []
    for name, corners in indices.items():
        points = tuple(view[i] for i in corners)
        edges = [_sub(point, points[0]) for point in points[1:]]
        normals = [_cross(a, b) for a, b in zip(edges, edges[1:])]
        normal = _unit(tuple(sum(axis) for axis in zip(*normals)))
        toward_eye = _dot(normal, points[0]) if camera.projection == 'perspective' else normal[2]
        if toward_eye < -EPS:
            faces.append(Face(name, points, normal, [projected[i] for i in corners]))
    if not faces:
        raise ValueError(f'No visible face for solid {spec["id"]}')
    return faces


def _face_order(faces, camera):
    # A visible cap's plane separates the camera from every side face. Side
    # quads can overlap at the concave shoulders, so compare depth in the overlap.
    sides = [face for face in faces if face.name.startswith('side_')]
    caps = [face for face in faces if not face.name.startswith('side_')]
    for cap in caps:
        for side in sides:
            yield side.name, cap.name
    for i, a in enumerate(sides):
        for b in sides[i+1:]:
            overlap = _overlap(a.points, b.points)
            if overlap:
                sample = tuple(sum(coords)/len(coords) for coords in zip(*overlap))
                if camera.depth(a, sample) > camera.depth(b, sample):
                    yield a.name, b.name
                else:
                    yield b.name, a.name


def project_solids(scene):
    """Lower optional 3D objects to existing paths and stacking constraints."""
    if 'solids' not in scene:
        return scene
    items = list(scene.get('items', []))
    solids = scene['solids']
    camera = Camera.from_spec(scene['camera']) if solids else None
    lighting = scene.get('lighting', {})
    light = _unit(_vec(lighting.get('direction', [-1, -2, 4]), 3, 'light direction'))
    # The screen basis is right-handed; convert the common world light once.
    if camera:
        light = tuple(_dot(axis, light) for axis in camera.axes)
    ambient, = _vec([lighting.get('ambient', 0.55)], 1, 'ambient')
    if not 0 < ambient <= 1:
        raise ValueError('ambient must be in (0, 1]')
    known = {item['id'] for item in items}
    groups = {(item['layer'], item.get('group')) for item in items}
    relations = []
    aliases = {}
    for solid in solids:
        ident = solid['id']
        group = 'Solid_' + ident
        layer = solid['layer']
        if (not re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]{0,63}', ident) or ident in known
                or (layer, group) in groups):
            raise ValueError(f'Invalid or conflicting solid ID: {ident}')
        known.add(ident)
        groups.add((layer, group))
        color = solid['fill']
        if not re.fullmatch(r'#[0-9a-fA-F]{6}', color):
            raise ValueError('Solid fill must use #RRGGBB')
        channels = [int(color[i:i+2], 16) for i in (1, 3, 5)]
        faces = _visible_faces(solid, camera)
        aliases[ident] = []
        for face in faces:
            face_id = f'{ident}__{face.name}'
            if face_id in known:
                raise ValueError(f'Generated face ID already exists: {face_id}')
            known.add(face_id)
            aliases[ident].append(face_id)
            intensity = ambient + (1-ambient)*max(0, min(1, _dot(face.normal, light)))
            fill = '#' + ''.join(f'{round(channel*intensity):02X}' for channel in channels)
            items.append(dict(id=face_id, layer=layer, group=group, kind='path',
                              points=face.points, closed=True, fill=fill))
        relations.extend(dict(back=f'{ident}__{back}', front=f'{ident}__{front}')
                         for back, front in _face_order(faces, camera))
    for relation in scene.get('occlusions', []):
        back, front = relation['back'], relation['front']
        if back == front:
            raise ValueError(f'Invalid occlusion endpoints: {back}, {front}')
        relations.extend(dict(back=a, front=b) for a in aliases.get(back, [back])
                         for b in aliases.get(front, [front]))
    # The source JSON retains the full 3D geometry; compiled plans are idempotent.
    return dict({k: v for k, v in scene.items() if k != 'solids'}, items=items, occlusions=relations)
