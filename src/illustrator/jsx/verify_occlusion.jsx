/* Inspect actual native ancestry and siblings, including layer and group boundaries. */
(function(relations, objects) {
    var d=app.activeDocument, byName={}, board=d.artboards[0].artboardRect;
    for(var j=0;j<d.pageItems.length;j++){
        var item=d.pageItems[j];
        if(item.typename!=='GroupItem') byName[item.name]=item;
    }
    function ancestry(item){
        var chain=[];
        while(item && item.typename!=='Document' && chain.length<12){
            if(item.locked || (item.typename==='Layer' ? !item.visible : item.hidden))
                throw Error('Object is locked or hidden: '+item.name);
            chain.unshift(item);item=item.parent;
        }
        if(!item || item.typename!=='Document')throw Error('Invalid object ancestry');
        return chain;
    }
    var chains={};
    for(var k=0;k<objects.length;k++){
        var spec=objects[k], leaf=byName[spec.name], chain=ancestry(leaf);
        if(!leaf.editable || chain[0].name!==spec.layer)throw Error('Wrong layer or uneditable: '+spec.name);
        if(spec.group && chain[1].name!=='SCI_GROUP_'+spec.group)throw Error('Wrong group: '+spec.name);
        if(spec.geometry && (leaf.closed || leaf.parent.name==='SCI_ARROW_'+spec.id)){
            var knots=leaf.closed?spec.geometry.outline:spec.geometry.shaft;
            spec.closed=leaf.closed; spec.points=[]; spec.handles=[];
            for(var n=0;n<knots.length;n++){spec.points.push(knots[n].anchor);spec.handles.push(knots[n]);}
        }
        if(spec.points){
            if(leaf.typename!=='PathItem' || leaf.closed!==spec.closed || leaf.pathPoints.length!==spec.points.length)
                throw Error('Lost complete path: '+spec.name);
            for(var p=0;p<spec.points.length;p++){
                var a=leaf.pathPoints[p].anchor, xy=spec.points[p];
                if(Math.abs(a[0]-board[0]-xy[0])>.015 || Math.abs(board[1]-a[1]-xy[1])>.015)
                    throw Error('Anchor changed: '+spec.name+' #'+p);
                if(spec.handles){
                    var sides=['left','right'];
                    for(var s=0;s<2;s++){
                        var side=sides[s], want=spec.handles[p][side] || xy, actual=leaf.pathPoints[p][side+'Direction'];
                        if(Math.abs(actual[0]-board[0]-want[0])>.015 || Math.abs(board[1]-actual[1]-want[1])>.015)
                            throw Error('Bezier handle changed: '+spec.name+' #'+p);
                    }
                }
            }
        }
        chains[spec.id]=chain;
    }
    for(var r=0;r<relations.length;r++){
        var rel=relations[r], front=chains[rel.front], back=chains[rel.back], i=0;
        while(i<front.length && i<back.length &&
              front[i].typename===back[i].typename && front[i].name===back[i].name)i++;
        if(i===front.length || i===back.length)throw Error('Cannot distinguish native siblings: '+rel.back+' and '+rel.front);
        var siblings=i===0?d.layers:front[i].parent.pageItems;
        // Illustrator collections enumerate the front sibling first.
        var first=null, near=front[i].name, far=back[i].name;
        for(var q=0;q<siblings.length;q++){
            var sibling=siblings[q].name;
            if(sibling===near || sibling===far){first=sibling;break;}
        }
        if(first!==near)throw Error('Occlusion order differs: '+rel.back+' behind '+rel.front);
    }
    return 'verified|'+relations.length;
})
