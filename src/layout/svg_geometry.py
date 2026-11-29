"""Conservative outline reconstruction for annotated vector imports."""

from __future__ import annotations

from collections import Counter
import math
import re

from .arrow_geometry import split


OUTLINE = 'data-scientific-outline'
TRACE_OF = 'data-trace-of'
SHAPES = {'rect', 'circle', 'ellipse', 'polygon', 'polyline', 'path', 'line'}
FLATNESS = .025


def _coordinates(value):
    return [float(v) for v in re.split(r'[\s,]+', value.strip())]


def _svg_shape(element):
    """Return sampled centerline geometry and the expected native topology."""
    from fontTools.pens.basePen import BasePen
    from fontTools.svgLib.path import parse_path
    from shapely.geometry import LineString

    if set(element.attrib).intersection({
        'transform', 'clip-path', 'mask', 'filter', 'stroke-dasharray',
        'stroke-dashoffset', 'vector-effect', 'display', 'visibility', 'opacity',
        'fill-opacity', 'stroke-opacity', 'marker-start', 'marker-mid', 'marker-end',
    }) or len(element):
        raise ValueError('shape uses protected appearance or nested content')

    def coord(name, default=None):
        return float(element.get(name, default))

    name = element.tag.split('}')[-1]
    closed = name in {'rect', 'circle', 'ellipse', 'polygon'}
    if name == 'rect':
        if element.get('rx') or element.get('ry'):
            raise ValueError('rounded rectangles need an explicit continuous path')
        x, y, width, height = coord('x', 0), coord('y', 0), coord('width'), coord('height')
        if width <= 0 or height <= 0:
            raise ValueError('rectangle needs positive dimensions')
        points = [(x, y), (x + width, y), (x + width, y + height), (x, y + height)]
        anchors = 4
    elif name in {'circle', 'ellipse'}:
        x, y = coord('cx', 0), coord('cy', 0)
        rx, ry = (coord('r'), coord('r')) if name == 'circle' else (coord('rx'), coord('ry'))
        if not all(math.isfinite(v) and v > 0 for v in (rx, ry)):
            raise ValueError('ellipse needs finite positive radii')
        count = max(32, math.ceil(math.tau * math.sqrt(max(rx, ry) / (8 * FLATNESS))))
        points = [(x + rx * math.cos(i * math.tau / count), y + ry * math.sin(i * math.tau / count))
                  for i in range(count)]
        anchors = 4
    elif name == 'line':
        points = [(coord('x1', 0), coord('y1', 0)), (coord('x2', 0), coord('y2', 0))]
        anchors = 2
    elif name in {'polygon', 'polyline'}:
        values = _coordinates(element.get('points', ''))
        if len(values) % 2:
            raise ValueError('incomplete SVG vertex')
        points = list(zip(values[::2], values[1::2]))
        anchors = len(points) - int(closed and len(points) > 1 and points[0] == points[-1])
    elif name == 'path':
        class OutlinePen(BasePen):
            def __init__(self):
                super().__init__(None)
                self.points = []
                self.anchors = []
                self.closed = False

            def _moveTo(self, point):
                if self.points:
                    raise ValueError('multiple subpaths may be intentional')
                self.points.append(point)
                self.anchors.append(point)

            def _lineTo(self, point):
                self.points.append(point)
                self.anchors.append(point)

            def _curveToOne(self, first, second, endpoint):
                from shapely.geometry import LineString, Point

                def sample(cubic, depth):
                    chord = LineString((cubic[0], cubic[-1]))
                    if max(chord.distance(Point(p)) for p in cubic[1:3]) <= FLATNESS:
                        self.points.append(cubic[-1])
                        return
                    if depth >= 14:
                        raise ValueError('curve cannot be sampled at the outline tolerance')
                    for part in split(cubic, .5):
                        sample(part, depth + 1)

                sample((self.points[-1], first, second, endpoint), 0)
                self.anchors.append(endpoint)

            def _closePath(self):
                self.closed = True

        pen = OutlinePen()
        parse_path(element.get('d', ''), pen)
        points, closed = pen.points, pen.closed
        anchors = len(pen.anchors) - int(closed and len(points) > 1 and points[0] == points[-1])
    else:
        raise ValueError('unsupported shape')

    if anchors < (3 if closed and name not in {'path'} else 2) or not all(
        math.isfinite(v) for point in points for v in point
    ):
        raise ValueError('degenerate outline')
    if closed and points[0] != points[-1]:
        points.append(points[0])
    line = LineString(points)
    if not line.length or not line.is_simple:
        raise ValueError('degenerate or self-intersecting outline')
    filled = name != 'line' and element.get('fill', '#000000') != 'none'
    stroke_width = coord('stroke-width', 1) if element.get('stroke', 'none') != 'none' else 0
    if not math.isfinite(stroke_width) or stroke_width < 0:
        raise ValueError('invalid stroke width')
    if not filled and stroke_width == 0:
        raise ValueError('outline has no visible paint')
    return line, dict(closed=closed, anchors=anchors, filled=filled, stroked=stroke_width > 0), stroke_width


