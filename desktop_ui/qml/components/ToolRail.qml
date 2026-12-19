import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import CapCap
import QtQuick.Shapes

Row {
    id: rail
    required property var controls
    spacing: 2
    readonly property var paths: [
        "M2 5 H9 L11 8 H22 V20 H2 Z M2 10 H22",
        "M3 9 V4 H8 M16 4 H21 V9 M3 15 V20 H8 M16 20 H21 V15 M7 12 H17 M9 9 H15 M9 15 H15",
        "M2 6 H14 M8 3 V6 M12 6 Q10 14 3 17 M5 9 L11 15 M12 21 L17 9 L22 21 M14 17 H20",
        "M3 10 V14 M7 6 V18 M12 2 V22 M17 7 V17 M21 10 V14",
        "M2 5 H22 V19 H2 Z M5 12 H10 M13 12 H19 M5 15 H15 M18 15 H19",
        "M3 7 H10 M14 7 H21 M3 17 H6 M10 17 H21 M10 4 H14 V10 H10 Z M6 14 H10 V20 H6 Z"
    ]
    Repeater {
        model: rail.controls.names
        delegate: AbstractButton {
            id: tab
            hoverEnabled: true
            width: rail.controls.width < 1140 ? 64 : rail.controls.width < 1300 ? 74 : rail.controls.width < 1440 ? 82 : 90
            height: 52
            text: modelData
            readonly property bool active: rail.controls.tool === index && rail.controls.showTools && !rail.controls.focusView
            Shortcut { sequence: "Alt+" + (index + 1); onActivated: rail.controls.selectTool(index) }
            onClicked: rail.controls.selectTool(index)
            ToolTip.visible: hovered
            ToolTip.delay: 450
            ToolTip.text: text + "  (Alt+" + (index + 1) + ")"
            background: Item {
                Rectangle {
                    anchors.fill: parent
                    anchors.margins: 4
                    radius: 8
                    color: tab.active ? Theme.accentSoft : tab.hovered ? Theme.panelRaised : "transparent"
                }
                Rectangle {
                    visible: tab.active
                    anchors.bottom: parent.bottom
                    anchors.bottomMargin: 2
                    anchors.horizontalCenter: parent.horizontalCenter
                    width: 24
                    height: 2
                    radius: 1
                    color: Theme.accent
                }
            }
            contentItem: Column {
                spacing: 2
                topPadding: 6
                Shape {
                    anchors.horizontalCenter: parent.horizontalCenter
                    width: 24; height: 22; scale: 0.82
                    ShapePath {
                        fillColor: "transparent"
                        strokeWidth: 1.7
                        capStyle: ShapePath.RoundCap
                        joinStyle: ShapePath.RoundJoin
                        strokeColor: tab.active ? "#8cbaff" : tab.hovered ? Theme.text : Theme.muted
                        PathSvg { path: rail.paths[index] }
                    }
                }
                Label {
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: tab.text
                    font.pixelSize: 12
                    font.weight: tab.active ? Font.DemiBold : Font.Normal
                    color: tab.active ? "#b4d2ff" : tab.hovered ? Theme.text : Theme.textSecondary
                }
            }
        }
    }
}
