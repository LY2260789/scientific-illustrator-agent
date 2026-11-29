"""Opt-in regression for native endpoint arrows surviving AI save and reopen."""
import os
import sys
import tempfile
import uuid
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
sys.path.insert(0, str(ROOT / 'examples'))


@unittest.skipUnless(os.environ.get('ILLUSTRATOR_INTEGRATION') == '1',
                     'Requires an interactive Windows Illustrator session')
class NativeArrowIntegrationTests(unittest.TestCase):
    def test_eight_bundled_stroke_presets_in_consecutive_batches(self):
        from illustrator.guarded_client import GuardedIllustratorClient
        from swarm_primitives import initialize_scene, draw_primitive_wave, verify_scene

        scales=[20,57,64.6,76,81.0667,81.4286,88.6667,91.2]
        items=[dict(id='preset_'+str(i),kind='arrow',layer='Endpoints',arrow_backend='native',
                    points=[[12,16+i*26],[180,16+i*26]],stroke='#123456',stroke_width=2,
                    arrowheads=dict(end=7,end_scale=s)) for i,s in enumerate(scales)]
        scene=dict(width=200,height=220,items=items)
        with GuardedIllustratorClient() as client:
            client.create_document(200,220)
            try:
                initialize_scene(client,scene,'PRESET_TEST')
                for i in range(len(items)):
                    draw_primitive_wave(client,scene,'PRESET_TEST',[i],i+1,0)
                client.execute_jsx("$.global.PRESET_TEST.releaseArrows(); 'released';")
                self.assertEqual(verify_scene(client,scene)['native_arrows'],len(items))
                heights=client.execute_jsx("""(function(){var out=[],d=app.activeDocument;
                    for(var i=0;i<8;i++){var p=d.pathItems.getByName('SCI_PATH_preset_'+i),b=p.visibleBounds;
                        out.push((b[1]-b[3])/p.strokeWidth);}
                    return out.join('|');})();""")
                ratios=[float(h)/s for h,s in zip(heights.split('|'),scales)]
                self.assertEqual(len(ratios),len(scales))
                self.assertGreater(min(ratios),.09)
                self.assertLess(max(ratios)-min(ratios),.001)
            finally:
                if client.available:
                    client.execute_jsx("""if($.global.PRESET_TEST){$.global.PRESET_TEST.releaseArrows();
                        delete $.global.PRESET_TEST;}
                        app.activeDocument.close(SaveOptions.DONOTSAVECHANGES); 'closed';""")

    def test_native_arrow_survives_save_and_reopen(self):
        from illustrator.com_client import jsx_literal
        from illustrator.guarded_client import GuardedIllustratorClient as IllustratorClient
        from swarm_primitives import initialize_scene, draw_primitive_wave, verify_scene

        key = 'SCI_ARROW_REGRESSION'
        scene = {'width': 240, 'height': 120, 'items': [
            {'id': 'arrow', 'kind': 'arrow', 'layer': 'Regression', 'group': None,
             'points': [[20, 40], [200, 40]], 'stroke': '#262B75', 'stroke_width': 4,
             'arrow_backend': 'native',
             'arrowheads': {'start': 0, 'end': 7, 'end_scale': 76, 'align': 0}},
            {'id': 'box', 'kind': 'rect', 'layer': 'Regression', 'group': None,
             'x': 20, 'y': 70, 'width': 40, 'height': 20, 'fill': '#CCCCCC'}]}
        inspect = '''function inspectArrow(doc) {
            if(doc.pathItems.length!==2) throw new Error('Unexpected path count');
            var arrow=doc.pathItems.getByName('SCI_PATH_arrow');
            if(arrow.closed || arrow.pathPoints.length!==2)
                throw new Error('Arrow geometry changed');
            var bounds=arrow.visibleBounds;
            if(bounds[1]-bounds[3]<=arrow.strokeWidth+0.01)
                throw new Error('Native endpoint arrowhead missing');
        }'''
        output=Path(tempfile.gettempdir())/('native_arrow_'+uuid.uuid4().hex+'.ai')
        self.addCleanup(output.unlink,missing_ok=True)
        with IllustratorClient() as client:
            client.create_document(240, 120)
            client.execute_jsx('$.global.' + key + 'Doc=app.activeDocument; "tracked";')
            try:
                initialize_scene(client, scene, key)
                draw_primitive_wave(client, scene, key, [0, 1], 2, 0)
                client.execute_jsx('$.global.' + key + '.releaseArrows(); "released";')
                verify_scene(client, scene)
                client.execute_jsx('(function(){' + inspect + 'inspectArrow(app.activeDocument);return "checked";})();')
                client.save_document(output)
                script = '(function(path){' + inspect + '''
                    var doc=app.activeDocument;
                    doc.close(SaveOptions.DONOTSAVECHANGES);
                    delete $.global.SCI_ARROW_REGRESSIONDoc;
                    doc=app.open(new File(path));
                    $.global.SCI_ARROW_REGRESSIONDoc=doc;
                    inspectArrow(doc); return 'persisted|2';
                })(''' + jsx_literal(output.as_posix()) + ');'
                self.assertEqual(client.execute_jsx(script), 'persisted|2')
            finally:
                if client.available:
                    client.execute_jsx('''(function(){
                    var state=$.global.SCI_ARROW_REGRESSION;
                    if(state) state.releaseArrows();
                    var doc=$.global.SCI_ARROW_REGRESSIONDoc;
                    if(doc) doc.close(SaveOptions.DONOTSAVECHANGES);
                    delete $.global.SCI_ARROW_REGRESSION;
                    delete $.global.SCI_ARROW_REGRESSIONDoc;
                    return 'closed test document';
                })();''', owned_document=False)


if __name__ == '__main__':
    unittest.main()
