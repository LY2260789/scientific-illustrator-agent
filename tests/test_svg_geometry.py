"""Exercise outline normalization through the shared SVG entry point."""

import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
import uuid
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'examples'))
from progressive_svg import prepare_svg, verify_svg_geometry
from illustrator.com_client import jsx_literal
from illustrator.guarded_client import GuardedIllustratorClient


SVG = '''<svg xmlns="http://www.w3.org/2000/svg" width="140" height="110">
<rect id="panel" data-scientific-outline="0.8" x="10" y="10" width="34" height="24"
      fill="none" stroke="#222222" stroke-width="1.5"/>
<path id="panel-trace" data-trace-of="panel" d="M10 10 L44 10 L44 10.4 L10 10.4 Z" fill="#555555"/>
<path id="reference-axis" d="M15 10 H24" fill="none" stroke="#222222"/>
<path id="leader" data-trace-of="panel" d="M20 10 V49" fill="none" stroke="#222222"/>
<path id="compound" data-trace-of="panel" d="M10 10 H44 V34 H10 Z M11 11 H43 V33 H11 Z"
      fill-rule="evenodd" fill="#222222"/>
<defs><clipPath id="clip"><rect x="10" y="9" width="34" height="4"/></clipPath></defs>
<path id="clipped" data-trace-of="panel" d="M10 10 H44" fill="none" stroke="#222222" clip-path="url(#clip)"/>
<path id="reused" data-trace-of="panel" d="M12 34 H20" fill="none" stroke="#222222"/>
<use href="#reused" x="20" y="0"/>
<polygon id="polygon" data-scientific-outline="0.6" points="55,10 95,10 95,25 55,38"
         fill="none" stroke="#222222"/>
<path id="fragment-top" data-trace-of="polygon" d="M55 10 H95 V25" fill="none" stroke="#222222"/>
<line id="fragment-left" data-trace-of="polygon" x1="55" y1="10" x2="55" y2="38" stroke="#222222"/>
<path id="curve" data-scientific-outline="0.5" d="M10 80 C20 70 40 70 50 80"
      fill="none" stroke="#222222"/>
<path id="curve-left" data-trace-of="curve" d="M10 80 C15 75 22.5 72.5 30 72.5"
      fill="none" stroke="#222222"/>
<path id="curve-right" data-trace-of="curve" d="M30 72.5 C37.5 72.5 45 75 50 80"
      fill="none" stroke="#222222"/>
<ellipse id="ellipse" data-scientific-outline="0.5" cx="100" cy="76" rx="15" ry="10"
         fill="none" stroke="#222222"/>
<circle id="circle" data-scientific-outline="0.5" cx="65" cy="76" r="8" fill="#555555"/>
</svg>'''


def prepared_svg(folder, source=SVG):
    original = folder / 'source.svg'
    prepared = folder / 'prepared.svg'
    original.write_text(source, encoding='utf-8')
    prepare_svg(original, prepared)
    return prepared, json.loads(prepared.with_suffix('.geometry.json').read_text(encoding='utf-8'))


