"""Construct an editable arrow silhouette in artboard coordinates (points)."""
from __future__ import annotations

import math


def sub(p, q):
    return (p[0]-q[0], p[1]-q[1])


def add(p, v, scale=1.0):
    return (p[0]+scale*v[0], p[1]+scale*v[1])


def dot(p, q):
    return p[0]*q[0]+p[1]*q[1]


def unit(v):
    length = math.hypot(*v)
    if length < 1e-10:
        raise ValueError("Arrow has no local direction")
    return (v[0]/length, v[1]/length)


def mix(a, b, t):
    return add(a, sub(b,a), t)


def line(a, b):
    return (a, mix(a,b,1/3), mix(a,b,2/3), b)


def straight(c):
    a,b=c[0],c[3]
    length=math.dist(a,b)
    if length<1e-10:
        return False
    u=unit(sub(b,a))
    offsets=[sub(p,a) for p in c[1:3]]
    return (all(abs(v[0]*u[1]-v[1]*u[0])<1e-9 for v in offsets)
            and -1e-9<=dot(offsets[0],u)<=dot(offsets[1],u)+1e-9<=length+2e-9)


def split(c, t):
    a,b,d = (mix(p,q,t) for p,q in zip(c,c[1:]))
    e,f = mix(a,b,t),mix(b,d,t)
    m = mix(e,f,t)
    return (c[0],a,e,m),(m,f,d,c[3])


def tangent(c, t):
    left,right = split(c,t)
    pairs = [(right[0],p) for p in right[1:]] if t<.5 else [(p,left[3]) for p in reversed(left[:3])]
    for a,b in pairs:
        if math.dist(a,b)>1e-10:
            return unit(sub(b,a))
    raise ValueError("Undefined tangent in arrow route")


def route(points, handles):
    curves = []
    for i,(a,b) in enumerate(zip(points,points[1:])):
        a,b = tuple(a),tuple(b)
        p = tuple(handles[i].get('right',a)) if handles else a
        q = tuple(handles[i+1].get('left',b)) if handles else b
        if p==a and q==b:
            if a==b:
                continue
            # A measured straight run may contain several collinear anchors.
            if curves and straight(curves[-1]):
                previous=unit(sub(a,curves[-1][0]))
                if dot(previous,unit(sub(b,a)))>1-1e-12:
                    a=curves.pop()[0]
            curves.append(line(a,b))
        else:
            curves.append((a,p,q,b))
    if not curves:
        raise ValueError('Arrow has no length')
    return curves


def reserve_head(curves, depth, radius, width, extend, fraction):
    """Work at the last endpoint. Reserve the cone before constructing either shaft edge."""
    if depth<=0:
        return None
    c=curves[-1]
    tip=c[3]
    u=tangent(c,1)
    if extend:
        base=tip
        tip=add(base,u,depth)
    else:
        # Locate the terminal interval where projection along the tip axis is monotonic.
        # Stay local at bends. A second head gets a share of the remaining route.
        far=0.0
        for i in range(1,65):
            t=1-i/64
            distance=dot(sub(tip,split(c,t)[0][3]),u)
            if distance<=far or dot(tangent(c,t),u)<.5:
                break
            far=distance
        if far<=1e-7:
            raise ValueError('Arrow endpoint turns too sharply for a solid head')
        used=min(depth,far*fraction)
        radius*=used/depth
        base=add(tip,u,-used)
        if straight(c):
            curves[-1]=line(c[0],base)
        else:
            # Retain the measured cubic up to a short transition, then approach the
            # baseline along its normal. Both shaft edges terminate on that baseline.
            samples=[split(c,i/64)[0][3] for i in range(65)]
            lengths=[math.dist(p,q) for p,q in zip(samples,samples[1:])]
            # Reserve space along the arc even when its projection turns back.
            # A transition squeezed against the baseline can add a spurious kink.
            remaining=min(used*3,sum(lengths)*.85)
            for j in reversed(range(64)):
                if lengths[j]>=remaining and lengths[j]>0:
                    break
                remaining-=lengths[j]
            kept=split(c,(j+1-remaining/lengths[j])/64)[0]
            anchor=kept[3]
            arm=math.dist(anchor,base)/3
            curves[-1:]=[kept,(anchor,add(anchor,tangent(kept,1),arm),add(base,u,-arm),base)]
    return (base,tip,u,max(radius,width*.55))


