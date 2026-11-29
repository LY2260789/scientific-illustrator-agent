"""Draw an Artwork scene in Illustrator with a single onscreen cartoon hand."""
from __future__ import annotations

import argparse
from bisect import bisect_right
from contextlib import suppress
import json
import math
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import uuid

from PIL import Image, ImageDraw

from progressive_svg import export_png
from illustrator.com_client import jsx_literal
from illustrator.guarded_client import GuardedIllustratorClient
from layout.occlusion import compile_spatial
from renderer.reference_checks import compare_reference
from swarm_primitives import initialize_scene, item_trace, validate_scene, verify_scene

ASSETS = Path(__file__).with_name('assets')
SPRITE = ASSETS / 'cartoon_stylus.png'
FPS = 24


def sample_route(points, count):
    route = [points[0]]
    distances = [0.]
    for point in points[1:]:
        distance = math.dist(route[-1], point)
        if distance > 1e-8:
            route.append(point)
            distances.append(distances[-1] + distance)
    if len(route) == 1:
        return route * count,[[] for _ in range(count)]
    result,corners = [],[]
    previous_segment=0
    for i in range(count-1):
        distance = distances[-1]*i/(count-1)
        index = bisect_right(distances, distance)-1
        u = (distance-distances[index])/(distances[index+1]-distances[index])
        result.append([a+u*(b-a) for a,b in zip(route[index],route[index+1])])
        corners.append(route[previous_segment+1:index+1])
        previous_segment=index
    return result+[route[-1]],corners+[route[previous_segment+1:-1]]


def pen_plan(scene, seconds, hand_width):
    previous = [hand_width/2,scene['height']*.78]
    marks = []
    for index in scene.get('stack_order',range(len(scene['items']))):
        item = scene['items'][index]
        points = ([[item['x'],item['y']+item['height']/2]] if item['kind']=='text'
                  else item_trace(item))
        length = sum(math.dist(a,b) for a,b in zip(points,points[1:]))
        travel = min(.75,.15+math.dist(previous,points[0])/(scene['width']+scene['height']))
        duration = min(1.5,.35+length/(scene['width']+scene['height']))
        color = item.get('stroke') or item.get('fill') or '#486171'
        marks.append((points,travel,duration,dict(index=index,previous=previous,trace=length>0,
                     width=min(4,max(1.1,item.get('stroke_width') or 1.8)),
                     rgb=list(bytes.fromhex(color[1:])))))
        previous = points[-1]
    rate = seconds*FPS/sum(travel+duration for _,travel,duration,_ in marks)
    for points,travel,duration,mark in marks:
        steps=max(4,min(60,round(duration*rate)))
        samples,corners=sample_route(points,steps)
        mark.update(travel=max(2,min(18,round(travel*rate))),points=samples,corners=corners)
        yield mark


def make_replay(scene, folder, ffmpeg, frames, plan, width):
    with Image.open(frames/'stage-01.png') as first:
        size=first.size
    sx,sy=size[0]/scene['width'],size[1]/scene['height']
    with Image.open(SPRITE) as source:
        hand=source.resize((max(1,round(width*sx)),max(1,round(width*source.height/source.width*sy))),
                           Image.Resampling.LANCZOS)
    def pixel(point):
        return (round(point[0]*sx),round(point[1]*sy))

    def write_frame(base, tip=None, mark=None, trace=(), opacity=1.):
        nonlocal count
        frame=base.copy()
        if len(trace)>1 and mark['trace']:
            pen=ImageDraw.Draw(frame)
            pen.line([pixel(point) for point in trace], fill=tuple(mark['rgb']),
                     width=max(1,round(mark['width']*sx)),joint='curve')
        if tip is not None:
            x,y=pixel(tip)
            sprite=hand
            if opacity<1:
                sprite=hand.copy()
                sprite.putalpha(hand.getchannel('A').point(lambda value: round(value*opacity)))
            frame.paste(sprite,(x-round(hand.width*87/1536),y-round(hand.height*636/1024)),sprite)
        frame.save(frames/f'frame-{count:08}.png',compress_level=1)
        frame.close()
        count+=1

    count=0
    base=Image.new('RGB',size,'white')
    for done,mark in enumerate(plan,1):
        points=mark['points']
        x0,y0=mark['previous']
        x1,y1=points[0]
        for i in range(1,mark['travel']+1):
            t=i/mark['travel']
            e=t*t*(3-2*t)
            write_frame(base,(x0+(x1-x0)*e,y0+(y1-y0)*e-3*math.sin(math.pi*t)))
        trace=[]
        for i,tip in enumerate(points[:-1]):
            trace.extend(mark['corners'][i])
            trace.append(tip)
            write_frame(base,tip,mark,trace)
        base.close()
        with Image.open(frames/f'stage-{done:02}.png') as stage:
            base=stage.convert('RGB')
        write_frame(base,points[-1])
    for i in range(1,9):
        x,y=points[-1]
        write_frame(base,(x+i*width/14,y+i*width/32),opacity=1-i/8)
    still=frames/f'frame-{count-1:08}.png'
    for i in range(count,count+2*FPS):
        shutil.copyfile(still,frames/f'frame-{i:08}.png')
    base.close()
    subprocess.run([ffmpeg,'-hide_banner','-loglevel','error','-n','-framerate',str(FPS),
                    '-i',str(frames/'frame-%08d.png'),'-vf','pad=ceil(iw/2)*2:ceil(ih/2)*2',
                    '-c:v','libx264','-pix_fmt','yuv420p','-movflags','+faststart',str(folder/'single-pen.mp4')],
                   check=True)
    return count


