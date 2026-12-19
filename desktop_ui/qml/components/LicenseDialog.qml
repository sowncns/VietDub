import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import CapCap

StudioDialog {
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
    width: Math.min(490, host.width - 40)
    title: "Giấy phép PRO & Cập nhật"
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

        SectionCard {
            title: box.download ? "Bản cập nhật mới" : (box.active ? "Đã kích hoạt VietDub PRO" : "Kích hoạt mã giấy phép PRO")
            Label {
                visible: !!box.message
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                textFormat: Text.PlainText
                text: box.message
                color: box.active ? Theme.success : Theme.textSecondary
            }
            StudioField {
                id: code
                objectName: "licenseKey"
                Layout.fillWidth: true
                placeholderText: "Nhập khóa kích hoạt (VDUB-…)"
                echoMode: TextInput.Password
                enabled: !box.waiting
                onAccepted: if (text.trim()) box.request("license_activate")
            }
            RowLayout {
                spacing: 8
                StudioButton {
                    text: "Kích hoạt"
                    highlighted: true
                    enabled: !!code.text.trim() && !box.waiting
                    onClicked: box.request("license_activate")
                }
                StudioButton {
                    text: "Kiểm tra trạng thái"
                    enabled: !box.waiting
                    onClicked: box.request("license_status")
                }
            }
        }

        SectionCard {
            visible: !!box.download
            title: "Sẵn sàng cài đặt phiên bản " + box.nextVersion
            Label {
                Layout.fillWidth: true
                text: "SHA-256: " + box.checksum
                font.family: "Consolas"
                font.pixelSize: 11
                color: Theme.muted
                wrapMode: Text.WrapAnywhere
            }
            StudioButton {
                Layout.fillWidth: true
                highlighted: true
                text: "Cập nhật " + box.nextVersion + (Qt.platform.os === "windows" ? " (.exe)" : " (.deb)") + " và mở lại"
                onClicked: box.request("license_install")
            }
        }

        RowLayout {
            spacing: 8
            StudioButton { text: "Kiểm tra cập nhật"; enabled: !box.waiting; onClicked: box.request("license_update") }
            StudioButton { visible: !!box.download; text: "Mở trang tải"; onClicked: Qt.openUrlExternally(box.download) }
            Item { Layout.fillWidth: true }
            StudioButton { text: "Đóng"; enabled: !box.waiting; onClicked: box.close() }
        }
    }
}