def offset_curve(c, distance, tolerance, level=0):
    def offset(t):
        u=tangent(c,t)
        return add(split(c,t)[0][3],(-u[1],u[0]),distance)
    a,b=offset(0),offset(1)
    if straight(c):
        return [line(a,b)]
    # Approximate the true parallel curve by adaptive cubic Hermite segments.
    # Compare at three interior samples; side curves remain editable Beziers.
    dt=1e-5
    p=add(a,sub(offset(dt),a),1/(3*dt))
    q=add(b,sub(offset(1-dt),b),1/(3*dt))
    fit=(a,p,q,b)
    error=max(math.dist(split(fit,t)[0][3],offset(t)) for t in (.25,.5,.75))
    if error<=tolerance:
        return [fit]
    if level>=12:
        raise ValueError('Curvature is too tight for the requested arrow width')
    left,right=split(c,.5)
    return offset_curve(left,distance,tolerance,level+1)+offset_curve(right,distance,tolerance,level+1)


def edge(curves, distance):
    sides=[]
    for curve in curves:
        segment=offset_curve(curve,distance,min(.12,abs(distance)*.025))
        if sides and math.dist(sides[-1][3],segment[0][0])>1e-6:
            # Intersect the parallel edges at an actual corner. Preserve cubic
            # endpoint tangents by translating the adjacent control handles.
            a,b=sides[-1][3],segment[0][0]
            midpoint=mix(a,b,.5)
            radial=sub(midpoint,curve[0])
            divisor=dot(radial,radial)
            if divisor<distance**2/16:
                raise ValueError('Arrow route reverses too sharply for a miter join')
            corner=add(curve[0],radial,distance**2/divisor)
            s=sides[-1]
            sides[-1]=(s[0],s[1],add(s[2],sub(corner,a)),corner)
            s=segment[0]
            segment[0]=(corner,add(s[1],sub(corner,b)),s[2],s[3])
        sides.extend(segment)
    return sides


def knots(segments, closed):
    anchors=[{'anchor':c[0],'right':c[1]} for c in segments]
    if not closed:
        anchors.append({'anchor':segments[-1][3],'right':segments[-1][3]})
        anchors[0]['left']=segments[0][0]
    for i,c in enumerate(segments):
        anchors[(i+1)%len(anchors)]['left']=c[2]
    # Straight handles can be collapsed into native Illustrator corner anchors.
    for i,c in enumerate(segments):
        if straight(c):
            anchors[i]['right']=c[0]
            anchors[(i+1)%len(anchors)]['left']=c[3]
    return anchors


def build_arrow(points, width, start=None, end=None, handles=None, extend=False, dashed=False):
    """Heads are (depth, half_width). Return a closed silhouette or a trimmed dashed shaft."""
    curves=route(points,handles)
    # Reserve both ends symmetrically when they share a short segment.
    fraction=.75
    if start and end and len(curves)==1 and not extend:
        chord=math.dist(curves[0][0],curves[0][3])
        factor=min(1.,chord*.75/(start[0]+end[0]))
        start,end=[(depth*factor,radius*factor) for depth,radius in (start,end)]
    def reserve(shape):
        return reserve_head(curves,*shape,width,extend,fraction) if shape else None
    end_head=reserve(end)
    curves=[c[::-1] for c in reversed(curves)]
    start_head=reserve(start)
    curves=[c[::-1] for c in reversed(curves)]

    def triangle(head):
        if head is None:
            return []
        base,tip,u,r=head
        normal=(-u[1],u[0])
        return [add(base,normal,r),tip,add(base,normal,-r)]
    if dashed:
        return dict(shaft=knots(curves,False),heads=[triangle(h) for h in (start_head,end_head) if h])
    left=edge(curves,width/2)
    right=[c[::-1] for c in reversed(edge(curves,-width/2))]
    def connect(a,head,b):
        chain=[a]+triangle(head)+[b]
        return [line(p,q) for p,q in zip(chain,chain[1:]) if math.dist(p,q)>1e-8]
    outline=left+connect(left[-1][3],end_head,right[0][0])+right+connect(right[-1][3],start_head,left[0][0])
    return dict(outline=knots(outline,True))


def artwork_arrow(item):
    options=item.get('arrowheads',{})
    width=item['stroke_width']
    def head(side,default):
        if options.get(side,default):
            scale=options.get(side+'_scale',100)/100
            return (options.get(side+'_length',8*width*scale),
                    options.get(side+'_width',8*width*scale)/2)
    return build_arrow(item['points'],width,head('start',0),head('end',7),
                       item.get('handles'),bool(options.get('align')),bool(item.get('dash')))
