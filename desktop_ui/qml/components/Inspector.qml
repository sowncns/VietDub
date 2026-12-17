import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Shapes
import CapCap

Rectangle {
    id: pane
    required property var controls
    property bool propertiesMode: false
    readonly property int tool: controls.tool
    readonly property var jobs: controls.jobs
    readonly property var player: controls.playerView
    property bool expanded: false
    readonly property var group: jobs.groups[tool]
    readonly property var actions: {
        if (!group) return []
        const items = group.items.slice()
        if (tool === 0) items.push("draft")
        if (tool === 2) { items.splice(2,0,"profiles"); items.push("srt","original") }
        if (tool === 3) items.splice(2,0,"speakers")
        return expanded ? items.concat(group.advanced || []) : items
    }
    readonly property var marks: ({
        importFile: "M12 2V15 M7 10L12 15L17 10 M3 14V21H21V14",
        exportFile: "M12 16V3 M7 8L12 3L17 8 M3 14V21H21V14",
        audio: "M3 10V14 M7 6V18 M12 3V21 M17 7V17 M21 10V14",
        frame: "M3 3H21V21H3Z M3 16L9 10L15 16L18 13L21 16",
        profiles: "M8 4A4 4 0 1 0 8 12A4 4 0 1 0 8 4 M1 21Q1 14 8 14Q15 14 15 21 M15 5Q22 8 15 12 M17 15Q22 16 22 21",
        text: "M3 4H21V20H3Z M7 9H17 M7 14H13",
        region: "M3 9V3H9 M15 3H21V9 M21 15V21H15 M9 21H3V15 M7 12H17",
        edit: "M4 20L5 15L17 3L21 7L9 19Z M14 6L18 10",
        play: "M5 3L21 12L5 21Z"
    })
    function mark(key) {
        if (key === "import") return marks.importFile
        if (["srt","original","draft","mixdown"].includes(key)) return marks.exportFile
        if (["speakers","profiles","clone"].includes(key)) return marks.profiles
        if (["stt","voice","mux","audio"].includes(key)) return marks.audio
        if (["ocr","region","hybrid"].includes(key)) return marks.region
        if (["translate","shorten","recap","hooks"].includes(key)) return marks.edit
        if (["join","split","preview"].includes(key)) return marks.play
        return marks[key] || marks.text
    }
    readonly property var details: tool === 0 ? [
        ["Tệp nguồn", controls.project?.video || "—"],
        ["Độ phân giải", controls.project?.resolution || "—"],
        ["Thời lượng gốc", player.clock(player.sourceLength)],
        ["Sau khi dựng", player.clock(player.duration)],
        ["Số đoạn", player.clips.length]
    ] : (jobs.settingsRows[tool] || [])
    readonly property int subtitles: controls.savedLayers.filter(row => row.kind === 0).length
    color: Theme.panel
    clip: true
    Loader {
        anchors.fill: parent
        active: pane.tool >= 4
        sourceComponent: LayerPanel { app: pane.controls; inspector: pane.propertiesMode }
    }
    ColumnLayout {
        visible: pane.tool < 4
        anchors.fill: parent
        anchors.margins: 12
        spacing: 10
        Label {
            text: pane.propertiesMode ? (pane.tool ? "Cấu hình hiện tại" : "Thông tin video") : pane.controls.names[pane.tool]
            font.bold: true
            font.pixelSize: 15
        }
        Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Theme.border }
        ScrollView {
            id: scroll
            ScrollBar.vertical.policy: contentHeight > height ? ScrollBar.AlwaysOn : ScrollBar.AsNeeded
            Connections {
                target: pane
                function onToolChanged() { pane.expanded = false; scroll.contentItem.contentY = 0 }
            }
            Layout.fillWidth: true
            Layout.fillHeight: true
            contentWidth: availableWidth
            clip: true
            Column {
                width: parent.width
                spacing: 4
                Repeater {
                    model: pane.propertiesMode ? [] : pane.actions
                    delegate: AbstractButton {
                        id: action
                        required property string modelData
                        objectName: "action_" + modelData
                        width: parent.width - 10
                        height: 38
                        enabled: !!pane.controls.project && !pane.jobs.running
                        text: modelData === "profiles" ? "Bối cảnh và nhân vật" : pane.jobs.names[pane.jobs.tasks.indexOf(modelData)]
                        onClicked: modelData === "profiles" ? pane.controls.openContext() : pane.jobs.showTask(modelData)
                        background: Rectangle {
                            radius: 6
                            color: action.down || action.visualFocus ? Theme.accentSoft : action.hovered ? Theme.border : Theme.panelRaised
                        }
                        contentItem: RowLayout {
                            Shape {
                                Layout.leftMargin: 6
                                implicitWidth: 24; implicitHeight: 24; scale: 0.75
                                ShapePath {
                                    fillColor: "transparent"; strokeWidth: 1.8
                                    strokeColor: ["#8fbaff","#5ddbc2","#bba2ff","#ffb97a"][pane.tool] || Theme.accent
                                    PathSvg { path: pane.mark(action.modelData) }
                                }
                            }
                            Label { Layout.fillWidth: true; text: action.text; elide: Text.ElideRight }
                            Label { Layout.rightMargin: 9; text: "›"; font.pixelSize: 18; color: Theme.muted }
                        }
                    }
                }
                Button {
                    objectName: "toolAdvanced"
                    visible: !pane.propertiesMode && !!pane.group?.advanced
                    width: parent.width - 10
                    flat: true
                    text: pane.expanded ? "▴  Thu gọn" : "▾  Nâng cao"
                    onClicked: pane.expanded = !pane.expanded
                }
                Repeater {
                    model: pane.propertiesMode ? pane.details : []
                    delegate: Column {
                        required property var modelData
                        width: parent.width - 12
                        spacing: 3
                        Label { text: modelData[0]; color: Theme.muted; font.pixelSize: 12 }
                        Label {
                            width: parent.width
                            text: String(modelData[1])
                            textFormat: Text.PlainText
                            elide: Text.ElideMiddle
                            bottomPadding: 8
                            ToolTip.visible: truncated && hover.hovered
                            ToolTip.text: text
                            HoverHandler { id: hover }
                        }
                    }
                }
            }
        }
        TranslationStyle {
            visible: pane.propertiesMode && pane.tool === 2
            jobs: pane.jobs
            compact: true
        }
        Label {
            visible: pane.propertiesMode
            color: Theme.muted
            text: pane.subtitles + " phụ đề   ·   " + Object.keys(pane.controls.workspace.profiles || {}).length + " nhân vật"
        }
        Button {
            Layout.fillWidth: true
            visible: !pane.propertiesMode || pane.tool > 0
            enabled: !!pane.controls.project && !pane.jobs.running
            text: pane.propertiesMode ? "Chỉnh cấu hình" : "Xử lý và hàng đợi"
            onClicked: pane.jobs.showTask(pane.propertiesMode ? pane.actions[0] : "export")
        }
    }
}
