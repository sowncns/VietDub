import QtQuick
import QtQuick.Controls
import QtQuick.Shapes
import CapCap

Button {
    id: button
    property bool compact: false
    text: "Tài nguyên"
    Accessible.name: text
    implicitHeight: 34
    implicitWidth: compact ? 38 : contents.implicitWidth + 24
    hoverEnabled: true
    ToolTip.visible: hovered
    ToolTip.delay: 450
    ToolTip.text: "Tải và quản lý mô hình AI"
    background: Rectangle {
        radius: 7
        color: button.down ? "#234759" : button.hovered ? "#234050" : "#1e303f"
        border.color: button.visualFocus || button.hovered ? "#6dd6ef" : "#345467"
    }
    contentItem: Item {
        Row {
            id: contents
            anchors.centerIn: parent
            spacing: 7
            Shape {
                width: 18
                height: 18
                ShapePath {
                    strokeColor: "#79d9f0"
                    fillColor: "transparent"
                    strokeWidth: 1.6
                    capStyle: ShapePath.RoundCap
                    joinStyle: ShapePath.RoundJoin
                    PathSvg { path: "M9 2 V11 M5 7 L9 11 L13 7 M2 11 V14 Q2 16 4 16 H14 Q16 16 16 14 V11" }
                }
            }
            Label {
                anchors.verticalCenter: parent.verticalCenter
                visible: !button.compact
                text: button.text
                color: "#d4f4ff"
                font.weight: Font.Medium
            }
        }
    }
}
