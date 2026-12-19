import QtQuick
import QtQuick.Controls
import QtQuick.Shapes
import CapCap

Button {
    id: button
    property bool compact: true
    text: "Cài đặt"
    Accessible.name: "Cài đặt hệ thống"
    implicitHeight: 34
    implicitWidth: compact ? 34 : contents.implicitWidth + 22
    hoverEnabled: true
    ToolTip.visible: hovered
    ToolTip.delay: 400
    ToolTip.text: "Cài đặt hiệu năng, thiết bị và quyền riêng tư"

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
                    strokeColor: button.hovered ? "#a8caff" : Theme.textSecondary
                    fillColor: "transparent"
                    strokeWidth: 1.5
                    capStyle: ShapePath.RoundCap
                    joinStyle: ShapePath.RoundJoin
                    PathSvg { path: "M9 6 A3 3 0 1 0 9 12 A3 3 0 1 0 9 6 M9 1.8 V3.6 M9 14.4 V16.2 M1.8 9 H3.6 M14.4 9 H16.2 M3.9 3.9 L5.2 5.2 M12.8 12.8 L14.1 14.1 M14.1 3.9 L12.8 5.2 M5.2 12.8 L3.9 14.1" }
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
