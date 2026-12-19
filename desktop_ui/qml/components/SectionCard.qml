import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import CapCap

Rectangle {
    id: card
    property string title: ""
    property string subtitle: ""
    property int innerSpacing: 8
    default property alias content: body.data

    Layout.fillWidth: true
    implicitHeight: frame.implicitHeight + 22
    color: Theme.cardBg
    radius: 10
    border.width: 1
    border.color: Theme.borderSubtle

    ColumnLayout {
        id: frame
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.margins: 11
        spacing: 8

        ColumnLayout {
            visible: card.title.length > 0 || card.subtitle.length > 0
            Layout.fillWidth: true
            spacing: 2
            Label {
                visible: card.title.length > 0
                text: card.title
                font.bold: true
                font.pixelSize: 12
                color: "#9db4d8"
            }
            Label {
                visible: card.subtitle.length > 0
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                text: card.subtitle
                font.pixelSize: 11
                color: Theme.muted
            }
        }

        ColumnLayout {
            id: body
            Layout.fillWidth: true
            spacing: card.innerSpacing
        }
    }
}
