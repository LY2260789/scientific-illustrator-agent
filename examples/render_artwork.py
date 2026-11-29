"""Render structured native Artwork scenes without a presentation overlay."""
import argparse
import json
from pathlib import Path
import uuid

from progressive_svg import export_png
from illustrator.com_client import jsx_literal
from illustrator.guarded_client import GuardedIllustratorClient as IllustratorClient
from layout.occlusion import compile_spatial
from swarm_primitives import initialize_scene, draw_primitive_wave, validate_scene, verify_scene


def render_artwork(scene, output, reference=None):
    scene = compile_spatial(scene)
    validate_scene(scene)
    output = Path(output).resolve()
    preview = output.with_suffix('.png')
    if output.suffix.lower() != '.ai' or output.exists() or preview.exists():
        raise ValueError('Choose a new .ai path with an unused PNG sibling')
    key = 'Artwork'+uuid.uuid4().hex
    items = scene['items']
    with IllustratorClient() as client:
        client.create_document(scene['width'],scene['height'])
        try:
            initialize_scene(client,scene,key)
            warning = draw_primitive_wave(client,scene,key,list(range(len(items))),len(items),
                                          sum(item['kind']=='text' for item in items))
            client.execute_jsx('$.global['+jsx_literal(key)+'].releaseArrows(); "released";')
            counts=verify_scene(client,scene)
            client.save_document(output)
            export_png(client,preview)
        finally:
            if client.available:
                client.execute_jsx('var s=$.global['+jsx_literal(key)+']; if(s){if(s.releaseArrows)s.releaseArrows();delete $.global['+
                                   jsx_literal(key)+'];} "released";')
    probes = []
    if reference:
        from renderer.reference_checks import compare_reference
        probes = compare_reference(scene,preview,reference)
        failed = [probe['label'] for probe in probes if not probe['passed']]
        if failed:
            raise ValueError(f'Reference differences in {preview}: {failed}')
    return dict(reference_probes=probes, ai=str(output), png=str(preview), objects=len(items),
                verified_occlusions=len(scene.get('occlusions',[])), warnings=warning, **counts)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('scene',type=Path)
    parser.add_argument('--output',type=Path)
    parser.add_argument('--reference',type=Path,help='Registered reference image for scene reference_probes')
    parser.add_argument('--validate-only',action='store_true')
    args=parser.parse_args()
    scene=compile_spatial(json.loads(args.scene.read_text(encoding='utf-8-sig')))
    validate_scene(scene)
    if args.validate_only:
        print('Valid:',len(scene['items']),'objects,',len(scene.get('occlusions',[])),'occlusions')
    elif not args.output:
        parser.error('Provide --output for rendering')
    else:
        print(json.dumps(render_artwork(scene,args.output,args.reference),ensure_ascii=False))
