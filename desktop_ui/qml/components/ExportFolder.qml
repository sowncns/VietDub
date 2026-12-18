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
    Files.FolderDialog {
        id: picker
        title: "Chọn thư mục lưu video"
        onAccepted: row.jobs.exportFolder = selectedFolder.toString()
    }
    Button {
        text: "Chọn thư mục"
        implicitHeight: 34
        background: Rectangle {
            radius: 7
            color: parent.down ? Theme.accentSoft : parent.hovered ? Theme.border : Theme.panelRaised
            border.color: Theme.border
        }
        onClicked: {
            if (row.jobs.exportFolder) picker.currentFolder = row.jobs.exportFolder
            picker.open()
        }
    }
    Label {
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        elide: Text.ElideMiddle
        textFormat: Text.PlainText
        text: row.jobs.exportFolder ? decodeURIComponent(row.jobs.exportFolder.replace(/^file:\/\/(\/([A-Za-z]:))?/, "$2")) : "output/Studio"
        color: Theme.muted
        HoverHandler { id: hover }
        ToolTip.visible: hover.hovered
        ToolTip.text: text
    }
    Button {
        visible: !!row.jobs.exportFolder
        text: "Mặc định"
        flat: true
        onClicked: row.jobs.exportFolder = ""
    }
}
