import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtCore
import QtMultimedia
import CapCap

StudioDialog {
    id: flow
    objectName: "pipeline"
    required property var jobs
    readonly property var host: jobs.host
    anchors.centerIn: parent
    modal: true
    focus: true
    title: ""
    closePolicy: active || jobs.checking ? Popup.NoAutoClose : Popup.CloseOnEscape
    width: Math.min(980, host.width - 48)
    height: Math.min(620, host.height - 40)
    padding: 18

    Settings {
        category: "StudioPipeline"
        property alias recognitionMethod: method.currentIndex
    }
    property string runId: ""
    function newRunId() { return Date.now().toString(36) + Math.random().toString(36).slice(2,7) }
    property bool manual: false
    property string lastResult: ""
    property url voiceUrl
    MediaPlayer { id: listen; audioOutput: AudioOutput {} }
    onClosed: listen.stop()
    readonly property string recognitionTask: ["stt","ocr","hybrid"][method.currentIndex]
    readonly property bool ready: !active && !jobs.running && !!host.store && host.playerView.duration > 0
    readonly property bool voiceReady: !host.lockedTrack(3) && jobs.voiceIndex >= 0 && !!host.voiceIds[jobs.voiceIndex]
    readonly property bool canTranslate: existing.length > 0 && !existing.some(r=>r.locked) && jobs.keyReady
    property var steps: []
    property int current: -1
    property bool active: false
    property bool reuseVoice: false
    property string status: ""
    property string resultUrl: ""
    readonly property var existing: host.savedLayers.filter(r => r.kind === 0 && r.shown && host.trackOf(r) === host.activeSubtitle)
    readonly property bool translated: existing.length > 0 && existing.every(r => !!r.original)
    readonly property bool hasText: existing.length > 0 || recognize.checked
    readonly property bool canStart: ready && !manual
        && (recognize.checked || translate.checked || voice.checked || render.checked)
        && (!translate.checked || jobs.keyReady) && (!voice.checked || voiceReady)

    function prepareManual() {
        prepare()
        manual = true
        reuseVoice = !!host.workspace.voicePath
    }
    function prepare() {
        optionsView.contentY = 0
        manual = false
        voiceUrl = ""
        runId = newRunId()
        lastResult = ""
        host.playerView.pause()
        recognize.checked = !existing.length
        translate.checked = !translated && jobs.sourceIndex !== jobs.targetIndex + 1 && !existing.some(r => r.locked)
        reuseVoice = !!host.workspace.voicePath
        voice.checked = host.voiceIds.length > 0
        render.checked = true
        status = ""
        resultUrl = ""
        current = -1
        steps = []
        open()
    }
    function start() {
        if (!canStart || !jobs.saveStyle()) return
        const plan = []
        if (recognize.checked) plan.push(recognitionTask)
        if (translate.checked) plan.push("translate")
        if (voice.checked) plan.push("voice")
        if (render.checked) plan.push("export")
        runId = newRunId()
        execute(plan)
    }
    function runStep(task) {
        if (!manual || !ready || !jobs.saveStyle()) return
        if (task === "translate" && !canTranslate) return
        if (task === "voice" && (!existing.length || !voiceReady)) return
        execute([task])
    }
    function execute(plan) {
        listen.stop()
        steps = plan
        if (plan.some(t=>["translate","ocr","stt","hybrid"].includes(t))) {
            reuseVoice = false
            voiceUrl = ""
        }
        lastResult = ""
        current = 0
        active = true
        jobs.stopping = false
        jobs.logLine((manual ? "Chạy từng bước · " : "Chạy tự động · ") + host.project.name)
        advance()
    }
    readonly property bool includeVoice: steps.includes("voice") || reuseVoice
    property alias sourceVolume: originalLevel.value
    function number(task) {
        return task === "translate" ? 2 : task === "voice" ? 3 : task === "export" ? 4 : 1
    }
    function advance() {
        if (jobs.stopping) { finish("Đã hủy"); return }
        if (current === steps.length) { finish("Đã hoàn thành các bước đã chọn"); return }
        jobs.task = steps[current]
        status = "Bước " + number(jobs.task) + " · " + jobs.names[jobs.tasks.indexOf(jobs.task)]
        jobs.logLine("Bước " + (current+1) + "/" + steps.length + " · " + jobs.names[jobs.tasks.indexOf(jobs.task)])
        jobs.run("")
    }
    function cancelRun() {
        if (!active || jobs.stopping) return
        jobs.stopping = true
        jobs.logLine("Đang hủy xử lý…")
        host.store.cancel()
    }
    function finish(text) {
        if (!manual) host.store.finishPipeline()
        status = text
        jobs.logLine(text)
        active = false
        jobs.running = false
        jobs.response = {}
    }
    function complete(data) {
        if (jobs.stopping || data.error) { finish(jobs.stopping ? "Đã hủy" : "Dừng tại bước " + number(jobs.task) + " · " + data.error); return }
        if (jobs.task === "voice") {
            const updated = Object.assign({},host.workspace,{voicePath:data.path,voiceSettings:data.voiceSettings})
            if (!data.path || !host.store.saveContext(updated)) { finish("Không lưu được giọng đọc"); return }
            host.workspace = updated
            jobs.logLine("Đã gắn giọng dịch vào video xem trước và bật trộn khi xuất MP4.")
            reuseVoice = true
            voiceUrl = data.url || ""
            voice.checked = false
        } else if (!["export","original"].includes(jobs.task)) {
            if (!data.cues?.length || !jobs.applyCues(true)) { finish("Không thể áp dụng phụ đề"); return }
            if (jobs.task === "translate") translate.checked = false
            else recognize.checked = false
        }
        if (data.url) resultUrl = data.url.toString()
        current++
        if (manual) {
            lastResult = data.cues?.length ? data.cues.length + " câu · " + data.cues.slice(0,3).map(c=>c.text).join("  /  ") : data.path || ""
            finish("Đã xong · " + jobs.names[jobs.tasks.indexOf(jobs.task)])
            return
        }
        Qt.callLater(advance)
    }

    contentItem: ColumnLayout {
        spacing: 10

        // Header with inline Auto / Step-by-step mode switcher
        RowLayout {
            spacing: 12
            Label {
                text: "Quy trình lồng tiếng AI"
                font.bold: true
                font.pixelSize: 19
                color: Theme.text
            }
            Rectangle {
                implicitHeight: 30
                implicitWidth: modeSwitch.implicitWidth + 6
                radius: 7
                color: Theme.surface
                border.color: Theme.border
                enabled: !flow.active && !flow.jobs.checking
                RowLayout {
                    id: modeSwitch
                    anchors.centerIn: parent
                    spacing: 2
                    StudioButton {
                        flat: flow.manual
                        checked: !flow.manual
                        implicitHeight: 24
                        text: "Tự động liền mạch"
                        onClicked: flow.manual = false
                    }
                    StudioButton {
                        flat: !flow.manual
                        checked: flow.manual
                        implicitHeight: 24
                        text: "Chạy từng bước"
                        onClicked: { flow.manual = true; flow.reuseVoice = !!flow.host.workspace.voicePath }
                    }
                }
            }
            Item { Layout.fillWidth: true }
            Label {
                text: flow.host.project?.name || ""
                elide: Text.ElideMiddle
                Layout.maximumWidth: 340
                color: Theme.muted
                font.pixelSize: 12
            }
        }

        // Keep the action row inside the popup even when extra options appear.
        Flickable {
            id: optionsView
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: 0
            clip: true
            contentWidth: width
            contentHeight: optionsRow.height
            boundsBehavior: Flickable.StopAtBounds
            flickableDirection: Flickable.VerticalFlick
            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

            RowLayout {
                id: optionsRow
                width: optionsView.width - 12
                height: Math.max(optionsView.height, implicitHeight)
                spacing: 14

                // Left Column: 4 Pipeline Steps
                ColumnLayout {
                    Layout.minimumWidth: 440
                    Layout.preferredWidth: 455
                    Layout.fillHeight: true
                    enabled: !flow.active && !flow.jobs.checking
                    spacing: 6

                    RowLayout {
                        spacing: 8
                        StudioComboBox {
                            Layout.fillWidth: true
                            model: flow.jobs.languages
                            currentIndex: flow.jobs.sourceIndex
                            onActivated: flow.jobs.sourceIndex = currentIndex
                        }
                        Label { text: "→"; color: Theme.muted }
                        StudioComboBox {
                            Layout.fillWidth: true
                            model: flow.jobs.languages.slice(1)
                            currentIndex: flow.jobs.targetIndex
                            onActivated: flow.jobs.targetIndex = currentIndex
                        }
                    }

                    component Step: Rectangle {
                        default property alias contents: line.data
                        Layout.fillWidth: true
                        Layout.preferredHeight: flow.height < 590 ? 45 : 50
                        radius: 8
                        property string taskKey: ""
                        readonly property int stepIndex: flow.steps.indexOf(taskKey)
                        readonly property bool done: stepIndex >= 0 && stepIndex < flow.current
                        readonly property bool processing: flow.active && stepIndex === flow.current
                        color: processing ? Theme.accentSoft : Theme.cardBg
                        border.width: 1
                        border.color: done ? Theme.success : processing ? Theme.accent : Theme.borderSubtle
                        RowLayout { id: line; anchors.fill: parent; anchors.margins: 7; spacing: 8 }
                    }

                    component RunButton: StudioButton {
                        required property string task
                        objectName: "runStep" + flow.number(task)
                        visible: flow.manual
                        highlighted: true
                        Layout.preferredWidth: 172
                        Layout.preferredHeight: 32
                        enabled: flow.ready
                        onClicked: flow.runStep(task)
                    }

                    // Step 1: Recognition
                    Step {
                        taskKey: flow.manual && flow.existing.length ? "original" : flow.recognitionTask
                        RunButton { text: "1 · Xuất SRT gốc"; task: flow.existing.length ? "original" : flow.recognitionTask }
                        StudioCheckBox {
                            id: recognize
                            visible: !flow.manual
                            text: "1 · SRT gốc"
                            enabled: !flow.existing.length
                            onToggled: if (!checked && !flow.existing.length) { translate.checked = false; voice.checked = false }
                        }
                        StudioComboBox {
                            id: method
                            objectName: "recognitionMethod"
                            Layout.fillWidth: true
                            visible: !flow.existing.length
                            model: ["Giọng nói (STT)", "Quét chữ (OCR)", "OCR + STT"]
                        }
                        Label {
                            visible: !!flow.existing.length
                            text: "✓ Dùng " + flow.existing.length + " câu có sẵn"
                            color: Theme.success
                            font.bold: true
                            font.pixelSize: 12
                        }
                    }

                    RowLayout {
                        visible: recognize.checked && method.currentIndex > 0
                        spacing: 6
                        StudioComboBox {
                            Layout.fillWidth: true
                            model: flow.jobs.regions
                            currentIndex: flow.jobs.regionIndex
                            onActivated: index => { flow.jobs.selectRegion(index); currentIndex = Qt.binding(() => flow.jobs.regionIndex) }
                        }
                        StudioButton {
                            text: flow.jobs.regionIndex === 3 ? "Chỉnh vùng" : "Khoanh vùng"
                            onClicked: flow.jobs.selectRegion(3)
                        }
                        StudioComboBox {
                            Layout.fillWidth: true
                            model: flow.jobs.qualityNames
                            currentIndex: flow.jobs.qualityIndex
                            onActivated: flow.jobs.qualityIndex = currentIndex
                        }
                    }

                    RowLayout {
                        visible: recognize.checked && !flow.existing.length && flow.recognitionTask !== "ocr"
                        spacing: 8
                        Label { text: "Model STT"; color: Theme.textSecondary; font.pixelSize: 12 }
                        StudioComboBox {
                            objectName: "stepRecognizer"
                            Accessible.name: "Model nhận dạng giọng nói"
                            Layout.fillWidth: true
                            model: flow.jobs.recognizerNames
                            currentIndex: flow.jobs.recognizerIndex
                            onActivated: index => flow.jobs.recognizerIndex = index
                        }
                    }

                    StudioCheckBox {
                        visible: !flow.existing.length && method.currentIndex > 0
                        text: "Lọc logo kênh cố định và di động"
                        checked: flow.jobs.filterLogo
                        onToggled: flow.jobs.filterLogo = checked
                    }

                    // Step 2: Translation
                    Step {
                        taskKey: "translate"
                        RunButton { text: "2 · Xuất SRT đã dịch"; task: "translate"; enabled: flow.ready && flow.canTranslate }
                        StudioCheckBox {
                            id: translate
                            visible: !flow.manual
                            text: "2 · Dịch SRT"
                            enabled: flow.hasText && !flow.existing.some(r => r.locked)
                        }
                        StudioComboBox {
                            id: servicePicker
                            objectName: "stepProvider"
                            Layout.fillWidth: true
                            Accessible.name: "Dịch vụ dịch phụ đề"
                            model: flow.jobs.providerLabels
                            currentIndex: flow.jobs.selectedProvider
                            onActivated: index => flow.jobs.switchProvider(index)
                        }
                    }

                    // Step 3: Voice Dubbing
                    Step {
                        taskKey: "voice"
                        RunButton {
                            text: "3 · Xuất giọng WAV"
                            task: "voice"
                            enabled: flow.ready && flow.existing.length > 0 && flow.voiceReady
                        }
                        StudioCheckBox {
                            id: voice
                            visible: !flow.manual
                            text: "3 · Giọng WAV"
                            enabled: flow.hasText && flow.host.voiceIds.length > 0
                        }
                        StudioComboBox {
                            Layout.fillWidth: true
                            enabled: flow.manual || voice.checked
                            model: flow.host.voiceLabels
                            currentIndex: flow.jobs.voiceIndex
                            onActivated: flow.jobs.voiceIndex = currentIndex
                            displayText: count ? currentText : "Chưa có giọng"
                        }
                    }

                    RowLayout {
                        visible: flow.manual || voice.checked
                        spacing: 8
                        Label { text: "Căn lời thoại"; color: Theme.textSecondary; font.pixelSize: 12 }
                        StudioComboBox {
                            Layout.fillWidth: true
                            model: flow.jobs.syncModes
                            currentIndex: flow.jobs.syncIndex
                            onActivated: flow.jobs.syncIndex = currentIndex
                        }
                    }

                    // Step 4: Render MP4
                    Step {
                        taskKey: "export"
                        RunButton { text: "4 · Xuất video MP4"; task: "export" }
                        StudioCheckBox { id: render; visible: !flow.manual; text: "4 · Xuất MP4" }
                        Label { text: flow.jobs.pixels; visible: !!text; font.family: "Consolas"; font.pixelSize: 12; color: "#a8caff" }
                        StudioComboBox {
                            Layout.fillWidth: true
                            model: flow.jobs.enhancementNames
                            currentIndex: flow.jobs.enhancementIndex
                            onActivated: flow.jobs.enhancementIndex = currentIndex
                        }
                        StudioComboBox {
                            Layout.fillWidth: true
                            model: flow.jobs.resolutions
                            currentIndex: flow.jobs.resolutionIndex
                            onActivated: flow.jobs.resolutionIndex = currentIndex
                        }
                    }

                    ExportFolder { visible: flow.manual || render.checked; jobs: flow.jobs; enabled: !flow.active && !flow.jobs.running }

                    RowLayout {
                        visible: flow.manual ? !!flow.host.workspace.voicePath : render.checked && (voice.checked || flow.reuseVoice)
                        spacing: 8
                        StudioCheckBox { visible: flow.manual; text: "Dùng giọng đã tạo"; checked: flow.reuseVoice; onClicked: flow.reuseVoice = checked }
                        Label { text: "Âm gốc"; color: Theme.textSecondary; font.pixelSize: 12 }
                        StudioSlider { id: originalLevel; Layout.fillWidth: true; value: 0.2; stepSize: 0.05 }
                        Label { text: Math.round(originalLevel.value * 100) + "%"; Layout.preferredWidth: 38; color: Theme.muted; font.pixelSize: 12 }
                    }

                    Label {
                        Layout.fillWidth: true
                        wrapMode: Text.Wrap
                        color: Theme.muted
                        font.pixelSize: 12
                        text: "Phụ đề và âm thanh lưu tại output/Studio. " +
                            (!flow.manual && render.checked && !voice.checked ? (flow.reuseVoice && !translate.checked ? "Dùng lại giọng vừa tạo." : "Xuất kèm âm thanh gốc.") : "")
                    }
                    Item { Layout.fillHeight: true }
                }

                // Right Column: API Credentials, Style & Live Log
                ColumnLayout {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.minimumWidth: 360
                    spacing: 8

                    Label {
                        Layout.fillWidth: true
                        visible: flow.manual
                        wrapMode: Text.Wrap
                        color: "#9ec3ff"
                        font.pixelSize: 12
                        text: "Bấm nút xanh ở từng bước để chạy kiểm tra riêng lẻ. Tệp WAV chỉ chứa giọng đọc."
                    }

                    SectionCard {
                        visible: ((flow.manual || translate.checked) && flow.jobs.testable && !flow.active) || (flow.manual || translate.checked)
                        title: "Cấu hình AI & Văn phong dịch"

                        ApiFields {
                            jobs: flow.jobs
                            visible: (flow.manual || translate.checked) && flow.jobs.testable && !flow.active
                        }
                        TranslationStyle {
                            jobs: flow.jobs
                            visible: flow.manual || translate.checked
                            enabled: !flow.active
                            compact: true
                        }
                    }

                    Label {
                        visible: flow.manual && !!flow.lastResult && !flow.jobs.testable
                        Layout.fillWidth: true
                        text: flow.lastResult
                        textFormat: Text.PlainText
                        wrapMode: Text.Wrap
                        maximumLineCount: 2
                        elide: Text.ElideRight
                        color: Theme.success
                        font.pixelSize: 12
                    }

                    LogBox { jobs: flow.jobs; Layout.fillWidth: true; Layout.fillHeight: true; Layout.minimumHeight: 140 }
                }
            }
        }

        ProgressBar {
            Layout.fillWidth: true
            Layout.preferredHeight: 7
            visible: flow.active
            from: 0
            to: Math.max(1, flow.steps.length)
            value: flow.current + (flow.jobs.task === "translate" ? Math.max(0, flow.jobs.exportPercent) / 100 : 0)
            background: Rectangle { radius: 4; color: Theme.border }
            contentItem: Item {
                Rectangle {
                    width: parent.parent.visualPosition * parent.width
                    height: parent.height
                    radius: 4
                    color: Theme.accent
                }
            }
        }

        RowLayout {
            spacing: 8
            Label {
                Layout.fillWidth: true
                elide: Text.ElideRight
                text: flow.active && flow.jobs.task === "translate" && flow.jobs.translationStatus
                    ? flow.jobs.translationProgress
                    : flow.existing.some(r => r.locked) && !flow.active
                        ? "Mở khóa dòng phụ đề để dịch."
                        : flow.status || (flow.manual ? "Chọn một bước bên trái để chạy" : "Đánh dấu các bước cần thực hiện rồi bấm Bắt đầu")
                color: Theme.textSecondary
            }
            StudioButton {
                visible: flow.manual && !flow.active && !!flow.voiceUrl.toString()
                text: listen.playing ? "Dừng nghe" : "Nghe giọng dịch"
                onClicked: { if (listen.playing) listen.stop(); else { listen.source = flow.voiceUrl; listen.play() } }
            }
            StudioButton { visible: !!flow.resultUrl; text: "Mở thư mục"; onClicked: flow.host.store.reveal(flow.resultUrl) }
            StudioButton { visible: flow.active; flat: true; text: "Nhật ký lớn"; onClicked: flow.host.openLog() }
            StudioButton { visible: flow.active; text: "Thu nhỏ"; onClicked: flow.host.minimizeJob(flow) }
            StudioButton {
                objectName: "closePipeline"
                enabled: !flow.jobs.checking
                danger: flow.active
                text: flow.active ? "Hủy xử lý" : (flow.manual && flow.lastResult ? "Về chỉnh sửa" : "Đóng")
                onClicked: flow.active ? flow.cancelRun() : flow.close()
            }
            StudioButton {
                objectName: "startPipeline"
                visible: !flow.manual
                text: "▶   Bắt đầu quy trình"
                enabled: flow.canStart
                highlighted: true
                implicitWidth: 164
                implicitHeight: 38
                onClicked: flow.start()
            }
        }
    }
}
