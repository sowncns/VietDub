import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs as Files
import CapCap

ApplicationWindow {
    id: app
    visible: true
    width: Math.min(1440, Screen.desktopAvailableWidth)
    height: Math.min(900, Screen.desktopAvailableHeight - 40)
    minimumWidth: 1040
    minimumHeight: 600
    property var store: typeof projectStore === "undefined" ? null : projectStore
    property var project: null
    property bool home: store !== null
    title: "VietDub Studio" + (home || !project ? "" : " — " + project.name)
    color: Theme.window
    font.family: "Segoe UI"
    font.pixelSize: 13
    palette.windowText: Theme.text
    palette.text: Theme.text
    palette.placeholderText: Theme.muted
    palette.buttonText: Theme.text
    palette.window: Theme.panel
    palette.button: Theme.panelRaised
    palette.base: Theme.window
    palette.light: Theme.accentSoft
    palette.midlight: "#345488"
    palette.mid: Theme.border
    palette.brightText: "white"
    palette.highlight: Theme.accent
    palette.highlightedText: "white"
    property int tool: 0
    property alias trackSelection: tracks
    property alias playerView: previewPlayer
    property alias layers: layerList
    ListModel { id: layerList }
    property int chosen: -1
    property var savedLayers: []
    property var workspace: ({})
    // Keep legacy track IDs for video, original subtitles, effects and linked audio.
    function trackOf(row) { return row.kind === 0 ? (row.subtitleTrack || 1) : 2 }
    function hidden(id) { return !!workspace.hiddenTracks?.[id] }
    function lockedTrack(id) { return !!workspace.lockedTracks?.[id] }
    function flip(key) {
        if (lockedTrack(0)) return
        const ws = Object.assign({},workspace)
        ws[key] = !ws[key]
        if (store.saveContext(ws)) workspace = ws
    }
    function toggleTrack(id, lock) {
        const field = lock ? "lockedTracks" : "hiddenTracks"
        const ws = Object.assign({},workspace)
        ws[field] = Object.assign({},ws[field] || {})
        ws[field][id] = !ws[field][id]
        if (store.saveContext(ws)) {
            workspace = ws
            tracks.clearTrack()
            chosen = -1
        }
    }
    readonly property var subtitleIds: {
        const ids = [1]
        for (const r of savedLayers) if (r.kind === 0 && !ids.includes(trackOf(r))) ids.push(trackOf(r))
        return ids.sort((a,b)=>a-b)
    }
    readonly property var populatedTracks: subtitleIds.filter(id=>savedLayers.some(r=>r.kind===0 && r.shown && trackOf(r)===id))
    readonly property int activeSubtitle: populatedTracks.filter(id=>!hidden(id)).pop() || -1
    function sourceTrack(task) {
        if (["translate","original"].includes(task) && populatedTracks.includes(1)) return 1
        return activeSubtitle
    }
    function preservesLocks(rows) {
        for (const key in (workspace.lockedTracks || {})) {
            const id = Number(key)
            if (!lockedTrack(id)) continue
            const snapshot = list => JSON.stringify(list.filter(r=>trackOf(r)===id).map(r=>{
                const item = defaults(r)
                return Object.keys(item).sort().map(k=>[k,item[k]])
            }))
            if (snapshot(rows) !== snapshot(savedLayers)) {
                jobsDialog.logLine("Dòng đang khóa. Mở khóa để chỉnh sửa.")
                return false
            }
        }
        return true
    }
    readonly property var catalog: store?.catalog || {}
    readonly property var voiceIds: Object.keys(catalog).length ? Object.keys(catalog) : (store?.voices ? store.voices() : [])
    readonly property var voiceLabels: voiceIds.map(id=>catalog[id] || id)
    property alias memory: subtitleMemory
    SubtitleMemory { id: subtitleMemory; host: ApplicationWindow.window }
    property alias jobs: jobsDialog
    property alias pipeline: workflow
    property alias license: licensing
    LicenseDialog { id: licensing; host: ApplicationWindow.window }
    property alias resources: resourcesDialog
    property alias settings: settingsDialog
    Pipeline { id: workflow; jobs: jobsDialog }
    Jobs { id: jobsDialog; host: ApplicationWindow.window; flow: workflow }
    property alias trainingConsent: consent
    TrainingConsent {
        id: consent
        onSharingAllowedChanged: if (!sharingAllowed && app.store) app.store.stopSharing()
    }
    Connections {
        target: app.store
        ignoreUnknownSignals: true
        function onSharingStatus(message) { jobsDialog.logLine(message) }
    }
    StartupSetup { id: setup; host: app; onClosed: consent.askOnce() }
    Component.onCompleted: if (store) setup.begin()
    Resources { id: resourcesDialog; host: ApplicationWindow.window }
    SettingsDialog { id: settingsDialog; host: ApplicationWindow.window }
    function openResources() {
        if (!home) previewPlayer.pause()
        resourcesDialog.open()
    }
    function openSettings() {
        if (!home) previewPlayer.pause()
        settingsDialog.open()
    }
    Shortcut { sequence: "Ctrl+,"; onActivated: app.openSettings() }
    readonly property bool logVisible: logDialog.visible
    property var minimizedJob: null
    function minimizeJob(dialog) {
        focusView = false
        minimizedJob = dialog
        dialog.close()
    }
    function restoreJob() {
        if (!minimizedJob) return
        const dialog = minimizedJob
        minimizedJob = null
        dialog.open()
    }
    function openLog() { logDialog.open() }
    StudioDialog {
        id: logDialog
        anchors.centerIn: parent
        modal: true
        objectName: "largeLog"
        title: jobsDialog.running ? jobsDialog.statusText : "Nhật ký xử lý"
        onClosed: if (!jobsDialog.running) app.restoreJob()
        width: app.width - 48
        height: app.height - 48
        contentItem: ColumnLayout {
            spacing: 10
            LogBox {
                jobs: jobsDialog
                Layout.fillWidth: true
                Layout.fillHeight: true
            }
            RowLayout {
                Layout.alignment: Qt.AlignRight
                StudioButton { text: "Đóng"; highlighted: true; onClicked: logDialog.close() }
            }
        }
    }
    function openContext() {
        previewPlayer.pause()
        contextEditor.open()
    }
    ContextEditor { id: contextEditor; app: ApplicationWindow.window }
    readonly property var currentLayer: chosen >= 0 && chosen < layerList.count ? layerList.get(chosen) : null
    // Read-only text such as the log can hold focus but is not typing.
    readonly property bool typing: (activeFocusItem instanceof TextInput || activeFocusItem instanceof TextEdit)
        && !activeFocusItem.readOnly
    readonly property var kinds: ["Phụ đề", "Làm mờ", "Mặt nạ", "Logo", "Văn bản"]
    // Match app.layers.follow_subtitles.merge_subtitle_windows in milliseconds.
    readonly property var subtitleWindows: {
        const duration = previewPlayer.duration
        const spans = []
        for (const r of savedLayers.filter(r => r.kind === 0 && r.shown && r.caption?.trim() && r.finish > r.begin)
                 .sort((a,b) => a.begin-b.begin)) {
            const start = Math.max(0, r.begin-50)
            const end = Math.min(duration, r.finish+50)
            if (end <= start) continue
            const last = spans[spans.length-1]
            if (last && start-last.finish <= 350) last.finish = Math.max(last.finish,end)
            else spans.push({begin:start,finish:end})
        }
        return spans.filter(s => s.finish-s.begin >= 120)
    }
    readonly property bool allEffects: tracks.selectedTrack === 2
    readonly property var coverEffects: tracks.trackLayers.filter(r => !r.locked && (r.kind === 1 || r.kind === 2))
    readonly property var blurEffects: coverEffects.filter(r => r.kind === 1)
    function changeEffects(values, blurOnly = false) {
        if (!allEffects) return
        const rows = savedLayers.map(r => {
            if (r.locked || !(r.kind === 1 || (!blurOnly && r.kind === 2))) return r
            return Object.assign({}, r, values)
        })
        commitLayers(rows)
    }
    function setSubtitleCover(enabled) {
        if (allEffects) {
            if (!coverEffects.length || (enabled && !subtitleWindows.length)) return
            changeEffects({coverSubtitles:enabled})
            if (enabled) previewPlayer.seek(subtitleWindows[0].begin)
            return
        }
        if (!currentLayer || currentLayer.locked || ![1,2].includes(currentLayer.kind)) return
        if (enabled && !subtitleWindows.length) return
        change("coverSubtitles",enabled)
        if (enabled) previewPlayer.seek(subtitleWindows[0].begin)
        else if (currentLayer) previewPlayer.seek(currentLayer.begin)
    }
    function speakerFields(row, speaker) {
        return row.speaker === speaker ? {speaker:speaker} :
            {speaker:speaker,listener:"",relationship:"",roleSuggestion:"",dialogueConfirmed:false}
    }
    function setDialogue(values) {
        if (!currentLayer || currentLayer.locked || lockedTrack(trackOf(currentLayer))) return
        layerList.set(chosen,values)
        persist()
    }
    function defaults(row) {
        return Object.assign({bold:true,outline:true,backdrop:false,pixelate:false,follow:false,coverSubtitles:false,original:"",
            translationRun:"",translationIndex:-1,apiMode:false,
            translationSource:"",translationStyleId:"",draftCaption:"",shareEligible:false,
            subtitleTrack:1,language:"",memoryKey:"",sourceType:"",speaker:"",listener:"",relationship:"",dialogueConfirmed:false,roleSuggestion:"",locked:false,originalBegin:row.begin,originalEnd:row.finish},row)
    }
    function restoreLayers(rows) {
        chosen = -1
        layerList.clear()
        for (const row of rows) layerList.append(defaults(row))
    }
    onProjectChanged: {
        jobsDialog.historyText = ""
        undoLayers = []
        redoLayers = []
        workspace = project?.workspace || {}
        jobsDialog.styleText = workspace.translationStyle || ""
        jobsDialog.stylePreset = workspace.translationPreset || "general_default"
        savedLayers = project?.layers || []
        restoreLayers(savedLayers)
    }
    property var undoLayers: []
    property var redoLayers: []
    function layerDelta(from, to, edit, voicePath) {
        let first = 0, last = 0
        const count = Math.min(from.length, to.length)
        function same(a,b) {
            if (a === b) return true
            for (const k in a) if (a[k] !== b[k]) return false
            for (const k in b) if (!(k in a)) return false
            return true
        }
        while (first < count && same(from[first],to[first])) ++first
        while (last < count-first && same(from[from.length-last-1],to[to.length-last-1])) ++last
        return {first:first, last:last, rows:to.slice(first,to.length-last), edit:edit, voicePath:voicePath}
    }
    function rememberLayers(rows, edit = null, voicePath = "") {
        undoLayers = undoLayers.slice(-29).concat([layerDelta(rows,savedLayers,edit,voicePath)])
        redoLayers = []
    }
    function commitLayers(rows) {
        if (!preservesLocks(rows)) return false
        if (store && !store.saveLayers(rows)) return false
        rememberLayers(rows)
        savedLayers = rows
        restoreLayers(rows)
        return true
    }
    function history(back) {
        const stack = back ? undoLayers : redoLayers
        if (!stack.length) return
        const entry = stack[stack.length-1]
        const rows = savedLayers.slice(0,entry.first).concat(entry.rows,savedLayers.slice(savedLayers.length-entry.last))
        if (!preservesLocks(rows) || (entry.voicePath && lockedTrack(3))) return
        const previous = layerDelta(rows,savedLayers,entry.edit,entry.voicePath ? workspace.voicePath : "")
        if (entry.voicePath) {
            const ws = Object.assign({},workspace,{voicePath:entry.voicePath})
            if (!store.saveDubEdit(rows,ws)) return
            workspace = ws
        } else if (store && !store.saveLayers(rows)) return
        memory.applyHistory(entry.edit,back)
        if (back) {
            redoLayers = redoLayers.concat([previous])
            undoLayers = stack.slice(0,-1)
        } else {
            undoLayers = undoLayers.concat([previous])
            redoLayers = stack.slice(0,-1)
        }
        savedLayers = rows
        restoreLayers(rows)
    }
    function bulk(action, find, replacement, delta) {
        const rows = savedLayers.map(r=>defaults(r))
        const selected = rows[chosen]
        let changed = false
        const duration = previewPlayer.duration
        for (let r of rows) {
            if (r.kind!==0 || lockedTrack(trackOf(r)) || trackOf(r)!==(selected?.kind===0 ? trackOf(selected) : tracks.layerTrack ? tracks.selectedTrack : sourceTrack("")) || r.locked || (find && !r.caption.includes(find))) continue
            if (action==="replace" && find) {
                r.original = r.original || r.caption
                r.caption = r.caption.split(find).join(replacement)
            } else if (action==="shift" && delta) {
                const offset = Math.max(-r.begin,Math.min(duration-r.finish,delta))
                r.begin += offset
                r.finish += offset
            } else if (action==="style" && selected?.kind===0) {
                for (const key of ["px","py","pw","ph","bold","outline","backdrop","size","tint"]) r[key]=selected[key]
            } else if (action==="speaker" && selected?.kind===0) Object.assign(r,speakerFields(r,selected.speaker))
            else if (action==="restore" && r.original) r.caption=r.original
            else continue
            changed = true
        }
        if (changed) commitLayers(rows)
    }
    function editDialogue(split, cursor) {
        const rows = savedLayers.map(r=>defaults(r))
        const r = rows[chosen]
        if (!r || r.kind!==0 || r.locked) return
        r.memoryKey = ""
        r.sourceType = "edited"
        r.roleSuggestion = ""
        if (split) {
            const cut = previewPlayer.position
            if (cut<=r.begin || cut>=r.finish || cursor<=0 || cursor>=r.caption.length) return
            const at = Math.round(r.original.length*cursor/r.caption.length)
            const right = Object.assign({},r,{begin:cut,originalBegin:cut,originalEnd:r.finish,
                caption:r.caption.slice(cursor).trim(),original:r.original.slice(at)})
            r.caption = r.caption.slice(0,cursor).trim()
            if (!right.caption || !r.caption) return
            r.original = r.original.slice(0,at)
            r.originalBegin=r.begin
            r.originalEnd=r.finish=cut
            rows.splice(chosen+1,0,right)
        } else {
            const next = rows.filter(c=>c.kind===0 && trackOf(c)===trackOf(r) && c.begin>r.begin).sort((a,b)=>a.begin-b.begin)[0]
            if (!next || next.locked) return
            if (next.speaker !== r.speaker || next.listener !== r.listener || next.relationship !== r.relationship)
                Object.assign(r,{listener:"",relationship:"",dialogueConfirmed:false})
            r.original = (r.original||r.caption)+" "+(next.original||next.caption)
            r.caption += " "+next.caption
            r.originalEnd=r.finish=Math.max(r.finish,next.finish)
            rows.splice(rows.indexOf(next),1)
        }
        commitLayers(rows)
    }
    function persist(edit = null, voicePath = "") {
        const rows = []
        for (let i=0; i<layerList.count; ++i)
            rows.push(JSON.parse(JSON.stringify(layerList.get(i))))
        if (!preservesLocks(rows)) { restoreLayers(savedLayers); return false }
        const ws = voicePath ? Object.assign({},workspace,{voicePath:voicePath}) : workspace
        if (store && !(voicePath ? store.saveDubEdit(rows,ws) : store.saveLayers(rows))) restoreLayers(savedLayers)
        else {
            if (edit && !memory.write([edit])) edit = null
            rememberLayers(rows,edit,voicePath ? workspace.voicePath : "")
            if (voicePath) workspace = ws
            savedLayers = rows
            if (edit) jobsDialog.logLine(edit.after ? "Đã ghi nhớ câu vừa sửa" : "Đã bỏ ghi nhớ câu này")
            return true
        }
        return false
    }
    function choose(i, jump) {
        previewPlayer.pause()
        chosen = i
        selectTool(layerList.get(i).kind === 0 ? 4 : 5)
        showProps = true
        if (jump) previewPlayer.seek(currentLayer.coverSubtitles && subtitleWindows.length
            ? subtitleWindows[0].begin : currentLayer.begin)
    }
    function addLayer(kind, path) {
        if (!previewPlayer.duration) return
        const begin = Math.min(previewPlayer.position, previewPlayer.duration-1)
        const logo = kind === 3
        layerList.append(defaults({kind:kind, begin:begin, finish:kind === 0 ? Math.min(begin+3000,previewPlayer.duration) : previewPlayer.duration,
            px:logo ? 0.75 : 0.15, py:logo ? 0.05 : 0.75, pw:logo ? 0.20 : 0.70, ph:0.15,
            caption:kind === 0 ? "Phụ đề mới" : kind===4 ? "Văn bản" : "", asset:path || "", strength:kind === 1 ? 85 : 100,
            tint:kind === 2 ? "#000000" : "#ffffff", size:5, shown:true}))
        choose(layerList.count-1,true)
        persist()
    }
    function change(key, value) {
        if (!currentLayer) return
        layerList.setProperty(chosen,key,value)
        persist()
    }
    property bool showTools: true
    property bool showProps: true
    property bool showLog: false
    property bool focusView: false
    readonly property var names: ["Tư liệu", "Nhận dạng", "Dịch", "Giọng đọc", "Phụ đề", "Hiệu ứng"]
    function selectTool(i) {
        if (home) return
        tool = i
        showTools = true
        focusView = false
    }
    Shortcut { sequence: "F11"; onActivated: app.focusView = !app.focusView }
    Shortcut { sequence: "Escape"; onActivated: { tracks.clearTrack(); app.focusView = false } }
    Shortcut { sequence: "Ctrl+["; onActivated: { app.focusView = false; app.showTools = !app.showTools } }
    Shortcut { sequence: "Ctrl+]"; onActivated: { app.focusView = false; app.showProps = !app.showProps } }
    Shortcut { sequence: "Ctrl+L"; onActivated: { app.focusView = false; app.showLog = !app.showLog } }
    ProjectBar {
        id: bar
        enabled: !jobsDialog.running
        visible: !app.home
        width: parent.width
        controls: app
    }
    component Grip: Rectangle {
        implicitWidth: 4
        implicitHeight: 4
        color: SplitHandle.hovered || SplitHandle.pressed ? Theme.accent : Theme.window
    }
    footer: ToolBar {
        visible: !app.home && (!app.focusView || jobsDialog.running)
        implicitHeight: 30
        background: Rectangle {
            color: Theme.panel
            Rectangle { width: parent.width; height: 1; color: Theme.borderSubtle }
        }
        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: 8
            anchors.rightMargin: 10
            spacing: 8
            StudioButton {
                objectName: "toggleLog"
                flat: true
                implicitHeight: 24
                text: app.showLog ? "▾  Thu gọn nhật ký" : "▴  Nhật ký"
                ToolTip.visible: hovered
                ToolTip.text: "Mở hoặc thu gọn nhật ký (Ctrl+L)"
                onClicked: app.showLog = !app.showLog
            }
            Rectangle {
                width: 7; height: 7; radius: 4
                color: jobsDialog.running || resourcesDialog.running ? Theme.success : Theme.muted
            }
            Label {
                Layout.fillWidth: true
                elide: Text.ElideRight
                textFormat: Text.PlainText
                font.pixelSize: 12
                color: Theme.muted
                text: jobsDialog.lastLine || "Sẵn sàng"
            }
            StudioButton {
                visible: !!app.minimizedJob
                implicitHeight: 24
                highlighted: jobsDialog.running
                text: jobsDialog.running ? jobsDialog.statusText + " · Mở lại" : "Xem kết quả"
                onClicked: app.restoreJob()
            }
            StudioButton {
                text: "Nhật ký lớn"
                flat: true
                implicitHeight: 24
                onClicked: app.openLog()
            }
        }
    }
    SplitView {
        visible: !app.home
        anchors.fill: parent
        anchors.topMargin: bar.height
        orientation: Qt.Vertical
        handle: Grip {
            implicitHeight: 8
            Rectangle {
                anchors.centerIn: parent
                width: 56; height: 3; radius: 2
                color: parent.SplitHandle.hovered || parent.SplitHandle.pressed ? "white" : Theme.borderStrong
            }
        }
        SplitView {
            enabled: !jobsDialog.running
            SplitView.fillHeight: true
            SplitView.minimumHeight: 216
            handle: Grip {}
            Inspector {
                objectName: "toolsPane"
                visible: app.showTools && !app.focusView
                controls: app
                SplitView.minimumWidth: 214
                SplitView.preferredWidth: Math.round(app.width * 0.20)
                SplitView.maximumWidth: Math.floor(app.width * 0.31)
            }
            PreviewCanvas {
                id: previewPlayer
                SplitView.fillWidth: true
                SplitView.minimumWidth: 380
                controls: app
            }
            Inspector {
                visible: app.showProps && !app.focusView
                controls: app
                propertiesMode: true
                SplitView.minimumWidth: 220
                SplitView.preferredWidth: Math.round(app.width * 0.22)
                SplitView.maximumWidth: Math.floor(app.width * 0.32)
            }
        }
        Timeline {
            id: tracks
            enabled: !jobsDialog.running
            viewer: previewPlayer
            objectName: "tracksPane"
            visible: !app.focusView
            SplitView.minimumHeight: Math.min(app.height-280,72+tracks.trackOrder.length*26)
            SplitView.preferredHeight: Math.round(app.height * 0.30)
            SplitView.maximumHeight: app.height - bar.height - 226
        }
        LogBox {
            jobs: jobsDialog
            objectName: "logPane"
            visible: app.showLog && !app.focusView
            SplitView.minimumHeight: 104
            SplitView.preferredHeight: Math.min(190, Math.max(120, Math.round(app.height * 0.17)))
            SplitView.maximumHeight: 300
        }
    }
    function saveCopy() {
        if (!project || home || jobsDialog.running || workflow.visible || jobsDialog.visible) return
        previewPlayer.pause()
        copyName.text = project.name + " - Bản sao"
        copyBox.open()
        copyName.forceActiveFocus()
        copyName.selectAll()
    }
    Shortcut { sequence: "Ctrl+Shift+S"; onActivated: app.saveCopy() }
    Shortcut { sequence: "Ctrl+O"; enabled: !setup.visible && !jobsDialog.running && !jobsDialog.visible && !workflow.visible; onActivated: { picker.mode = 0; picker.open() } }
    Files.FileDialog {
        id: picker
        onVisibleChanged: if (visible) previewPlayer.pause()
        title: "Mở dự án hoặc nhập video"
        property int mode: 0
        nameFilters: mode === 1 ? ["Dự án Studio (*.ccstudio)", "Nhập bản sao CapCap (project.json)"] : mode === 2 ? ["Video (*.mp4 *.mov *.mkv *.avi *.webm *.m4v)"] : ["Video và dự án (*.mp4 *.mov *.mkv *.avi *.webm *.m4v *.ccstudio project.json)"]
        onAccepted: app.store.open(selectedFile)
    }
    ProjectHome {
        anchors.fill: parent
        visible: app.home
        controls: app
        onBrowse: projectOnly => { picker.mode = projectOnly ? 1 : 2; picker.open() }
    }
    Connections {
        target: app.store
        function onOpened(data) {
            app.project = data
            app.home = false
            app.selectTool(0)
            app.showProps = true
        }
        function onFailed(message) { errorText.text = message; errorBox.open() }
    }
    StudioDialog {
        id: copyBox
        anchors.centerIn: parent
        modal: true
        title: "Lưu bản sao dự án"
        width: 420
        contentItem: ColumnLayout {
            spacing: 12
            StudioField {
                id: copyName
                Layout.fillWidth: true
                maximumLength: 180
                placeholderText: "Tên dự án"
                onAccepted: if (text.trim()) copyBox.accept()
            }
            RowLayout {
                Layout.alignment: Qt.AlignRight
                spacing: 8
                StudioButton { text: "Hủy"; onClicked: copyBox.close() }
                StudioButton { text: "Lưu bản sao"; highlighted: true; enabled: !!copyName.text.trim(); onClicked: copyBox.accept() }
            }
        }
        onAccepted: app.store.copy(copyName.text)
    }
    StudioDialog {
        id: errorBox
        modal: true
        anchors.centerIn: parent
        title: "VietDub Studio"
        width: 420
        contentItem: ColumnLayout {
            spacing: 14
            Label { id: errorText; Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.textSecondary }
            RowLayout {
                Layout.alignment: Qt.AlignRight
                StudioButton { text: "Đóng"; highlighted: true; onClicked: errorBox.close() }
            }
        }
    }
    Popup {
        anchors.centerIn: parent
        modal: true
        padding: 18
        closePolicy: Popup.NoAutoClose
        visible: app.store ? app.store.busy : false
        background: Rectangle { color: Theme.panel; radius: 12; border.color: Theme.borderStrong }
        Overlay.modal: Rectangle { color: "#99090c12" }
        contentItem: RowLayout {
            spacing: 12
            BusyIndicator { running: parent.visible; implicitWidth: 26; implicitHeight: 26 }
            Label { text: "Đang đọc video…"; font.bold: true }
        }
    }
}
