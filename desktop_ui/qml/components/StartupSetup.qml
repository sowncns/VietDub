import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import CapCap

Popup {
    id: setup
    objectName: "startupSetup"
    required property var host
    anchors.centerIn: parent
    width: Math.min(540, host.width - 48)
    padding: 30
    modal: true
    focus: true
    closePolicy: Popup.NoAutoClose
    property bool running: false
    property bool skipping: false
    property string errorText: ""
    property var info: ({})
    readonly property int total: info.total || 0
    readonly property int percent: info.percent ?? -1
    readonly property real fraction: total ? ((info.index || 1) - 1 + Math.max(0, percent)/100) / total : 0

    function begin() {
        if (running || !host.store) return
        info = ({})
        errorText = ""
        skipping = false
        running = true
        open()
        host.store.run("setup_resources", {}, "")
    }
    function skip() {
        if (!running) { close(); return }
        skipping = true
        host.store.cancel()
    }
    Connections {
        target: setup.host.store
        ignoreUnknownSignals: true
        function onResourceProgress(data) {
            if (setup.running && !setup.skipping) setup.info = data
        }
        function onCompleted(data) {
            if (!setup.running || data._task !== "setup_resources") return
            setup.running = false
            if (setup.total || data.downloaded?.length) setup.host.store.refreshVoices()
            if (setup.skipping) { setup.close(); return }
            const failures = data.failed || []
            if (data.error || failures.length) {
                setup.errorText = data.error || failures.map(item => item.name + " · " + item.error).join("\n")
                setup.host.jobs.logLine("Cài tài nguyên · " + setup.errorText)
                return
            }
            setup.close()
        }
    }
    background: Rectangle { color: Theme.panel; radius: 18; border.color: Theme.border }
    Overlay.modal: Rectangle { color: "#e610131b" }
    contentItem: ColumnLayout {
        spacing: 14
        RowLayout {
            spacing: 12
            Image { source: "vietdub.png"; Layout.preferredWidth: 42; Layout.preferredHeight: 42; mipmap: true }
            Label { text: "VietDub Studio"; font.pixelSize: 21; font.bold: true }
        }
        Label {
            Layout.topMargin: 8
            font.pixelSize: 17
            font.bold: true
            text: setup.skipping ? "Đang dừng…" : setup.errorText ? "Chưa cài đủ tài nguyên"
                : setup.total ? "Đang tải và cài đặt tài nguyên AI" : "Đang kiểm tra tài nguyên…"
        }
        RowLayout {
            visible: setup.total > 0 && !setup.errorText
            Label {
                Layout.fillWidth: true
                elide: Text.ElideRight
                text: (setup.info.index || 0) + "/" + setup.total + "   " + (setup.info.name || "")
            }
            Label { text: setup.percent >= 0 ? setup.percent + "%" : ""; color: Theme.text }
        }
        ProgressBar {
            objectName: "setupProgress"
            visible: !setup.errorText
            Layout.fillWidth: true
            Layout.preferredHeight: 9
            indeterminate: !setup.total || setup.percent < 0
            value: setup.fraction
        }
        Label {
            Layout.fillWidth: true
            textFormat: Text.PlainText
            wrapMode: Text.WrapAnywhere
            maximumLineCount: 5
            elide: Text.ElideRight
            color: setup.errorText ? "#ffaaaa" : Theme.muted
            text: setup.errorText || (setup.info.message || "").replace("Downloading...", "Đang tải…")
                .replace("Extracting files...", "Đang giải nén…").replace("Downloading zip file...", "Đang kết nối…")
            visible: text.length > 0
        }
        Label {
            Layout.fillWidth: true
            color: Theme.muted
            wrapMode: Text.Wrap
            text: setup.errorText ? "Kiểm tra kết nối và dung lượng đĩa. Thử lại chỉ tải các gói còn thiếu."
                : "Lần đầu có thể cần vài GB. Các gói đã cài sẽ được giữ lại khi mở ứng dụng lần sau."
        }
        RowLayout {
            Layout.alignment: Qt.AlignRight
            Button { text: "Để sau"; enabled: !setup.skipping; onClicked: setup.skip() }
            Button { text: "Thử lại"; visible: !!setup.errorText; highlighted: true; onClicked: setup.begin() }
        }
    }
}
