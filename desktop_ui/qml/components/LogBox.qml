import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import CapCap

Rectangle {
    id: box
    required property var jobs
    color: "#0b0f17"
    radius: 9
    border.width: 1
    border.color: Theme.borderSubtle
    TextEdit { id: full; visible: false; textFormat: TextEdit.PlainText }
    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 10
        spacing: 4
        RowLayout {
            Layout.fillHeight: false
            spacing: 8
            Rectangle {
                implicitWidth: 7
                implicitHeight: 7
                radius: 4
                color: box.jobs.running ? Theme.success : Theme.muted
            }
            Label {
                text: box.jobs.running ? box.jobs.statusText : "Nhật ký xử lý"
                elide: Text.ElideRight
                font.bold: true
                font.pixelSize: 12
                color: Theme.textSecondary
                Layout.fillWidth: true
            }
            StudioButton {
                flat: true
                implicitHeight: 26
                text: "Sao chép"
                enabled: !!output.length
                onClicked: { full.text = box.jobs.historyText; full.selectAll(); full.copy(); full.text = "" }
            }
            StudioButton {
                flat: true
                implicitHeight: 26
                text: "Xóa"
                enabled: !box.jobs.running && !!output.length
                onClicked: box.jobs.historyText = ""
            }
        }
        Label {
            Layout.fillWidth: true
            text: box.jobs.metricsText
            visible: !!text
            color: Theme.muted
            font.pixelSize: 12
            wrapMode: Text.Wrap
        }
        ScrollView {
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            TextArea {
                id: output
                objectName: "logOutput"
                text: box.visible ? box.jobs.historyTail : ""
                placeholderTextColor: Theme.muted
                placeholderText: "Thông báo và kết quả từng bước sẽ hiện ở đây."
                textFormat: TextEdit.PlainText
                readOnly: true
                selectByMouse: true
                wrapMode: TextEdit.Wrap
                color: "#bdd5f0"
                font.family: "Consolas"
                font.pixelSize: 13
                padding: 8
                background: null
                onTextChanged: cursorPosition = length
            }
        }
    }
}
