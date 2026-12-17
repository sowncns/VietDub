import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import CapCap

ColumnLayout {
    id: field
    required property var jobs
    property bool compact: false
    spacing: 4
    Layout.fillWidth: true
    Label {
        text: "Yêu cầu về văn phong"
        font.bold: true
        color: Theme.text
    }
    ComboBox {
        id: styles
        objectName: "translationPresets"
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        Layout.preferredHeight: 34
        textRole: "labelVi"
        model: field.jobs.styleOptions
        currentIndex: field.jobs.styleIndex
        onActivated: index => field.jobs.chooseStyle(index)
        Accessible.name: "Mẫu văn phong dịch"
        ToolTip.visible: hovered && !down
        ToolTip.delay: 300
        ToolTip.text: field.jobs.styleOptions[field.jobs.styleIndex].hintVi || currentText
        popup.height: Math.min(300, styles.count * 40 + 2)
        popup.width: Math.max(styles.width, 360)
        popup.x: styles.width < 360 ? styles.width - 360 : 0
    }
    ScrollView {
        Layout.fillWidth: true
        Layout.preferredHeight: field.compact ? 54 : 68
        clip: true
        TextArea {
            objectName: "translationStyle"
            textFormat: TextEdit.PlainText
            wrapMode: TextEdit.Wrap
            selectByMouse: true
            placeholderText: "Yêu cầu thêm, ví dụ xưng ta – ngươi, giữ nguyên tên riêng."
            text: field.jobs.styleText
            onTextChanged: if (activeFocus && text !== field.jobs.styleText) field.jobs.styleText = text
            onActiveFocusChanged: if (!activeFocus) field.jobs.saveStyle()
            background: Rectangle { color: Theme.window; radius: 6; border.color: parent.activeFocus ? Theme.accent : Theme.border }
        }
    }
    Label {
        visible: field.jobs.selectedProvider === 0
        Layout.fillWidth: true
        text: "Chọn dịch vụ AI để áp dụng văn phong."
        color: Theme.warning
        wrapMode: Text.Wrap
        font.pixelSize: 12
    }
}
