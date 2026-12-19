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

    readonly property var coreActions: {
        if (!group) return []
        const items = group.items.slice()
        if (tool === 2) items.splice(1, 0, "profiles")
        return items
    }
    readonly property var advancedActions: group?.advanced || []

    readonly property var toolHints: [
        "Nhập phụ đề và xử lý tệp media nguồn",
        "Trích xuất chữ trên hình (OCR) hoặc lời thoại (STT)",
        "Dịch phụ đề theo ngữ cảnh và xưng hô nhân vật",
        "Tạo giọng lồng tiếng AI và đồng bộ thời gian"
    ]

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
        if (["speakers","profiles","clone","identity"].includes(key)) return marks.profiles
        if (["stt","voice","mux","audio"].includes(key)) return marks.audio
        if (["ocr","region","hybrid"].includes(key)) return marks.region
        if (["translate","shorten","recap","hooks"].includes(key)) return marks.edit
        if (["join","split","preview"].includes(key)) return marks.play
        return marks[key] || marks.text
    }

    readonly property var videoDetails: [
        ["Tệp nguồn", controls.project?.video || "—"],
        ["Độ phân giải", controls.project?.resolution || "—"],
        ["Thời lượng gốc", player.clock(player.sourceLength)],
        ["Sau khi dựng", player.clock(player.duration)],
        ["Số đoạn cắt", String(player.clips.length)]
    ]
    readonly property int subtitles: controls.savedLayers.filter(row => row.kind === 0).length
    readonly property int characterCount: Object.keys(controls.workspace.profiles || {}).length

    color: Theme.panel
    clip: true

    component ActionRow: AbstractButton {
        id: action
        required property string actionKey
        objectName: "action_" + actionKey
        width: parent.width
        height: 40
        hoverEnabled: true
        enabled: !!pane.controls.project && !pane.jobs.running
        opacity: enabled ? 1.0 : 0.45
        text: actionKey === "profiles" ? "Bối cảnh và nhân vật" : pane.jobs.names[pane.jobs.tasks.indexOf(actionKey)]
        onClicked: actionKey === "profiles" ? pane.controls.openContext() : pane.jobs.showTask(actionKey)
        background: Rectangle {
            radius: 8
            color: action.down || action.visualFocus ? Theme.accentSoft : action.hovered ? Theme.panelHover : Theme.panelRaised
            border.width: 1
            border.color: action.hovered ? Theme.borderStrong : Theme.borderSubtle
        }
        contentItem: RowLayout {
            spacing: 8
            Rectangle {
                Layout.leftMargin: 6
                implicitWidth: 26
                implicitHeight: 26
                radius: 6
                color: Theme.surface
                Shape {
                    anchors.centerIn: parent
                    width: 24; height: 24; scale: 0.68
                    ShapePath {
                        fillColor: "transparent"
                        strokeWidth: 1.9
                        capStyle: ShapePath.RoundCap
                        joinStyle: ShapePath.RoundJoin
                        strokeColor: ["#7eb2ff","#56d9be","#b79eff","#f5b26b"][pane.tool] || Theme.accent
                        PathSvg { path: pane.mark(action.actionKey) }
                    }
                }
            }
            Label {
                Layout.fillWidth: true
                text: action.text
                color: Theme.text
                elide: Text.ElideRight
            }
            Label {
                Layout.rightMargin: 8
                text: "›"
                font.pixelSize: 17
                color: action.hovered ? "#9ec3ff" : Theme.muted
            }
        }
    }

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

        ColumnLayout {
            Layout.fillWidth: true
            spacing: 2
            Label {
                text: pane.propertiesMode
                    ? ["Thông tin & Khung hình", "Cấu hình nhận dạng", "Cấu hình dịch thuật", "Cấu hình giọng đọc"][pane.tool]
                    : pane.controls.names[pane.tool]
                font.bold: true
                font.pixelSize: 15
                color: Theme.text
            }
            Label {
                visible: !pane.propertiesMode
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                text: pane.toolHints[pane.tool] || ""
                font.pixelSize: 12
                color: Theme.muted
            }
        }

        Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Theme.borderSubtle }

        // LEFT PANE: Tool Actions List
        ScrollView {
            id: leftScroll
            visible: !pane.propertiesMode
            Layout.fillWidth: true
            Layout.fillHeight: true
            contentWidth: availableWidth
            clip: true
            ScrollBar.vertical.policy: contentHeight > height ? ScrollBar.AlwaysOn : ScrollBar.AsNeeded

            Connections {
                target: pane
                function onToolChanged() {
                    pane.expanded = false
                    leftScroll.contentItem.contentY = 0
                    rightScroll.contentItem.contentY = 0
                }
            }

            Column {
                width: parent.width - (leftScroll.ScrollBar.vertical.visible ? 10 : 0)
                spacing: 6

                Repeater {
                    model: pane.coreActions
                    delegate: ActionRow {
                        required property string modelData
                        actionKey: modelData
                    }
                }

                StudioButton {
                    objectName: "toolAdvanced"
                    visible: pane.advancedActions.length > 0
                    width: parent.width
                    flat: true
                    text: pane.expanded
                        ? "▴  Thu gọn"
                        : (pane.tool === 2 ? "▾  Công cụ nội dung AI (" + pane.advancedActions.length + ")" : "▾  Công cụ mở rộng (" + pane.advancedActions.length + ")")
                    onClicked: pane.expanded = !pane.expanded
                }

                Repeater {
                    model: pane.expanded ? pane.advancedActions : []
                    delegate: ActionRow {
                        required property string modelData
                        actionKey: modelData
                    }
                }
            }
        }

        StudioButton {
            visible: !pane.propertiesMode
            Layout.fillWidth: true
            enabled: !!pane.controls.project && !pane.jobs.running
            text: pane.tool === 0 ? "Xuất tệp & Phụ đề…" : "Mở bảng xử lý & Hàng đợi…"
            onClicked: pane.jobs.showTask(pane.tool === 0 ? "export" : pane.coreActions[0])
        }

        // RIGHT PANE: Inline Live Configuration & Project Summary
        ScrollView {
            id: rightScroll
            visible: pane.propertiesMode
            Layout.fillWidth: true
            Layout.fillHeight: true
            contentWidth: availableWidth
            clip: true
            ScrollBar.vertical.policy: ScrollBar.AsNeeded

            ColumnLayout {
                width: parent.width - (rightScroll.ScrollBar.vertical.visible ? 10 : 0)
                spacing: 10
                enabled: !!pane.controls.project && !pane.jobs.running

                // Tab 0: Media Info & Quick Frame Options
                SectionCard {
                    visible: pane.tool === 0
                    title: "Thông số tệp nguồn"
                    innerSpacing: 6
                    Repeater {
                        model: pane.videoDetails
                        delegate: ColumnLayout {
                            required property var modelData
                            Layout.fillWidth: true
                            spacing: 1
                            Label { text: modelData[0]; color: Theme.muted; font.pixelSize: 12 }
                            Label {
                                Layout.fillWidth: true
                                text: String(modelData[1])
                                textFormat: Text.PlainText
                                color: Theme.text
                                elide: Text.ElideMiddle
                                ToolTip.visible: truncated && infoHover.hovered
                                ToolTip.text: text
                                HoverHandler { id: infoHover }
                            }
                        }
                    }
                }

                SectionCard {
                    visible: pane.tool === 0
                    title: "Khung hình & Thư mục lưu"
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 12
                        StudioCheckBox {
                            text: "Lật ngang"
                            enabled: !pane.controls.lockedTrack(0)
                            checked: !!pane.controls.workspace.mirror
                            onClicked: pane.controls.flip("mirror")
                        }
                        StudioCheckBox {
                            text: "Lật dọc"
                            enabled: !pane.controls.lockedTrack(0)
                            checked: !!pane.controls.workspace.flipVertical
                            onClicked: pane.controls.flip("flipVertical")
                        }
                    }
                    Label { text: "Thư mục xuất mặc định"; color: Theme.muted; font.pixelSize: 12 }
                    ExportFolder { jobs: pane.jobs }
                }

                // Tab 1: Inline Recognition Config (OCR & STT)
                SectionCard {
                    visible: pane.tool === 1
                    title: "Ngôn ngữ & Quét chữ (OCR)"
                    Label { text: "Ngôn ngữ trong video"; color: Theme.muted; font.pixelSize: 12 }
                    StudioComboBox {
                        Layout.fillWidth: true
                        model: pane.jobs.languages
                        currentIndex: pane.jobs.sourceIndex
                        onActivated: index => pane.jobs.sourceIndex = index
                    }
                    Label { text: "Vùng quét phụ đề"; color: Theme.muted; font.pixelSize: 12 }
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 6
                        StudioComboBox {
                            Layout.fillWidth: true
                            model: pane.jobs.regions
                            currentIndex: pane.jobs.regionIndex
                            onActivated: index => {
                                pane.jobs.selectRegion(index)
                                currentIndex = Qt.binding(() => pane.jobs.regionIndex)
                            }
                        }
                        StudioButton {
                            text: pane.jobs.regionIndex === 3 ? "Sửa vùng" : "Khoanh"
                            onClicked: pane.jobs.selectRegion(3)
                        }
                    }
                    Label { text: "Độ chi tiết OCR"; color: Theme.muted; font.pixelSize: 12 }
                    StudioComboBox {
                        Layout.fillWidth: true
                        model: pane.jobs.qualityNames
                        currentIndex: pane.jobs.qualityIndex
                        onActivated: index => pane.jobs.qualityIndex = index
                    }
                    StudioCheckBox {
                        text: "Lọc logo kênh cố định và di động"
                        checked: pane.jobs.filterLogo
                        onToggled: pane.jobs.filterLogo = checked
                    }
                }

                SectionCard {
                    visible: pane.tool === 1
                    title: "Nhận dạng giọng nói (STT)"
                    Label { text: "Mô hình nhận dạng"; color: Theme.muted; font.pixelSize: 12 }
                    StudioComboBox {
                        Layout.fillWidth: true
                        model: pane.jobs.recognizerNames
                        currentIndex: pane.jobs.recognizerIndex
                        onActivated: index => pane.jobs.recognizerIndex = index
                    }
                }

                // Tab 2: Inline Translation Config
                SectionCard {
                    visible: pane.tool === 2
                    title: "Ngôn ngữ & Dịch vụ AI"
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 6
                        StudioComboBox {
                            Layout.fillWidth: true
                            model: pane.jobs.languages
                            currentIndex: pane.jobs.sourceIndex
                            onActivated: index => pane.jobs.sourceIndex = index
                        }
                        Label { text: "→"; color: Theme.muted }
                        StudioComboBox {
                            Layout.fillWidth: true
                            model: pane.jobs.languages.slice(1)
                            currentIndex: pane.jobs.targetIndex
                            onActivated: index => pane.jobs.targetIndex = index
                        }
                    }
                    Label { text: "Dịch vụ dịch"; color: Theme.muted; font.pixelSize: 12 }
                    StudioComboBox {
                        Layout.fillWidth: true
                        model: pane.jobs.providerLabels
                        currentIndex: pane.jobs.selectedProvider
                        onActivated: index => pane.jobs.switchProvider(index)
                    }
                    StudioButton {
                        visible: pane.jobs.testable
                        Layout.fillWidth: true
                        flat: pane.jobs.keyReady
                        text: pane.jobs.keyReady ? ("Model: " + pane.jobs.chosenModel + " · Đổi key…") : "Nhập API key & chọn model…"
                        onClicked: pane.jobs.showTask("translate")
                    }
                }

                SectionCard {
                    visible: pane.tool === 2
                    title: "Văn phong & Nhân vật"
                    TranslationStyle {
                        jobs: pane.jobs
                        compact: true
                    }
                    StudioButton {
                        Layout.fillWidth: true
                        text: "Hồ sơ nhân vật & Xưng hô (" + pane.characterCount + ")"
                        onClicked: pane.controls.openContext()
                    }
                }

                // Tab 3: Inline Voice / TTS Config
                SectionCard {
                    visible: pane.tool === 3
                    title: "Giọng đọc & Đồng bộ"
                    Label { text: "Ngôn ngữ đọc"; color: Theme.muted; font.pixelSize: 12 }
                    StudioComboBox {
                        Layout.fillWidth: true
                        model: pane.jobs.languages.slice(1)
                        currentIndex: pane.jobs.targetIndex
                        onActivated: index => pane.jobs.targetIndex = index
                    }
                    Label { text: "Giọng mặc định"; color: Theme.muted; font.pixelSize: 12 }
                    StudioComboBox {
                        Layout.fillWidth: true
                        model: pane.controls.voiceLabels
                        currentIndex: pane.jobs.voiceIndex
                        displayText: count ? currentText : "Chưa có giọng"
                        onActivated: index => pane.jobs.voiceIndex = index
                    }
                    Label { text: "Căn khớp thời lượng"; color: Theme.muted; font.pixelSize: 12 }
                    StudioComboBox {
                        Layout.fillWidth: true
                        model: pane.jobs.syncModes
                        currentIndex: pane.jobs.syncIndex
                        onActivated: index => pane.jobs.syncIndex = index
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        Label { text: "Tốc độ đọc"; Layout.fillWidth: true; color: Theme.muted; font.pixelSize: 12 }
                        StudioSpinBox {
                            from: 70; to: 180; stepSize: 5
                            value: pane.jobs.speedPercent
                            textFromValue: v => v + "%"
                            valueFromText: t => parseInt(t) || 100
                            onValueModified: pane.jobs.speedPercent = value
                        }
                    }
                }

                SectionCard {
                    visible: pane.tool === 3
                    title: "Trộn âm khi xem trước"
                    RowLayout {
                        Layout.fillWidth: true
                        Label { text: "Âm gốc"; color: Theme.muted; font.pixelSize: 12 }
                        StudioSlider {
                            Layout.fillWidth: true
                            from: 0; to: 1; stepSize: 0.05
                            value: pane.controls.pipeline.sourceVolume
                            onMoved: pane.controls.pipeline.sourceVolume = value
                        }
                        Label {
                            Layout.preferredWidth: 36
                            horizontalAlignment: Text.AlignRight
                            text: Math.round(pane.controls.pipeline.sourceVolume * 100) + "%"
                            color: Theme.textSecondary
                            font.pixelSize: 12
                        }
                    }
                }
            }
        }

        Rectangle {
            visible: pane.propertiesMode
            Layout.fillWidth: true
            implicitHeight: 1
            color: Theme.borderSubtle
        }

        Label {
            visible: pane.propertiesMode
            color: Theme.muted
            font.pixelSize: 12
            text: pane.subtitles + " phụ đề   ·   " + pane.characterCount + " nhân vật"
        }

        StudioButton {
            Layout.fillWidth: true
            visible: pane.propertiesMode && pane.tool > 0
            highlighted: true
            enabled: !!pane.controls.project && !pane.jobs.running
            text: ["", "Mở bảng Nhận dạng…", "Mở bảng Dịch phụ đề…", "Mở bảng Tạo giọng đọc…"][pane.tool] || "Chỉnh cấu hình"
            onClicked: pane.jobs.showTask(pane.coreActions[0])
        }
    }
}
