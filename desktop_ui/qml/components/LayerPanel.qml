import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs as Files
import CapCap

ScrollView {
    id: panel
    required property var app
    required property bool inspector
    readonly property var row: app.currentLayer
    readonly property bool subtitle: app.tool === 4
    readonly property bool hasText: subtitle || row?.kind === 4
    readonly property bool groupText: subtitle && app.trackSelection.layerTrack && app.trackSelection.selectedTrack !== 2
    readonly property var sample: groupText ? app.trackSelection.trackLayers.find(r=>!r.locked) : row

    function style(values) {
        if (groupText) {
            app.commitLayers(app.savedLayers.map(r=>app.trackSelection.inTrack(r) && !r.locked ? Object.assign({},r,values) : r))
        } else if (matches) {
            app.layers.set(app.chosen,values)
            app.persist()
        }
    }

    readonly property bool groupFX: app.allEffects && !subtitle
    readonly property bool covering: groupFX ? app.coverEffects.length > 0 && app.coverEffects.every(r => r.coverSubtitles) : !!row?.coverSubtitles
    property bool replaceLogo: false
    readonly property bool matches: !!row && ((row.kind === 0) === subtitle)

    contentWidth: availableWidth
    clip: true
    padding: 12

    Files.FileDialog {
        id: picker
        title: "Chọn logo"
        nameFilters: ["Ảnh (*.png *.jpg *.jpeg *.webp)"]
        onAccepted: panel.replaceLogo ? panel.app.change("asset",selectedFile.toString()) : panel.app.addLayer(3,selectedFile.toString())
    }

    ColumnLayout {
        width: panel.availableWidth
        spacing: 10

        Label {
            font.bold: true
            font.pixelSize: 15
            color: Theme.text
            text: panel.inspector && panel.groupFX
                ? "Hiệu ứng cả dòng (" + panel.app.trackSelection.selectionCount + ")"
                : panel.inspector && panel.groupText
                    ? "Phụ đề cả dòng (" + panel.app.trackSelection.selectionCount + ")"
                    : panel.inspector
                        ? (panel.matches ? "Thuộc tính · " + panel.app.kinds[panel.row.kind] : "Thuộc tính lớp")
                        : panel.app.names[panel.app.tool]
        }
        Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Theme.borderSubtle }

        // ============================================================
        // LEFT PANE: Add Layers, Import/Export SRT, Bulk Edit, Cue List
        // ============================================================
        ColumnLayout {
            visible: !panel.inspector
            spacing: 8
            Layout.fillWidth: true

            // Add Subtitle (Tab 4)
            StudioButton {
                visible: panel.subtitle
                Layout.fillWidth: true
                highlighted: true
                text: "＋  Thêm phụ đề tại đầu phát"
                enabled: panel.app.playerView.duration > 0
                onClicked: {
                    panel.app.playerView.pause()
                    panel.app.addLayer(0, "")
                }
            }

            // Add Effects 2x2 Grid (Tab 5)
            GridLayout {
                visible: !panel.subtitle
                Layout.fillWidth: true
                columns: 2
                columnSpacing: 6
                rowSpacing: 6
                Repeater {
                    model: [1, 2, 3, 4]
                    delegate: StudioButton {
                        required property int modelData
                        Layout.fillWidth: true
                        text: "＋ " + panel.app.kinds[modelData]
                        enabled: panel.app.playerView.duration > 0
                        onClicked: {
                            panel.app.playerView.pause()
                            panel.replaceLogo = false
                            if (modelData === 3) picker.open()
                            else panel.app.addLayer(modelData, "")
                        }
                    }
                }
            }

            // Subtitle Import / Export SRT pair
            RowLayout {
                visible: panel.subtitle
                Layout.fillWidth: true
                spacing: 6
                uniformCellSizes: true
                StudioButton {
                    Layout.fillWidth: true
                    text: "Nhập SRT"
                    onClicked: panel.app.jobs.showTask("import")
                }
                StudioButton {
                    Layout.fillWidth: true
                    text: "Xuất SRT"
                    onClicked: panel.app.jobs.showTask("srt")
                }
            }

            StudioButton {
                visible: !panel.subtitle
                Layout.fillWidth: true
                text: "Tự tìm vùng che phụ đề gốc…"
                onClicked: panel.app.jobs.showTask("region")
            }

            StudioButton {
                visible: panel.subtitle
                Layout.fillWidth: true
                text: "Bộ nhớ OCR và bản dịch…"
                onClicked: { panel.app.playerView.pause(); panel.app.memory.open() }
            }

            StudioField {
                id: search
                visible: panel.subtitle
                Layout.fillWidth: true
                placeholderText: "Tìm lời thoại…"
            }

            StudioButton {
                id: expand
                visible: panel.subtitle
                Layout.fillWidth: true
                checkable: true
                text: checked ? "▴  Thu gọn sửa hàng loạt" : "▾  Sửa hàng loạt"
            }

            SectionCard {
                visible: panel.subtitle && expand.checked
                title: "Thao tác hàng loạt"
                subtitle: search.text ? "Áp dụng cho các câu khớp từ khóa (trừ câu khóa)" : "Áp dụng cho toàn bộ dòng hiện tại (trừ câu khóa)"

                StudioField {
                    id: replacement
                    Layout.fillWidth: true
                    placeholderText: "Nội dung thay thế…"
                }
                StudioButton {
                    Layout.fillWidth: true
                    text: "Thay thế văn bản"
                    enabled: !!search.text
                    onClicked: panel.app.bulk("replace", search.text, replacement.text, 0)
                }

                RowLayout {
                    Layout.fillWidth: true
                    spacing: 6
                    StudioSpinBox {
                        id: offset
                        Layout.fillWidth: true
                        from: -600000
                        to: 600000
                        stepSize: 100
                    }
                    StudioButton {
                        text: "Dịch (ms)"
                        onClicked: panel.app.bulk("shift", search.text, "", offset.value)
                    }
                }

                StudioButton {
                    Layout.fillWidth: true
                    text: "Đồng bộ kiểu theo câu đang chọn"
                    enabled: panel.matches
                    onClicked: panel.app.bulk("style", search.text, "", 0)
                }
                StudioButton {
                    Layout.fillWidth: true
                    text: "Gán cùng nhân vật đang chọn"
                    enabled: panel.matches
                    onClicked: panel.app.bulk("speaker", search.text, "", 0)
                }
                StudioButton {
                    Layout.fillWidth: true
                    text: "Khôi phục về câu gốc"
                    onClicked: panel.app.bulk("restore", search.text, "", 0)
                }
            }

            Label {
                text: "Danh sách trên dòng thời gian"
                color: Theme.muted
                font.bold: true
                font.pixelSize: 12
                topPadding: 4
            }

            Repeater {
                model: panel.app.layers
                delegate: AbstractButton {
                    id: cueItem
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    implicitHeight: 36
                    hoverEnabled: true
                    visible: (kind === 0) === panel.subtitle && (!panel.subtitle || caption.toLowerCase().includes(search.text.toLowerCase()))
                    readonly property bool active: panel.app.chosen === index || (panel.groupFX && kind !== 0)
                    onClicked: panel.app.choose(index, true)
                    background: Rectangle {
                        radius: 7
                        color: cueItem.active ? Theme.accentSoft : cueItem.hovered ? Theme.panelHover : Theme.panelRaised
                        border.width: cueItem.active ? 1 : 0
                        border.color: Theme.accentBorder
                    }
                    contentItem: RowLayout {
                        spacing: 6
                        Label {
                            Layout.leftMargin: 8
                            text: panel.app.playerView.clock(begin)
                            font.family: "Consolas"
                            font.pixelSize: 11
                            color: cueItem.active ? "#9ec3ff" : Theme.muted
                        }
                        Label {
                            visible: !!model.roleSuggestion
                            text: "AI"
                            font.bold: true
                            font.pixelSize: 10
                            color: "#8dcaff"
                        }
                        Label {
                            Layout.fillWidth: true
                            Layout.rightMargin: 8
                            text: caption || panel.app.kinds[kind]
                            elide: Text.ElideRight
                            color: Theme.text
                            textFormat: Text.PlainText
                        }
                    }
                }
            }
        }

        // ============================================================
        // RIGHT PANE: Layer / Track Properties Inspector
        // ============================================================

        // Group FX Card
        SectionCard {
            visible: panel.inspector && panel.groupFX
            enabled: !panel.app.lockedTrack(2)
            title: "Chỉnh cả dòng Hiệu ứng"
            subtitle: panel.app.trackSelection.trackLayers.map(r => panel.app.kinds[r.kind] + (r.locked ? " (khóa)" : "")).join(" · ") || "Chưa có hiệu ứng"

            Label {
                visible: panel.app.blurEffects.length > 0
                text: "Độ mờ · " + Math.round(groupBlur.value) + "%"
                color: Theme.textSecondary
                font.pixelSize: 12
            }
            StudioSlider {
                id: groupBlur
                objectName: "groupBlur"
                Layout.fillWidth: true
                visible: panel.app.blurEffects.length > 0
                from: 0; to: 100; stepSize: 1
                value: panel.app.blurEffects[0]?.strength ?? 0
                onMoved: if (!pressed) panel.app.changeEffects({strength:value}, true)
                onPressedChanged: if (!pressed && panel.groupFX) panel.app.changeEffects({strength:value}, true)
            }
            StudioButton {
                objectName: "groupCover"
                Layout.fillWidth: true
                visible: panel.app.coverEffects.length > 0
                enabled: panel.covering || panel.app.subtitleWindows.length > 0
                text: panel.covering ? "Khôi phục thời gian gốc" : "Tự phủ theo phụ đề"
                highlighted: panel.covering
                onClicked: panel.app.setSubtitleCover(!panel.covering)
            }
            Label {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                color: Theme.muted
                font.pixelSize: 12
                text: "Áp dụng cho toàn bộ lớp hiệu ứng đang mở khóa."
            }
        }

        // Empty State when no layer/track selected
        SectionCard {
            visible: panel.inspector && !panel.matches && !panel.groupFX && !panel.groupText
            title: "Chưa chọn đối tượng"
            Label {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                color: Theme.muted
                font.pixelSize: 12
                text: "Nhấp vào một khối trên dòng thời gian để chỉnh chi tiết, hoặc nhấp vào nhãn dòng (S1, FX) để chỉnh kiểu cho cả dòng."
            }
        }

        // Single Layer Visibility & Behavior Card
        SectionCard {
            visible: panel.inspector && panel.matches
            enabled: !panel.row || !panel.app.lockedTrack(panel.app.trackOf(panel.row))
            title: "Trạng thái lớp"

            RowLayout {
                Layout.fillWidth: true
                spacing: 14
                StudioCheckBox {
                    text: "Hiển thị"
                    checked: panel.row?.shown ?? false
                    onClicked: panel.app.change("shown", checked)
                }
                StudioCheckBox {
                    text: "Khóa vị trí"
                    checked: panel.row?.locked ?? false
                    onClicked: panel.app.change("locked", checked)
                }
            }

            StudioCheckBox {
                visible: panel.row?.kind === 1
                text: "Khảm điểm ảnh (Pixelate)"
                checked: panel.row?.pixelate ?? false
                onClicked: panel.app.change("pixelate", checked)
            }

            StudioButton {
                objectName: "subtitleCover"
                visible: panel.row?.kind === 1 || panel.row?.kind === 2
                Layout.fillWidth: true
                highlighted: panel.covering
                enabled: !panel.row?.locked && (panel.covering || panel.app.subtitleWindows.length > 0)
                text: panel.covering ? "Khôi phục thời gian gốc" : "Tự phủ theo khoảng phụ đề"
                onClicked: panel.app.setSubtitleCover(!panel.covering)
            }

            Label {
                visible: panel.row?.kind === 1 || panel.row?.kind === 2
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                font.pixelSize: 12
                color: panel.covering ? Theme.success : Theme.muted
                text: panel.row?.locked ? "Mở khóa lớp để thay đổi." :
                    !panel.app.subtitleWindows.length ? "Chưa có phụ đề hiển thị." :
                    panel.covering ? "Đang phủ " + panel.app.subtitleWindows.length + " khoảng phụ đề." :
                    "Tự bật che mờ đúng lúc phụ đề xuất hiện."
            }

            StudioCheckBox {
                visible: panel.row?.kind === 1 && !panel.covering
                enabled: !panel.row?.locked
                text: "Bám theo chữ di chuyển trong đoạn"
                checked: panel.row?.follow ?? false
                onClicked: panel.app.change("follow", checked)
            }

            StudioButton {
                visible: panel.row?.kind === 3
                Layout.fillWidth: true
                text: "Thay ảnh logo…"
                onClicked: { panel.replaceLogo = true; picker.open() }
            }
        }

        // Dialogue Speaker / Listener Card
        SectionCard {
            id: roles
            visible: panel.inspector && panel.matches && panel.subtitle
            enabled: !panel.row?.locked && (!panel.row || !panel.app.lockedTrack(panel.app.trackOf(panel.row)))
            title: "Hội thoại & Vai diễn"

            readonly property var profiles: panel.app.workspace.profiles || {}
            readonly property var ids: Object.keys(profiles)
            readonly property var listeners: ids.filter(id => id !== panel.row?.speaker)
            readonly property var rule: profiles[panel.row?.speaker]?.relations?.[panel.row?.listener] || {}
            readonly property var suggestion: {
                try { return panel.row?.roleSuggestion ? JSON.parse(panel.row.roleSuggestion) : null }
                catch (e) { return null }
            }
            function name(id) { return profiles[id]?.name || id }

            StudioButton {
                Layout.fillWidth: true
                flat: true
                implicitHeight: 28
                text: "Quản lý hồ sơ nhân vật (" + roles.ids.length + ") ›"
                onClicked: panel.app.openContext()
            }

            Rectangle {
                visible: !!roles.suggestion
                Layout.fillWidth: true
                implicitHeight: sugCol.implicitHeight + 16
                radius: 7
                color: Theme.accentSoft
                border.color: Theme.accentBorder
                ColumnLayout {
                    id: sugCol
                    anchors.fill: parent
                    anchors.margins: 8
                    spacing: 6
                    Label {
                        Layout.fillWidth: true
                        wrapMode: Text.Wrap
                        textFormat: Text.PlainText
                        font.pixelSize: 12
                        color: "#b4d4ff"
                        text: roles.suggestion ? "AI gợi ý: " + roles.name(roles.suggestion.speaker) + " → " +
                              roles.name(roles.suggestion.listener) + (roles.suggestion.relationship ? " (" + roles.suggestion.relationship + ")" : "") : ""
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 6
                        StudioButton {
                            objectName: "confirmDialogue"
                            Layout.fillWidth: true
                            implicitHeight: 28
                            highlighted: true
                            text: "Xác nhận"
                            onClicked: panel.app.setDialogue(Object.assign({}, roles.suggestion, {dialogueConfirmed:true,roleSuggestion:""}))
                        }
                        StudioButton {
                            Layout.fillWidth: true
                            implicitHeight: 28
                            text: "Bỏ qua"
                            onClicked: panel.app.setDialogue({roleSuggestion:""})
                        }
                    }
                }
            }

            StudioComboBox {
                Layout.fillWidth: true
                Accessible.name: "Người nói"
                model: ["Chưa gán"].concat(roles.ids.map(k=>roles.name(k)))
                displayText: "Người nói · " + currentText
                currentIndex: roles.ids.indexOf(panel.row?.speaker || "") + 1
                onActivated: panel.app.setDialogue(panel.app.speakerFields(panel.row, roles.ids[currentIndex-1] || ""))
            }

            StudioComboBox {
                objectName: "listenerBox"
                Layout.fillWidth: true
                enabled: !!panel.row?.speaker
                Accessible.name: "Người nghe"
                model: ["Chưa rõ"].concat(roles.listeners.map(k=>roles.name(k)))
                displayText: "Người nghe · " + currentText
                currentIndex: roles.listeners.indexOf(panel.row?.listener || "") + 1
                onActivated: panel.app.setDialogue({listener:roles.listeners[currentIndex-1] || "",relationship:"",
                    roleSuggestion:"",dialogueConfirmed:true})
            }

            StudioField {
                visible: !!panel.row?.listener
                Layout.fillWidth: true
                Accessible.name: "Quan hệ của người nói với người nghe"
                placeholderText: roles.rule.relationship || "Quan hệ với người nghe"
                text: panel.row?.relationship || ""
                maximumLength: 100
                onTextEdited: panel.app.setDialogue({relationship:text,dialogueConfirmed:true,roleSuggestion:""})
            }

            Label {
                visible: !!panel.row?.listener
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                font.pixelSize: 12
                color: Theme.muted
                text: "Xưng: " + (roles.rule.self || "—") + "   ·   Gọi: " + (roles.rule.address || "—")
            }
        }

        // Caption Text Editing Card
        SectionCard {
            visible: panel.inspector && panel.matches && panel.hasText
            enabled: !panel.row || !panel.app.lockedTrack(panel.app.trackOf(panel.row))
            title: panel.subtitle ? "Nội dung phụ đề" : "Nội dung văn bản"

            StudioTextArea {
                id: captionField
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                Layout.preferredHeight: 72
                readOnly: panel.subtitle && (!!panel.app.workspace.voicePath || !!panel.row?.locked)
                placeholderText: "Nội dung phụ đề"
                text: panel.row?.caption ?? ""
                onTextChanged: if (!readOnly && activeFocus && panel.matches && panel.hasText && text !== panel.row.caption)
                    panel.app.change("caption", text)
            }

            StudioButton {
                visible: panel.subtitle && !!panel.app.workspace.voicePath
                enabled: !panel.row?.locked
                highlighted: true
                Layout.fillWidth: true
                text: "Sửa câu và tự lồng lại…"
                onClicked: panel.app.trackSelection.editCaption(panel.app.chosen)
            }

            Label {
                visible: panel.subtitle && !!panel.row?.original
                text: "Gốc: " + (panel.row?.original || "")
                color: Theme.muted
                font.pixelSize: 12
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                textFormat: Text.PlainText
            }

            RowLayout {
                visible: panel.subtitle
                Layout.fillWidth: true
                spacing: 6
                StudioButton {
                    Layout.fillWidth: true
                    text: "Tách tại con trỏ"
                    ToolTip.visible: hovered
                    ToolTip.text: "Đặt đầu phát giữa câu và đặt con trỏ chữ tại vị trí cần tách"
                    enabled: !panel.row?.locked && captionField.cursorPosition > 0 && captionField.cursorPosition < captionField.length &&
                        panel.app.playerView.position > panel.row?.begin && panel.app.playerView.position < panel.row?.finish
                    onClicked: panel.app.editDialogue(true, captionField.cursorPosition)
                }
                StudioButton {
                    Layout.fillWidth: true
                    text: "Gộp câu kế"
                    onClicked: panel.app.editDialogue(false, 0)
                }
            }

            StudioButton {
                visible: panel.subtitle && !!panel.row?.original
                Layout.fillWidth: true
                text: "Khôi phục văn bản gốc"
                onClicked: panel.app.change("caption", panel.row.original)
            }
        }

        // Visual Style Card (Typography / Opacity / Color)
        SectionCard {
            visible: panel.inspector && (panel.matches || panel.groupText)
            enabled: !!panel.sample && !panel.app.lockedTrack(panel.app.trackOf(panel.sample))
            title: panel.groupText ? ("Kiểu chữ cả dòng (" + panel.app.trackSelection.selectionCount + " câu)") : "Kiểu dáng & Màu sắc"

            StudioComboBox {
                Layout.fillWidth: true
                visible: panel.hasText
                model: ["Mẫu kiểu chữ nhanh…","Trắng viền đen","Vàng nổi bật","Trắng nền tối","Xanh nhẹ"]
                onActivated: i => {
                    if (i) panel.style({tint:["","#ffffff","#ffd34d","#ffffff","#85cbff"][i],bold:i!==4,outline:i!==3,backdrop:i===3})
                    currentIndex = 0
                }
            }

            RowLayout {
                visible: panel.hasText
                Layout.fillWidth: true
                spacing: 10
                Repeater {
                    model: ["bold","outline","backdrop"]
                    StudioCheckBox {
                        text: ["Đậm","Viền","Nền"][index]
                        checked: panel.sample?.[modelData] ?? (index !== 2)
                        onClicked: panel.style({[modelData]:checked})
                    }
                }
            }

            Label {
                text: panel.hasText ? ("Cỡ chữ · " + Math.round(fontSize.value) + "%") : (panel.sample?.kind === 1 ? ("Độ mờ · " + Math.round(fontSize.value) + "%") : ("Độ đậm · " + Math.round(fontSize.value) + "%"))
                color: Theme.textSecondary
                font.pixelSize: 12
            }
            StudioSlider {
                id: fontSize
                objectName: "captionSize"
                Layout.fillWidth: true
                from: panel.hasText ? 1 : 0
                to: panel.hasText ? 15 : 100
                stepSize: 1
                value: panel.hasText ? (panel.sample?.size ?? 5) : (panel.sample?.strength ?? 100)
                onMoved: if (!pressed) panel.style(panel.hasText ? {size:value} : {strength:value})
                onPressedChanged: if (!pressed && panel.sample) panel.style(panel.hasText ? {size:value} : {strength:value})
            }

            RowLayout {
                visible: panel.hasText || panel.sample?.kind === 2
                Layout.fillWidth: true
                spacing: 6
                Repeater {
                    model: ["#ffffff","#000000","#ffd34d","#85cbff","#ef6868"]
                    Rectangle {
                        width: 26; height: 26; radius: 6; color: modelData
                        border.width: panel.sample?.tint === modelData ? 2 : 1
                        border.color: panel.sample?.tint === modelData ? Theme.accent : Theme.borderStrong
                        TapHandler { onTapped: panel.style({tint:modelData}) }
                    }
                }
                Item { Layout.fillWidth: true }
                StudioButton {
                    visible: panel.hasText
                    implicitHeight: 28
                    text: "Màu khác…"
                    onClicked: customColor.open()
                }
            }
            Files.ColorDialog {
                id: customColor
                title: "Chọn màu chữ"
                onAccepted: panel.style({tint:selectedColor.toString().slice(0,7)})
            }
        }

        // Timing Card
        SectionCard {
            visible: panel.inspector && panel.matches && !panel.covering
            enabled: !panel.row || !panel.app.lockedTrack(panel.app.trackOf(panel.row))
            title: "Thời gian xuất hiện"

            Repeater {
                model: ["begin","finish"]
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 4
                    Label {
                        text: index ? "Kết thúc (giây)" : "Bắt đầu (giây)"
                        color: Theme.muted
                        font.pixelSize: 12
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 6
                        StudioSpinBox {
                            Layout.fillWidth: true
                            from: index ? (panel.row?.begin ?? 0) + 1 : 0
                            to: index ? panel.app.playerView.duration : (panel.row?.finish ?? 1) - 1
                            value: panel.row ? panel.row[modelData] : 0
                            stepSize: 100
                            validator: DoubleValidator { decimals: 3; bottom: 0; locale: "C" }
                            textFromValue: v => (v/1000).toFixed(3)
                            valueFromText: t => Math.round(Number(t)*1000)
                            onValueModified: panel.app.change(modelData, value)
                        }
                        StudioButton {
                            text: "Lấy mốc"
                            ToolTip.visible: hovered
                            ToolTip.text: "Đặt theo vị trí đầu phát hiện tại"
                            enabled: !!panel.row && (index ? panel.app.playerView.position > panel.row.begin : panel.app.playerView.position < panel.row.finish)
                            onClicked: panel.app.change(modelData, panel.app.playerView.position)
                        }
                    }
                }
            }

            StudioButton {
                Layout.fillWidth: true
                text: "Khôi phục thời gian gốc"
                onClicked: {
                    panel.app.layers.set(panel.app.chosen, {begin:panel.row.originalBegin, finish:panel.row.originalEnd})
                    panel.app.persist()
                }
            }
        }

        // Danger Delete Action (cleanly separated at bottom)
        StudioButton {
            visible: panel.inspector && panel.matches
            enabled: !panel.row || (!panel.row.locked && !panel.app.lockedTrack(panel.app.trackOf(panel.row)))
            Layout.fillWidth: true
            danger: true
            text: "Xóa lớp đang chọn"
            onClicked: {
                const i = panel.app.chosen
                panel.app.chosen = -1
                panel.app.layers.remove(i)
                panel.app.persist()
            }
        }
    }
}
