import QtQuick
import QtQuick.Controls
import CapCap

Button {
    id: control
    property bool danger: false
    hoverEnabled: true
    implicitHeight: Theme.controlHeight
    implicitWidth: Math.max(64, labelItem.implicitWidth + leftPadding + rightPadding)
    leftPadding: flat ? 10 : 14
    rightPadding: flat ? 10 : 14
    opacity: enabled ? 1.0 : 0.45

    background: Rectangle {
        radius: 7
        color: {
            if (control.danger) {
                if (control.down) return "#8f2736"
                if (control.hovered) return Theme.danger
                return Theme.dangerSoft
            }
            if (control.highlighted) {
                if (!control.enabled) return Theme.panelRaised
                if (control.down) return Theme.accentPressed
                if (control.hovered) return Theme.accentHover
                return Theme.accent
            }
            if (control.checked) {
                return control.hovered ? "#274173" : Theme.accentSoft
            }
            if (control.flat) {
                if (control.down) return Theme.accentSoft
                if (control.hovered) return Theme.panelRaised
                return "transparent"
            }
            if (control.down) return Theme.accentSoft
            if (control.hovered) return Theme.panelHover
            return Theme.panelRaised
        }
        border.width: control.flat && !control.checked && !control.visualFocus ? 0 : 1
        border.color: {
            if (control.visualFocus) return Theme.accent
            if (control.danger) return control.hovered ? Theme.dangerHover : "#7a2c39"
            if (control.highlighted) return control.enabled ? Theme.accentHover : Theme.border
            if (control.checked) return Theme.accentBorder
            return control.hovered ? Theme.borderStrong : Theme.border
        }
    }

    contentItem: Label {
        id: labelItem
        text: control.text
        font.family: control.font.family
        font.pixelSize: control.font.pixelSize
        font.bold: control.font.bold || control.highlighted || control.checked
        color: {
            if (control.danger) return control.hovered || control.down ? "white" : "#ff9aa6"
            if (control.highlighted && control.enabled) return "white"
            if (control.checked) return "#a8caff"
            return control.flat && !control.hovered ? Theme.textSecondary : Theme.text
        }
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
    }
}
