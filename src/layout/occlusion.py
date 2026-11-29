"""Platform-independent planning for an annotated, projected scientific scene."""
from __future__ import annotations

from collections import defaultdict
import heapq
import math

from .solid_geometry import project_solids

EPS = 1e-8


def _cross(a, b):
    return a[0] * b[1] - a[1] * b[0]


def _sub(a, b):
    return a[0] - b[0], a[1] - b[1]


def _points(raw):
    if not isinstance(raw, list) or len(raw) < 2:
        raise ValueError("Each visible run needs at least two points")
    for p in raw:
        if (not isinstance(p, (list, tuple)) or len(p) != 2 or
                not all(isinstance(v, (float, int)) and math.isfinite(v) for v in p)):
            raise ValueError("Expected finite 2D coordinates")
    return raw


def _opaque_footprint(item):
    """Convex opaque fill; inscribe ellipses conservatively. No stroke expansion."""
    if item.get('opacity', 100) != 100:
        return None
    gradient = item.get('gradient')
    if not item.get('fill') and not gradient:
        return None
    if gradient and any(s.get('opacity', 100) != 100 for s in gradient['stops']):
        return None
    if item['kind'] == 'path' and item.get('closed') and not item.get('handles'):
        pts = list(_points(item['points']))
        if pts[0] == pts[-1]:
            pts.pop()
    elif item['kind'] in ('rect', 'ellipse'):
        x,y,w,h = (item[k] for k in ('x', 'y', 'width', 'height'))
        if w <= 0 or h <= 0 or item.get('radius'):
            return None
        if item['kind'] == 'rect':
            pts = [(x,y), (x+w,y), (x+w,y+h), (x,y+h)]
        else:
            pts = [(x+w/2*(1+math.cos(i*math.tau/64)),
                    y+h/2*(1+math.sin(i*math.tau/64))) for i in range(64)]
    else:
        return None
    if len(pts) < 3 or len(set(map(tuple, pts))) != len(pts):
        return None
    winding = sum(_cross(a,b) for a,b in zip(pts,pts[1:]+pts[:1]))
    if abs(winding) <= EPS:
        return None
    if winding < 0:
        pts.reverse()
    # All vertices must lie inside every edge. This also rejects star polygons.
    for a,b in zip(pts,pts[1:]+pts[:1]):
        edge = _sub(b,a)
        if any(_cross(edge,_sub(p,a)) < -EPS for p in pts):
            return None
    return pts


def _covered_interval(a,b,polygon,half_width):
    """Clip the full-width bridge cross section to the polygon's half planes."""
    delta = _sub(b,a)
    length = math.hypot(*delta)
    normal = (-delta[1]/length, delta[0]/length)
    lo,hi = 0.,1.
    for p,q in zip(polygon,polygon[1:]+polygon[:1]):
        edge = _sub(q,p)
        available = _cross(edge,_sub(a,p))-half_width*abs(_cross(edge,normal))
        slope = _cross(edge,delta)
        if abs(slope) < EPS:
            if available < -EPS:
                return None
        elif slope > 0:
            lo = max(lo,-available/slope)
        else:
            hi = min(hi,-available/slope)
        if lo > hi+EPS:
            return None
    return lo,hi


