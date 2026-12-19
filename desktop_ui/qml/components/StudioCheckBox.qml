import QtQuick
import QtQuick.Controls
import QtQuick.Shapes
import CapCap

CheckBox {
    id: control
    hoverEnabled: true
    spacing: 8
    implicitHeight: 28
    opacity: enabled ? 1.0 : 0.45

    indicator: Rectangle {
        implicitWidth: 18
        implicitHeight: 18
        x: control.leftPadding
        y: parent.height / 2 - height / 2
        radius: 5
        color: control.checked ? (control.down ? Theme.accentPressed : Theme.accent)
             : (control.hovered ? Theme.panelRaised : Theme.surface)
        border.width: 1
        border.color: control.visualFocus || control.checked ? Theme.accentHover
                    : (control.hovered ? Theme.borderStrong : Theme.border)

        Shape {
            visible: control.checked
            anchors.centerIn: parent
            width: 12
            height: 12
            ShapePath {
                fillColor: "transparent"
                strokeColor: "white"
                strokeWidth: 2.0
                capStyle: ShapePath.RoundCap
                joinStyle: ShapePath.RoundJoin
                PathSvg { path: "M2 6.5 L5 9.5 L10.5 3" }
            }
        }
    }

    contentItem: Label {
        leftPadding: control.indicator.width + control.spacing
        text: control.text
        font: control.font
        color: Theme.text
        verticalAlignment: Text.AlignVCenter
        wrapMode: Text.Wrap
    }
}