class SVGGeometryTests(unittest.TestCase):
    def test_minimum_sufficient_outlines_preserve_independent_scientific_geometry(self):
        with tempfile.TemporaryDirectory() as temporary:
            prepared, report = prepared_svg(Path(temporary))
            nodes = {e.get('id'): e for e in ET.parse(prepared).getroot().iter() if e.get('id')}
            removed = {row['trace'] for row in report['removed']}
            self.assertEqual(removed, {'panel-trace', 'fragment-top', 'fragment-left', 'curve-left', 'curve-right'})
            self.assertTrue(removed.isdisjoint(nodes))
            self.assertEqual({row['trace'] for row in report['retained']}, {'leader', 'compound', 'clipped', 'reused'})
            self.assertEqual(report['candidates'], [{'trace': 'reference-axis', 'outlines': ['panel']}])
            self.assertTrue({'reference-axis', 'leader', 'compound', 'clip', 'clipped', 'reused'} <= nodes.keys())
            self.assertEqual({name: (spec['anchors'], spec['closed']) for name, spec in report['outlines'].items()},
                             {'panel': (4, True), 'polygon': (4, True), 'curve': (2, False),
                              'circle': (4, True), 'ellipse': (4, True)})
            for name, spec in report['outlines'].items():
                self.assertEqual(list(nodes[spec['unit']]), [nodes[name]])

    def test_requires_a_single_explicit_contour_and_retains_filled_interior(self):
        with tempfile.TemporaryDirectory() as temporary:
            source = SVG.replace('<defs>', '<rect id="solid" data-trace-of="panel" x="10" y="10" '
                                   'width="34" height="24" fill="#222222"/><defs>')
            _, report = prepared_svg(Path(temporary), source)
            self.assertIn('solid', {row['trace'] for row in report['retained']})
            invalid = SVG.replace('d="M10 80 C20 70 40 70 50 80"', 'd="M10 80 H20 M20 80 H40"')
            with self.assertRaisesRegex(ValueError, 'multiple subpaths'):
                prepared_svg(Path(temporary), invalid)

    @unittest.skipUnless(os.environ.get('ILLUSTRATOR_INTEGRATION') == '1',
                         'Requires an interactive Windows Illustrator session')
    def test_native_paths_save_reopen_and_move_independently(self):
        source = '\n'.join(line for line in SVG.splitlines() if not any(
            f'id="{name}"' in line for name in ('reference-axis', 'leader', 'compound', 'clip', 'clipped', 'reused')
        ) and 'fill-rule=' not in line and '<use ' not in line)
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary).resolve()
            prepared, report = prepared_svg(folder, source)
            key = '$.global[' + jsx_literal('SCI_OUTLINES_' + uuid.uuid4().hex) + ']'
            ai = jsx_literal((folder / 'outlines.ai').as_posix())
            panel = jsx_literal(report['outlines']['panel']['unit'])
            curve = jsx_literal(report['outlines']['curve']['unit'])
            with GuardedIllustratorClient() as client:
                try:
                    client.execute_jsx(f'{key}=app.open(new File({jsx_literal(prepared.as_posix())})); "open";',
                                       owned_document=False)

                    class OpenedDocument:
                        def execute_jsx(self, script):
                            return client.execute_jsx(script, owned_document=False)

                    self.assertEqual(verify_svg_geometry(OpenedDocument(), prepared)['verified_svg_outlines'], 5)
                    client.execute_jsx(f'{key}.saveAs(new File({ai}),new IllustratorSaveOptions()); '
                                       f'{key}.close(SaveOptions.DONOTSAVECHANGES); {key}=app.open(new File({ai})); "reopened";',
                                       owned_document=False)
                    self.assertEqual(verify_svg_geometry(OpenedDocument(), prepared)['verified_svg_outlines'], 5)
                    move = f'''(function(doc){{
                        if(doc.pathItems.length!==5) throw Error('Unexpected fragment in native output');
                        var frame=doc.groupItems.getByName({panel}).pathItems[0];
                        var curve=doc.groupItems.getByName({curve}).pathItems[0];
                        if(!frame.closed || frame.pathPoints.length!==4 || !frame.editable)
                            throw Error('A plain frame requires one editable four-anchor outline');
                        var left=frame.left, other=curve.left;
                        frame.translate(13,-7);
                        if(Math.abs(frame.left-left-13)>.01 || curve.left!==other)
                            throw Error('Outline is not independently editable');
                        return 'moved';
                    }})({key});'''
                    self.assertEqual(client.execute_jsx(move, owned_document=False), 'moved')
                finally:
                    if client.available:
                        client.execute_jsx(f'if({key}) {key}.close(SaveOptions.DONOTSAVECHANGES); delete {key}; "closed";',
                                           owned_document=False)
