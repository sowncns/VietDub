import QtQuick
import QtQuick.Controls
import CapCap

Slider {
    id: control
    hoverEnabled: true
    implicitHeight: 24
    implicitWidth: 140
    leftPadding: 7
    rightPadding: 7
    opacity: enabled ? 1.0 : 0.45

    background: Rectangle {
        x: control.leftPadding
        y: control.topPadding + (control.availableHeight - height) / 2
        width: control.availableWidth
        height: 4
        radius: 2
        color: Theme.border
        Rectangle {
            width: control.visualPosition * parent.width
            height: parent.height
            radius: 2
            color: Theme.accent
        }
    }

    handle: Rectangle {
        x: control.leftPadding + control.visualPosition * (control.availableWidth - width)
        y: control.topPadding + (control.availableHeight - height) / 2
        width: control.pressed || control.hovered ? 15 : 13
        height: width
        radius: width / 2
        color: control.pressed ? Theme.accent : "#d8e7ff"
        border.width: 1
        border.color: Theme.accent
    }
}
