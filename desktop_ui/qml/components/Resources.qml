import QtQuick
import QtCore
import QtQuick.Controls
import QtQuick.Layouts
import CapCap

Dialog {
    id: downloadDialog
    objectName: "resourcesDialog"
    required property var host
    anchors.centerIn: parent
    width: Math.min(920, host.width - 70)
    height: Math.min(680, host.height - 60)
    title: "Tài nguyên và model"
    modal: true
    focus: true
    closePolicy: Popup.NoAutoClose

    Settings {
        id: perf
        category: "Performance"
        property int mode: 0
        property int ram: 4
        property int vram: 4
        property int threads: 4
        property int cache: 1024
    }
    property var items: []
    property string deviceMode: ""
    property string gpuReason: ""
    property string pendingDevice: ""
    property string selectedGroup: ""
    readonly property var visibleGroups: selectedGroup
        ? groups.filter(group => group.key === selectedGroup) : groups
    property bool loading: false
    property bool running: false
    property string statusText: ""
    property string errorText: ""
    property string currentResource: ""
    property string currentName: ""
    property int percent: -1
    property int batchIndex: 0
    property int batchTotal: 0
    property var progressMap: ({})
    property var expandedGroups: ({speaker: false, omnivoice: false})

    readonly property var groupDefs: [
        {key: "cpu", title: "Tài nguyên CPU", subtitle: "Nhận dạng giọng nói và OCR chạy trên CPU"},
        {key: "gpu", title: "Tài nguyên GPU", subtitle: "Whisper bản lớn và gói tăng tốc GPU"},
        {key: "speaker", title: "Phát hiện người nói", subtitle: "Phân vai và nhận diện giọng nói"},
        {key: "voice", title: "Giọng đọc và TTS", subtitle: "Giọng Piper, VieNeu và các model giọng đọc khác"},
        {key: "omnivoice", title: "OmniVoice", subtitle: "Model và runtime OmniVoice"},
        {key: "upscale", title: "Tăng nét", subtitle: "Real-ESRGAN · tải khi cần xuất AI"},
        {key: "other", title: "Khác", subtitle: ""}
    ]

    readonly property var groups: {
        const result = []
        for (const def of groupDefs) {
            const rows = items.filter(function(item) { return item.group === def.key })
            if (rows.length) result.push({key: def.key, title: def.title, subtitle: def.subtitle, items: rows})
        }
        return result
    }
    readonly property var missingIds: groupMissingIds(items)
    readonly property int missingCount: missingIds.length

    function groupMissingIds(rows) {
        return rows.filter(function(item) {
            return item.downloadable && item.available && item.status !== "installed"
        }).map(function(item) { return item.id })
    }

    function groupInstalledCount(rows) {
        return rows.filter(function(item) { return item.installed }).length
    }

    function isGroupExpanded(key) {
        return expandedGroups[key] !== false
    }

    function toggleGroup(key) {
        const next = Object.assign({}, expandedGroups)
        next[key] = !isGroupExpanded(key)
        expandedGroups = next
    }

    function progressLabel(info) {
        if (!info) return ""
        if (info.state === "queued") return "Đang chờ…"
        if (info.state === "done") return "Hoàn tất"
        if (info.state === "error") return "Lỗi: " + (info.message || "Không tải được")
        return info.message || "Đang tải…"
    }

    function refresh(device) {
        if (running || loading) return
        if (host.jobs && host.jobs.running) {
            errorText = "Đang có tác vụ khác chạy. Hãy đợi hoặc hủy tác vụ đó trước khi tải model."
            return
        }
        loading = true
        errorText = ""
        pendingDevice = device || ""
        host.store.run("resources", pendingDevice ? {device: pendingDevice} : {}, "")
    }

    function startDownloads(ids) {
        if (running || !ids || !ids.length) return
        if (host.jobs && host.jobs.running) {
            errorText = "Đang có tác vụ khác chạy. Hãy đợi hoặc hủy tác vụ đó trước khi tải model."
            return
        }
        running = true
        loading = false
        errorText = ""
        percent = -1
        currentResource = ""
        currentName = ""
        batchIndex = 0
        batchTotal = ids.length
        const queued = {}
        for (const id of ids) queued[id] = {percent: -1, message: "Đang chờ…", state: "queued"}
        progressMap = queued
        statusText = "Đang chuẩn bị tải " + ids.length + " model…"
        host.jobs.logLine("Bắt đầu tải " + ids.length + " tài nguyên/model")
        host.store.run("download_resource", {ids: ids}, "")
    }

    function download(item) {
        startDownloads([item.id])
    }

    function downloadAll() {
        startDownloads(missingIds)
    }

    function downloadGroup(rows) {
        startDownloads(groupMissingIds(rows))
    }

    function cancel() {
        if (!running) return
        statusText = "Đang hủy tải…"
        host.store.cancel()
    }

    onOpened: {
        selectedGroup = ""
        deviceMode = ""
        progressMap = {}
        errorText = ""
        statusText = ""
        refresh()
    }
    onClosed: if (running) host.store.cancel()

    Connections {
        target: downloadDialog.host.store
        ignoreUnknownSignals: true
        function onResourceProgress(info) {
            if (!downloadDialog.running) return
            const rid = info.resource || ""
            const next = Object.assign({}, downloadDialog.progressMap)
            const previous = next[rid] || {}
            next[rid] = {
                percent: info.percent >= 0 ? info.percent
                    : (info.state === "done" ? 100 : -1),
                message: info.message || previous.message || "",
                state: info.state || "running",
                index: info.index || previous.index || 0,
                total: info.total || previous.total || 0
            }
            downloadDialog.progressMap = next
            downloadDialog.currentResource = rid
            downloadDialog.currentName = info.name || downloadDialog.currentName
            downloadDialog.percent = next[rid].percent
            downloadDialog.batchIndex = next[rid].index
            downloadDialog.batchTotal = next[rid].total
            const prefix = downloadDialog.batchTotal ? "[" + downloadDialog.batchIndex + "/" + downloadDialog.batchTotal + "] " : ""
            const pct = downloadDialog.percent >= 0 ? " · " + downloadDialog.percent + "%" : ""
            const detail = next[rid].message ? " · " + next[rid].message : ""
            downloadDialog.statusText = prefix + (downloadDialog.currentName || rid) + pct + detail
        }
        function onProgress(message) {
            if (!downloadDialog.running) return
            downloadDialog.statusText = message
        }
        function onCompleted(data) {
            if (data.resources && (data._task === "resources" || data._task === "download_resource")) {
                downloadDialog.items = data.resources
                downloadDialog.deviceMode = data.deviceMode
                downloadDialog.gpuReason = data.gpuReason || ""
            }
            if (data._task === "resources") {
                downloadDialog.loading = false
                if (data.error) downloadDialog.errorText = data.error
                else if (downloadDialog.pendingDevice)
                    downloadDialog.host.jobs.logLine("Đã chuyển sang chế độ " + data.deviceMode)
                downloadDialog.pendingDevice = ""
                return
            }
            if (data._task !== "download_resource") return
            if ((data.downloaded || []).some(item => item.id.startsWith("cuda:")))
                downloadDialog.host.store.refreshVoices()
            downloadDialog.running = false
            downloadDialog.percent = -1
            const map = Object.assign({}, downloadDialog.progressMap)
            if (data.error) {
                for (const id of Object.keys(map)) {
                    if (map[id].state === "queued" || map[id].state === "running") {
                        map[id] = Object.assign({}, map[id], {state: "error", message: data.error})
                    }
                }
            } else {
                for (const item of (data.downloaded || [])) {
                    map[item.id] = {percent: 100, message: "Đã tải xong", state: "done"}
                }
                for (const item of (data.failed || [])) {
                    map[item.id] = {percent: -1, message: item.error || "Lỗi tải", state: "error"}
                }
            }
            downloadDialog.progressMap = map
            if (data.error) {
                downloadDialog.statusText = data.error
                downloadDialog.errorText = data.error
                downloadDialog.host.jobs.logLine("Lỗi tải model · " + data.error)
                return
            }
            const done = (data.downloaded || []).length
            const failed = data.failed || []
            if (failed.length) {
                downloadDialog.errorText = failed.map(function(item) {
                    return (item.name || item.id) + ": " + item.error
                }).join("; ")
                downloadDialog.statusText = "Đã tải " + done + " model, lỗi " + failed.length + " model."
            } else {
                downloadDialog.statusText = "Đã tải xong " + done + " model."
            }
            downloadDialog.host.jobs.logLine((failed.length ? "Lỗi tải model · " : "Xong · ") + downloadDialog.statusText)
            if (!data.resources) downloadDialog.refresh()
        }
    }

    contentItem: ColumnLayout {
        RowLayout {
            Label { text: "Hiệu năng"; font.bold: true }
            ComboBox {
                objectName: "performanceMode"
                model: ["Tự động", "Tiết kiệm RAM", "Cân bằng", "Hiệu năng cao", "Tùy chỉnh"]
                Layout.preferredWidth: 180
                currentIndex: perf.mode
                onActivated: { perf.mode = currentIndex; perf.sync() }
            }
            Item { Layout.fillWidth: true }
            Label { text: "Cache OCR/STT (MiB)" }
            SpinBox { from: 64; to: 32768; stepSize: 64; value: perf.cache; editable: true
                onValueModified: { perf.cache = value; perf.sync() } }
        }
        RowLayout {
            visible: perf.mode === 4
            Label { text: "Mục tiêu RAM (GiB)" }
            SpinBox { from: 1; to: 256; value: perf.ram; onValueModified: { perf.ram = value; perf.sync() } }
            Label { text: "VRAM (GiB)" }
            SpinBox { from: 1; to: 128; value: perf.vram; onValueModified: { perf.vram = value; perf.sync() } }
            Label { text: "Luồng AI" }
            SpinBox { from: 1; to: 32; value: perf.threads; onValueModified: { perf.threads = value; perf.sync() } }
        }
        spacing: 10
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            Label { text: "Tài nguyên và model"; font.pixelSize: 18; font.bold: true }
            Item { Layout.fillWidth: true }
            Button {
                text: "Làm mới"
                enabled: !downloadDialog.running && !downloadDialog.loading
                onClicked: downloadDialog.refresh()
            }
            Button {
                objectName: "downloadAllResources"
                text: downloadDialog.missingCount > 0 ? "Tải tất cả (" + downloadDialog.missingCount + ")" : "Tải tất cả"
                highlighted: true
                enabled: !downloadDialog.running && !downloadDialog.loading && downloadDialog.missingCount > 0
                ToolTip.visible: hovered
                ToolTip.text: downloadDialog.missingCount > 0
                    ? "Tải toàn bộ model còn thiếu (có thể vài GB)"
                    : "Tất cả model đã có trên máy"
                onClicked: downloadDialog.downloadAll()
            }
            Button {
                text: "Đóng"
                enabled: !downloadDialog.running && !downloadDialog.pendingDevice
                onClicked: downloadDialog.close()
            }
        }
        RowLayout {
            Layout.fillWidth: true
            Label { text: "Chế độ xử lý"; font.bold: true }
            Repeater {
                model: ["CPU", "GPU"]
                delegate: Button {
                    required property string modelData
                    objectName: "mode" + modelData
                    text: modelData
                    checked: downloadDialog.deviceMode === modelData
                    highlighted: checked
                    enabled: !!downloadDialog.deviceMode && !downloadDialog.loading && !downloadDialog.running
                             && (modelData === "CPU" || !downloadDialog.gpuReason)
                    onClicked: if (!checked) downloadDialog.refresh(modelData === "CPU" ? "cpu" : "cuda")
                }
            }
            Label {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                color: Theme.muted
                text: downloadDialog.loading ? "Đang kiểm tra…"
                    : downloadDialog.gpuReason || "CUDA sẵn sàng. Chế độ áp dụng cho tác vụ tiếp theo."
            }
            Button { flat: true; text: "Nhật ký"; onClicked: downloadDialog.host.openLog() }
        }
        Flow {
            Layout.fillWidth: true
            spacing: 4
            Repeater {
                model: [{key: "", title: "Tất cả"}].concat(downloadDialog.groups)
                delegate: Button {
                    required property var modelData
                    text: modelData.title.replace("Tài nguyên ", "")
                    highlighted: downloadDialog.selectedGroup === modelData.key
                    onClicked: {
                        const key = modelData.key
                        if (key && !downloadDialog.isGroupExpanded(key)) downloadDialog.toggleGroup(key)
                        downloadDialog.selectedGroup = key
                        resourceScroll.contentItem.contentY = 0
                    }
                }
            }
        }
        ScrollView {
            id: resourceScroll
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            contentWidth: availableWidth
            ColumnLayout {
                width: parent.width
                spacing: 8
                Label {
                    visible: downloadDialog.loading
                    text: "Đang kiểm tra tài nguyên…"
                    color: Theme.muted
                }
                Repeater {
                    model: downloadDialog.visibleGroups
                    delegate: ColumnLayout {
                        id: groupBox
                        required property var modelData
                        Layout.fillWidth: true
                        spacing: 6
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 6
                            Button {
                                flat: true
                                font.bold: true
                                text: (downloadDialog.isGroupExpanded(groupBox.modelData.key) ? "▼ " : "▶ ") + groupBox.modelData.title
                                onClicked: downloadDialog.toggleGroup(groupBox.modelData.key)
                            }
                            Label {
                                text: downloadDialog.groupInstalledCount(groupBox.modelData.items) + "/" + groupBox.modelData.items.length + " đã có"
                                color: Theme.muted
                                font.pixelSize: 11
                            }
                            Item { Layout.fillWidth: true }
                            Button {
                                readonly property var groupMissing: downloadDialog.groupMissingIds(groupBox.modelData.items)
                                visible: groupMissing.length > 0
                                text: "Tải nhóm (" + groupMissing.length + ")"
                                enabled: !downloadDialog.running && !downloadDialog.loading
                                onClicked: downloadDialog.downloadGroup(groupBox.modelData.items)
                            }
                        }
                        Label {
                            Layout.fillWidth: true
                            visible: downloadDialog.isGroupExpanded(groupBox.modelData.key) && !!groupBox.modelData.subtitle
                            text: groupBox.modelData.subtitle || ""
                            color: Theme.muted
                            font.pixelSize: 11
                        }
                        ColumnLayout {
                            Layout.fillWidth: true
                            visible: downloadDialog.isGroupExpanded(groupBox.modelData.key)
                            spacing: 6
                            Repeater {
                                model: groupBox.modelData.items
                                delegate: Rectangle {
                                    id: resourceCard
                                    required property var modelData
                                    readonly property var progressInfo: downloadDialog.progressMap[modelData.id] || null
                                    Layout.fillWidth: true
                                    implicitHeight: rowContent.implicitHeight + 20
                                    color: Theme.panelRaised
                                    radius: 8
                                    border.color: resourceCard.progressInfo && resourceCard.progressInfo.state === "done"
                                        ? Theme.success
                                        : resourceCard.progressInfo && resourceCard.progressInfo.state === "error"
                                            ? "#ff6b6b" : Theme.border
                                    ColumnLayout {
                                        id: rowContent
                                        anchors.fill: parent
                                        anchors.margins: 10
                                        spacing: 4
                                        RowLayout {
                                            Layout.fillWidth: true
                                            spacing: 8
                                            Label {
                                                Layout.fillWidth: true
                                                text: resourceCard.modelData.name || resourceCard.modelData.id
                                                font.bold: true
                                                elide: Text.ElideRight
                                                textFormat: Text.PlainText
                                            }
                                            Rectangle {
                                                implicitWidth: statusBadge.implicitWidth + 14
                                                implicitHeight: 22
                                                radius: 11
                                                color: resourceCard.modelData.status === "installed" ? "#1b3b2c"
                                                    : !resourceCard.modelData.available ? "#33363f" : "#3b1a1a"
                                                border.color: resourceCard.modelData.status === "installed" ? "#3ddc97"
                                                    : !resourceCard.modelData.available ? "#6b7280" : "#ff6b6b"
                                                Label {
                                                    id: statusBadge
                                                    anchors.centerIn: parent
                                                    font.pixelSize: 11
                                                    font.bold: true
                                                    color: resourceCard.modelData.status === "installed" ? "#3ddc97"
                                                        : !resourceCard.modelData.available ? "#aab2c0" : "#ff8c8c"
                                                    text: resourceCard.modelData.status === "installed"
                                                        ? (resourceCard.modelData.statusLabel || "Đã có")
                                                        : !resourceCard.modelData.available ? "Không hỗ trợ"
                                                        : (resourceCard.modelData.statusLabel || "Thiếu")
                                                }
                                            }
                                            Button {
                                                text: resourceCard.modelData.installed ? "Tải lại" : "Tải"
                                                enabled: !downloadDialog.running && !downloadDialog.loading
                                                    && !!resourceCard.modelData.downloadable && !!resourceCard.modelData.available
                                                onClicked: downloadDialog.download(resourceCard.modelData)
                                            }
                                        }
                                        Label {
                                            Layout.fillWidth: true
                                            visible: !!resourceCard.modelData.description
                                            text: resourceCard.modelData.description || ""
                                            color: Theme.muted
                                            font.pixelSize: 12
                                            wrapMode: Text.Wrap
                                        }
                                        Label {
                                            Layout.fillWidth: true
                                            text: (resourceCard.modelData.available === false
                                                ? (resourceCard.modelData.reason || "Không hỗ trợ trên hệ điều hành này.") + " · "
                                                : "") + (resourceCard.modelData.targetDir || "")
                                            color: Theme.muted
                                            font.pixelSize: 11
                                            elide: Text.ElideMiddle
                                            textFormat: Text.PlainText
                                        }
                                        ColumnLayout {
                                            Layout.fillWidth: true
                                            visible: resourceCard.progressInfo !== null
                                            spacing: 2
                                            RowLayout {
                                                Layout.fillWidth: true
                                                Label {
                                                    Layout.fillWidth: true
                                                    text: downloadDialog.progressLabel(resourceCard.progressInfo)
                                                    color: resourceCard.progressInfo && resourceCard.progressInfo.state === "error"
                                                        ? "#ff9999"
                                                        : resourceCard.progressInfo && resourceCard.progressInfo.state === "done"
                                                            ? Theme.success : Theme.muted
                                                    font.pixelSize: 11
                                                    wrapMode: Text.Wrap
                                                    textFormat: Text.PlainText
                                                }
                                                Label {
                                                    visible: !!resourceCard.progressInfo
                                                        && resourceCard.progressInfo.percent >= 0
                                                        && resourceCard.progressInfo.state !== "queued"
                                                    text: (resourceCard.progressInfo ? resourceCard.progressInfo.percent : 0) + "%"
                                                    color: Theme.muted
                                                    font.pixelSize: 11
                                                }
                                            }
                                            ProgressBar {
                                                Layout.fillWidth: true
                                                from: 0
                                                to: 100
                                                value: resourceCard.progressInfo
                                                    ? Math.max(0, Math.min(100, resourceCard.progressInfo.percent || 0)) : 0
                                                indeterminate: !!resourceCard.progressInfo
                                                    && resourceCard.progressInfo.state === "running"
                                                    && (resourceCard.progressInfo.percent || -1) < 0
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
                Label {
                    visible: !downloadDialog.loading && downloadDialog.items.length === 0
                    Layout.fillWidth: true
                    text: "Không có tài nguyên nào."
                    color: Theme.muted
                }
            }
        }
        Rectangle {
            visible: downloadDialog.running || !!downloadDialog.statusText
            Layout.fillWidth: true
            implicitHeight: progressCol.implicitHeight + 16
            color: Theme.panelRaised
            radius: 6
            border.color: Theme.border
            ColumnLayout {
                id: progressCol
                anchors.fill: parent
                anchors.margins: 8
                spacing: 4
                Label {
                    Layout.fillWidth: true
                    text: downloadDialog.statusText
                    wrapMode: Text.Wrap
                    textFormat: Text.PlainText
                    font.pixelSize: 12
                }
                ProgressBar {
                    Layout.fillWidth: true
                    visible: downloadDialog.running
                    indeterminate: downloadDialog.percent < 0
                    from: 0
                    to: 100
                    value: Math.max(0, downloadDialog.percent)
                }
            }
        }
        Label {
            visible: !!downloadDialog.errorText
            Layout.fillWidth: true
            text: downloadDialog.errorText
            color: "#ff9999"
            wrapMode: Text.Wrap
            maximumLineCount: 4
            elide: Text.ElideRight
        }
        RowLayout {
            Layout.fillWidth: true
            Label {
                Layout.fillWidth: true
                text: downloadDialog.items.length
                    ? downloadDialog.missingCount + " model còn thiếu · "
                        + downloadDialog.groupInstalledCount(downloadDialog.items) + " đã có · "
                        + downloadDialog.groups.length + " nhóm"
                    : ""
                color: Theme.muted
                font.pixelSize: 11
            }
            Button {
                objectName: "privacySettings"
                text: "Quyền riêng tư · " + (downloadDialog.host.trainingConsent.sharingAllowed ? "Cho phép chia sẻ" : "Không chia sẻ")
                onClicked: downloadDialog.host.trainingConsent.open()
            }
            Button {
                visible: downloadDialog.running
                text: "Hủy tải"
                onClicked: downloadDialog.cancel()
            }
        }
    }
}
