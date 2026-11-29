"""Check 3D occlusion and one semantic label in a saved native Illustrator file."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
import uuid

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'src'), str(ROOT/'examples')]
from illustrator.com_client import jsx_literal
from illustrator.guarded_client import GuardedIllustratorClient
from illustrator.jsx_builder import JSXBuilder
from layout.base import compute_layout
from layout.occlusion import compile_spatial
from models.figure_spec import FigureSpec
from progressive_svg import export_png
from swarm_primitives import draw_primitive_wave, initialize_scene, verify_scene
from test_solid_geometry import fixture


@unittest.skipUnless(os.environ.get('ILLUSTRATOR_INTEGRATION') == '1',
                     'Requires an interactive Windows Illustrator session')
class ProjectedArtworkIntegrationTests(unittest.TestCase):
    def test_figure_spec_styles_are_retained_across_repeated_native_renders(self):
        spec = FigureSpec.parse_file(ROOT/'examples/specs/pm25_workflow.json')
        scene = compute_layout(spec)
        script = JSXBuilder.render_scene(scene)
        inspect = r"""(function(){
            var doc=app.activeDocument;
            var multiline=doc.textFrames.getByName('SCI_TEXT_data');
            var single=doc.textFrames.getByName('SCI_TEXT_preprocess');
            var title=doc.textFrames.getByName('SCI_TITLE_text');
            if(doc.textFrames.length!==8 || multiline.paragraphs.length!==2 ||
               multiline.contents!=='Air Quality Data\r+ Meteorological Data' ||
               single.contents!=='Data Preprocessing')
                throw Error('Unexpected label contents or frame count');
            for(var i=0;i<doc.textFrames.length;i++){
                var frame=doc.textFrames[i];
                if(!frame.editable || frame.textRange.characterAttributes.textFont.name!=='ArialMT' ||
                   frame.textRange.characterAttributes.size!==(frame.name===title.name?12:9))
                    throw Error('Wrong text style: '+frame.name);
            }
            return 'verified|8';
        })();"""
        with GuardedIllustratorClient() as client:
            for run in range(3):
                with self.subTest(run=run):
                    client.create_document(scene['width'], scene['height'])
                    try:
                        self.assertEqual(client.execute_jsx(script), 'OK|21|')
                        self.assertEqual(client.execute_jsx(inspect), 'verified|8')
                    finally:
                        if client.available:
                            client.execute_jsx("app.activeDocument.close(SaveOptions.DONOTSAVECHANGES); 'closed';")

    def test_native_faces_and_multiline_editing_after_reopen(self):
        scene = compile_spatial(fixture())
        work_dir = os.environ.get('PROJECTED_QA_DIR')
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(work_dir or temporary).resolve()
            folder.mkdir(exist_ok=True, parents=True)
            ai, png, hidden, restored = (folder/name for name in
                                         ('solids.ai', 'solids.png', 'occluder_off.png', 'restored.png'))
            key = 'SCI_3D_' + uuid.uuid4().hex
            ref = '$.global[' + jsx_literal(key) + ']'
            document = '$.global[' + jsx_literal(key+'Doc') + ']'
            with GuardedIllustratorClient() as client:
                client.create_document(scene['width'], scene['height'])
                client.execute_jsx(document+'=app.activeDocument; "tracked";')
                try:
                    initialize_scene(client, scene, key)
                    count = len(scene['items'])
                    warnings = draw_primitive_wave(client, scene, key, list(range(count)), count, 2)
                    self.assertEqual(warnings, '')
                    client.execute_jsx(ref+'.releaseArrows(); "released";')
                    verify_scene(client, scene)
                    export_png(client, png)
                    client.execute_jsx("app.activeDocument.groupItems.getByName('SCI_GROUP_Solid_Block').hidden=true; 'hidden';")
                    export_png(client, hidden)
                    client.execute_jsx("app.activeDocument.groupItems.getByName('SCI_GROUP_Solid_Block').hidden=false; 'visible';")
                    export_png(client, restored)
                    client.save_document(ai)
                    with Image.open(png) as final, Image.open(hidden) as revealed, Image.open(restored) as again:
                        self.assertEqual(final.tobytes(), again.tobytes())
                        # Inside the crossing and on both exposed ends of the shaft.
                        self.assertNotEqual(final.getpixel((220, 115)), revealed.getpixel((220, 115)))
                        self.assertEqual(revealed.getpixel((220, 115)), final.getpixel((144, 92)))
                        self.assertEqual(revealed.getpixel((220, 115)), final.getpixel((300, 140)))
                    script = document+".close(SaveOptions.DONOTSAVECHANGES); delete "+document+";\n"
                    script += document+"=app.open(new File("+jsx_literal(ai.as_posix())+"));\n"
                    script += r"""
                        var doc=app.activeDocument;
                        var cap=doc.pathItems.getByName('SCI_PATH_Flow__top');
                        if(!cap.editable || !cap.closed || cap.stroked || cap.pathPoints.length!==7)
                            throw Error('Lost or fragmented arrow cap after reopening');
                        var frame=doc.textFrames.getByName('SCI_TEXT_Nutrients');
                        var other=doc.textFrames.getByName('SCI_TEXT_FlowLabel');
                        var a=frame.textRange.characterAttributes;
                        if(doc.textFrames.length!==2 || other.contents!=='Flow' ||
                            !frame.editable || frame.contents!=='Recycled\rnutrients' ||
                            frame.paragraphs.length!==2 || a.textFont.name!=='ArialMT' ||
                            a.size!==16 || a.leading!==20 || a.autoLeading)
                            throw Error('Native label or type attributes changed');
                        for(var i=0;i<frame.paragraphs.length;i++)
                            if(frame.paragraphs[i].paragraphAttributes.justification!==Justification.CENTER)
                                throw Error('Paragraph alignment changed');
                        // Remove and reinsert the delimiter within the same native story.
                        frame.characters[8].remove();
                        if(frame.contents!=='Recyclednutrients') throw Error('Could not join the lines');
                        frame.characters.add('\r',frame.characters[8],ElementPlacement.PLACEBEFORE);
                        if(frame.contents!=='Recycled\rnutrients') throw Error('Could not restore the break: '+frame.contents);
                        frame.characters.add('!');
                        if(frame.contents!=='Recycled\rnutrients!' || doc.textFrames.length!==2)
                            throw Error('Unexpected edit at the end of the story: '+frame.contents);
                        'roundtrip|2';
                    """
                    self.assertEqual(client.execute_jsx(script), 'roundtrip|2')
                finally:
                    if client.available:
                        client.execute_jsx('if('+ref+') '+ref+'.releaseArrows(); delete '+ref+'; if('+document+') '+document+
                                           '.close(SaveOptions.DONOTSAVECHANGES); delete '+document+'; "closed";',
                                           owned_document=False)
