"""Plan spatial waves and create native paths/text through the bundled COM renderer."""
from __future__ import annotations

import json
import math
import re
from pathlib import Path

from illustrator.com_client import jsx_literal
from illustrator.jsx_builder import NATIVE_TEXT
from layout.occlusion import compile_spatial
from layout.arrow_geometry import artwork_arrow, split

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / 'src/illustrator/jsx/artwork.jsx'
ARROW_TEMPLATE = ROOT / 'src/illustrator/jsx/native_arrows.jsx'
ARROW_PATH = ROOT / 'src/illustrator/jsx/arrow_path.jsx'

INITIALIZE = '''function initializeSwarm(scene,key){
    var doc=app.activeDocument, layers={}, groups={}, slots=[];
    for(var order=0;order<scene.items.length;order++){
        var i=scene.stack_order ? scene.stack_order[order] : order;
        var item=scene.items[i];
        if(!layers[item.layer]){
            var layer=doc.layers.add(); layer.name=item.layer; layers[item.layer]=layer;
        }
        var parent=layers[item.layer];
        if(item.group){
            var groupKey=item.layer+'/'+item.group;
            if(!groups[groupKey]){
                groups[groupKey]=parent.groupItems.add();
                groups[groupKey].name='SCI_GROUP_'+item.group;
            }
            parent=groups[groupKey];
        }
        slots[i]=parent.groupItems.add();
        slots[i].name='SWARM_SLOT'+('00000'+i).slice(-5);
    }
    $.global[key]={slots:slots};
    app.executeMenuCommand('fitin'); app.redraw(); return 'ready';
}'''


def validate_scene(scene):
    scene = compile_spatial(scene)
    for dimension in ('width', 'height'):
        value = scene[dimension]
        if not isinstance(value, (int, float)) or not math.isfinite(value) or not 1 <= value <= 16383:
            raise ValueError('Scene dimensions must be finite and 1..16383 points')
    items = scene['items']
    if not items or len({item['id'] for item in items}) != len(items):
        raise ValueError('Scene needs primitives with unique IDs')
    for item in items:
        if item['kind'] not in ('rect', 'ellipse', 'path', 'arrow', 'text'):
            raise ValueError('Unsupported primitive kind')
        if item['kind'] in ('path', 'arrow') and len(item['points']) < 2:
            raise ValueError('A path needs at least two points')
        if 'handles' in item:
            handles = item['handles']
            if item['kind'] not in ('path','arrow') or len(handles) != len(item['points']):
                raise ValueError('Provide one Bezier handle record per path anchor')
            for pair in handles:
                if not isinstance(pair, dict) or set(pair) - {'left', 'right'}:
                    raise ValueError('Expected left/right Bezier handles')
                for point in pair.values():
                    if len(point) != 2 or not all(math.isfinite(v) for v in point):
                        raise ValueError('Bezier handles require finite 2D coordinates')
        for point in item_trace(item):
            if not all(math.isfinite(value) for value in point):
                raise ValueError('Primitive coordinates must be finite')
        if 'gradient' in item:
            validate_gradient(item)
        if item['kind'] == 'text':
            if not isinstance(item.get('text'), str) or not item['text'].strip():
                raise ValueError('A text primitive needs a nonempty semantic label')
            leading = item.get('leading')
            if leading is not None and (type(leading) not in (int, float) or not 0 < leading <= 1000):
                raise ValueError('Text leading must be in (0, 1000] points')
            if item.get('paragraph_align') not in (None, 'left', 'center', 'right'):
                raise ValueError('Unknown text paragraph alignment')
        if item['kind'] == 'arrow':
            validate_arrow(item)
            prepare_arrow(item)
    # Validate all nested numeric attributes, including opacity and rich text runs.
    json.dumps(scene, allow_nan=False)


def validate_gradient(item):
    if item['kind'] == 'text':
        raise ValueError('Gradient fills require a shape primitive')
    gradient = item['gradient']
    start, end = gradient['start'], gradient['end']
    if len(start) != 2 or len(end) != 2 or not all(math.isfinite(v) for v in start + end):
        raise ValueError('Gradient start and end require two finite coordinates')
    if math.dist(start, end) <= 0:
        raise ValueError('Gradient start and end must differ')
    stops = gradient['stops']
    if len(stops) < 2:
        raise ValueError('A gradient requires at least two stops')
    offsets = [stop['offset'] for stop in stops]
    if offsets != sorted(offsets) or not all(math.isfinite(v) and 0 <= v <= 100 for v in offsets):
        raise ValueError('Gradient offsets must increase within 0..100')
    for stop in stops:
        if not re.fullmatch(r'#[0-9A-Fa-f]{6}', stop['color']):
            raise ValueError('Gradient colors must use #RRGGBB')
        opacity = stop.get('opacity', 100)
        if not math.isfinite(opacity) or not 0 <= opacity <= 100:
            raise ValueError('Gradient opacity must be 0..100')


