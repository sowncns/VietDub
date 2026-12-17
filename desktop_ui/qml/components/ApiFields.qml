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
            placeholderText: "API key · chỉ phiên này"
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
