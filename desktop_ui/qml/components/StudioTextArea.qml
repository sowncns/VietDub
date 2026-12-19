import QtQuick
import QtQuick.Controls
import CapCap

TextArea {
    id: control
    padding: 10
    color: Theme.text
    placeholderTextColor: Theme.muted
    selectionColor: Theme.accent
    selectedTextColor: "white"
    selectByMouse: true
    wrapMode: TextEdit.Wrap
    textFormat: TextEdit.PlainText
    opacity: enabled ? 1.0 : 0.55

    background: Rectangle {
        radius: 7
        color: control.readOnly ? Theme.panel : Theme.surface
        border.width: 1
        border.color: control.activeFocus ? Theme.accent : control.hovered ? Theme.borderStrong : Theme.border
    }
}
