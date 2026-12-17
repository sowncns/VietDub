import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtCore
import CapCap

Dialog {
    id: memory
    required property var host
    anchors.centerIn: parent
    modal: true
    width: Math.min(820, host.width-50)
    height: Math.min(560, host.height-40)
    title: "Bộ nhớ OCR và bản dịch"
    Settings {
        id: prefs
        category: "SubtitleMemory"
        property bool ocr: true
        property bool translation: true
        property bool examples: false
    }
    property alias ocrEnabled: prefs.ocr
    property alias translationEnabled: prefs.translation
    property alias shareExamples: prefs.examples
    property var entries: ({})
    property string selectedKey: ""
    function reload() { entries = host.store.readMemory() }
    onAboutToShow: { reload(); selectedKey = ""; search.clear() }
    function write(changes) {
        if (!changes.length) return true
        if (host.store.updateMemory(changes)) return true
        host.jobs.logLine("Không lưu được bộ nhớ. Kiểm tra quyền ghi hoặc thay đổi từ cửa sổ khác.")
        return false
    }
    function change(key, value) {
        const before = host.store.readMemory()[key] || ""
        const after = value.trim() === key.slice(key.indexOf(":")+1) ? "" : value.trim()
        if (before === after) return null
        return {key:key, before:before, after:after}
    }
    function applyHistory(change, back) {
        if (!change) return
        write([back ? {key:change.key,before:change.after,after:change.before} : change])
    }
    function updateSelected(value) {
        if (write([{key:selectedKey,before:entries[selectedKey],after:value.trim()}])) selectedKey = ""
        reload()
    }
    contentItem: ColumnLayout {
        spacing: 10
        RowLayout {
            CheckBox { text: "Ghi nhớ lỗi OCR"; checked: prefs.ocr; onClicked: prefs.ocr = checked }
            CheckBox { text: "Ghi nhớ bản dịch AI"; checked: prefs.translation; onClicked: prefs.translation = checked }
        }
        CheckBox {
            enabled: prefs.translation
            text: "Cho phép gửi ví dụ từ các dự án khác tới dịch vụ AI khi dịch"
            checked: prefs.examples
            onClicked: prefs.examples = checked
        }
        Label {
            Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.muted
            text: "Câu trùng khớp được sửa trên máy theo ngôn ngữ đã chọn. Tắt ghi nhớ để tạm ngưng cả lưu và áp dụng."
        }
        TextField { id: search; Layout.fillWidth: true; placeholderText: "Tìm câu gốc hoặc câu đã sửa" }
        ListView {
            Layout.fillWidth: true; Layout.fillHeight: true; clip: true
            model: Object.keys(memory.entries).filter(k => (k+" "+memory.entries[k]).toLowerCase().includes(search.text.toLowerCase()))
            ScrollBar.vertical: ScrollBar {}
            delegate: ItemDelegate {
                required property string modelData
                width: ListView.view.width-12
                highlighted: modelData === memory.selectedKey
                contentItem: RowLayout {
                    Label { Layout.preferredWidth: 104; text: modelData.split(":")[0]; color: "#a6c8ff" }
                    Label { Layout.fillWidth: true; Layout.preferredWidth: 1; textFormat: Text.PlainText; text: modelData.slice(modelData.indexOf(":")+1); elide: Text.ElideRight }
                    Label { text: "→" }
                    Label { Layout.fillWidth: true; Layout.preferredWidth: 1; textFormat: Text.PlainText; text: memory.entries[modelData] || ""; elide: Text.ElideRight }
                }
                onClicked: { memory.selectedKey = modelData; replacement.text = memory.entries[modelData] }
            }
            Label { anchors.centerIn: parent; visible: !parent.count; text: "Không có câu nào"; color: Theme.muted }
        }
        RowLayout {
            visible: !!memory.selectedKey
            TextField { id: replacement; Layout.fillWidth: true }
            Button { text: "Cập nhật"; enabled: !!replacement.text.trim(); onClicked: memory.updateSelected(replacement.text) }
            Button { text: "Quên câu này"; onClicked: memory.updateSelected("") }
        }
        Button { Layout.alignment: Qt.AlignRight; text: "Đóng"; onClicked: memory.close() }
    }
}
