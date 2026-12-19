import QtQuick
import QtQuick.Controls
import QtQuick.Shapes
import CapCap

Button {
    id: button
    property bool compact: false
    text: "Model AI"
    Accessible.name: "Tài nguyên và mô hình AI"
    implicitHeight: 34
    implicitWidth: compact ? 34 : contents.implicitWidth + 22
    hoverEnabled: true
    ToolTip.visible: hovered
    ToolTip.delay: 400
    ToolTip.text: "Tải và quản lý mô hình AI"

    background: Rectangle {
        radius: 7
        color: button.down ? Theme.accentSoft : button.hovered ? Theme.panelHover : Theme.panelRaised
        border.width: 1
        border.color: button.visualFocus ? Theme.accent : button.hovered ? Theme.borderStrong : Theme.border
    }

    contentItem: Item {
        Row {
            id: contents
            anchors.centerIn: parent
            spacing: 6
            Shape {
                anchors.verticalCenter: parent.verticalCenter
                width: 18
                height: 18
                ShapePath {
                    strokeColor: button.hovered ? "#8ec5ff" : Theme.textSecondary
                    fillColor: "transparent"
                    strokeWidth: 1.5
                    capStyle: ShapePath.RoundCap
                    joinStyle: ShapePath.RoundJoin
                    PathSvg { path: "M9 2.2 V11 M5.2 7.2 L9 11 L12.8 7.2 M2.2 11.2 V13.8 Q2.2 15.6 4 15.6 H14 Q15.8 15.6 15.8 13.8 V11.2" }
                }
            }
            Label {
                anchors.verticalCenter: parent.verticalCenter
                visible: !button.compact
                text: button.text
                color: Theme.text
            }
        }
    }
}
