// Illustrator endpoint appearances bundled in a clean, versioned AI library.
function nativeArrowOptions(item) {
    var a = item.arrowheads || {};
    return {start: a.start === undefined ? 0 : a.start, end: a.end === undefined ? 7 : a.end,
            startScale: a.start_scale === undefined ? 100 : a.start_scale,
            endScale: a.end_scale === undefined ? 100 : a.end_scale, align: a.align || 0};
}
function nativeArrowKey(item) {
    var a = nativeArrowOptions(item);
    return [a.start, a.end, a.startScale, a.endScale, a.align].join('_');
}
function installNativeArrowTemplates(scene, state, sessionKey) {
    var doc = app.activeDocument, home = doc.activeLayer, layer = null, source = null;
    var templates = state.arrowTemplates = {}, needed = {}, any = false;
    state.releaseArrows = function () {
        if (layer) { layer.visible = true; layer.remove(); layer = null; }
        state.arrowTemplates = {};
    };
    for (var i = 0; i < scene.items.length; i++) {
        var item = scene.items[i];
        if (item.kind === 'arrow' && item.attempt_native) {
            needed[nativeArrowKey(item)] = true; any = true;
        }
    }
    if (!any) return;
    var library = new File(scene.arrow_library);
    if (!library.exists) return;
    // A separate copy avoids activating or closing a user's open library document.
    var copy = new File(Folder.temp.fsName+'/sci_arrow_'+new Date().getTime()+'_'+Math.floor(Math.random()*1e9)+'.ai');
    if (!library.copy(copy)) throw Error('Could not copy Illustrator arrow library');
    try {
        layer = doc.layers.add(); layer.name = '__SCI_LIBRARY_'+sessionKey;
        source = app.open(copy);
        for (var key in needed) {
            if (!needed.hasOwnProperty(key)) continue;
            var prototype;
            try { prototype = source.pathItems.getByName('SCI_ARROW_'+key); }
            catch (missing) { continue; }
            if (key === '0_7_100_76_0') {
                // Slot 7 is the custom GraphicStyle authored in this bundled document.
                prototype = source.pathItems.add();
                prototype.setEntirePath([[0,0],[100,0]]);
                source.graphicStyles[7].applyTo(prototype);
            }
            var bounds = prototype.visibleBounds;
            if (bounds[1]-bounds[3] <= prototype.strokeWidth*1.01)
                throw Error('Arrow library appearance missing for '+key);
            templates[key] = prototype.duplicate(layer,ElementPlacement.PLACEATBEGINNING);
        }
    } finally {
        if (source) source.close(SaveOptions.DONOTSAVECHANGES);
        doc.activate(); doc.activeLayer = home;
        if (layer) layer.visible = false;
        copy.remove();
    }
}
