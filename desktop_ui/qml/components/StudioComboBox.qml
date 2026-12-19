import QtQuick
import QtQuick.Controls
import CapCap

ComboBox {
    id: control
    hoverEnabled: true
    implicitHeight: Theme.controlHeight
    implicitWidth: 160
    leftPadding: 11
    rightPadding: 28
    opacity: enabled ? 1.0 : 0.45

    delegate: ItemDelegate {
        id: rowItem
        required property var model
        required property int index
        width: ListView.view ? ListView.view.width : control.width
        height: 32
        leftPadding: 10
        rightPadding: 10
        hoverEnabled: true
        highlighted: control.highlightedIndex === index
        text: control.textRole ? (Array.isArray(control.model) ? model[control.textRole] : (model[control.textRole] ?? model.modelData ?? "")) : (model.modelData ?? model)
        background: Rectangle {
            radius: 5
            color: rowItem.highlighted ? Theme.accentSoft : rowItem.hovered ? Theme.panelHover : "transparent"
        }
        contentItem: Label {
            text: rowItem.text
            color: control.currentIndex === rowItem.index ? "#9ec3ff" : Theme.text
            font.bold: control.currentIndex === rowItem.index
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
            textFormat: Text.PlainText
        }
    }

    indicator: Label {
        x: control.width - width - 10
        anchors.verticalCenter: parent.verticalCenter
        text: control.down ? "▴" : "▾"
        font.pixelSize: 12
        color: control.hovered || control.down ? "#9ec3ff" : Theme.muted
    }

    contentItem: Label {
        leftPadding: 0
        rightPadding: 4
        text: control.displayText
        font: control.font
        color: Theme.text
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
        textFormat: Text.PlainText
    }

    background: Rectangle {
        radius: 7
        color: control.down ? Theme.accentSoft : control.hovered ? Theme.panelHover : Theme.panelRaised
        border.width: 1
        border.color: control.visualFocus || control.down ? Theme.accent : control.hovered ? Theme.borderStrong : Theme.border
    }

    popup: Popup {
        y: control.height + 3
        width: Math.max(control.width, 180)
        implicitHeight: Math.min(300, contentItem.implicitHeight + 8)
        padding: 4
        contentItem: ListView {
            clip: true
            implicitHeight: contentHeight
            model: control.popup.visible ? control.delegateModel : null
            currentIndex: control.highlightedIndex
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
        }
        background: Rectangle {
            color: "#171d2a"
            radius: 8
            border.width: 1
            border.color: Theme.borderStrong
        }
    }
}