def validate_arrow(item):
    if item.get('arrow_backend', 'auto') not in ('auto','geometry','native'):
        raise ValueError('Unknown arrow_backend')
    if item.get('closed') or item.get('gradient') or not item.get('stroke') or item.get('stroke_width', 0) <= 0:
        raise ValueError('A native arrow requires an open stroked path')
    options = item.get('arrowheads', {})
    for end, default in [('start', 0), ('end', 7)]:
        number = options.get(end, default)
        if not isinstance(number, int) or not 0 <= number <= 39:
            raise ValueError('Native arrowhead numbers must be 0..39')
        scale = options.get(end + '_scale', 100)
        if not math.isfinite(scale) or scale <= 0:
            raise ValueError('Native arrowhead scales must be positive')
        for attr in ('length','width'):
            key=end+'_'+attr
            if key in options and (not math.isfinite(options[key]) or options[key]<=0
                                   or item.get('arrow_backend')=='native'):
                raise ValueError('Explicit head dimensions require positive geometry lengths in points')
    if not options.get('start', 0) and not options.get('end', 7):
        raise ValueError('A native arrow requires at least one arrowhead')
    if options.get('align', 0) not in (0, 1):
        raise ValueError('Native arrowhead alignment must be 0 or 1')
    coordinates = [tuple(p) for p in item['points']]
    coordinates.extend(tuple(p) for pair in item.get('handles', []) for p in pair.values())
    if len(set(coordinates)) < 2:
        raise ValueError('An arrow needs an endpoint direction')


def item_trace(item):
    if item['kind'] in ('path', 'arrow'):
        points = [list(point) for point in item['points']]
        if item.get('handles'):
            trace=[points[0]]
            segments=list(zip(points,points[1:]))
            if item.get('closed'):
                segments.append((points[-1],points[0]))
            for i,(a,b) in enumerate(segments):
                p=item['handles'][i].get('right',a)
                q=item['handles'][(i+1)%len(points)].get('left',b)
                trace.extend(split((a,p,q,b),j/16)[0][3] for j in range(1,17))
            return trace
        if item.get('closed'):
            points.append(points[0])
        return points
    x, y, width, height = (item[key] for key in ('x', 'y', 'width', 'height'))
    if item['kind'] == 'ellipse':
        return [[x + width / 2 * (1 + math.cos(i * math.tau / 32)),
                 y + height / 2 * (1 + math.sin(i * math.tau / 32))] for i in range(33)]
    return [[x, y], [x + width, y], [x + width, y + height], [x, y + height], [x, y]]


def item_bounds(item, width, height):
    points = item_trace(item)
    xs, ys = zip(*points)
    return [min(xs) / width, min(ys) / height, max(xs) / width, max(ys) / height]


def plan_primitive_waves(scene, agents, max_waves=72):
    scene = compile_spatial(scene)
    if not 2 <= agents <= 30:
        raise ValueError('agents must be 2..30')
    width, height = scene['width'], scene['height']
    columns = min(agents, math.ceil(math.sqrt(agents * width / height)))
    rows = math.ceil(agents / columns)
    lanes = [[] for _ in range(agents)]
    boxes = [item_bounds(item, width, height) for item in scene['items']]
    for index, bounds in enumerate(boxes):
        center_x = (bounds[0] + bounds[2]) / 2
        center_y = (bounds[1] + bounds[3]) / 2
        column = max(0, min(columns - 1, int(center_x * columns)))
        row = max(0, min(rows - 1, int(center_y * rows)))
        lanes[min(agents - 1, row * columns + column)].append(index)
    count = min(max_waves, max(map(len, lanes)))
    waves = []
    for step in range(count):
        jobs = []
        for agent, lane in enumerate(lanes):
            start, stop = step * len(lane) // count, (step + 1) * len(lane) // count
            indices = lane[start:stop]
            if not indices:
                continue
            # Show the actual geometry of the current primitive under the cursor.
            index = indices[-1]
            trace = [[x / width, y / height] for x, y in item_trace(scene['items'][index])]
            jobs.append({'agent': agent, 'indices': indices, 'bounds': boxes[index], 'trace': trace})
        waves.append(jobs)
    return waves


def initialize_scene(client, scene, key):
    return client.execute_jsx(installation_script(scene, key))