def draw(scene, folder, seconds, reference=None):
    scene=compile_spatial(scene)
    validate_scene(scene)
    ffmpeg=shutil.which('ffmpeg')
    if not ffmpeg:
        raise RuntimeError('ffmpeg is required for the MP4 replay')
    key='SinglePen'+uuid.uuid4().hex
    symbol='$.global['+jsx_literal(key)+']'
    folder=folder.resolve()
    folder.mkdir(parents=True,exist_ok=False)
    width=min(scene['width']*.29,scene['height']*.51)
    with Image.open(SPRITE) as asset:
        height=width*asset.height/asset.width
    plan=list(pen_plan(scene,seconds,width))
    warnings=[]
    with tempfile.TemporaryDirectory(prefix='illustrator-pen-') as temp:
        frames=Path(temp)
        with GuardedIllustratorClient(timeout=max(60,seconds+30)) as client:
            version=client.get_version()
            client.create_document(scene['width'],scene['height'])
            try:
                initialize_scene(client,scene,key)
                script=(ASSETS/'scene_cartoon_hand.jsx').read_text(encoding='utf-8')
                args=map(jsx_literal,(key,SPRITE.as_posix(),width,height))
                client.execute_jsx(script+'('+','.join(args)+');')
                started=time.monotonic()
                texts=0
                stages={min(2,len(plan)):'early',len(plan)//2+1:'middle',len(plan):'late'}
                for done,mark in enumerate(plan,1):
                    item=scene['items'][mark['index']]
                    texts+=item['kind']=='text'
                    preview=(folder/f'hand-{stages[done]}.png').as_posix() if done in stages else None
                    stage=(frames/f'stage-{done:02}.png').as_posix()
                    args=map(jsx_literal,(mark,stage,preview,FPS))
                    result=client.execute_jsx(symbol+'.penGesture('+','.join(args)+');')
                    if not result.startswith(f'OK|{done}|{texts}|'):
                        raise RuntimeError(result)
                    warning=result.split('|',3)[3]
                    if warning:
                        warnings.append(warning)
                    print(f'{done}/{len(plan)} {item["id"]}',flush=True)
                client.execute_jsx(symbol+f'.penFinish({FPS});')
                elapsed=round(time.monotonic()-started,2)
                client.execute_jsx(symbol+'.releaseArrows(); "released";')
                counts=verify_scene(client,scene)
                client.save_document(folder/'drawing.ai')
                export_png(client,folder/'final.png')
            finally:
                if client.available:
                    with suppress(Exception):
                        client.execute_jsx('var s='+symbol+'; if(s){if(s.releasePen)s.releasePen();'
                                           'if(s.releaseArrows)s.releaseArrows();delete '+symbol+';} "released";')
        probes=compare_reference(scene,folder/'final.png',reference) if reference else []
        if any(not result['passed'] for result in probes):
            raise ValueError('Final Illustrator PNG differs at a reference probe')
        count=make_replay(scene,folder,ffmpeg,frames,plan,width)
    report=dict(illustrator=version,objects=len(plan),verified_occlusions=len(scene.get('occlusions',[])),
                order=[scene['items'][mark['index']]['id'] for mark in plan],
                fps=FPS,animation_frames=count,live_elapsed_seconds=elapsed,
                replay_seconds=round(count/FPS+2,2),reference_probes=probes,warnings=warnings,**counts)
    (folder/'process.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('scene',type=Path)
    parser.add_argument('--output-dir',type=Path,required=True)
    parser.add_argument('--reference',type=Path)
    parser.add_argument('--seconds',type=float,default=9)
    args=parser.parse_args()
    if not math.isfinite(args.seconds) or not 3<=args.seconds<=120:
        parser.error('--seconds must be in 3..120')
    scene=json.loads(args.scene.read_text(encoding='utf-8-sig'))
    print(json.dumps(draw(scene,args.output_dir,args.seconds,args.reference),ensure_ascii=False))


if __name__=='__main__':
    main()
