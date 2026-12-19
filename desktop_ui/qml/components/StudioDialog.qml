import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import CapCap

Dialog {
    id: dialog
    padding: 16
    topPadding: title.length > 0 ? 14 : 16

    Overlay.modal: Rectangle {
        color: "#bf090c12"
    }

    background: Rectangle {
        color: Theme.panel
        radius: 14
        border.width: 1
        border.color: Theme.borderStrong
    }

    header: Item {
        visible: dialog.title.length > 0
        implicitHeight: dialog.title.length > 0 ? 46 : 0
        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: 18
            anchors.rightMargin: 16
            Label {
                Layout.fillWidth: true
                text: dialog.title
                font.bold: true
                font.pixelSize: 16
                color: Theme.text
                elide: Text.ElideRight
            }
        }
        Rectangle {
            anchors.bottom: parent.bottom
            anchors.left: parent.left
            anchors.right: parent.right
            height: 1
            color: Theme.borderSubtle
        }
    }
}