def prepare_arrow(item):
    if item['kind']!='arrow':
        return item
    options=item.get('arrowheads',{})
    backend=item.get('arrow_backend','auto')
    triangular=all(n in (0,7) for n in (options.get('start',0),options.get('end',7)))
    sized=any(k.endswith(('_width','_length')) for k in options)
    attempt=backend=='native' or (backend=='auto' and not sized and (not triangular or bool(item.get('dash'))))
    result=dict(item,attempt_native=attempt)
    if backend!='native':
        result['geometry']=artwork_arrow(item)
    return result


def installation_script(scene, key):
    scene = dict(compile_spatial(scene), arrow_library=(ROOT/'src/illustrator/assets/arrow-styles.ai').as_posix())
    scene['items']=[prepare_arrow(o) for o in scene['items']]
    # Keep the scene and renderer in one ExtendScript closure for the entire run.
    setup = '(function(){' + INITIALIZE + '\n' + NATIVE_TEXT + '\n'
    setup += '\n'.join(t.read_text(encoding='utf-8') for t in (ARROW_TEMPLATE,ARROW_PATH,TEMPLATE))
    setup += '\nvar scene=' + jsx_literal(scene) + ', key=' + jsx_literal(key) + ';\n'
    return setup + '''
        initializeSwarm(scene,key);
        var state=$.global[key]; state.total=0; state.texts=0;
        installNativeArrowTemplates(scene,state,key);
        state.draw=function(indices){
            var items=[], texts=state.texts;
            for(var i=0;i<indices.length;i++){
                var index=indices[i], item=scene.items[index];
                item.swarm_index=index; items.push(item);
                if(item.kind==='text') texts++;
            }
            var total=state.total+items.length;
            var result=renderArtwork({items:items,session_key:key,defer_redraw:true,
                defer_validation:true,expected_total:total,expected_text_total:texts});
            if(result.indexOf('OK|')===0){state.total=total;state.texts=texts;}
            return result;
        };
        return 'cached|'+scene.items.length;
    })();'''


def draw_primitive_wave(client, scene, key, indices, completed, texts):
    script = '$.global[' + jsx_literal(key) + '].draw(' + jsx_literal(indices) + ');'
    result = client.execute_jsx(script)
    if not result.startswith(f'OK|{completed}|{texts}|'):
        raise RuntimeError(result)
    return result.split('|', 3)[3]


