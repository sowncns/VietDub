import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import CapCap

Dialog {
    id: editor
    objectName: "contextEditor"
    required property var app
    anchors.centerIn: parent
    width: Math.min(1020, app.width-64)
    height: Math.min(680, app.height-60)
    modal: true
    focus: true
    closePolicy: Popup.NoAutoClose
    title: "Ngữ cảnh và nhân vật"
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
        voice.currentIndex = app.voiceIds.indexOf(p.voice || "")+1
    }
    function addPerson() {
        let n = 0
        while (people["SPEAKER_"+String(n).padStart(2,"0")]) ++n
        const id = "SPEAKER_"+String(n).padStart(2,"0")
        people[id] = {name:"Nhân vật " + (ids.length+1),relations:{}}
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
        const data = Object.assign({},app.workspace,{profiles:people, context:summary.text, stale:!reviewed.checked})
        if (app.store.saveContext(data)) {
            app.workspace = data
            close()
        }
    }
    contentItem: ColumnLayout {
        RowLayout {
            Layout.fillHeight: true
            spacing: 18
            ColumnLayout {
                Layout.preferredWidth: 235
                Layout.fillHeight: true
                Label { text: "Ngữ cảnh chung"; font.bold: true }
                ScrollView {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    TextArea {
                        id: summary
                        objectName: "sharedContext"
                        placeholderText: "Bối cảnh, tình tiết, quy ước dịch…"
                        wrapMode: TextEdit.Wrap
                        textFormat: TextEdit.PlainText
                    }
                }
                CheckBox { id: reviewed; text: "Đã rà soát ngữ cảnh" }
            }
            ColumnLayout {
                Layout.preferredWidth: 170
                Layout.fillHeight: true
                Button { text: "+  Thêm nhân vật"; Layout.fillWidth: true; onClicked: editor.addPerson() }
                ListView {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    model: editor.ids
                    delegate: Button {
                        width: ListView.view.width
                        text: editor.label(modelData,editor.revision)
                        highlighted: editor.speaker === modelData
                        onClicked: editor.select(modelData)
                    }
                }
            }
            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                enabled: !!editor.speaker
                Label { text: "Hồ sơ nhân vật"; font.bold: true }
                ComboBox {
                    id: voice
                    Layout.fillWidth: true
                    model: ["Giọng mặc định"].concat(editor.app.voiceLabels)
                    onModelChanged: if (editor.speaker) currentIndex=editor.app.voiceIds.indexOf(editor.people[editor.speaker]?.voice || "")+1
                    onActivated: editor.people[editor.speaker].voice = editor.app.voiceIds[currentIndex-1] || ""
                }
                TextField {
                    id: personName
                    objectName: "personName"
                    Layout.fillWidth: true
                    placeholderText: "Tên nhân vật"
                    onTextEdited: { editor.people[editor.speaker].name = text; ++editor.revision }
                }
                RowLayout {
                    TextField { id: gender; Layout.fillWidth: true; placeholderText: "Giới tính"; onTextEdited: editor.people[editor.speaker].gender = text }
                    TextField { id: role; Layout.fillWidth: true; placeholderText: "Vai trò"; onTextEdited: editor.people[editor.speaker].role = text }
                }
                ScrollView {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 75
                    TextArea {
                        id: description
                        placeholderText: "Mô tả nhân vật"
                        wrapMode: TextEdit.Wrap
                        textFormat: TextEdit.PlainText
                        onTextChanged: if (editor.speaker) editor.people[editor.speaker].description = text
                    }
                }
                Label { text: "Xưng hô của nhân vật đang chọn"; font.bold: true; topPadding: 8 }
                ListView {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    model: editor.ids.filter(id => id !== editor.speaker)
                    spacing: 8
                    delegate: ColumnLayout {
                        id: relation
                        width: ListView.view.width
                        property string other: modelData
                        Label { text: "Với " + editor.label(relation.other,editor.revision) }
                        RowLayout {
                            Repeater {
                                model: ["self","address","relationship"]
                                TextField {
                                    Layout.fillWidth: true
                                    Layout.preferredWidth: 105
                                    placeholderText: ["Tự xưng","Gọi là","Quan hệ"][index]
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
        RowLayout {
            Layout.alignment: Qt.AlignRight
            Button { text: "Hủy"; onClicked: editor.close() }
            Button { text: "Lưu ngữ cảnh"; highlighted: true; onClicked: editor.save() }
        }
    }
}
