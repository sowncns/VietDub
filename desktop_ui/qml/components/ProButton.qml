import QtQuick
import QtQuick.Controls
import QtQuick.Shapes
import CapCap

Button {
    id: pro
    required property var license
    implicitWidth: license.active ? 54 : 36
    implicitHeight: 34
    hoverEnabled: true
    Accessible.name: license.active ? "PRO · Giấy phép và cập nhật" : "Nâng cấp PRO và kiểm tra cập nhật"
    ToolTip.visible: hovered
    ToolTip.delay: 400
    ToolTip.text: Accessible.name
    onClicked: license.show()

    background: Rectangle {
        radius: 7
        color: pro.down ? Theme.warningSoft : pro.hovered ? Theme.panelHover : Theme.panelRaised
        border.width: 1
        border.color: pro.visualFocus ? Theme.accent : pro.license.active ? "#6b5327" : (pro.hovered ? Theme.borderStrong : Theme.border)
    }

    contentItem: Item {
        Row {
            anchors.centerIn: parent
            spacing: 4
            Shape {
                anchors.verticalCenter: parent.verticalCenter
                width: 20
                height: 20
                ShapePath {
                    strokeWidth: 1.5
                    strokeColor: "#f0be59"
                    joinStyle: ShapePath.RoundJoin
                    capStyle: ShapePath.RoundCap
                    fillColor: pro.license.active ? "#e6ab39" : "transparent"
                    PathSvg { path: "M2.5 6 L6.5 9.5 L10 3.5 L13.5 9.5 L17.5 6 L16 13.5 H4 Z M5 16 H15" }
                }
            }
            Label {
                visible: pro.license.active
                anchors.verticalCenter: parent.verticalCenter
                text: "PRO"
                font.pixelSize: 10
                font.bold: true
                color: "#f5ca73"
            }
        }
    }
}
