"""Check measured visibility at selected reference landmarks, in artboard coordinates."""
from math import isfinite
from PIL import Image


def compare_reference(scene, rendered, reference):
    probes = scene.get('reference_probes',[])
    if not probes:
        raise ValueError('Reference comparison requires reference_probes in the scene')
    results = []
    with Image.open(rendered) as raw_a, Image.open(reference) as raw_b:
        a,b = (img.convert('RGB') for img in (raw_a,raw_b))
        for img in (a,b):
            expected = scene['width'] / scene['height']
            if abs(img.width-img.height*expected) > 1+expected:
                raise ValueError('Register the reference to the same artboard before comparison')
        for probe in probes:
            x,y = probe['point']
            if not (isfinite(x) and isfinite(y) and 0<=x<scene['width'] and 0<=y<scene['height']):
                raise ValueError('Probe lies outside the artboard')
            tolerance = probe.get('tolerance',12)
            if not isinstance(tolerance,int) or not 0<=tolerance<=255:
                raise ValueError('Probe tolerance must be an RGB difference between 0 and 255')
            colors = [im.getpixel((int(x*im.width/scene['width']),int(y*im.height/scene['height']))) for im in (a,b)]
            diff = max(abs(u-v) for u,v in zip(*colors))
            results.append(dict(label=probe['label'],point=[x,y],actual=colors[0],reference=colors[1],
                                max_channel_difference=diff,passed=diff<=tolerance))
    return results
