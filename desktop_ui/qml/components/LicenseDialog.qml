import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import CapCap

Dialog {
    id: box
    objectName: "licenseDialog"
    required property var host
    property bool active: false
    property bool waiting: false
    property string message: ""
    property string download: ""
    property string nextVersion: ""
    property string checksum: ""
    property var available: null
    function showUpdate() {
        if (!available || waiting) return
        nextVersion = available.nextVersion
        checksum = available.sha256
        message = available.message
        download = available.download
        open()
    }
    anchors.centerIn: parent
    modal: true
    focus: true
    z: 1000
    width: Math.min(480, host.width-40)
    title: "VietDub Studio · Giấy phép và cập nhật"
    closePolicy: waiting ? Popup.NoAutoClose : Popup.CloseOnEscape
    function request(task) {
        if (waiting || !host.store || host.store.busy || host.jobs.running || host.resources.running) {
            message = "Vui lòng đợi tác vụ hiện tại hoàn tất."
            return
        }
        waiting = true
        message = task === "license_install" ? "Đang tải bản cập nhật…" : "Đang kiểm tra…"
        download = ""
        const options = task === "license_activate" ? {key: code.text.trim()} : {version: Qt.application.version, nextVersion: nextVersion, sha256: checksum}
        code.clear()
        host.store.run(task, options, "")
    }
    function show() { open(); request("license_status") }
    function prompt(text) { active = false; message = text; download = ""; open(); code.forceActiveFocus() }
    onClosed: code.clear()
    Connections {
        target: box.host.store
        ignoreUnknownSignals: true
        function onUpdateAvailable(info) { box.available = info }
        function onProgress(text) { if (box.waiting) box.message = text }
        function onCompleted(data) {
            if (!box.waiting || !data._task?.startsWith("license_")) return
            box.waiting = false
            if (data.installed || data.installerStarted) { Qt.quit(); return }
            if (data._task === "license_update" && !data.error)
                box.available = data.nextVersion ? data : null
            box.nextVersion = data.nextVersion || ""
            if (data.active !== undefined) box.active = data.active
            box.message = data.error || data.message || ""
            box.download = data.download || ""
            box.checksum = data.sha256 || ""
        }
    }
    contentItem: ColumnLayout {
        spacing: 12
        Label { text: box.download ? "Cập nhật VietDub" : box.active ? "VietDub PRO" : "Kích hoạt xuất video"; color: box.active ? Theme.success : Theme.text; font.bold: true; font.pixelSize: 19 }
        Label { Layout.fillWidth: true; wrapMode: Text.Wrap; textFormat: Text.PlainText; text: box.message; color: Theme.muted }
        TextField {
            id: code
            objectName: "licenseKey"
            Layout.fillWidth: true
            placeholderText: "VDUB-…"
            echoMode: TextInput.Password
            enabled: !box.waiting
            onAccepted: if (text.trim()) box.request("license_activate")
        }
        RowLayout {
            Button { text: "Kích hoạt"; highlighted: true; enabled: !!code.text.trim() && !box.waiting; onClicked: box.request("license_activate") }
            Button { text: "Kiểm tra key"; enabled: !box.waiting; onClicked: box.request("license_status") }
        }
        Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Theme.border }
        Label { visible: !!box.download; Layout.fillWidth: true; text: "SHA-256  " + box.checksum; wrapMode: Text.WrapAnywhere }
        Button {
            visible: !!box.download
            Layout.fillWidth: true
            highlighted: true
            text: "Cập nhật " + box.nextVersion + (Qt.platform.os === "windows" ? " (.exe)" : " (.deb)") + " và mở lại"
            onClicked: box.request("license_install")
        }
        RowLayout {
            Button { text: "Kiểm tra cập nhật"; enabled: !box.waiting; onClicked: box.request("license_update") }
            Button { visible: !!box.download; text: "Mở trang tải"; onClicked: Qt.openUrlExternally(box.download) }
            Item { Layout.fillWidth: true }
            Button { text: "Đóng"; enabled: !box.waiting; onClicked: box.close() }
        }
    }
}
