import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import CapCap

Rectangle {
    id: bar
    required property var controls
    readonly property bool compact: width < 1320
    height: 54
    color: Theme.panel
    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: 16
        anchors.rightMargin: 12
        spacing: bar.width < 1380 ? 4 : 8
        Button {
            implicitWidth: 54
            flat: true
            text: bar.controls.license.active ? "PRO" : "Key"
            onClicked: bar.controls.license.show()
            ToolTip.visible: hovered
            ToolTip.text: "Giấy phép và cập nhật"
        }
        Button { implicitWidth: 72; text: "‹ Dự án"; flat: true; onClicked: bar.controls.home = true }
        Rectangle { implicitWidth: 1; implicitHeight: 22; color: Theme.border }
        ToolRail { controls: bar.controls }
        Item { Layout.fillWidth: true }
        Label {
            visible: bar.width >= 1520
            Layout.maximumWidth: Math.max(60, bar.width - 1450)
            elide: Text.ElideMiddle
            text: bar.controls.project ? bar.controls.project.name : ""
            color: Theme.muted
        }
        Button { implicitWidth: bar.width < 1240 ? 68 : 95; text: bar.width < 1240 ? "Bản sao" : "Lưu bản sao"; flat: true; onClicked: bar.controls.saveCopy() }
        Repeater {
            model: bar.width >= 1220 ? ["◧", "◨"] : []
            delegate: Button {
                implicitWidth: 32
                implicitHeight: 30
                text: modelData
                font.pixelSize: 18
                flat: true
                checked: !bar.controls.focusView && (index ? bar.controls.showProps : bar.controls.showTools)
                Accessible.name: index ? "Bảng thuộc tính" : "Bảng công cụ"
                ToolTip.visible: hovered
                ToolTip.text: Accessible.name + (index ? "  Ctrl+]" : "  Ctrl+[")
                onClicked: {
                    bar.controls.focusView = false
                    if (index) bar.controls.showProps = !bar.controls.showProps
                    else bar.controls.showTools = !bar.controls.showTools
                }
            }
        }
        Button {
            flat: true
            implicitWidth: 76
            text: "Tài nguyên"
            ToolTip.visible: hovered
            ToolTip.text: "Tải và quản lý model local"
            onClicked: bar.controls.openResources()
        }
        Button {
            objectName: "manualButton"
            text: bar.compact ? "Thủ công" : "Chạy thủ công"
            enabled: !!bar.controls.project && !bar.controls.jobs.running
            implicitWidth: bar.compact ? 84 : 112
            implicitHeight: 34
            background: Rectangle {
                radius: 7
                color: parent.down ? Theme.accentSoft : parent.hovered ? Theme.border : Theme.panelRaised
                border.color: "#7063c5"
            }
            onClicked: bar.controls.pipeline.prepareManual()
        }
        Button {
            objectName: "automaticButton"
            text: bar.compact ? "▶ Tự động" : "▶  Chạy tự động"
            font.bold: true
            enabled: !!bar.controls.project && !bar.controls.jobs.running
            implicitWidth: bar.compact ? 96 : 124
            implicitHeight: 34
            background: Rectangle { radius: 7; color: parent.down ? "#5141bd" : parent.hovered ? "#8874ff" : "#6954dc" }
            onClicked: bar.controls.pipeline.prepare()
        }
        Button {
            objectName: "exportButton"
            text: "Xuất video"
            enabled: !!bar.controls.project
            onClicked: bar.controls.jobs.showTask("export")
            implicitWidth: bar.compact ? 90 : 106
            implicitHeight: 32
            background: Rectangle { radius: 6; color: !parent.enabled ? Theme.border : parent.down ? "#194b98" : parent.hovered ? "#3376dd" : "#2462bf" }
            contentItem: Label { text: parent.text; color: parent.enabled ? "white" : Theme.muted; font.bold: true; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
        }
    }
}

