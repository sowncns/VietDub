import QtQuick
import QtQuick.Controls
import QtQuick.Shapes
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
        ProButton { license: bar.controls.license }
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
            model: bar.width >= 1220 ? 2 : 0
            delegate: Button {
                implicitWidth: 32
                implicitHeight: 34
                id: toggle
                hoverEnabled: true
                background: Rectangle {
                    radius: 7
                    color: toggle.hovered ? Theme.border : toggle.checked ? Theme.panelRaised : "transparent"
                    border.color: toggle.visualFocus ? Theme.accent : "transparent"
                }
                contentItem: Item {
                    Shape {
                        anchors.centerIn: parent
                        width: 18
                        height: 18
                        ShapePath {
                            fillColor: "transparent"
                            strokeColor: toggle.checked ? "#a8caff" : Theme.muted
                            strokeWidth: 1.5
                            PathSvg { path: "M3 2.5 H15 Q17 2.5 17 4.5 V13.5 Q17 15.5 15 15.5 H3 Q1 15.5 1 13.5 V4.5 Q1 2.5 3 2.5 Z " + (index ? "M12 3 V15" : "M6 3 V15") }
                        }
                    }
                }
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
        ResourceButton {
            compact: bar.width < 1400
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
            implicitHeight: 34
            background: Rectangle { radius: 7; color: !parent.enabled ? Theme.border : parent.down ? "#194b98" : parent.hovered ? "#3376dd" : "#2462bf" }
            contentItem: Label { text: parent.text; color: parent.enabled ? "white" : Theme.muted; font.bold: true; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
        }
    }
}

