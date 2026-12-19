import QtQuick
import QtQuick.Controls
import CapCap

TextField {
    id: control
    implicitHeight: Theme.controlHeight
    leftPadding: 11
    rightPadding: 11
    color: Theme.text
    placeholderTextColor: Theme.muted
    selectionColor: Theme.accent
    selectedTextColor: "white"
    selectByMouse: true
    verticalAlignment: TextInput.AlignVCenter
    opacity: enabled ? 1.0 : 0.5

    background: Rectangle {
        radius: 7
        color: Theme.surface
        border.width: 1
        border.color: control.activeFocus ? Theme.accent : control.hovered ? Theme.borderStrong : Theme.border
    }
}
