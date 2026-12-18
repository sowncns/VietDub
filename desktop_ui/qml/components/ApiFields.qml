import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import CapCap

ColumnLayout {
    id: fields
    required property var jobs
    Layout.fillWidth: true
    enabled: !jobs.running
    spacing: 4
    RowLayout {
        ComboBox {
            objectName: "aiModel"
            Layout.fillWidth: true
            Layout.preferredWidth: 190
            visible: fields.jobs.preset
            model: fields.jobs.presetModels[fields.jobs.providerId] || []
            currentIndex: fields.jobs.modelIndex
            onActivated: index => fields.jobs.modelIndex = index
        }
        TextField {
            visible: !fields.jobs.preset
            Layout.fillWidth: true
            placeholderText: "Model"
            text: fields.jobs.customModel
            onTextEdited: fields.jobs.customModel = text
        }
        TextField {
            objectName: "apiKey"
            Layout.fillWidth: true
            Layout.preferredWidth: 190
            echoMode: TextInput.Password
            enabled: !["save","delete"].includes(fields.jobs.vaultAction)
            placeholderText: fields.jobs.savedKey ? "Đã lưu · nhập để thay" : "API key"
            text: fields.jobs.sessionKey
            onTextEdited: fields.jobs.sessionKey = text
        }
    }
    TextField {
        Layout.fillWidth: true
        visible: !fields.jobs.preset
        placeholderText: "Base URL tùy chọn"
        text: fields.jobs.customUrl
        onTextEdited: fields.jobs.customUrl = text
    }
    RowLayout {
        Layout.fillWidth: true
        Button {
            objectName: "saveApiKey"
            text: fields.jobs.savedKey ? "Cập nhật key" : "Lưu key trên máy"
            enabled: !!fields.jobs.sessionKey.trim() && !fields.jobs.vaultAction
            onClicked: fields.jobs.keyAction("save")
        }
        Button {
            objectName: "deleteApiKey"
            visible: fields.jobs.savedKey
            enabled: !fields.jobs.vaultAction
            text: "Xóa key"
            onClicked: fields.jobs.keyAction("delete")
        }
        Label {
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            font.pixelSize: 12
            color: Theme.muted
            text: fields.jobs.vaultAction ? "Đang xử lý…" : fields.jobs.vaultMessage ||
                (fields.jobs.sessionKey.trim() ? "Key mới chỉ dùng cho phiên này" :
                 fields.jobs.savedKey ? "Tự dùng key đã lưu" : "Lưu trong kho khóa hệ điều hành")
        }
    }
    RowLayout {
        Button {
            objectName: "checkConnection"
            text: fields.jobs.checking ? "Đang kiểm tra…" : "Kiểm tra kết nối"
            onClicked: fields.jobs.checkConnection()
        }
        Label {
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            textFormat: Text.PlainText
            font.pixelSize: 12
            text: fields.jobs.checkMessage || (fields.jobs.keyReady
                ? "Gửi một câu thử ngắn, có thể tốn token." : "Nhập API key để bật bước dịch.")
            color: !fields.jobs.checkMessage || fields.jobs.checking ? Theme.muted
                : fields.jobs.checkPassed ? Theme.success : Theme.warning
        }
    }
}
