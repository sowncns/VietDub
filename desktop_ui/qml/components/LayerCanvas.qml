import QtQuick
import QtQuick.Effects
import CapCap

Item {
    id: canvas
    objectName: "layerCanvas"
    required property var app
    required property Item sourceItem
    clip: true
    readonly property var selection: app.trackSelection
    property real groupX: 0
    property real groupY: 0
    Repeater {
        model: canvas.app.layers
        delegate: Item {
            id: box
            readonly property int trackId: canvas.app.trackOf(model)
            readonly property bool grouped: !locked && !canvas.app.lockedTrack(trackId) && canvas.selection.selectedTrack === trackId
            x: (grouped ? Math.max(0,Math.min(1-pw,px+canvas.groupX)) : px) * canvas.width
            y: (grouped ? Math.max(0,Math.min(1-ph,py+canvas.groupY)) : py) * canvas.height
            width: pw * canvas.width
            height: ph * canvas.height
            z: kind === 0 || kind === 4 ? 3 : kind === 3 ? 2 : 1
            visible: shown && !canvas.app.hidden(trackId) && (model.coverSubtitles
                ? canvas.app.subtitleWindows.some(s => canvas.app.playerView.position >= s.begin && canvas.app.playerView.position < s.finish)
                : (kind!==1 || !model.follow || canvas.app.savedLayers.some(r=>r.kind===0 && r.shown &&
                canvas.app.playerView.position>=r.begin && canvas.app.playerView.position<r.finish)) && canvas.app.playerView.position >= begin && canvas.app.playerView.position < finish)
            readonly property bool editing: canvas.app.chosen === index && !canvas.app.playerView.playing && canvas.app.tool >= 4
            Rectangle { anchors.fill: parent; visible: kind === 2; color: tint; opacity: strength / 100 }
            Image {
                anchors.fill: parent
                sourceSize.width: 1920
                // Only local file URLs from the picker. Exclude network paths.
                source: kind === 3 && (Qt.platform.os === "windows"
                        ? /^file:\/\/\/[a-z]:\//i.test(asset)
                        : /^file:\/\/\/[^/\\]/i.test(asset)) ? asset : ""
                fillMode: Image.PreserveAspectFit
                opacity: strength / 100
            }
            Rectangle {
                anchors.centerIn: parent
                width: Math.min(parent.width,words.paintedWidth+8)
                height: Math.min(parent.height,words.paintedHeight+4)
                color: "#a6000000"
                visible: words.visible && model.backdrop
            }
            Text {
                id: words
                anchors.fill: parent
                visible: kind === 0 || kind === 4
                text: caption
                textFormat: Text.PlainText
                color: tint
                font.bold: model.bold
                font.pixelSize: Math.max(1,canvas.height*model.size/100)
                style: model.outline ? Text.Outline : Text.Normal
                styleColor: "black"
                wrapMode: Text.Wrap
                clip: true
                horizontalAlignment: Text.AlignHCenter
                verticalAlignment: Text.AlignVCenter
            }
            Loader {
                anchors.fill: parent
                active: kind === 1 && box.visible && strength > 0
                sourceComponent: Item {
                    ShaderEffectSource {
                        id: crop
                        visible: model.pixelate
                        anchors.fill: parent
                        smooth: false
                        textureSize: model.pixelate ? Qt.size(Math.max(1,box.width/(1+strength/6)),Math.max(1,box.height/(1+strength/6))) : Qt.size(0,0)
                        sourceItem: canvas.sourceItem
                        sourceRect: Qt.rect(canvas.x+box.x,canvas.y+box.y,box.width,box.height)
                    }
                    MultiEffect {
                        visible: !model.pixelate
                        anchors.fill: parent
                        source: crop
                        blurEnabled: true
                        blurMax: 64
                        blurMultiplier: 1.0
                        blur: strength/100
                        autoPaddingEnabled: false
                    }
                }
            }
            Rectangle {
                anchors.fill: parent
                visible: box.editing || box.grouped
                color: "transparent"
                // Subtitle bounds are a wrapping guide, often much wider than the text.
                border.width: kind === 0 ? 0 : 1
                border.color: "#8dbdff"
                Rectangle { visible: box.editing && (kind !== 0 || hitArea.atHandle); anchors.right: parent.right; anchors.bottom: parent.bottom; width: 11; height: 11; color: "white" }
            }
            MouseArea {
                id: hitArea
                readonly property bool atHandle: containsMouse && mouseX > width-14 && mouseY > height-14
                anchors.fill: parent
                enabled: !canvas.app.playerView.playing && !model.locked && !canvas.app.lockedTrack(box.trackId) && (!canvas.selection.layerTrack || box.grouped)
                hoverEnabled: true
                property point origin
                property rect initial
                property bool resize
                cursorShape: box.editing && atHandle ? Qt.SizeFDiagCursor : Qt.SizeAllCursor
                onPressed: mouse => {
                    origin = mapToItem(canvas,mouse.x,mouse.y)
                    initial = Qt.rect(px,py,pw,ph)
                    resize = box.editing && mouse.x > width-14 && mouse.y > height-14
                    if (!box.grouped) canvas.app.choose(index,false)
                }
                onPositionChanged: mouse => {
                    if (!pressed) return
                    const p = mapToItem(canvas,mouse.x,mouse.y)
                    const dx = (p.x-origin.x)/canvas.width, dy = (p.y-origin.y)/canvas.height
                    if (box.grouped) {
                        canvas.groupX = dx
                        canvas.groupY = dy
                    } else if (resize) canvas.app.layers.set(index,{
                        pw:Math.min(1-initial.x,Math.max(0.05,initial.width+dx)),
                        ph:Math.min(1-initial.y,Math.max(0.05,initial.height+dy))})
                    else canvas.app.layers.set(index,{
                        px:Math.max(0,Math.min(1-initial.width,initial.x+dx)),
                        py:Math.max(0,Math.min(1-initial.height,initial.y+dy))})
                }
                onReleased: {
                    if (!box.grouped) { canvas.app.persist(); return }
                    const dx = canvas.groupX, dy = canvas.groupY
                    canvas.groupX = canvas.groupY = 0
                    canvas.selection.moveTrack(dx,dy,0)
                }
                onCanceled: {
                    canvas.groupX = canvas.groupY = 0
                    if (!box.grouped) canvas.app.persist()
                }
            }
        }
    }
}