def _complete(item, covers):
    evidence = item['completion']
    if (evidence.get('method') != 'straight' or not isinstance(evidence.get('evidence'), str)
            or not evidence['evidence'].strip()):
        raise ValueError("Straight completion requires a nonempty evidence note")
    if item['kind'] not in ('path','arrow') or any(item.get(k) for k in ('closed','fill','gradient','handles')):
        raise ValueError("Straight completion requires an open stroked path or arrow")
    width = item.get('stroke_width',0)
    if not item.get('stroke') or not math.isfinite(width) or width <= 0:
        raise ValueError("Completion requires a positive stroke width")
    runs = [_points(run) for run in evidence['visible_runs']]
    if len(runs) < 2:
        raise ValueError("Completion needs two or more observed runs")
    tol = evidence.get('tolerance',.5)
    if not isinstance(tol,(int,float)) or not math.isfinite(tol) or tol < 0:
        raise ValueError("Invalid collinearity tolerance")
    pts = [p for run in runs for p in run]
    dx,dy = _sub(pts[-1],pts[0])
    length = math.hypot(dx,dy)
    if length <= EPS:
        raise ValueError("Degenerate straight completion")
    direction = (dx/length,dy/length)
    last = -float('inf')
    for point in pts:
        v = _sub(point,pts[0])
        along = v[0]*direction[0]+v[1]*direction[1]
        if abs(_cross(direction,v)) > tol+EPS or along <= last+EPS:
            raise ValueError("Visible runs must be collinear and ordered along the object")
        last = along
    polys = [p for p in (_opaque_footprint(x) for x in covers) if p]
    for left,right in zip(runs,runs[1:]):
        intervals = [_covered_interval(left[-1],right[0],p,width/2) for p in polys]
        reach = 0.
        for lo,hi in sorted(i for i in intervals if i is not None):
            if lo > reach+EPS:
                break
            reach = max(reach,hi)
        if reach < 1-EPS:
            raise ValueError(f"Unproven hidden bridge in {item['id']}: visible gap or unsupported cover")
    if 'points' in item and item['points'] != pts:
        raise ValueError("Explicit points disagree with measured completion runs")
    return dict(item,points=pts)


def compile_spatial(scene):
    """Keep item indices stable; return a separate back-to-front slot schedule."""
    scene = project_solids(scene)
    relations = scene.get('occlusions', [])
    if not relations and not any('completion' in item for item in scene['items']):
        return {k:v for k,v in scene.items() if k!='stack_order'} if 'stack_order' in scene else scene
    items = scene['items']
    by_id = {item['id']:item for item in items}
    if len(by_id) != len(items):
        raise ValueError("Spatial objects require unique IDs")
    children = defaultdict(dict)
    addresses = {}
    for index,item in enumerate(items):
        path = [('layer',item['layer'])]
        if item.get('group'):
            path.append(('group',item['group']))
        path.append(('item',item['id']))
        addresses[item['id']] = path
        for j,part in enumerate(path):
            children[tuple(path[:j])].setdefault(part,index)
    edges = defaultdict(set)
    fronts = defaultdict(list)
    for rel in relations:
        back,front = rel['back'],rel['front']
        if back not in by_id or front not in by_id or back == front:
            raise ValueError(f"Invalid occlusion endpoints: {back}, {front}")
        fronts[back].append(by_id[front])
        a,b = addresses[back],addresses[front]
        k = next(i for i,(x,y) in enumerate(zip(a,b)) if x!=y)
        edges[tuple(a[:k])].add((a[k],b[k]))
    order = []
    def visit(parent):
        nodes = children[parent]
        degrees = dict.fromkeys(nodes,0)
        after = defaultdict(list)
        for a,b in edges[parent]:
            degrees[b] += 1
            after[a].append(b)
        ready = [(rank,node) for node,rank in nodes.items() if degrees[node]==0]
        heapq.heapify(ready)
        seen = 0
        while ready:
            _,node = heapq.heappop(ready)
            seen += 1
            if node[0]=='item':
                order.append(nodes[node])
            else:
                visit(parent+(node,))
            for nxt in after[node]:
                degrees[nxt] -= 1
                if not degrees[nxt]:
                    heapq.heappush(ready,(nodes[nxt],nxt))
        if seen!=len(nodes):
            blocked=[node[1] for node in nodes if degrees[node]]
            raise ValueError(f"Incompatible stacking under {parent or 'document'}: {blocked}")
    visit(())
    planned=[_complete(item,fronts[item['id']]) if 'completion' in item else item for item in items]
    return dict(scene,items=planned,stack_order=order)
