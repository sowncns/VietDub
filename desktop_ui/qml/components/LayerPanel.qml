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
    readonly property bool hasText: subtitle || row?.kind===4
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
    component PanelButton: Button {
        id: action
        Layout.fillWidth: true
        implicitHeight: 36
        hoverEnabled: true
        opacity: enabled ? 1 : 0.55
        background: Rectangle {
            radius: 6
            color: action.down || action.checked || action.highlighted ? Theme.accentSoft
                 : action.hovered ? Theme.border : Theme.panelRaised
            border.width: action.visualFocus || action.checked || action.highlighted ? 1 : 0
            border.color: Theme.accent
        }
    }
    component PanelInputBackground: Rectangle {
        radius: 6
        color: Theme.window
        border.color: parent.activeFocus ? Theme.accent : Theme.border
    }
    component PanelField: TextField {
        Layout.fillWidth: true
        implicitHeight: 36
        background: PanelInputBackground {}
    }
    component StepIndicator: Rectangle {
        required property bool pressed
        required property string symbol
        implicitWidth: 36
        height: parent.height
        radius: 6
        color: pressed ? Theme.accentSoft : Theme.panelRaised
        Label { anchors.centerIn: parent; text: parent.symbol; font.pixelSize: 18 }
    }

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
            text: panel.inspector && panel.groupFX ? "Hiệu ứng đã chọn (" + panel.app.trackSelection.selectionCount + ")" : panel.inspector ? (panel.matches ? panel.app.kinds[panel.row.kind] : "Thuộc tính") : panel.app.names[panel.app.tool]
        }
        Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Theme.border }
        ColumnLayout {
            visible: !panel.inspector
            spacing: 6
            Layout.fillWidth: true
            Repeater {
                model: panel.subtitle ? [0] : [1,2,3,4]
                PanelButton {
                    text: "+  " + panel.app.kinds[modelData]
                    enabled: panel.app.playerView.duration > 0
                    onClicked: {
                        panel.app.playerView.pause()
                        panel.replaceLogo = false
                        if (modelData === 3) picker.open()
                        else panel.app.addLayer(modelData,"")
                    }
                }
            }
            PanelButton {
                visible: panel.subtitle
                text: "Nhập / xuất SRT"
                onClicked: panel.app.jobs.showTask("import")
            }
            PanelButton {
                visible: !panel.subtitle
                text: "Tìm vùng phụ đề"
                onClicked: panel.app.jobs.showTask("region")
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: 6
                uniformCellSizes: true
                PanelButton { text: "Hoàn tác"; enabled: panel.app.undoLayers.length>0; onClicked: panel.app.history(true) }
                PanelButton { text: "Làm lại"; enabled: panel.app.redoLayers.length>0; onClicked: panel.app.history(false) }
            }
            PanelButton {
                visible: panel.subtitle
                text: "Bộ nhớ OCR và bản dịch"
                onClicked: { panel.app.playerView.pause(); panel.app.memory.open() }
            }
            PanelField { id: search; visible: panel.subtitle; placeholderText: "Tìm lời thoại" }
            PanelButton { id: expand; visible: panel.subtitle; checkable: true; text: checked ? "Thu gọn" : "Sửa hàng loạt" }
            ColumnLayout {
                visible: panel.subtitle && expand.checked
                Layout.fillWidth: true
                spacing: 6
                Label { Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.muted; text: search.text ? "Các câu tìm thấy · trừ câu khóa" : "Tất cả câu · trừ câu khóa" }
                PanelField { id: replacement; placeholderText: "Thay bằng…" }
                PanelButton { text: "Thay nội dung"; enabled: !!search.text; onClicked: panel.app.bulk("replace",search.text,replacement.text,0) }
                SpinBox {
                    id: offset
                    Layout.fillWidth: true
                    implicitHeight: 36
                    from: -600000
                    to: 600000
                    stepSize: 100
                    editable: true
                    background: PanelInputBackground {}
                    down.indicator: StepIndicator {
                        x: offset.mirrored ? offset.width - width : 0
                        pressed: offset.down.pressed
                        symbol: "−"
                    }
                    up.indicator: StepIndicator {
                        x: offset.mirrored ? 0 : offset.width - width
                        pressed: offset.up.pressed
                        symbol: "+"
                    }
                }
                PanelButton { text: "Dịch thời gian (ms)"; onClicked: panel.app.bulk("shift",search.text,"",offset.value) }
                PanelButton { text: "Dùng kiểu câu đã chọn"; enabled: panel.matches; onClicked: panel.app.bulk("style",search.text,"",0) }
                PanelButton { text: "Dùng nhân vật đã chọn"; enabled: panel.matches; onClicked: panel.app.bulk("speaker",search.text,"",0) }
                PanelButton { text: "Khôi phục câu gốc"; onClicked: panel.app.bulk("restore",search.text,"",0) }
            }
            Label { text: "Trên dòng thời gian"; color: Theme.muted; topPadding: 10 }
            Repeater {
                model: panel.app.layers
                PanelButton {
                    Layout.minimumWidth: 0
                    visible: (kind === 0) === panel.subtitle && (!panel.subtitle || caption.toLowerCase().includes(search.text.toLowerCase()))
                    highlighted: panel.app.chosen === index || (panel.groupFX && kind !== 0)
                    text: (model.roleSuggestion ? "AI · " : "") + panel.app.playerView.clock(begin) + "   " + (caption || panel.app.kinds[kind])
                    onClicked: panel.app.choose(index,true)
                    contentItem: Label { text: parent.text; elide: Text.ElideRight; color: Theme.text }
                }
            }
        }
        ColumnLayout {
            visible: panel.inspector && panel.groupFX
            enabled: !panel.app.lockedTrack(2)
            Layout.fillWidth: true
            Label {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                color: Theme.muted
                text: panel.app.trackSelection.trackLayers.map(r => panel.app.kinds[r.kind] + (r.locked ? " (khóa)" : "")).join(" · ") || "Chưa có hiệu ứng"
            }
            Label {
                visible: panel.app.blurEffects.length > 0
                text: "Độ mờ · " + Math.round(groupBlur.value) + "%"
            }
            Slider {
                id: groupBlur
                objectName: "groupBlur"
                Layout.fillWidth: true
                visible: panel.app.blurEffects.length > 0
                from: 0; to: 100; stepSize: 1
                value: panel.app.blurEffects[0]?.strength ?? 0
                onMoved: if (!pressed) panel.app.changeEffects({strength:value}, true)
                onPressedChanged: if (!pressed && panel.groupFX) panel.app.changeEffects({strength:value}, true)
            }
            Button {
                objectName: "groupCover"
                Layout.fillWidth: true
                visible: panel.app.coverEffects.length > 0
                enabled: panel.covering || panel.app.subtitleWindows.length > 0
                text: panel.covering ? "Khôi phục thời gian gốc" : "Phủ theo phụ đề"
                highlighted: panel.covering
                onClicked: panel.app.setSubtitleCover(!panel.covering)
            }
            Label {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                color: Theme.muted
                text: "Sửa trực tiếp các lớp hiện có. Các lớp đã khóa được giữ nguyên."
            }
        }
        Label { visible: panel.inspector && !panel.matches && !panel.groupFX && !panel.groupText; text: "Chưa chọn lớp"; color: Theme.muted }
        ColumnLayout {
            visible: panel.inspector && panel.matches
            enabled: !panel.row || !panel.app.lockedTrack(panel.app.trackOf(panel.row))
            Layout.fillWidth: true
            spacing: 8
            CheckBox {
                text: "Hiển thị"
                checked: panel.row?.shown ?? false
                onClicked: panel.app.change("shown",checked)
            }
            CheckBox { text: "Khóa vị trí"; checked: panel.row?.locked ?? false; onClicked: panel.app.change("locked",checked) }
            CheckBox { visible: panel.row?.kind===1; text: "Khảm điểm ảnh"; checked: panel.row?.pixelate ?? false; onClicked: panel.app.change("pixelate",checked) }
            Button {
                objectName: "subtitleCover"
                visible: panel.row?.kind === 1 || panel.row?.kind === 2
                Layout.fillWidth: true
                highlighted: panel.covering
                enabled: !panel.row?.locked && (panel.covering || panel.app.subtitleWindows.length > 0)
                text: panel.covering ? "Khôi phục thời gian gốc" : "Phủ theo phụ đề"
                onClicked: panel.app.setSubtitleCover(!panel.covering)
            }
            Label {
                visible: panel.row?.kind === 1 || panel.row?.kind === 2
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                color: panel.covering ? Theme.success : Theme.muted
                text: panel.row?.locked ? "Mở khóa lớp để thay đổi." :
                    !panel.app.subtitleWindows.length ? "Chưa có phụ đề hiển thị." :
                    panel.covering ? "Đang phủ " + panel.app.subtitleWindows.length + " khoảng phụ đề." :
                    "Tự cập nhật theo thời gian của tất cả phụ đề đang hiện."
            }
            CheckBox { visible: panel.row?.kind===1 && !panel.covering; enabled: !panel.row?.locked; text: "Bám chữ trong đoạn"; checked: panel.row?.follow ?? false; onClicked: panel.app.change("follow",checked) }
            Button { visible: panel.row?.kind===3; text: "Thay ảnh"; onClicked: {panel.replaceLogo=true;picker.open()} }
            ColumnLayout {
                id: roles
                Layout.fillWidth: true
                visible: panel.subtitle
                enabled: !panel.row?.locked
                readonly property var profiles: panel.app.workspace.profiles || {}
                readonly property var ids: Object.keys(profiles)
                readonly property var listeners: ids.filter(id => id !== panel.row?.speaker)
                readonly property var rule: profiles[panel.row?.speaker]?.relations?.[panel.row?.listener] || {}
                readonly property var suggestion: {
                    try { return panel.row?.roleSuggestion ? JSON.parse(panel.row.roleSuggestion) : null }
                    catch (e) { return null }
                }
                function name(id) { return profiles[id]?.name || id }
                RowLayout {
                    Label { text: "Hội thoại"; font.bold: true }
                    Item { Layout.fillWidth: true }
                    Button { flat: true; text: "Nhân vật"; onClicked: panel.app.openContext() }
                }
                Label {
                    visible: !!roles.suggestion
                    Layout.fillWidth: true
                    wrapMode: Text.Wrap
                    textFormat: Text.PlainText
                    color: "#8dcaff"
                    text: roles.suggestion ? "AI gợi ý · " + roles.name(roles.suggestion.speaker) + " → " +
                          roles.name(roles.suggestion.listener) + (roles.suggestion.relationship ? " · "+roles.suggestion.relationship : "") : ""
                }
                RowLayout {
                    visible: !!roles.suggestion
                    PanelButton {
                        objectName: "confirmDialogue"
                        text: "Xác nhận"
                        onClicked: panel.app.setDialogue(Object.assign({}, roles.suggestion, {dialogueConfirmed:true,roleSuggestion:""}))
                    }
                    PanelButton { text: "Bỏ qua"; onClicked: panel.app.setDialogue({roleSuggestion:""}) }
                }
                ComboBox {
                    Layout.fillWidth: true
                    Accessible.name: "Người nói"
                    model: ["Chưa gán"].concat(roles.ids.map(k=>roles.name(k)))
                    displayText: "Người nói · " + currentText
                    currentIndex: roles.ids.indexOf(panel.row?.speaker || "")+1
                    onActivated: panel.app.setDialogue(panel.app.speakerFields(panel.row,roles.ids[currentIndex-1] || ""))
                }
                ComboBox {
                    objectName: "listenerBox"
                    Layout.fillWidth: true
                    enabled: !!panel.row?.speaker
                    Accessible.name: "Người nghe"
                    model: ["Chưa rõ"].concat(roles.listeners.map(k=>roles.name(k)))
                    displayText: "Người nghe · " + currentText
                    currentIndex: roles.listeners.indexOf(panel.row?.listener || "")+1
                    onActivated: panel.app.setDialogue({listener:roles.listeners[currentIndex-1] || "",relationship:"",
                        roleSuggestion:"",dialogueConfirmed:true})
                }
                PanelField {
                    visible: !!panel.row?.listener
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
                    color: Theme.muted
                    text: "Tự xưng: " + (roles.rule.self || "—") + "   ·   Gọi: " + (roles.rule.address || "—")
                }
            }
            TextArea {
                id: captionField
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                visible: panel.hasText
                wrapMode: TextEdit.Wrap
                textFormat: TextEdit.PlainText
                readOnly: panel.subtitle && (!!panel.app.workspace.voicePath || !!panel.row?.locked)
                placeholderText: "Nội dung phụ đề"
                text: panel.row?.caption ?? ""
                onTextChanged: if (!readOnly && activeFocus && panel.matches && panel.hasText && text !== panel.row.caption)
                    panel.app.change("caption",text)
            }
            Button {
                visible: panel.subtitle && !!panel.app.workspace.voicePath
                enabled: !panel.row?.locked
                Layout.fillWidth: true
                text: "Sửa câu và lồng lại"
                onClicked: panel.app.trackSelection.editCaption(panel.app.chosen)
            }
            Label { visible: panel.subtitle && !!panel.row?.original; text: panel.row?.original || ""; color: Theme.muted; Layout.fillWidth: true; wrapMode: Text.Wrap; textFormat: Text.PlainText }
            Button {
                visible: panel.subtitle
                text: "Tách tại con trỏ và mốc phát"
                enabled: !panel.row?.locked && captionField.cursorPosition>0 && captionField.cursorPosition<captionField.length &&
                    panel.app.playerView.position>panel.row?.begin && panel.app.playerView.position<panel.row?.finish
                onClicked: panel.app.editDialogue(true,captionField.cursorPosition)
            }
            Button { visible: panel.subtitle; text: "Gộp với câu kế tiếp"; onClicked: panel.app.editDialogue(false,0) }
            Button { text: "Dùng câu gốc"; visible: panel.subtitle && !!panel.row?.original; onClicked: panel.app.change("caption",panel.row.original) }
        }
        ColumnLayout {
            visible: panel.inspector && (panel.matches || panel.groupText)
            enabled: !!panel.sample && !panel.app.lockedTrack(panel.app.trackOf(panel.sample))
            Layout.fillWidth: true
            Label { visible: panel.groupText; text: "Kiểu cả dòng · " + panel.app.trackSelection.selectionCount + " câu" }
            ComboBox {
                Layout.fillWidth: true
                visible: panel.hasText
                model: ["Chọn kiểu chữ…","Trắng viền đen","Vàng nổi bật","Trắng nền tối","Xanh nhẹ"]
                onActivated: i => {
                    if (i) panel.style({tint:["","#ffffff","#ffd34d","#ffffff","#85cbff"][i],bold:i!==4,outline:i!==3,backdrop:i===3})
                    currentIndex = 0
                }
            }
            Repeater {
                model: ["bold","outline","backdrop"]
                CheckBox {
                    visible: panel.hasText
                    text: ["In đậm","Viền chữ","Nền chữ"][index]
                    checked: panel.sample?.[modelData] ?? (index !== 2)
                    onClicked: panel.style({[modelData]:checked})
                }
            }
            Label { text: panel.hasText ? "Cỡ chữ · " + Math.round(fontSize.value) + "%" : panel.sample?.kind === 1 ? "Độ mờ" : "Độ đậm" }
            Slider {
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
            Row {
                visible: panel.hasText || panel.sample?.kind === 2
                spacing: 6
                Repeater {
                    model: ["#ffffff","#000000","#ffd34d","#85cbff","#ef6868"]
                    Rectangle {
                        width: 26; height: 26; radius: 3; color: modelData
                        border.width: 2
                        border.color: panel.sample?.tint === modelData ? Theme.accent : Theme.border
                        TapHandler { onTapped: panel.style({tint:modelData}) }
                    }
                }
            }
            Button { visible: panel.hasText; text: "Chọn màu khác…"; onClicked: customColor.open() }
            Files.ColorDialog { id: customColor; title: "Màu chữ"; onAccepted: panel.style({tint:selectedColor.toString().slice(0,7)}) }
        }
        ColumnLayout {
            visible: panel.inspector && panel.matches
            enabled: !panel.row || !panel.app.lockedTrack(panel.app.trackOf(panel.row))
            Layout.fillWidth: true
            Button {
                visible: !panel.covering
                text: "Khôi phục thời gian"
                onClicked: {
                    panel.app.layers.set(panel.app.chosen,{begin:panel.row.originalBegin,finish:panel.row.originalEnd})
                    panel.app.persist()
                }
            }
            Repeater {
                model: panel.covering ? [] : ["begin","finish"]
                ColumnLayout {
                    Layout.fillWidth: true
                    Label { text: index ? "Kết thúc (giây)" : "Bắt đầu (giây)" }
                    SpinBox {
                        Layout.fillWidth: true
                        editable: true
                        from: index ? (panel.row?.begin ?? 0)+1 : 0
                        to: index ? panel.app.playerView.duration : (panel.row?.finish ?? 1)-1
                        value: panel.row ? panel.row[modelData] : 0
                        stepSize: 100
                        validator: DoubleValidator { decimals: 3; bottom: 0; locale: "C" }
                        textFromValue: v => (v/1000).toFixed(3)
                        valueFromText: t => Math.round(Number(t)*1000)
                        onValueModified: panel.app.change(modelData,value)
                    }
                    Button {
                        Layout.fillWidth: true
                        text: "Lấy mốc hiện tại"
                        enabled: !!panel.row && (index ? panel.app.playerView.position > panel.row.begin : panel.app.playerView.position < panel.row.finish)
                        onClicked: panel.app.change(modelData,panel.app.playerView.position)
                    }
                }
            }
            Button {
                Layout.fillWidth: true
                text: "Xóa lớp"
                onClicked: {
                    const i = panel.app.chosen
                    panel.app.chosen = -1
                    panel.app.layers.remove(i)
                    panel.app.persist()
                }
            }
        }
    }
}
