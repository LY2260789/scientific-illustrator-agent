/* Draw a live pen trail, then commit the actual Artwork primitive in its slot. */
(function(key, sprite, handWidth, handHeight){
    var state=$.global[key], doc=app.activeDocument, board=doc.artboards[0].artboardRect;
    var layer=doc.layers.add(), paint=new ExportOptionsPNG24();
    layer.name='Single pen - live hand';
    state.releasePen=function(){if(layer){layer.remove();layer=null;app.redraw();}};
    var hand=layer.placedItems.add();
    hand.file=new File(sprite);hand.name='Cartoon hand';
    hand.width=handWidth;hand.height=handHeight;
    paint.antiAliasing=true;paint.artBoardClipping=true;paint.transparency=false;
    paint.horizontalScale=paint.verticalScale=Math.min(300,160000/Math.max(board[2]-board[0],board[1]-board[3]));
    function xy(p){return [board[0]+p[0],board[1]-p[1]];}
    function move(p){
        hand.position=xy([p[0]-handWidth*87/1536,p[1]-handHeight*636/1024]);
    }
    function capture(path){
        doc.exportFile(new File(path),ExportType.PNG24,paint);
    }
    state.penGesture=function(mark,stage,preview,fps){
        var prior=app.coordinateSystem, ink=null, result, i;
        app.coordinateSystem=CoordinateSystem.DOCUMENTCOORDINATESYSTEM;
        try {
            var pts=mark.points, first=pts[0], start=new Date().getTime();
            var fixed=[], rgb=new RGBColor();
            rgb.red=mark.rgb[0];rgb.green=mark.rgb[1];rgb.blue=mark.rgb[2];
            for(i=0;i<mark.travel;i++){
                var t=(i+1)/mark.travel,e=t*t*(3-2*t);
                move([mark.previous[0]+(first[0]-mark.previous[0])*e,
                      mark.previous[1]+(first[1]-mark.previous[1])*e-3*Math.sin(Math.PI*t)]);
                app.redraw();pace(start,i+1,fps);
            }
            for(i=0;i<pts.length-1;i++){
                var corners=mark.corners[i];
                for(var k=0;k<corners.length;k++)fixed.push(xy(corners[k]));
                fixed.push(xy(pts[i]));move(pts[i]);
                if(fixed.length>=2 && mark.trace){
                    if(!ink){
                        ink=state.slots[mark.index].pathItems.add();ink.name='Wet ink';
                        ink.filled=false;ink.stroked=true;ink.strokeColor=rgb;
                        ink.strokeWidth=mark.width;ink.strokeCap=StrokeCap.ROUNDENDCAP;
                    }
                    ink.setEntirePath(fixed);
                }
                app.redraw();
                if(preview && i===Math.floor(pts.length/2))capture(preview);
                pace(start,mark.travel+i+1,fps);
            }
            if(ink){ink.remove();ink=null;}
            result=state.draw([mark.index]);
            if(result.indexOf('OK|')!==0)throw Error(result);
            move(pts[pts.length-1]);
            layer.visible=false;
            try {capture(stage);}
            finally {layer.visible=true;app.redraw();}
            return result;
        } finally {
            if(ink)ink.remove();
            app.coordinateSystem=prior;
        }
    };
    function pace(start,index,fps){
        var remaining=start+1000*index/fps-new Date().getTime();
        if(remaining>0)$.sleep(Math.round(remaining));
    }
    state.penFinish=function(fps){
        var bounds=hand.position.slice(), start=new Date().getTime(), i;
        for(i=1;i<=8;i++){
            hand.opacity=100*(1-i/8);
            hand.position=[bounds[0]+i*handWidth/14,bounds[1]-i*handHeight/21];
            app.redraw();pace(start,i,fps);
        }
        state.releasePen();app.redraw();
        return 'finished';
    };
    try {
        var prior=app.coordinateSystem;
        app.coordinateSystem=CoordinateSystem.DOCUMENTCOORDINATESYSTEM;
        move([handWidth/2,board[1]-board[3]-handHeight/2]);
        app.coordinateSystem=prior;
        app.redraw();return 'pen ready';
    } catch (error) {
        app.coordinateSystem=prior;
        state.releasePen();throw error;
    }
})
