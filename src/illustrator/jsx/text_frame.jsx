/* One native point-text object per logical label. Keep paragraph breaks editable. */
function nativeTextContents(value) {
    return String(value).replace(/\r\n|\n/g, "\r");
}

function createNativeTextFrame(parent, name, value) {
    var frame=parent.textFrames.add();
    frame.name=name;
    frame.contents=nativeTextContents(value);
    return frame;
}

function verifyNativeTextFrame(frame, value) {
    if (frame.typename !== "TextFrame" || !frame.editable ||
        frame.contents !== nativeTextContents(value))
        throw new Error("Text block integrity failed: " + frame.name);
}

function applyNativeParagraphLayout(frame, leading, alignment) {
    if(leading !== undefined && leading !== null){
        frame.textRange.characterAttributes.autoLeading=false;
        frame.textRange.characterAttributes.leading=leading;
    }
    if(alignment){
        var modes={left:Justification.LEFT,center:Justification.CENTER,right:Justification.RIGHT};
        frame.textRange.paragraphAttributes.justification=modes[alignment];
    }
}
