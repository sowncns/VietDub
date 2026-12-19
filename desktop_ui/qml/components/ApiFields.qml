import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import CapCap

ColumnLayout {
    id: fields
    required property var jobs
    Layout.fillWidth: true
    enabled: !jobs.running
    spacing: 6

    RowLayout {
        spacing: 8
        StudioComboBox {
            objectName: "aiModel"
            Layout.fillWidth: true
            Layout.preferredWidth: 185
            visible: fields.jobs.preset
            model: fields.jobs.presetModels[fields.jobs.providerId] || []
            currentIndex: fields.jobs.modelIndex
            onActivated: index => fields.jobs.modelIndex = index
        }
        StudioField {
            visible: !fields.jobs.preset
            Layout.fillWidth: true
            placeholderText: "Tên model (vd: qwen2.5:14b)"
            text: fields.jobs.customModel
            onTextEdited: fields.jobs.customModel = text
        }
        StudioField {
            objectName: "apiKey"
            Layout.fillWidth: true
            Layout.preferredWidth: 185
            echoMode: TextInput.Password
            enabled: !["save","delete"].includes(fields.jobs.vaultAction)
            placeholderText: fields.jobs.savedKey ? "Đã lưu · nhập để thay" : "API key"
            text: fields.jobs.sessionKey
            onTextEdited: fields.jobs.sessionKey = text
        }
    }
    StudioField {
        Layout.fillWidth: true
        visible: !fields.jobs.preset
        placeholderText: "Base URL tùy chọn (để trống nếu dùng mặc định)"
        text: fields.jobs.customUrl
        onTextEdited: fields.jobs.customUrl = text
    }
    RowLayout {
        Layout.fillWidth: true
        spacing: 6
        StudioButton {
            objectName: "saveApiKey"
            implicitHeight: 30
            text: fields.jobs.savedKey ? "Cập nhật key" : "Lưu key trên máy"
            enabled: !!fields.jobs.sessionKey.trim() && !fields.jobs.vaultAction
            onClicked: fields.jobs.keyAction("save")
        }
        StudioButton {
            objectName: "deleteApiKey"
            implicitHeight: 30
            danger: true
            visible: fields.jobs.savedKey
            enabled: !fields.jobs.vaultAction
            text: "Xóa key"
            onClicked: fields.jobs.keyAction("delete")
        }
        StudioButton {
            objectName: "checkConnection"
            implicitHeight: 30
            text: fields.jobs.checking ? "Đang kiểm tra…" : "Kiểm tra kết nối"
            onClicked: fields.jobs.checkConnection()
        }
    }
    Label {
        Layout.fillWidth: true
        wrapMode: Text.Wrap
        textFormat: Text.PlainText
        font.pixelSize: 12
        text: fields.jobs.checkMessage
            ? fields.jobs.checkMessage
            : (fields.jobs.vaultAction ? "Đang xử lý kho khóa…" : (fields.jobs.vaultMessage ||
                (fields.jobs.sessionKey.trim() ? "Key mới chỉ dùng cho phiên này (bấm Lưu key để ghi nhớ)."
                : fields.jobs.savedKey ? "Đang dùng API key đã lưu trên máy."
                : "Nhập API key để bật bước dịch AI.")))
        color: fields.jobs.checkMessage && !fields.jobs.checking
            ? (fields.jobs.checkPassed ? Theme.success : Theme.warning)
            : Theme.muted
    }
}
