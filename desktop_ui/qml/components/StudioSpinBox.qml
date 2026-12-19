import QtQuick
import QtQuick.Controls
import CapCap

SpinBox {
    id: control
    implicitHeight: Theme.controlHeight
    implicitWidth: 128
    editable: true
    opacity: enabled ? 1.0 : 0.45

    contentItem: TextInput {
        text: control.displayText
        font: control.font
        color: Theme.text
        selectionColor: Theme.accent
        selectedTextColor: "white"
        horizontalAlignment: Qt.AlignHCenter
        verticalAlignment: Qt.AlignVCenter
        readOnly: !control.editable
        validator: control.validator
        inputMethodHints: control.inputMethodHints
    }

    up.indicator: Rectangle {
        x: control.mirrored ? 1 : parent.width - width - 1
        y: 1
        implicitWidth: 30
        height: parent.height - 2
        radius: 6
        color: control.up.pressed ? Theme.accentSoft : control.up.hovered ? Theme.panelHover : Theme.panelRaised
        Label {
            anchors.centerIn: parent
            text: "+"
            font.pixelSize: 16
            color: control.up.hovered ? "white" : Theme.textSecondary
        }
    }

    down.indicator: Rectangle {
        x: control.mirrored ? parent.width - width - 1 : 1
        y: 1
        implicitWidth: 30
        height: parent.height - 2
        radius: 6
        color: control.down.pressed ? Theme.accentSoft : control.down.hovered ? Theme.panelHover : Theme.panelRaised
        Label {
            anchors.centerIn: parent
            text: "−"
            font.pixelSize: 16
            color: control.down.hovered ? "white" : Theme.textSecondary
        }
    }

    background: Rectangle {
        radius: 7
        color: Theme.surface
        border.width: 1
        border.color: control.activeFocus ? Theme.accent : control.hovered ? Theme.borderStrong : Theme.border
    }
}
