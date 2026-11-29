// Map precomputed knots to Illustrator native corner and Bezier anchors.
function setArrowKnots(path, knots, closed, xy) {
    var points=[], i;
    for(i=0;i<knots.length;i++) points.push(xy(knots[i].anchor));
    path.setEntirePath(points); path.closed=closed;
    for(i=0;i<knots.length;i++){
        var k=knots[i], p=path.pathPoints[i];
        p.leftDirection=xy(k.left); p.rightDirection=xy(k.right);
    }
}

function drawArrowGeometry(parent,id,geometry,xy,paint,width,dashes) {
    var owner=parent, path;
    if(geometry.shaft){
        owner=parent.groupItems.add(); owner.name='SCI_ARROW_'+id;
    }
    path=owner.pathItems.add(); path.name='SCI_PATH_'+id;
    if(geometry.outline){
        setArrowKnots(path,geometry.outline,true,xy);
        path.stroked=false; path.filled=true; path.fillColor=paint;
        return path;
    }
    setArrowKnots(path,geometry.shaft,false,xy);
    path.filled=false; path.stroked=true; path.strokeColor=paint;
    path.strokeWidth=width; path.strokeCap=StrokeCap.BUTTENDCAP; path.strokeDashes=dashes;
    for(var h=0;h<geometry.heads.length;h++){
        var head=owner.pathItems.add(), vertices=[];
        head.name='SCI_HEAD_'+id+'_'+h;
        for(var i=0;i<3;i++)vertices.push(xy(geometry.heads[h][i]));
        head.setEntirePath(vertices); head.closed=true;
        head.stroked=false; head.filled=true; head.fillColor=paint;
    }
    return owner;
}
