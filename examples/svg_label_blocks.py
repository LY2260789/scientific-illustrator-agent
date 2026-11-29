"""Consolidate explicit SVG line runs into one native text frame per label."""
from __future__ import annotations

import math
from pathlib import Path
import xml.etree.ElementTree as ET

from illustrator.com_client import jsx_literal

NS = '{http://www.w3.org/2000/svg}'
TEMPLATE = Path(__file__).with_name('assets')/'combine_svg_labels.jsx'
PREFIXES = ('SCIUNIT','PenUnit_','SCITEXTBLOCK')


def _label_lines(label):
    if label.tag not in ('text',NS+'text') or (label.text or '').strip():
        return None
    lines = list(label)
    if not lines or any(
        part.tag not in ('tspan',NS+'tspan') or set(part.attrib)!={'x','y'} or len(part)
        or not (part.text or '').strip() or (part.tail or '').strip()
        or '\r' in part.text or '\n' in part.text for part in lines
    ):
        return None
    try:
        y = [float(line.get('y')) for line in lines]
        x = [float(line.get('x')) for line in lines]
    except ValueError:
        return None
    if not all(map(math.isfinite,x+y)):
        return None
    leading = y[1]-y[0] if len(y)>1 else None
    if leading is not None and (leading<=0 or any(abs(value-y[0]-i*leading)>.001 for i,value in enumerate(y))):
        return None
    return [line.text for line in lines]


def mark_svg_label_blocks(root):
    """Anchor each supported nested label without joining sibling text elements."""
    ids = {element.get('id') for element in root.iter()}
    counter = 0

    def mark(parent):
        nonlocal counter
        if parent.get('id','').startswith(PREFIXES) and len(parent)==1 and _label_lines(parent[0]):
            return
        for index,element in enumerate(list(parent)):
            if element.tag in ('g',NS+'g'):
                mark(element)
                continue
            lines = _label_lines(element)
            if not lines or len(lines)<2:
                continue
            while f'SCITEXTBLOCK{counter:05d}' in ids:
                counter+=1
            name = f'SCITEXTBLOCK{counter:05d}'
            ids.add(name)
            wrapper = ET.Element(NS+'g',{'id':name})
            parent.remove(element)
            wrapper.append(element)
            parent.insert(index,wrapper)

    mark(root)


def svg_label_blocks(prepared):
    """Collect complete, consistently spaced labels from prepared SVG units."""
    blocks = []
    for unit in ET.parse(prepared).getroot().iter():
        ident = unit.get('id','')
        if ident.startswith(PREFIXES) and len(unit)==1:
            lines = _label_lines(unit[0])
            if lines:
                blocks.append(dict(unit=ident.replace('_',' '),lines=lines))
    return blocks


def combine_labels_script(blocks):
    template = TEMPLATE.read_text(encoding='ascii')
    return template+'('+jsx_literal(blocks)+');'


def combine_prepared_labels(prepared):
    blocks = svg_label_blocks(prepared)
    if any(len(block['lines'])>1 for block in blocks):
        return combine_labels_script(blocks)
    return ''
