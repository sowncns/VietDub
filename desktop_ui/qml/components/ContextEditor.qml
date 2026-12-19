import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import CapCap

StudioDialog {
    id: editor
    objectName: "contextEditor"
    required property var app
    anchors.centerIn: parent
    width: Math.min(1040, app.width - 56)
    height: Math.min(680, app.height - 56)
    modal: true
    focus: true
    closePolicy: Popup.NoAutoClose
    title: "Ngữ cảnh phim & Hồ sơ nhân vật"

    property var people: ({})
    property var ids: []
    property string speaker: ""
    property int revision: 0

    function select(id) {
        speaker = id
        const p = people[id] || {}
        personName.text = p.name || ""
        gender.text = p.gender || ""
        role.text = p.role || ""
        description.text = p.description || ""
        voice.currentIndex = app.voiceIds.indexOf(p.voice || "") + 1
    }
    function addPerson() {
        let n = 0
        while (people["SPEAKER_" + String(n).padStart(2, "0")]) ++n
        const id = "SPEAKER_" + String(n).padStart(2, "0")
        people[id] = {name: "Nhân vật " + (ids.length + 1), relations: {}}
        ids = Object.keys(people)
        select(id)
        personName.forceActiveFocus()
        personName.selectAll()
    }
    function label(id, rev) { return people[id]?.name || id }

    onAboutToShow: {
        speaker = ""
        ids = []
        people = JSON.parse(JSON.stringify(app.workspace.profiles || {}))
        ids = Object.keys(people)
        summary.text = app.workspace.context || ""
        reviewed.checked = !app.workspace.stale && !!summary.text
        select(ids[0] || "")
    }

    function save() {
        const data = Object.assign({}, app.workspace, {profiles: people, context: summary.text, stale: !reviewed.checked})
        if (app.store.saveContext(data)) {
            app.workspace = data
            close()
        }
    }

    contentItem: ColumnLayout {
        spacing: 14

        RowLayout {
            Layout.fillHeight: true
            spacing: 14

            // Left: Shared Story Context
            Rectangle {
                Layout.preferredWidth: 250
                Layout.fillHeight: true
                color: Theme.cardBg
                radius: 10
                border.color: Theme.borderSubtle

                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: 12
                    spacing: 8
                    Label { text: "Ngữ cảnh chung"; font.bold: true; color: Theme.textSecondary }
                    ScrollView {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        clip: true
                        StudioTextArea {
                            id: summary
                            objectName: "sharedContext"
                            placeholderText: "Bối cảnh phim, thế giới, cốt truyện, quy ước thuật ngữ dịch…"
                        }
                    }
                    StudioCheckBox { id: reviewed; text: "Đã rà soát ngữ cảnh" }
                }
            }

            // Middle: Character Roster
            Rectangle {
                Layout.preferredWidth: 196
                Layout.fillHeight: true
                color: Theme.surface
                radius: 10
                border.color: Theme.borderSubtle

                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: 10
                    spacing: 8

                    StudioButton {
                        text: "＋  Thêm nhân vật"
                        highlighted: true
                        Layout.fillWidth: true
                        onClicked: editor.addPerson()
                    }

                    ListView {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        clip: true
                        spacing: 4
                        model: editor.ids
                        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                        delegate: StudioButton {
                            width: ListView.view.width
                            text: editor.label(modelData, editor.revision)
                            checked: editor.speaker === modelData
                            flat: editor.speaker !== modelData
                            onClicked: editor.select(modelData)
                        }
                        Label {
                            anchors.centerIn: parent
                            visible: !parent.count
                            text: "Chưa có nhân vật"
                            color: Theme.muted
                            font.pixelSize: 12
                        }
                    }
                }
            }

            // Right: Selected Character Profile & Relations
            Rectangle {
                Layout.fillWidth: true
                Layout.fillHeight: true
                color: Theme.cardBg
                radius: 10
                border.color: Theme.borderSubtle

                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: 12
                    spacing: 8
                    enabled: !!editor.speaker

                    Label { text: "Hồ sơ nhân vật đang chọn"; font.bold: true; color: Theme.textSecondary }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 8
                        StudioField {
                            id: personName
                            objectName: "personName"
                            Layout.fillWidth: true
                            placeholderText: "Tên nhân vật"
                            onTextEdited: { editor.people[editor.speaker].name = text; ++editor.revision }
                        }
                        StudioComboBox {
                            id: voice
                            Layout.preferredWidth: 210
                            model: ["Giọng mặc định"].concat(editor.app.voiceLabels)
                            onModelChanged: if (editor.speaker) currentIndex = editor.app.voiceIds.indexOf(editor.people[editor.speaker]?.voice || "") + 1
                            onActivated: editor.people[editor.speaker].voice = editor.app.voiceIds[currentIndex - 1] || ""
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 8
                        StudioField { id: gender; Layout.fillWidth: true; placeholderText: "Giới tính (Nam / Nữ)"; onTextEdited: editor.people[editor.speaker].gender = text }
                        StudioField { id: role; Layout.fillWidth: true; placeholderText: "Vai trò / Thân phận"; onTextEdited: editor.people[editor.speaker].role = text }
                    }

                    ScrollView {
                        Layout.fillWidth: true
                        Layout.preferredHeight: 68
                        clip: true
                        StudioTextArea {
                            id: description
                            placeholderText: "Tính cách, giọng điệu, đặc điểm nhân vật…"
                            onTextChanged: if (editor.speaker) editor.people[editor.speaker].description = text
                        }
                    }

                    Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Theme.borderSubtle }

                    Label { text: "Quy tắc xưng hô với các nhân vật khác"; font.bold: true; color: Theme.textSecondary; font.pixelSize: 12 }

                    ListView {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        clip: true
                        model: editor.ids.filter(id => id !== editor.speaker)
                        spacing: 8
                        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                        delegate: ColumnLayout {
                            id: relation
                            width: ListView.view.width - 6
                            spacing: 4
                            property string other: modelData
                            Label { text: "Khi nói với " + editor.label(relation.other, editor.revision); color: Theme.muted; font.pixelSize: 12 }
                            RowLayout {
                                spacing: 6
                                Repeater {
                                    model: ["self", "address", "relationship"]
                                    StudioField {
                                        Layout.fillWidth: true
                                        Layout.preferredWidth: 105
                                        placeholderText: ["Tự xưng (ta/anh…)", "Gọi đối phương", "Mối quan hệ"][index]
                                        text: editor.people[editor.speaker]?.relations?.[relation.other]?.[modelData] || ""
                                        onTextEdited: {
                                            const p = editor.people[editor.speaker]
                                            if (!p.relations) p.relations = {}
                                            if (!p.relations[relation.other]) p.relations[relation.other] = {}
                                            p.relations[relation.other][modelData] = text
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }

        RowLayout {
            Layout.alignment: Qt.AlignRight
            spacing: 8
            StudioButton { text: "Hủy"; onClicked: editor.close() }
            StudioButton { text: "Lưu ngữ cảnh & Nhân vật"; highlighted: true; onClicked: editor.save() }
        }
    }
}
