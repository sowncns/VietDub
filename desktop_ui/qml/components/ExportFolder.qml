import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs as Files
import CapCap

RowLayout {
    id: row
    required property var jobs
    Layout.fillWidth: true
    enabled: !jobs.running
    spacing: 8

    Files.FolderDialog {
        id: picker
        title: "Chọn thư mục lưu video"
        onAccepted: row.jobs.exportFolder = selectedFolder.toString()
    }
    StudioButton {
        text: "Chọn thư mục…"
        onClicked: {
            if (row.jobs.exportFolder) picker.currentFolder = row.jobs.exportFolder
            picker.open()
        }
    }
    Rectangle {
        Layout.fillWidth: true
        Layout.minimumWidth: 60
        implicitHeight: Theme.controlHeight
        radius: 7
        color: Theme.surface
        border.color: Theme.borderSubtle
        Label {
            anchors.fill: parent
            anchors.leftMargin: 10
            anchors.rightMargin: 10
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideMiddle
            textFormat: Text.PlainText
            text: row.jobs.exportFolder ? decodeURIComponent(row.jobs.exportFolder.replace(/^file:\/\/(\/([A-Za-z]:))?/, "$2")) : "output/Studio"
            color: row.jobs.exportFolder ? Theme.text : Theme.muted
            font.pixelSize: 12
            HoverHandler { id: hover }
            ToolTip.visible: hover.hovered
            ToolTip.text: text
        }
    }
    StudioButton {
        visible: !!row.jobs.exportFolder
        text: "Mặc định"
        flat: true
        onClicked: row.jobs.exportFolder = ""
    }
}
