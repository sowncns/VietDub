import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtCore
import CapCap

StudioDialog {
    id: memory
    required property var host
    anchors.centerIn: parent
    modal: true
    width: Math.min(820, host.width - 50)
    height: Math.min(560, host.height - 40)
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

        SectionCard {
            title: "Tự động học từ chỉnh sửa của bạn"
            subtitle: "Các câu trùng khớp được tự sửa trên máy theo cặp ngôn ngữ. Tắt để tạm ngưng lưu và áp dụng."
            RowLayout {
                spacing: 18
                StudioCheckBox { text: "Ghi nhớ sửa lỗi OCR"; checked: prefs.ocr; onClicked: prefs.ocr = checked }
                StudioCheckBox { text: "Ghi nhớ bản dịch AI"; checked: prefs.translation; onClicked: prefs.translation = checked }
            }
            StudioCheckBox {
                enabled: prefs.translation
                text: "Cho phép gửi các cặp câu mẫu đã sửa làm ví dụ tham khảo khi dịch bằng AI"
                checked: prefs.examples
                onClicked: prefs.examples = checked
            }
        }

        StudioField {
            id: search
            Layout.fillWidth: true
            placeholderText: "Tìm câu gốc hoặc câu đã sửa…"
        }

        Rectangle {
            Layout.fillWidth: true
            Layout.fillHeight: true
            color: Theme.surface
            radius: 9
            border.color: Theme.borderSubtle

            ListView {
                anchors.fill: parent
                anchors.margins: 6
                clip: true
                spacing: 2
                model: Object.keys(memory.entries).filter(k => (k+" "+memory.entries[k]).toLowerCase().includes(search.text.toLowerCase()))
                ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                delegate: ItemDelegate {
                    id: memRow
                    required property string modelData
                    width: ListView.view.width - 8
                    height: 34
                    hoverEnabled: true
                    highlighted: modelData === memory.selectedKey
                    background: Rectangle {
                        radius: 6
                        color: memRow.highlighted ? Theme.accentSoft : memRow.hovered ? Theme.panelHover : "transparent"
                    }
                    contentItem: RowLayout {
                        spacing: 8
                        Label { Layout.preferredWidth: 112; text: modelData.split(":")[0]; color: "#9ec3ff"; font.pixelSize: 12; elide: Text.ElideRight }
                        Label { Layout.fillWidth: true; Layout.preferredWidth: 1; textFormat: Text.PlainText; text: modelData.slice(modelData.indexOf(":")+1); elide: Text.ElideRight; color: Theme.textSecondary }
                        Label { text: "→"; color: Theme.muted }
                        Label { Layout.fillWidth: true; Layout.preferredWidth: 1; textFormat: Text.PlainText; text: memory.entries[modelData] || ""; elide: Text.ElideRight; color: Theme.text }
                    }
                    onClicked: { memory.selectedKey = modelData; replacement.text = memory.entries[modelData] }
                }
                Label { anchors.centerIn: parent; visible: !parent.count; text: "Chưa có mục ghi nhớ nào"; color: Theme.muted }
            }
        }

        RowLayout {
            visible: !!memory.selectedKey
            spacing: 8
            StudioField { id: replacement; Layout.fillWidth: true }
            StudioButton { text: "Cập nhật"; highlighted: true; enabled: !!replacement.text.trim(); onClicked: memory.updateSelected(replacement.text) }
            StudioButton { text: "Quên câu này"; danger: true; onClicked: memory.updateSelected("") }
        }

        RowLayout {
            Layout.alignment: Qt.AlignRight
            StudioButton { text: "Đóng"; highlighted: !memory.selectedKey; onClicked: memory.close() }
        }
    }
}