def _trace_paint(element, line, topology, stroke_width):
    from shapely.geometry import Polygon

    stroke = line.buffer(
        stroke_width / 2 + FLATNESS,
        cap_style=element.get('stroke-linecap', 'butt').replace('butt', 'flat'),
        join_style=element.get('stroke-linejoin', 'miter').replace('miter', 'mitre'),
        mitre_limit=float(element.get('stroke-miterlimit', '4')),
    ) if stroke_width else None
    if topology['filled']:
        if not topology['closed']:
            raise ValueError('open filled path has an implicit closing edge')
        fill = Polygon(line.coords)
        if not fill.is_valid or not fill.area:
            raise ValueError('invalid filled trace')
        return fill.buffer(FLATNESS).union(stroke) if stroke is not None else fill.buffer(FLATNESS)
    return stroke


def refine_svg_geometry(root):
    """Suppress confirmed leaf traces and report nearby unclassified paint."""
    marked = [e for e in root.iter() if OUTLINE in e.attrib or TRACE_OF in e.attrib]
    if not marked:
        return None

    from shapely.errors import ShapelyError

    children = list(root)
    leaves = [e for e in children if e.tag.split('}')[-1] in SHAPES]
    if any(e not in leaves for e in marked):
        raise ValueError('Semantic SVG annotations require top-level shapes')
    if any(OUTLINE in e.attrib and TRACE_OF in e.attrib for e in marked):
        raise ValueError('An outline cannot also be a trace')
    ids = Counter(e.get('id') for e in root.iter() if e.get('id'))
    outlines = {e.get('id'): e for e in marked if OUTLINE in e.attrib}
    if any(not name or ids[name] != 1 for name in outlines):
        raise ValueError('Semantic outlines need unique nonempty SVG IDs')
    if any(e.get(TRACE_OF) not in outlines for e in marked if TRACE_OF in e.attrib):
        raise ValueError('Trace references an unknown semantic outline')
    if root.get('viewBox') and root.get('preserveAspectRatio') == 'none':
        raise ValueError('Semantic SVG checks require uniform viewport scaling')
    inherited = {'transform', 'clip-path', 'mask', 'opacity', 'fill', 'stroke', 'stroke-width',
                 'stroke-dasharray', 'fill-opacity', 'stroke-opacity', 'style', 'class'}
    if inherited.intersection(root.attrib):
        raise ValueError('Specify outline appearance directly on the top-level shapes')

    references = set()
    for element in root.iter():
        for key, value in element.attrib.items():
            references.update(re.findall(r'''url\(\s*['"]?#([^\s'"\)]+)''', value))
            if key.split('}')[-1] == 'href' and value.startswith('#'):
                references.add(value[1:])

    def label(element):
        return element.get('id') or f'element[{children.index(element)}]'

    specs, bands, removed, retained, candidates = {}, {}, [], [], []
    for ident, element in outlines.items():
        try:
            tolerance = float(element.get(OUTLINE))
            if not math.isfinite(tolerance) or tolerance < 0:
                raise ValueError('expected a finite nonnegative tolerance')
            line, specs[ident], stroke = _svg_shape(element)
            bands[ident] = line.buffer(stroke / 2 + tolerance,
                                       cap_style='square', join_style='mitre')
        except (ValueError, TypeError, KeyError, IndexError, ShapelyError) as exc:
            raise ValueError(f'Unsupported semantic outline {ident}: {exc}') from exc

    for element in leaves:
        if OUTLINE in element.attrib:
            continue
        target = element.get(TRACE_OF)
        ident = label(element)
        try:
            if ident in references or (element.get('id') and ids[ident] > 1):
                raise ValueError('referenced or duplicate ID')
            line, topology, width = _svg_shape(element)
            selected = [target] if target else list(outlines)
            # Eliminate unrelated regions before constructing a buffered polygon.
            possible = [i for i in selected if bands[i].envelope.covers(line.envelope)]
            painted = _trace_paint(element, line, topology, width) if possible else None
            matches = [i for i in possible if bands[i].covers(painted)]
            if target and not matches:
                raise ValueError('paint extends outside the declared outline band')
        except (ValueError, TypeError, KeyError, IndexError, ShapelyError) as exc:
            if target:
                retained.append(dict(trace=ident, outline=target, reason=str(exc)))
            continue
        if target:
            root.remove(element)
            removed.append(dict(trace=ident, outline=target))
        elif matches:
            candidates.append(dict(trace=ident, outlines=matches))

    return dict(outlines=specs, removed=removed, retained=retained, candidates=candidates)