def verify_scene(client, scene):
    scene = compile_spatial(scene)
    expected = {('SCI_TEXT_' if item['kind'] == 'text' else 'SCI_PATH_') + item['id']:
                item['text'] if item['kind']=='text' else None for item in scene['items']}
    gradients = {'SCI_PATH_' + item['id']: item['gradient'] for item in scene['items'] if 'gradient' in item}
    arrows = {item['id']: prepare_arrow(item) for item in scene['items'] if item['kind']=='arrow'}
    basic_shapes = {'SCI_PATH_' + item['id']: 8 if item.get('radius') and item['kind']=='rect' else 4
                    for item in scene['items'] if item['kind'] in ('rect','ellipse')}
    script = '''(function(expected,gradients,arrows,basicShapes){
        NATIVE_TEXT
        var doc=app.activeDocument, seen={}, leaves=0, heads={}, nativeCount=0, geometryCount=0;
        if(doc.rasterItems.length || doc.placedItems.length) throw new Error('Raster output');
        for(var id in arrows){
            if(!arrows.hasOwnProperty(id))continue;
            var spec=arrows[id], shaft=doc.pathItems.getByName('SCI_PATH_'+id);
            var geometry=spec.geometry, dashed=shaft.parent.name==='SCI_ARROW_'+id;
            if(!shaft.editable)throw Error('Uneditable arrow: '+id);
            if(shaft.closed || dashed){
                geometryCount++;
                if(!geometry || spec.arrow_backend==='native')throw Error('Unexpected geometric arrow: '+id);
                if(dashed){
                    if(!geometry.shaft || !shaft.parent.editable || shaft.closed || !shaft.stroked ||
                       shaft.parent.pathItems.length!==1+geometry.heads.length)throw Error('Invalid dashed shaft: '+id);
                    for(var j=0;j<geometry.heads.length;j++){
                        var name='SCI_HEAD_'+id+'_'+j, head=shaft.parent.pathItems.getByName(name);
                        if(!head.editable || !head.closed || !head.filled || head.stroked || head.pathPoints.length!==3)
                            throw Error('Invalid geometry arrowhead: '+name);
                        heads[name]=true;
                    }
                }else if(!geometry.outline || !shaft.filled || shaft.stroked){
                    throw Error('Expected a single filled arrow outline: '+id);
                }
            }else{
                nativeCount++;
                if(!spec.attempt_native || !shaft.stroked)throw Error('Native arrow was not requested: '+id);
            }
        }
        for(var i=0;i<doc.pageItems.length;i++){
            var item=doc.pageItems[i]; if(item.typename==='GroupItem') continue;
            if(heads[item.name]){delete heads[item.name];continue;}
            if(!expected.hasOwnProperty(item.name) || seen[item.name]) throw new Error('Unexpected primitive');
            if(expected[item.name]!==null) verifyNativeTextFrame(item,expected[item.name]);
            else if(item.typename!=='PathItem') throw Error('Expected a native path: '+item.name);
            if(basicShapes.hasOwnProperty(item.name) &&
               (!item.editable || !item.closed || item.clipping || item.pathPoints.length!==basicShapes[item.name]))
                throw Error('Incomplete basic shape: '+item.name);
            if(gradients.hasOwnProperty(item.name)){
                var spec=gradients[item.name], paint=item.fillColor, stops=spec.stops;
                if(paint.typename!=='GradientColor' || paint.gradient.gradientStops.length!==stops.length)
                    throw new Error('Native gradient missing: '+item.name);
                var expectedAngle=Math.atan2(spec.start[1]-spec.end[1],spec.end[0]-spec.start[0]);
                var actualAngle=Math.atan2(paint.matrix.mValueB,paint.matrix.mValueA);
                var difference=actualAngle-expectedAngle;
                if(Math.abs(Math.atan2(Math.sin(difference),Math.cos(difference)))>.0001)
                    throw new Error('Gradient direction changed: '+item.name);
                for(var j=0;j<stops.length;j++){
                    var actual=paint.gradient.gradientStops[j];
                    if(Math.abs(actual.rampPoint-stops[j].offset)>.01)
                        throw new Error('Gradient stop changed: '+item.name);
                }
            }
            seen[item.name]=true; leaves++;
        }
        var count=0; for(var name in expected){if(expected.hasOwnProperty(name)) count++;}
        if(count!==leaves) throw new Error('Missing primitive');
        return 'verified|'+leaves+'|'+nativeCount+'|'+geometryCount+'|'+doc.pathItems.length;
    })'''.replace('NATIVE_TEXT',NATIVE_TEXT) + '(' + ','.join(map(jsx_literal, (expected,gradients,arrows,basic_shapes))) + ');'
    result = client.execute_jsx(script).split('|')
    if result[:2] != ['verified',str(len(scene['items']))]:
        raise RuntimeError(result)

    if scene.get('occlusions') or arrows or any(item['kind']=='path' for item in scene['items']):
        objects = []
        for item in scene['items']:
            prefix = 'SCI_TEXT_' if item['kind']=='text' else 'SCI_PATH_'
            objects.append(dict(id=item['id'], name=prefix+item['id'], layer=item['layer'],
                                group=item.get('group'), points=item.get('points'), handles=item.get('handles'),
                                closed=bool(item.get('closed')), geometry=arrows.get(item['id'],{}).get('geometry')))
        verifier = (ROOT/'src/illustrator/jsx/verify_occlusion.jsx').read_text(encoding='utf-8-sig')
        relations=scene.get('occlusions',[])
        check = verifier+'('+jsx_literal(relations)+','+jsx_literal(objects)+');'
        if client.execute_jsx(check) != 'verified|'+str(len(relations)):
            raise RuntimeError('Native occlusion inspection failed')
    return dict(native_arrows=int(result[2]), geometric_arrows=int(result[3]), path_items=int(result[4]),
                verified_basic_shapes=len(basic_shapes))


def write_commands(scene, path, agents, duration):
    """Emit a standalone JSX command file for app.DoJavaScriptFile(path)."""
    waves = plan_primitive_waves(scene, agents)
    key = 'SCI_SWARM_COMMANDS'
    parts = ['// Native Illustrator primitive reconstruction. Generated from a visual reference.',
             '// Run with Illustrator.Application.DoJavaScriptFile using an absolute path.',
             '(function(){',
             f"app.documents.add(DocumentColorSpace.RGB,{scene['width']},{scene['height']});",
             installation_script(scene, key), 'var result;']
    for jobs in waves:
        indices = [index for job in jobs for index in job['indices']]
        parts.append(f'result=$.global[{jsx_literal(key)}].draw({jsx_literal(indices)});')
        parts.append("if(result.indexOf('OK|')!==0) throw new Error(result);")
        parts.append(f'$.sleep({round(duration * 1000 / len(waves))});')
    parts.extend([f'$.global[{jsx_literal(key)}].releaseArrows();',
                  f'delete $.global[{jsx_literal(key)}];', 'return result;', '})();'])
    path.write_text('\n'.join(parts), encoding='utf-8')
