import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import CapCap

ColumnLayout {
    id: field
    required property var jobs
    property bool compact: false
    spacing: 6
    Layout.fillWidth: true

    Label {
        text: "Yêu cầu về văn phong"
        font.bold: true
        font.pixelSize: 12
        color: Theme.textSecondary
    }
    StudioComboBox {
        id: styles
        objectName: "translationPresets"
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        textRole: "labelVi"
        model: field.jobs.styleOptions
        currentIndex: field.jobs.styleIndex
        onActivated: index => field.jobs.chooseStyle(index)
        Accessible.name: "Mẫu văn phong dịch"
        ToolTip.visible: hovered && !down
        ToolTip.delay: 300
        ToolTip.text: field.jobs.styleOptions[field.jobs.styleIndex].hintVi || currentText
        popup.width: Math.max(styles.width, 340)
        popup.x: styles.width < 340 ? styles.width - 340 : 0
    }
    ScrollView {
        Layout.fillWidth: true
        Layout.preferredHeight: field.compact ? 56 : 70
        clip: true
        StudioTextArea {
            objectName: "translationStyle"
            placeholderText: "Yêu cầu thêm, ví dụ xưng ta – ngươi, giữ nguyên tên riêng."
            text: field.jobs.styleText
            onTextChanged: if (activeFocus && text !== field.jobs.styleText) field.jobs.styleText = text
            onActiveFocusChanged: if (!activeFocus) field.jobs.saveStyle()
        }
    }
    Label {
        visible: field.jobs.selectedProvider === 0
        Layout.fillWidth: true
        text: "Chọn dịch vụ AI (thay vì Google Translate) để áp dụng văn phong."
        color: Theme.warning
        wrapMode: Text.Wrap
        font.pixelSize: 12
    }
}
