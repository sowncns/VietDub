import QtQuick
import QtQuick.Controls
import QtQuick.Shapes
import CapCap

Button {
    id: pro
    required property var license
    implicitWidth: 38
    implicitHeight: 34
    hoverEnabled: true
    Accessible.name: license.active ? "PRO · Giấy phép và cập nhật" : "Nâng cấp PRO và kiểm tra cập nhật"
    ToolTip.visible: hovered
    ToolTip.text: Accessible.name
    onClicked: license.show()
    background: Rectangle {
        radius: 8
        color: pro.down ? "#604423" : pro.hovered ? "#493925" : "#342d27"
        border.color: pro.visualFocus ? Theme.accent : "#665134"
    }
    contentItem: Item {
        Shape {
            anchors.centerIn: parent
            width: 24
            height: 24
            ShapePath {
                strokeWidth: 1.6
                strokeColor: "#ffcf70"
                joinStyle: ShapePath.RoundJoin
                capStyle: ShapePath.RoundCap
                fillColor: pro.license.active ? "#f5b746" : "transparent"
                PathSvg { path: "M3 7 L8 11 L12 4 L16 11 L21 7 L19 16 H5 Z M6 19 H18" }
            }
        }
    }
}
