import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import CapCap

Rectangle {
    id: box
    required property var jobs
    color: "#0e121b"
    radius: 9
    border.color: Theme.border
    TextEdit { id: full; visible: false; textFormat: TextEdit.PlainText }
    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 10
        spacing: 4
        RowLayout {
            Layout.fillHeight: false
            Rectangle { implicitWidth: 7; implicitHeight: 7; radius: 4; color: box.jobs.running ? Theme.success : Theme.muted }
            Label { text: box.jobs.running ? box.jobs.statusText : "Nhật ký xử lý"; elide: Text.ElideRight; font.bold: true; Layout.fillWidth: true }
            Button { flat: true; text: "Sao chép"; enabled: !!output.length; onClicked: { full.text = box.jobs.historyText; full.selectAll(); full.copy(); full.text = "" } }
            Button { flat: true; text: "Xóa"; enabled: !box.jobs.running && !!output.length; onClicked: box.jobs.historyText = "" }
        }
        Label {
            Layout.fillWidth: true
            text: box.jobs.metricsText
            visible: !!text
            color: Theme.muted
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
                color: "#b7d4ed"
                font.family: "Consolas"
                font.pixelSize: 15
                padding: 12
                background: null
                onTextChanged: cursorPosition = length
            }
        }
    }
}
