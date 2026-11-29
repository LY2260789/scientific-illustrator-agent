/* Merge each authored SVG text element inside its own drawing unit. */
(function(blocks){
    var doc=app.activeDocument, prior=app.coordinateSystem, records=[], merged=0, units={};
    app.coordinateSystem=CoordinateSystem.DOCUMENTCOORDINATESYSTEM;
    try {
        // Illustrator can nest positioned tspans inside an unnamed subgroup.
        for(var k=0;k<doc.textFrames.length;k++){
            var frame=doc.textFrames[k], parent=frame.parent;
            while(parent && parent.typename==='GroupItem'){
                if(/^(SCIUNIT\d+|SCITEXTBLOCK\d+|PenUnit \d+)$/.test(parent.name)){
                    if(!units[parent.name])units[parent.name]=[];
                    units[parent.name].push(frame);
                    break;
                }
                parent=parent.parent;
            }
        }
        for(var i=0;i<blocks.length;i++){
            var spec=blocks[i];
            var text=spec.lines.join('\r'), existing=units[spec.unit]||[];
            if(existing.length===1 && existing[0].contents===text)continue;
            if(existing.length!==spec.lines.length)throw Error('Line count differs in '+spec.unit);
            if(spec.lines.length<2)throw Error('Single-line text changed in '+spec.unit);
            var frames=[];
            for(var j=0;j<existing.length;j++){
                var old=existing[j], anchor=old.anchor;
                if(old.kind!==TextType.POINTTEXT)throw Error('Unrecognized SVG text type in '+spec.unit);
                frames.push({item:old,x:anchor[0],y:anchor[1]});
            }
            frames.sort(function(a,b){return b.y-a.y;});
            var first=frames[0], left=first.x, mat=first.item.matrix;
            if(Math.abs(mat.mValueB)>.001||Math.abs(mat.mValueC)>.001||mat.mValueA<=0||mat.mValueD<=0)
                throw Error('The label has a rotated or skewed baseline in '+spec.unit);
            for(j=0;j<frames.length;j++){
                if(frames[j].item.contents!==spec.lines[j])throw Error('Text differs in '+spec.unit);
                left=Math.min(left,frames[j].x);
            }
            var block=first.item.duplicate();
            block.move(first.item,ElementPlacement.PLACEBEFORE);
            records.push({block:block,frames:frames});
            block.name='SCI TEXT - '+spec.lines.join(' ');
            block.contents=text;
            if(first.x!==left)block.translate(left-first.x,0);
            var a=block.textRange.characterAttributes;
            a.autoLeading=false;
            a.leading=(first.y-frames[1].y)/mat.mValueD;
            for(j=0;j<frames.length;j++){
                var para=block.paragraphs[j].paragraphAttributes;
                para.firstLineIndent=(frames[j].x-left)/mat.mValueA;
                para.spaceBefore=0;para.spaceAfter=0;
            }
            if(block.contents!==text||block.paragraphs.length!==spec.lines.length||!block.editable)
                throw Error('The consolidated label is not one editable text object in '+spec.unit);
            merged++;
        }
    } catch(error) {
        for(var j=records.length-1;j>=0;j--)records[j].block.remove();
        throw error;
    } finally {
        app.coordinateSystem=prior;
    }
    for(var i=0;i<records.length;i++){
        var lines=records[i].frames;
        for(var j=0;j<lines.length;j++)lines[j].item.remove();
    }
    app.redraw();
    return 'combined|'+merged+'|'+doc.textFrames.length;
})
