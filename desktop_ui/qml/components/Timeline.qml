import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import CapCap

Rectangle {
    id: timeline
    required property var viewer
    color: Theme.panel
    readonly property var app: viewer.controls
    property bool layerFocus: false
    property int selectedTrack: -1
    readonly property bool layerTrack: selectedTrack === 1 || selectedTrack === 2 || selectedTrack >= 4
    function inTrack(row) {
        return selectedTrack === app.trackOf(row)
    }
    readonly property var trackLayers: layerTrack ? app.savedLayers.filter(row => inTrack(row)) : []
    // Media is a continuous sequence. Timed layers have independent positions.
    property var picks: []
    property int anchorIndex: -1
    readonly property bool multiple: picks.length > 1
    readonly property int selectionCount: multiple ? picks.length : selectedTrack < 0 ? 0 : layerTrack ? trackLayers.length : rows.length
    property int trackDelta: 0
    readonly property var timedLayers: (multiple && layerFocus ? picks.map(i => app.savedLayers[i]) : trackLayers)
        .filter(row => row && !row.locked && !row.coverSubtitles && !app.lockedTrack(app.trackOf(row)))
    function pick(i, layer, modifiers) {
        const extend = modifiers & (Qt.ControlModifier | Qt.ShiftModifier)
        if (selectedTrack >= 0 || layerFocus !== layer) clearTrack()
        layerFocus = layer
        const prior = layer ? app.chosen : selected
        const anchor = anchorIndex >= 0 ? anchorIndex : prior
        function eligible(n) {
            if (!layer) return n >= 0 && n < rows.length
            const r = app.savedLayers[n]
            return r && !r.locked && !r.coverSubtitles && !app.lockedTrack(app.trackOf(r))
        }
        if (!extend) {
            if (!picks.includes(i)) picks = []
            anchorIndex = i
            if (!layer) selected = i
            return false
        }
        if (!eligible(i)) return true
        const base = eligible(anchor) ? anchor : i
        if (modifiers & Qt.ShiftModifier) {
            const range = []
            const source = layer ? app.savedLayers : rows
            const time = n => layer ? source[n].begin : n
            const lo = Math.min(time(base),time(i)), hi = Math.max(time(base),time(i))
            for (let n=0; n<source.length; n++)
                if (eligible(n) && time(n)>=lo && time(n)<=hi &&
                    (!layer || app.trackOf(source[n]) === app.trackOf(source[i]))) range.push(n)
            picks = range
        } else {
            const current = picks.length ? picks : [base]
            if (!current.includes(i)) picks = current.concat([i])
            else picks = current.length > 1 ? current.filter(n => n !== i) : current
        }
        anchorIndex = base
        if (layer) app.chosen = -1
        else selected = picks[0]
        if (picks.length === 1) {
            const only = picks[0]
            picks = []
            anchorIndex = only
            if (layer) app.chosen = only
        }
        return true
    }
    function moveClips(from, dest) {
        if (!multiple) { commit(3,from,dest,dest); return }
        if (picks.includes(dest)) return
        const group = rows.filter((r,i) => picks.includes(i))
        const rest = rows.filter((r,i) => !picks.includes(i))
        const insert = dest - picks.filter(i => i < dest).length + (dest > from ? 1 : 0)
        rest.splice(insert,0,...group)
        commit(0,0,0,insert,rest)
    }
    function movePicked(ms) {
        if (!ms || !multiple || !layerFocus || timedLayers.length !== picks.length) return
        const next = app.savedLayers.map((r,i) => picks.includes(i)
            ? Object.assign({},r,{begin:r.begin+ms,finish:r.finish+ms}) : r)
        app.commitLayers(next)
    }
    readonly property int minShift: timedLayers.reduce((limit,r) => Math.max(limit,-r.begin), -viewer.duration)
    readonly property int maxShift: timedLayers.reduce((limit,r) => Math.min(limit,viewer.duration-r.finish), viewer.duration)
    function moveTrack(dx, dy, ms) {
        if (!layerTrack || app.lockedTrack(selectedTrack) || !(dx || dy || ms)) return
        const updated = app.savedLayers.map(row => {
            if (!inTrack(row) || row.locked) return row
            if (ms) return row.coverSubtitles ? row : Object.assign({},row,{begin:row.begin+ms,finish:row.finish+ms})
            return Object.assign({},row,{
                px:Math.max(0,Math.min(1-row.pw,row.px+dx)),
                py:Math.max(0,Math.min(1-row.ph,row.py+dy))})
        })
        app.commitLayers(updated)
    }
    function selectTrack(track) {
        clearTrack()
        forceActiveFocus()
        viewer.pause()
        if (track !== 0 && track !== 3) {
            app.selectTool(track === 2 ? 5 : 4)
            app.showProps = true
        }
        app.chosen = -1
        trackDelta = 0
        selectedTrack = track
        layerFocus = layerTrack
        if (!layerTrack || !viewer.seekable) return
        // When the playhead is in a gap, show a draggable item from this track.
        const spans = []
        for (const row of trackLayers) {
            if (row.locked || !row.shown) continue
            if (row.coverSubtitles) {
                spans.push(...app.subtitleWindows)
                break
            }
            spans.push(row)
        }
        const pos = viewer.position
        if (spans.length && !spans.some(r => r.begin <= pos && pos < r.finish)) {
            const target = spans.find(r => r.begin >= pos) || spans[0]
            viewer.seek(target.begin)
        }
    }
    function clearTrack() {
        picks = []
        anchorIndex = -1
        trackDelta = 0
        if (selectedTrack < 0) return
        selectedTrack = -1
        layerFocus = false
    }
    readonly property bool subtitleSelected: layerFocus && app.currentLayer?.kind === 0
    function editCaption(i) {
        const row = app.layers.get(i)
        if (!row || row.kind !== 0 || row.locked || app.lockedTrack(app.trackOf(row))) return
        app.choose(i, true)
        layerFocus = true
        editor.rowIndex = i
        editor.failure = ""
        redub.checked = !!app.workspace.voicePath && row.shown && app.trackOf(row) === (app.workspace.voiceSettings?.subtitleTrack ?? app.activeSubtitle) && !app.lockedTrack(3)
        editor.translation = row.sourceType === "translation"
        editor.key = row.memoryKey || (!row.sourceType && !row.original && row.caption.trim()
            ? "OCR " + app.jobs.codes[app.jobs.sourceIndex] + ":" + row.caption.trim() : "")
        learn.checked = !!row.memoryKey && editor.allowed
        input.text = row.caption
        editor.x = Math.max(6, Math.min(width-editor.width-6, lane.x + row.begin*scaleMs-lane.contentX))
        editor.y = 60 + trackHeight - editor.height - 4
        editor.open()
        input.forceActiveFocus()
        input.selectAll()
    }
    Popup {
        id: editor
        property string key: ""
        property bool waiting: false
        property string failure: ""
        readonly property string voiceName: timeline.app.workspace.profiles?.[timeline.app.currentLayer?.speaker]?.voice
            || timeline.app.workspace.voiceSettings?.name || timeline.app.voiceIds[timeline.app.jobs.voiceIndex] || ""
        Connections {
            target: timeline.app.store
            ignoreUnknownSignals: true
            function onCompleted(data) {
                if (data._task !== "revoice" || !editor.waiting) return
                editor.waiting = false
                if (data.error || !data.path) {
                    editor.failure = data.error || "Không thể lồng lại câu."
                    timeline.app.jobs.logLine(editor.failure)
                    return
                }
                editor.applyText(data.path)
            }
        }
        property bool translation: false
        readonly property bool allowed: !!key && (translation ? timeline.app.memory.translationEnabled : timeline.app.memory.ocrEnabled)
        property int rowIndex: -1
        width: Math.min(460, timeline.width-12)
        padding: 10
        modal: true
        focus: true
        closePolicy: waiting ? Popup.NoAutoClose : Popup.CloseOnEscape
        background: Rectangle { radius: 10; color: Theme.panel; border.width: 1; border.color: Theme.accentBorder }
        function save() {
            const row = timeline.app.layers.get(rowIndex)
            if (waiting || !row || row.locked || !input.text.trim()) return
            if (redub.visible && redub.checked && input.text !== row.caption) {
                if (timeline.app.jobs.running || timeline.app.store.busy) {
                    failure = "Hãy đợi tác vụ hiện tại hoàn tất."
                    return
                }
                waiting = true
                failure = ""
                const jobs = timeline.app.jobs
                jobs.logLine("Đang lồng lại câu tại " + timeline.viewer.clock(row.begin))
                timeline.app.store.run("revoice", {index:rowIndex,caption:input.text,
                    name:voiceName,speed:jobs.voiceSpeed,target:jobs.codes[jobs.targetIndex+1]}, "")
                return
            }
            applyText("")
        }
        function applyText(voicePath) {
            const row = timeline.app.layers.get(rowIndex)
            if (input.text !== row.caption) {
                const edit = allowed && learn.checked ? timeline.app.memory.change(key,input.text) : null
                timeline.app.layers.setProperty(rowIndex, "caption", input.text)
                if (allowed && learn.checked && !row.memoryKey)
                    timeline.app.layers.set(rowIndex,{memoryKey:key,sourceType:"ocr"})
                if (!timeline.app.persist(edit,voicePath)) { failure = "Không lưu được thay đổi."; return }
                if (voicePath) {
                    timeline.viewer.hearVoice = true
                    timeline.viewer.seek(row.begin)
                    timeline.app.jobs.logLine("Đã cập nhật phụ đề và giọng đọc của câu vừa sửa.")
                }
            }
            close()
        }
        contentItem: ColumnLayout {
            enabled: !editor.waiting
            spacing: 8
            StudioTextArea {
                id: input
                objectName: "timelineCaption"
                Layout.fillWidth: true
                Layout.preferredHeight: 74
                Keys.onPressed: event => {
                    if ((event.key === Qt.Key_Return || event.key === Qt.Key_Enter) && !(event.modifiers & Qt.ShiftModifier)) {
                        event.accepted = true
                        editor.save()
                    }
                }
            }
            StudioCheckBox {
                id: redub
                objectName: "redubCaption"
                visible: !!timeline.app.workspace.voicePath && !!timeline.app.currentLayer?.shown &&
                    !timeline.app.lockedTrack(3) && timeline.app.trackOf(timeline.app.currentLayer) ===
                    (timeline.app.workspace.voiceSettings?.subtitleTrack ?? timeline.app.activeSubtitle)
                text: "Tự lồng lại câu này · " + editor.voiceName
            }
            Label {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                visible: editor.waiting || !!editor.failure
                text: editor.waiting ? "Đang tạo giọng cho câu vừa sửa…" : editor.failure
                color: editor.waiting ? Theme.muted : Theme.warning
            }
            StudioCheckBox {
                id: learn
                objectName: "rememberCaption"
                visible: editor.allowed
                text: editor.translation ? "Ghi nhớ bản dịch đã sửa" : "Ghi nhớ cho OCR"
            }
            RowLayout {
                spacing: 8
                Label { text: "Shift+Enter xuống dòng"; color: Theme.muted; font.pixelSize: 12; Layout.fillWidth: true }
                StudioButton { text: "Hủy"; onClicked: editor.close() }
                StudioButton { text: "Lưu  ↵"; highlighted: true; enabled: !!input.text.trim(); onClicked: editor.save() }
            }
        }
    }
    function undo(back) {
        if (layerFocus) app.history(back)
        else commit(back ? -1 : -2,0,0,0)
    }
    function removeSelected() {
        if (!canDelete) return
        if (multiple) {
            if (layerFocus) app.commitLayers(app.savedLayers.filter((r,i) => !picks.includes(i)))
            else commit(0,0,0,Math.min(...picks),rows.filter((r,i) => !picks.includes(i)))
            return
        }
        if (layerTrack) {
            const kept = app.savedLayers.filter(row => !inTrack(row) || row.locked)
            if (app.commitLayers(kept)) selectedTrack = -1
            return
        }
        if (!layerFocus) { commit(2,selected,0,selected); return }
        const i = app.chosen
        if (!app.currentLayer || app.currentLayer.locked) return
        app.chosen = -1
        app.layers.remove(i)
        app.persist()
    }
    readonly property bool mediaLocked: app.lockedTrack(0) || app.lockedTrack(3)
    readonly property bool canDelete: editable && (multiple ? (layerFocus ? timedLayers.length === picks.length : !mediaLocked && rows.length > picks.length)
        : selectedTrack >= 0
        ? layerTrack && !app.lockedTrack(selectedTrack) && trackLayers.some(row => !row.locked)
        : layerFocus ? !!app.currentLayer && !app.currentLayer.locked && !app.lockedTrack(app.trackOf(app.currentLayer)) : !mediaLocked && rows.length>1)
    readonly property bool canUndo: editable && (layerFocus || !mediaLocked) && (layerFocus ? app.undoLayers.length : past.length) > 0
    readonly property bool canRedo: editable && (layerFocus || !mediaLocked) && (layerFocus ? app.redoLayers.length : future.length) > 0
    property int selected: 0
    property real zoom: 1
    property var past: []
    property var future: []
    readonly property var rows: viewer.clips
    // Clips stay clickable while a text field has focus; pressing one moves focus
    // to the timeline so editing and shortcuts become available again.
    readonly property bool ready: visible && !editor.visible && viewer.seekable && !!viewer.controls.store
        && !viewer.controls.store.busy && !viewer.controls.home
    readonly property bool editable: ready && !viewer.controls.typing
    readonly property real scaleMs: lane.contentWidth / Math.max(1,viewer.duration)
    readonly property int cursorIndex: viewer.locate(viewer.position)
    readonly property var cursorClip: rows[cursorIndex]
    readonly property bool canSplit: editable && !multiple && !mediaLocked && selectedTrack < 0 && rows.length < 4096 && !!cursorClip
        && viewer.position > cursorClip.offset && viewer.position < cursorClip.offset + cursorClip.end - cursorClip.start
    readonly property bool canJoin: editable && !multiple && !mediaLocked && selectedTrack < 0 && selected+1 < rows.length && rows[selected].end === rows[selected+1].start
    Connections {
        target: timeline.viewer.controls
        function onSavedLayersChanged() {
            if (timeline.layerFocus && timeline.multiple) timeline.clearTrack()
        }
        function onChosenChanged() {
            if (timeline.app.chosen >= 0) timeline.clearTrack()
        }
        function onToolChanged() {
            timeline.clearTrack()
            if (timeline.app.tool !== 4 && timeline.app.tool !== 5) timeline.layerFocus = false
        }
        function onProjectChanged() {
            editor.close()
            lane.stopDrag()
            lane.heldClip = -1
            lane.heldCue = -1
            timeline.clearTrack()
            timeline.layerFocus = false
            timeline.past = []
            timeline.future = []
            timeline.selected = 0
            timeline.zoom = 1
            lane.contentX = 0
        }
    }
    function commit(op, index, value, dest, replacement = null) {
        if (!editable || mediaLocked) return
        clearTrack()
        layerFocus = false
        viewer.pause()
        const old = {rows:rows, selected:selected, time:viewer.position}
        const history = op === -1 ? past : future
        const state = op < 0 ? history[history.length-1] : null
        const result = viewer.controls.store.edit(state ? state.rows : (replacement || rows), viewer.sourceLength,
            Math.max(0,op), state ? 0 : index, Math.round(value))
        if (!result.length) return
        past = op === -1 ? past.slice(0,-1) : past.slice(-49).concat([old])
        future = op === -1 ? future.concat([old]) : op === -2 ? future.slice(0,-1) : []
        viewer.edits = result
        selected = Math.min(result.length-1, state ? state.selected : dest)
        viewer.seek(state ? state.time : rows[selected].offset)
    }
    function split() {
        if (canSplit) commit(1,cursorIndex,cursorClip.start + viewer.position - cursorClip.offset,cursorIndex+1)
    }
    function changeZoom(factor, anchor = viewer.position * scaleMs - lane.contentX) {
        const time = (lane.contentX + anchor) / scaleMs
        zoom = Math.min(128, Math.max(1, zoom * factor))
        lane.contentX = Math.max(0,Math.min(lane.contentWidth-lane.width,time*scaleMs-anchor))
    }
    Shortcut { sequence: "Ctrl+B"; enabled: timeline.canSplit; onActivated: timeline.split() }
    Shortcut { sequence: "Delete"; enabled: timeline.canDelete; onActivated: timeline.removeSelected() }
    Shortcut { sequence: "Ctrl+Z"; enabled: timeline.canUndo; onActivated: timeline.undo(true) }
    Shortcut { sequence: "Ctrl+Y"; enabled: timeline.canRedo; onActivated: timeline.undo(false) }
    component Tool: Button {
        id: toolBtn
        flat: true
        hoverEnabled: true
        focusPolicy: Qt.NoFocus
        implicitHeight: 26
        implicitWidth: Math.max(28, toolLabel.implicitWidth + 20)
        opacity: enabled ? 1.0 : 0.42
        background: Rectangle {
            radius: 6
            color: toolBtn.down || toolBtn.checked ? Theme.accentSoft : toolBtn.hovered ? Theme.panelHover : Theme.panelRaised
            border.width: toolBtn.checked ? 1 : 0
            border.color: Theme.accentBorder
        }
        contentItem: Label {
            id: toolLabel
            text: toolBtn.text
            font.pixelSize: 12
            font.weight: toolBtn.checked ? Font.DemiBold : Font.Normal
            color: toolBtn.checked ? "#a8caff" : Theme.text
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
        }
    }
    Rectangle { width: parent.width; height: 1; color: Theme.borderSubtle }
    Rectangle { y: 35; width: parent.width; height: 1; color: Theme.borderSubtle }
    RowLayout {
        width: parent.width; height: 36; spacing: 5
        Label {
            Layout.leftMargin: 12
            Layout.preferredWidth: 138
            text: timeline.multiple || timeline.selectedTrack >= 0 ? "Đã chọn " + timeline.selectionCount + " mục" : "Dòng thời gian"
            font.bold: true
            color: Theme.text
            HoverHandler { id: helpHover }
            ToolTip.visible: helpHover.hovered
            ToolTip.text: "Ctrl + nhấp để chọn nhiều khối · Shift + nhấp để chọn một dải · Esc để bỏ chọn nhóm"
        }
        Tool { text: "Hoàn tác"; enabled: timeline.canUndo; onClicked: timeline.undo(true) }
        Tool { text: "Làm lại"; enabled: timeline.canRedo; onClicked: timeline.undo(false) }
        Tool { visible: timeline.subtitleSelected; text: "Sửa câu"; enabled: !timeline.app.currentLayer?.locked; onClicked: timeline.editCaption(timeline.app.chosen) }
        Tool { visible: !timeline.subtitleSelected; text: "Cắt"; enabled: timeline.canSplit; onClicked: timeline.split() }
        Tool { visible: !timeline.subtitleSelected; text: "Nối"; enabled: timeline.canJoin; onClicked: timeline.commit(6,timeline.selected,0,timeline.selected) }
        Tool { text: timeline.layerTrack ? "Xóa mục mở khóa" : "Xóa"; enabled: timeline.canDelete; onClicked: timeline.removeSelected() }
        Tool {
            id: magnet
            text: "Hút mép"
            checkable: true
            checked: true
            palette.buttonText: checked ? "#83dfff" : Theme.muted
            ToolTip.visible: hovered
            ToolTip.text: "Căn vào đầu phát và mép khối · Giữ Alt để tạm tắt"
        }
        Item { Layout.fillWidth: true }
        Label { visible: timeline.width >= 1220; text: timeline.rows.length + " đoạn   ·   " + timeline.viewer.clock(timeline.viewer.duration); color: Theme.muted }
        Tool { text: "−"; enabled: timeline.zoom>1; onClicked: timeline.changeZoom(0.5) }
        Slider {
            id: zoomSlider
            objectName: "timelineZoom"
            Accessible.name: "Thu phóng dòng thời gian"
            Layout.preferredWidth: 115
            Layout.preferredHeight: 28
            from: 0; to: 7; stepSize: 1
            snapMode: Slider.SnapAlways
            focusPolicy: Qt.NoFocus
            value: Math.log2(timeline.zoom)
            onMoved: timeline.changeZoom(Math.pow(2,value) / timeline.zoom)
            background: Rectangle {
                x: zoomSlider.leftPadding; y: (zoomSlider.height-4)/2
                width: zoomSlider.availableWidth; height: 4; radius: 2; color: Theme.border
                Rectangle { width: parent.width*zoomSlider.visualPosition; height: 4; color: Theme.accent; radius: 2 }
            }
            handle: Rectangle {
                width: 13; height: 13; radius: 7
                x: zoomSlider.leftPadding + (zoomSlider.availableWidth-width)*zoomSlider.visualPosition
                y: (zoomSlider.height-height)/2
                color: zoomSlider.pressed ? Theme.accent : "#cbe2ff"
            }
        }
        Label { Layout.preferredWidth: 34; text: timeline.zoom + "×"; color: Theme.text }
        Tool { text: "+"; enabled: timeline.zoom<128; onClicked: timeline.changeZoom(2) }
        Tool { text: "Vừa khung"; onClicked: timeline.changeZoom(0) }
    }
    readonly property var trackOrder: [0,...app.subtitleIds,2,3]
    readonly property real trackHeight: (height-72)/trackOrder.length
    component TrackButton: ToolButton {
        required property int trackId
        required property bool lock
        readonly property bool active: lock ? timeline.app.lockedTrack(trackId) : timeline.app.hidden(trackId)
        objectName: (lock ? "trackLock" : "trackEye") + trackId
        width: 26; height: Math.min(28,parent.height)
        anchors.verticalCenter: parent.verticalCenter
        enabled: !!timeline.app.project && !editor.visible && !timeline.app.store?.busy
        onClicked: timeline.app.toggleTrack(trackId,lock)
        Accessible.name: lock ? (active ? "Mở khóa" : "Khóa") : (active ? "Hiện" : "Ẩn")
        ToolTip.visible: hovered
        ToolTip.text: Accessible.name + (lock && (trackId===0 || trackId===3) ? " · V1 và A1 dùng chung điểm cắt" : "")
        contentItem: Canvas {
            id: icon
            onWidthChanged: requestPaint()
            onHeightChanged: requestPaint()
            readonly property bool stateOn: parent.active
            onStateOnChanged: requestPaint()
            onPaint: {
                const c = getContext("2d")
                c.reset()
                c.translate(width/2,height/2)
                c.strokeStyle = stateOn ? "#ffb768" : "#c2d1e6"
                c.lineWidth = 1.5
                c.beginPath()
                if (parent.lock) {
                    c.rect(-5,-1,10,8)
                    c.moveTo(-3.5,-1); c.lineTo(-3.5,stateOn ? -3 : -5)
                    c.arc(0,stateOn ? -3 : -5,3.5,Math.PI,2*Math.PI)
                    if (stateOn) c.lineTo(3.5,-1)
                } else {
                    c.moveTo(-8,0); c.quadraticCurveTo(0,-10,8,0); c.quadraticCurveTo(0,10,-8,0)
                    c.moveTo(2,0); c.arc(0,0,2,0,2*Math.PI)
                    if (stateOn) { c.moveTo(-7,-7); c.lineTo(7,7) }
                }
                c.stroke()
            }
        }
    }
    Column {
        y: 60
        Repeater {
            model: timeline.trackOrder
            Rectangle {
                id: header
                required property int modelData
                required property int index
                readonly property int tid: modelData
                readonly property string label: ["Video","Phụ đề","Hiệu ứng","Âm thanh"][tid] ||
                    ("Dịch " + (timeline.app.savedLayers.find(r=>timeline.app.trackOf(r)===tid)?.language || "").toUpperCase())
                width: timeline.width; height: timeline.trackHeight
                color: timeline.selectedTrack === tid ? Theme.accentSoft : index%2 ? "#191c21" : "#21252b"
                MouseArea {
                    objectName: "trackHeader" + header.tid
                    width: lane.x-54; height: parent.height
                    enabled: !!timeline.app.project && !editor.visible
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: timeline.selectTrack(header.tid)
                    ToolTip.visible: containsMouse
                    ToolTip.delay: 500
                    ToolTip.text: "Chọn toàn bộ dòng " + header.label
                    Rectangle { anchors.fill: parent; color: parent.containsMouse ? "#20ffffff" : "transparent" }
                }
                Rectangle {
                    x: 5; anchors.verticalCenter: parent.verticalCenter
                    width: 26; height: Math.min(21,parent.height-4); radius: 5
                    color: ["#254574","#543977","#704526","#175345"][header.tid] || "#256268"
                    Label { anchors.centerIn: parent; font.bold: true; font.pixelSize: 11; text: ["V1","S1","FX","A1"][header.tid] || "S"+(header.tid-2) }
                }
                Label { x: 36; width: 64; elide: Text.ElideRight; anchors.verticalCenter: parent.verticalCenter; text: header.label; font.pixelSize: 12; color: Theme.text }
                TrackButton { x: 101; trackId: header.tid; lock: true }
                TrackButton { x: 127; trackId: header.tid; lock: false }
            }
        }
    }
    Flickable {
        id: lane
        objectName: "timelineLane"
        property int moving: -1
        property int destination: -1
        property real displacement: 0
        property var dragOwner: null
        property real pointerX: 0
        property int guide: -1
        property var edges: []
        // Keep the mouse grab alive even when auto-scroll takes its source offscreen.
        property int heldClip: -1
        property int heldCue: -1
        // Page the overscan window so ordinary scrolling doesn't recheck every row.
        readonly property real overscan: Math.max(128, width / 4)
        readonly property int viewportPage: Math.floor(contentX / overscan)
        readonly property real firstTime: ((viewportPage - 1) * overscan) / Math.max(timeline.scaleMs, 0.000001)
        readonly property real lastTime: ((viewportPage + 2) * overscan + width) / Math.max(timeline.scaleMs, 0.000001)
        function nearViewport(start, end) {
            return end >= firstTime && start <= lastTime
        }
        readonly property var visibleSubtitleWindows: {
            const spans = timeline.app.subtitleWindows
            // The merged windows are ordered and non-overlapping.
            let lo = 0, hi = spans.length
            while (lo < hi) {
                const mid = (lo + hi) >> 1
                if (spans[mid].finish < firstTime) lo = mid + 1
                else hi = mid
            }
            let end = lo
            while (end < spans.length && spans[end].begin <= lastTime) ++end
            return spans.slice(lo, end)
        }
        function prepareEdges(index) {
            const points = [0,timeline.viewer.position,timeline.viewer.duration]
            for (const clip of timeline.rows) points.push(clip.offset)
            timeline.app.savedLayers.forEach((r,i) => {
                if (i !== index && !timeline.picks.includes(i) && !timeline.inTrack(r) && !r.coverSubtitles)
                    points.push(r.begin,r.finish)
            })
            edges = points.sort((a,b) => a-b)
        }
        function snap(ms, starts, low, high, bypass) {
            guide = -1
            let best = 7/timeline.scaleMs, shift = ms
            if (magnet.checked && ms && !bypass) for (const start of starts) {
                const t = start + ms
                let a = 0, b = edges.length
                while (a < b) {
                    const mid = (a+b) >> 1
                    if (edges[mid] < t) a = mid+1
                    else b = mid
                }
                for (let i=Math.max(0,a-1); i<=a && i<edges.length; i++) {
                    const diff = Math.abs(edges[i]-t), candidate = edges[i]-start
                    if (diff < best && candidate >= low && candidate <= high) {
                        best = diff
                        shift = candidate
                        guide = edges[i]
                    }
                }
            }
            return Math.max(low,Math.min(high,shift))
        }
        Timer {
            interval: 24
            repeat: true
            running: !!lane.dragOwner && timeline.zoom > 1 && (lane.pointerX < 28 || lane.pointerX > lane.width-28)
            onTriggered: {
                const x = lane.contentX
                const step = lane.pointerX < 28 ? lane.pointerX-28 : lane.pointerX-lane.width+28
                lane.contentX = Math.max(0,Math.min(lane.contentWidth-lane.width,x+Math.max(-20,Math.min(20,step))))
                if (x !== lane.contentX && lane.dragOwner) lane.dragOwner.updateDrag(lane.pointerX+lane.contentX)
            }
        }
        Rectangle {
            visible: lane.guide >= 0
            x: lane.guide*timeline.scaleMs
            width: 2
            y: 23
            height: lane.height-23
            color: "#70e4ce"
            z: 6
        }
        function stopDrag() {
            dragOwner = null
            guide = -1
            edges = []
            moving = -1
            destination = -1
            displacement = 0
        }
        x: 155; y: 36; width: parent.width-x; height: parent.height-y
        clip: true; contentWidth: width*timeline.zoom; contentHeight: height
        boundsBehavior: Flickable.StopAtBounds
        interactive: false
        WheelHandler {
            target: null
            acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
            onWheel: event => {
                // Wheel coordinates are relative to the scrolled content.
                if (event.angleDelta.y && !(event.modifiers & Qt.ShiftModifier))
                    timeline.changeZoom(event.angleDelta.y > 0 ? 2 : 0.5, event.x - lane.contentX)
                else lane.contentX = Math.max(0, Math.min(lane.contentWidth-lane.width,
                    lane.contentX - (event.angleDelta.x || event.angleDelta.y)))
            }
        }
        MouseArea {
            anchors.fill: parent
            acceptedButtons: Qt.MiddleButton
            property real origin
            onPressed: mouse => origin = mouse.x
            onPositionChanged: mouse => {
                if (pressed) lane.contentX = Math.max(0, Math.min(lane.contentWidth-lane.width, lane.contentX + origin - mouse.x))
            }
        }
        ScrollBar.horizontal: ScrollBar { policy: ScrollBar.AlwaysOn; interactive: true }
        Rectangle {
            id: ruler
            objectName: "timelineRuler"
            x: lane.contentX
            width: lane.width; height: 24
            color: Theme.panelRaised
            readonly property int stepTime: {
                const target = 86 / Math.max(timeline.scaleMs, 0.000001)
                const steps = [1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000,
                    10000, 15000, 30000, 60000, 120000, 300000, 600000, 900000,
                    1800000, 3600000, 7200000, 18000000, 43200000, 86400000]
                return steps.find(ms => ms >= target) || Math.ceil(target / 86400000) * 86400000
            }
            readonly property real tickWidth: Math.max(1, stepTime * timeline.scaleMs)
            readonly property int firstTick: Math.max(0, Math.floor(lane.contentX / tickWidth) - 1)
            readonly property int tickCount: timeline.viewer.duration > 0 ? Math.ceil(width / tickWidth) + 3 : 1
            Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.border }
            Repeater {
                model: ruler.tickCount
                delegate: Item {
                    readonly property real time: (ruler.firstTick + index) * ruler.stepTime
                    x: (ruler.firstTick + index) * ruler.tickWidth - lane.contentX
                    visible: time <= timeline.viewer.duration
                    width: ruler.tickWidth; height: ruler.height
                    Label {
                        x: 5; y: 1
                        text: timeline.viewer.clock(parent.time) + (ruler.stepTime < 1000
                            ? "." + String(parent.time % 1000).padStart(3, "0") : "")
                        color: Theme.text; font.family: "Consolas"; font.pixelSize: 11
                    }
                    Rectangle { anchors.bottom: parent.bottom; width: 1; height: 6; color: Theme.muted }
                    Rectangle {
                        x: parent.width / 2
                        anchors.bottom: parent.bottom
                        width: 1; height: 3; color: Theme.muted; opacity: 0.5
                        visible: parent.time + ruler.stepTime / 2 <= timeline.viewer.duration
                    }
                }
            }
        }
        MouseArea {
            width: lane.contentWidth; height: 24
            onPressed: mouse => { timeline.clearTrack(); timeline.viewer.seek(mouse.x/timeline.scaleMs) }
            onPositionChanged: mouse => { if (pressed) timeline.viewer.seek(mouse.x/timeline.scaleMs) }
        }
        Repeater {
            model: timeline.rows
            delegate: Item {
                id: pair
                readonly property bool moving: lane.moving >= 0 && (lane.moving === number || timeline.picks.includes(number))
                z: moving ? 2 : 0
                x: modelData.offset*timeline.scaleMs
                width: Math.max(1,(modelData.end-modelData.start)*timeline.scaleMs)
                height: lane.height
                property int number: index
                property var segment: modelData
                readonly property real visualStart: segment.offset + (moving ? lane.displacement / timeline.scaleMs : 0)
                Repeater {
                    model: lane.heldClip === pair.number || lane.nearViewport(pair.visualStart,
                        pair.visualStart + pair.segment.end - pair.segment.start) ? 2 : 0
                    delegate: Rectangle {
                        x: pair.moving ? lane.displacement : 0
                        y: 25 + index*(timeline.trackOrder.length-1)*timeline.trackHeight
                        opacity: timeline.app.hidden(index*3) ? 0.35 : pair.moving ? 0.8 : 1
                        height: timeline.trackHeight-2
                        width: Math.max(1,pair.width-1)
                        radius: 3
                        clip: true
                        color: index ? (picked ? "#216c5e" : "#175348") : (picked ? "#315f9d" : "#254a80")
                        Rectangle {
                            x: 3; y: 3; radius: 1; width: 3; height: parent.height-6
                            color: index ? "#52dcc4" : "#7cb9ff"
                        }
                        readonly property bool picked: timeline.selectedTrack >= 0
                            ? timeline.selectedTrack === index * 3
                            : !timeline.layerFocus && (timeline.multiple ? timeline.picks.includes(pair.number) : pair.number === timeline.selected)
                        border.color: picked ? "#c4defe" : "transparent"
                        border.width: picked ? 2 : 0
                        Label {
                            x: 9; anchors.verticalCenter: parent.verticalCenter
                            text: (index ? "A" : "V") + (pair.number+1) + "   " + ((pair.segment.end-pair.segment.start)/1000).toFixed(2) + " s"
                            color: Theme.text
                        }
                        MouseArea {
                            id: drag
                            anchors.fill: parent
                            enabled: timeline.ready && !timeline.mediaLocked
                            hoverEnabled: true
                            property real origin
                            property int action
                            function mode(px) {
                                const edge = Math.min(8,width/4)
                                return px < edge ? 4 : px > width-edge ? 5 : 3
                            }
                            preventStealing: true
                            cursorShape: (pressed ? action : mode(mouseX)) !== 3 ? Qt.SizeHorCursor
                                : pressed ? Qt.ClosedHandCursor : Qt.OpenHandCursor
                            onPressed: mouse => {
                                timeline.forceActiveFocus()
                                timeline.viewer.pause()
                                lane.heldClip = pair.number
                                if (timeline.pick(pair.number,false,mouse.modifiers)) { action = 0; return }
                                origin = mouse.x
                                action = timeline.multiple ? 3 : mode(mouse.x)
                            }
                            // pair stays fixed while its two linked blocks follow the pointer.
                            onPositionChanged: mouse => {
                                if (!pressed || action !== 3 || timeline.rows.length < 2) return
                                lane.pointerX = mapToItem(lane,mouse.x,0).x
                                updateDrag(lane.pointerX+lane.contentX)
                            }
                            function updateDrag(contentX) {
                                const px = contentX-pair.x
                                if (Math.abs(px-origin) < 3) { lane.stopDrag(); return }
                                lane.dragOwner = drag
                                lane.moving = pair.number
                                lane.displacement = Math.max(-pair.x, Math.min(lane.contentWidth-pair.x-pair.width, px-origin))
                                lane.destination = timeline.viewer.locate((pair.x+px)/timeline.scaleMs)
                            }
                            onCanceled: { lane.stopDrag(); lane.heldClip = -1 }
                            onReleased: mouse => {
                                if (!action) { lane.heldClip = -1; return }
                                const px = lane.dragOwner === drag ? lane.pointerX+lane.contentX-pair.x : mapToItem(pair, mouse.x, 0).x
                                const delta = Math.round((px-origin)/timeline.scaleMs)
                                const time = Math.max(0,Math.min(timeline.viewer.duration,(pair.x+px)/timeline.scaleMs))
                                const i = pair.number
                                lane.stopDrag()
                                if (Math.abs(px-origin)<3) { timeline.picks = []; timeline.viewer.seek(time) }
                                else if (action === 3) {
                                    const dest = timeline.viewer.locate(time)
                                    if (dest !== i) timeline.moveClips(i,dest)
                                } else if (action === 4 && delta)
                                    timeline.commit(4,i,Math.max(0,pair.segment.start+timeline.viewer.duration-timeline.viewer.sourceLength,Math.min(pair.segment.end-1,pair.segment.start+delta)),i)
                                else if (action === 5 && delta)
                                    timeline.commit(5,i,Math.min(timeline.viewer.sourceLength,pair.segment.end+timeline.viewer.sourceLength-timeline.viewer.duration,Math.max(pair.segment.start+1,pair.segment.end+delta)),i)
                                lane.heldClip = -1
                            }
                            Rectangle { visible: drag.pressed && drag.action !== 3; x: drag.mouseX; width: 2; height: parent.height; color: "white" }
                        }
                    }
                }
            }
        }
        Rectangle {
            visible: lane.moving >= 0 && lane.destination !== lane.moving && !timeline.picks.includes(lane.destination)
            readonly property var targetClip: timeline.rows[lane.destination]
            readonly property real boundary: !targetClip ? 0 : targetClip.offset +
                (lane.destination > lane.moving ? targetClip.end - targetClip.start : 0)
            x: Math.max(0, Math.min(lane.contentWidth-width, boundary*timeline.scaleMs-width/2))
            y: 24
            z: 4
            width: 3
            height: lane.height-y
            color: "#70e4ce"
        }
        Repeater {
            model: timeline.viewer.controls.layers
            delegate: Loader {
                id: cueSlot
                readonly property int trackId: timeline.app.trackOf(model)
                readonly property bool grouped: timeline.selectedTrack === trackId || (timeline.layerFocus && timeline.picks.includes(index))
                readonly property int groupOffset: grouped && !locked ? timeline.trackDelta : 0
                active: !model.coverSubtitles && begin < timeline.viewer.duration &&
                    (lane.heldCue === index || lane.nearViewport(begin + groupOffset, finish + groupOffset))
                z: lane.heldCue === index ? 3 : grouped || timeline.app.chosen === index ? 1 : 0
                sourceComponent: Rectangle {
                    id: cue
                    readonly property int tid: cueSlot.trackId
                    readonly property bool active: grouped || timeline.app.chosen === index
                    readonly property bool grouped: cueSlot.grouped
                    readonly property bool movable: !timeline.app.lockedTrack(tid) && !locked && timeline.viewer.duration > 0
                    readonly property int leftTime: begin + (grouped && !locked ? timeline.trackDelta : handle.mode === 2 ? 0 : handle.delta)
                    readonly property int rightTime: finish + (grouped && !locked ? timeline.trackDelta : handle.mode === 1 ? 0 : handle.delta)
                    x: leftTime * timeline.scaleMs
                    width: Math.max(1,(rightTime-leftTime)*timeline.scaleMs)
                    y: 25 + timeline.trackOrder.indexOf(tid)*timeline.trackHeight
                    height: timeline.trackHeight-2
                    clip: true
                    radius: 4
                    color: kind === 0 ? (active ? "#835bbd" : "#654c90") : "#805732"
                    opacity: shown && !timeline.app.hidden(tid) ? 1 : 0.35
                    border.color: cue.active ? "#efe6ff" : handle.containsMouse ? "#aebfda" : "transparent"
                    border.width: cue.active ? 2 : 1
                    Label {
                        x: 9; width: Math.max(0,parent.width-18)
                        anchors.verticalCenter: parent.verticalCenter
                        text: caption || timeline.app.kinds[kind]
                        textFormat: Text.PlainText
                        elide: Text.ElideRight
                        maximumLineCount: 1
                        color: "white"
                    }
                    Repeater {
                        model: cue.movable && !cue.grouped && cue.width >= 14 && (cue.active || handle.containsMouse) ? 2 : 0
                        Rectangle {
                            x: index ? cue.width-6 : 3
                            anchors.verticalCenter: parent.verticalCenter
                            width: 3; height: Math.min(20,cue.height-6); radius: 1
                            color: "#ece3ff"
                        }
                    }
                    MouseArea {
                        id: handle
                        anchors.fill: parent
                        hoverEnabled: true
                        preventStealing: true
                        property bool bypass: false
                        property bool selecting: false
                        property bool draggedGroup: false
                        property int mode: 0
                        property real origin
                        property int delta: 0
                        function edge(px) {
                            if (cue.grouped) return 0
                            const grip = Math.min(9,width/3)
                            return px < grip ? 1 : px > width-grip ? 2 : 0
                        }
                        cursorShape: !cue.movable ? Qt.PointingHandCursor :
                            (pressed ? mode : edge(mouseX)) ? Qt.SizeHorCursor : pressed ? Qt.ClosedHandCursor : Qt.OpenHandCursor
                        ToolTip.visible: (containsMouse || pressed) && !editor.visible
                        ToolTip.delay: pressed ? 0 : 600
                        ToolTip.text: cue.grouped && timeline.multiple ? "Kéo để di chuyển nhóm đã chọn" : cue.grouped ? "Kéo để dịch thời gian cả dòng" : pressed ? (cue.leftTime/1000).toFixed(3) + " s  –  " + (cue.rightTime/1000).toFixed(3) + " s" : !cue.movable ? "Đã khóa" : kind !== 0 ? "Kéo để di chuyển • Kéo hai mép để chỉnh thời gian" : "Nhấp đúp để sửa • Kéo hai mép để chỉnh thời gian"
                        onPressed: mouse => {
                            timeline.forceActiveFocus()
                            timeline.viewer.pause()
                            lane.heldCue = index
                            selecting = false
                            if (timeline.selectedTrack !== cue.tid || (mouse.modifiers & (Qt.ControlModifier | Qt.ShiftModifier)))
                                selecting = timeline.pick(index,true,mouse.modifiers)
                            if (selecting) return
                            origin = mapToItem(lane.contentItem,mouse.x,0).x
                            draggedGroup = false
                            mode = edge(mouse.x)
                            if (cue.movable) lane.prepareEdges(index)
                            delta = 0
                        }
                        onPositionChanged: mouse => {
                            if (!pressed || selecting || !cue.movable || editor.visible) return
                            bypass = !!(mouse.modifiers & Qt.AltModifier)
                            lane.pointerX = mapToItem(lane,mouse.x,0).x
                            updateDrag(lane.pointerX+lane.contentX)
                        }
                        function updateDrag(contentX) {
                            const dx = contentX - origin
                            if (Math.abs(dx) >= 3) lane.dragOwner = handle
                            const ms = Math.abs(dx)<3 ? 0 : Math.round(dx/timeline.scaleMs)
                            if (cue.grouped) {
                                if (ms) draggedGroup = true
                                timeline.trackDelta = lane.snap(ms,[begin,finish],Math.min(0,timeline.minShift),Math.max(0,timeline.maxShift),bypass)
                                return
                            }
                            const low = mode === 2 ? begin+1-finish : -begin
                            const high = mode === 1 ? finish-begin-1 : timeline.viewer.duration-finish
                            delta = lane.snap(ms,mode === 1 ? [begin] : mode === 2 ? [finish] : [begin,finish],low,high,bypass)
                        }
                        onCanceled: { lane.stopDrag(); delta = 0; timeline.trackDelta = 0; lane.heldCue = -1 }
                        onReleased: {
                            lane.stopDrag()
                            if (editor.visible || selecting) { lane.heldCue = -1; return }
                            if (cue.grouped && draggedGroup) {
                                const shift = timeline.trackDelta
                                timeline.trackDelta = 0
                                if (timeline.multiple) timeline.movePicked(shift)
                                else timeline.moveTrack(0,0,shift)
                                lane.heldCue = -1
                                return
                            }
                            if (delta && cue.movable) {
                                const times = {begin:cue.leftTime, finish:cue.rightTime}
                                delta = 0
                                timeline.app.layers.set(index,times)
                                timeline.app.persist()
                            }
                            if (cue.grouped) timeline.clearTrack()
                            if (index < timeline.app.layers.count) timeline.app.choose(index,true)
                            lane.heldCue = -1
                        }
                        onDoubleClicked: if (kind === 0 && cue.movable) timeline.editCaption(index)
                    }
                }
            }
        }
        Repeater {
            model: timeline.app.layers
            delegate: Item {
                id: group
                readonly property bool covering: !!model.coverSubtitles
                readonly property int layerIndex: index
                readonly property string title: timeline.app.kinds[kind]
                y: 25 + timeline.trackOrder.indexOf(2)*timeline.trackHeight
                height: timeline.trackHeight-2
                width: lane.contentWidth
                opacity: shown && !timeline.app.hidden(2) ? 1 : 0.35
                Repeater {
                    model: group.covering ? lane.visibleSubtitleWindows : []
                    delegate: Rectangle {
                        x: modelData.begin * timeline.scaleMs
                        width: Math.max(1,(modelData.finish-modelData.begin)*timeline.scaleMs)
                        height: group.height
                        radius: 3
                        clip: true
                        color: "#895631"
                        border.color: timeline.selectedTrack === 2 || timeline.app.chosen === group.layerIndex ? "#ffdaac" : "transparent"
                        Label { x: 5; anchors.verticalCenter: parent.verticalCenter; text: group.title + " · Phụ đề" }
                        TapHandler {
                            onTapped: {
                                timeline.app.choose(group.layerIndex,false)
                                timeline.viewer.seek(modelData.begin)
                            }
                        }
                    }
                }
            }
        }
        Rectangle {
            x: Math.min(lane.contentWidth-1,timeline.viewer.position*timeline.scaleMs)
            z: 5; width: 2; height: parent.height-12; color: "#ff7979"
            Rectangle { x: -5; width: 12; height: 10; radius: 3; color: parent.color }
            onXChanged: if (timeline.viewer.playing && (x < lane.contentX || x >= lane.contentX+lane.width))
                lane.contentX = Math.min(lane.contentWidth-lane.width,Math.max(0,x-lane.width/4))
        }
    }
}

