import QtQuick
import QtQuick.Controls
import QtQuick.Shapes
import QtQuick.Layouts
import CapCap

Rectangle {
    id: bar
    required property var controls
    readonly property bool compact: width < 1340
    height: 54
    color: Theme.panel

    Rectangle {
        anchors.bottom: parent.bottom
        width: parent.width
        height: 1
        color: Theme.borderSubtle
    }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: 12
        anchors.rightMargin: 12
        spacing: bar.width < 1380 ? 5 : 8

        StudioButton {
            flat: true
            implicitWidth: 74
            text: "‹ Dự án"
            ToolTip.visible: hovered
            ToolTip.delay: 400
            ToolTip.text: "Quay về thư viện dự án"
            onClicked: bar.controls.home = true
        }

        ProButton { license: bar.controls.license }

        Rectangle { implicitWidth: 1; implicitHeight: 22; color: Theme.borderSubtle }

        ToolRail { controls: bar.controls }

        Item { Layout.fillWidth: true }

        Label {
            visible: bar.width >= 1560
            Layout.maximumWidth: Math.max(70, bar.width - 1470)
            elide: Text.ElideMiddle
            text: bar.controls.project ? bar.controls.project.name : ""
            color: Theme.muted
            font.pixelSize: 12
        }

        StudioButton {
            flat: true
            implicitWidth: bar.width < 1260 ? 68 : 96
            text: bar.width < 1260 ? "Bản sao" : "Lưu bản sao"
            ToolTip.visible: hovered
            ToolTip.delay: 400
            ToolTip.text: "Lưu bản sao dự án (Ctrl+Shift+S)"
            onClicked: bar.controls.saveCopy()
        }

        Repeater {
            model: bar.width >= 1220 ? 2 : 0
            delegate: Button {
                id: toggle
                implicitWidth: 32
                implicitHeight: 34
                hoverEnabled: true
                checked: !bar.controls.focusView && (index ? bar.controls.showProps : bar.controls.showTools)
                Accessible.name: index ? "Bảng thuộc tính" : "Bảng công cụ"
                ToolTip.visible: hovered
                ToolTip.delay: 400
                ToolTip.text: Accessible.name + (index ? "  (Ctrl+])" : "  (Ctrl+[)")
                background: Rectangle {
                    radius: 7
                    color: toggle.hovered ? Theme.panelHover : toggle.checked ? Theme.panelRaised : "transparent"
                    border.width: toggle.checked || toggle.visualFocus ? 1 : 0
                    border.color: toggle.visualFocus ? Theme.accent : Theme.border
                }
                contentItem: Item {
                    Shape {
                        anchors.centerIn: parent
                        width: 18
                        height: 18
                        ShapePath {
                            fillColor: "transparent"
                            strokeColor: toggle.checked ? "#9cc3ff" : Theme.muted
                            strokeWidth: 1.5
                            PathSvg { path: "M3 2.5 H15 Q17 2.5 17 4.5 V13.5 Q17 15.5 15 15.5 H3 Q1 15.5 1 13.5 V4.5 Q1 2.5 3 2.5 Z " + (index ? "M12 3 V15" : "M6 3 V15") }
                        }
                    }
                }
                onClicked: {
                    bar.controls.focusView = false
                    if (index) bar.controls.showProps = !bar.controls.showProps
                    else bar.controls.showTools = !bar.controls.showTools
                }
            }
        }

        ResourceButton {
            compact: bar.width < 1440
            onClicked: bar.controls.openResources()
        }

        SettingsButton {
            compact: true
            onClicked: bar.controls.openSettings()
        }

        // Unified AI Workflow segmented pill (Step-by-step | Auto)
        Rectangle {
            implicitHeight: 34
            implicitWidth: workflowRow.implicitWidth + 4
            radius: 8
            color: Theme.surface
            border.width: 1
            border.color: Theme.border
            opacity: !!bar.controls.project && !bar.controls.jobs.running ? 1.0 : 0.45

            RowLayout {
                id: workflowRow
                anchors.fill: parent
                anchors.margins: 2
                spacing: 0

                Button {
                    id: manualBtn
                    objectName: "manualButton"
                    text: bar.compact ? "Từng bước" : "Chạy từng bước"
                    enabled: !!bar.controls.project && !bar.controls.jobs.running
                    hoverEnabled: true
                    implicitWidth: bar.compact ? 78 : 108
                    implicitHeight: 30
                    ToolTip.visible: hovered
                    ToolTip.delay: 400
                    ToolTip.text: "Mở quy trình lồng tiếng và chạy kiểm soát từng bước"
                    background: Rectangle {
                        radius: 6
                        color: manualBtn.down ? Theme.accentSoft : manualBtn.hovered ? Theme.panelHover : "transparent"
                    }
                    contentItem: Label {
                        text: manualBtn.text
                        color: manualBtn.hovered ? Theme.text : Theme.textSecondary
                        font.pixelSize: 12
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                    }
                    onClicked: bar.controls.pipeline.prepareManual()
                }

                Rectangle {
                    implicitWidth: 1
                    implicitHeight: 18
                    color: Theme.border
                }

                Button {
                    id: autoBtn
                    objectName: "automaticButton"
                    text: bar.compact ? "▶ Tự động" : "▶ Quy trình AI"
                    enabled: !!bar.controls.project && !bar.controls.jobs.running
                    hoverEnabled: true
                    implicitWidth: bar.compact ? 88 : 114
                    implicitHeight: 30
                    ToolTip.visible: hovered
                    ToolTip.delay: 400
                    ToolTip.text: "Nhận dạng → Dịch → Lồng tiếng → Xuất video tự động"
                    background: Rectangle {
                        radius: 6
                        color: autoBtn.down ? "#233c6e" : autoBtn.hovered ? "#243a66" : Theme.accentSoft
                    }
                    contentItem: Label {
                        text: autoBtn.text
                        color: "#b4d2ff"
                        font.pixelSize: 12
                        font.weight: Font.DemiBold
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                    }
                    onClicked: bar.controls.pipeline.prepare()
                }
            }
        }

        StudioButton {
            objectName: "exportButton"
            text: "Xuất video"
            highlighted: true
            enabled: !!bar.controls.project
            implicitWidth: bar.compact ? 92 : 106
            onClicked: bar.controls.jobs.showTask("export")
        }
    }
}
