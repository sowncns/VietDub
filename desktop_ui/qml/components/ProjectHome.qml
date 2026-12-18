import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import CapCap

Rectangle {
    id: home
    required property var controls
    signal browse(bool projectOnly)
    color: Theme.window
    Dialog {
        id: confirmDelete
        property url projectFile
        property string projectName
        anchors.centerIn: parent
        modal: true
        focus: true
        width: 440
        title: "Xóa dự án?"
        contentItem: ColumnLayout {
            Label {
                Layout.fillWidth: true
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                text: "Chuyển “" + confirmDelete.projectName + "” vào Thùng rác? Video gốc và các tệp đã xuất vẫn được giữ lại."
            }
            RowLayout {
                Layout.alignment: Qt.AlignRight
                Button { text: "Hủy"; onClicked: confirmDelete.close() }
                Button {
                    text: "Xóa dự án"
                    background: Rectangle { color: parent.hovered ? "#c73e53" : "#a02d43"; radius: 6 }
                    onClicked: {
                        const file = confirmDelete.projectFile
                        confirmDelete.close()
                        if (!home.controls.store.trashProject(file)) return
                        if (home.controls.project?.file?.toString() === file.toString()) home.controls.project = null
                        home.controls.jobs.queue = home.controls.jobs.queue.filter(p => p.file.toString() !== file.toString())
                    }
                }
            }
        }
    }
    function normalizeName(value) {
        return value.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/đ/g, "d")
    }
    readonly property string query: normalizeName(search.text.trim())
    readonly property var items: {
        const result = (controls.store?.recent || []).filter(p => normalizeName(p.name).includes(query))
        if (order.currentIndex === 1)
            result.sort((a,b) => normalizeName(a.name).localeCompare(normalizeName(b.name)))
        return result
    }
    Shortcut {
        enabled: home.visible
        sequence: "Ctrl+F"
        onActivated: { search.forceActiveFocus(); search.selectAll() }
    }
    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Math.round(Math.min(60, home.width * 0.038))
        spacing: 16
        RowLayout {
            Image { source: "vietdub.png"; Layout.preferredWidth: 40; Layout.preferredHeight: 40; mipmap: true }
            Label { Layout.leftMargin: 5; text: "VietDub"; font.bold: true; font.pixelSize: 22; color: Theme.text }
            Label { text: "Studio"; font.pixelSize: 22; color: "#7bdeff" }
            Label { Layout.leftMargin: 6; text: "v" + Qt.application.version; color: Theme.muted }
            Item { Layout.fillWidth: true }
            Button {
                visible: !!home.controls.license.available
                text: "Cập nhật " + (home.controls.license.available?.nextVersion || "")
                highlighted: true
                onClicked: home.controls.license.showUpdate()
            }
            ProButton { license: home.controls.license }
            ResourceButton { compact: home.width < 1160; onClicked: home.controls.openResources() }
            Button { visible: !!home.controls.project; text: "Tiếp tục chỉnh sửa"; flat: true; onClicked: home.controls.home = false }
            Label { text: "Ctrl+O   ·   Mở tệp"; color: Theme.muted }
        }
        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: home.height < 720 ? 146 : 180
            radius: 16
            clip: true
            gradient: Gradient {
                orientation: Gradient.Horizontal
                GradientStop { position: 0; color: "#203961" }
                GradientStop { position: 0.63; color: "#292750" }
                GradientStop { position: 1; color: "#433275" }
            }
            Row {
                anchors.verticalCenter: parent.verticalCenter
                anchors.right: parent.right
                anchors.rightMargin: 32
                spacing: 5
                height: 110
                Repeater {
                    model: 48
                    Rectangle {
                        anchors.verticalCenter: parent.verticalCenter
                        width: 4; radius: 2
                        height: 9 + 92*Math.abs(Math.sin(index*.31)*Math.cos(index*.13))
                        color: index < 23 ? "#7eb7ff" : "#c3a2ff"
                        opacity: 0.25 + 0.45*Math.abs(Math.sin(index*.09))
                    }
                }
            }
            Rectangle {
                anchors.right: parent.right; anchors.rightMargin: 207
                anchors.verticalCenter: parent.verticalCenter
                width: 74; height: 74; radius: 24; rotation: -10
                color: "#7860ed"; border.color: "#b1a0ff"
                Label { anchors.centerIn: parent; text: "▶"; font.pixelSize: 35; color: "white" }
            }
            Column {
                anchors.verticalCenter: parent.verticalCenter
                x: 28; spacing: 9
                Label { text: "Bắt đầu dự án mới"; font.pixelSize: 25; font.bold: true }
                Label { text: "Kéo video vào đây hoặc chọn tệp từ máy tính."; color: "#c4d2ed"; bottomPadding: 5 }
                Row {
                    spacing: 10
                    Button {
                        text: "＋  Nhập video"; font.bold: true
                        implicitWidth: 144; implicitHeight: 38
                        background: Rectangle { radius: 8; color: parent.hovered ? "#5089f6" : "#316ee1" }
                        onClicked: home.browse(false)
                    }
                    Button {
                        text: "Mở dự án"
                        implicitWidth: 120; implicitHeight: 38
                        background: Rectangle { radius: 8; color: parent.hovered ? "#475982" : "#30466e"; border.color: "#60769f" }
                        onClicked: home.browse(true)
                    }
                }
            }
        }
        RowLayout {
            Label { text: "Thư viện dự án"; font.pixelSize: 20; font.bold: true; color: Theme.text }
            Label { text: home.items.length; color: Theme.muted }
            Item { Layout.fillWidth: true }
            TextField {
                id: search
                objectName: "projectSearch"
                Layout.preferredWidth: 280
                placeholderText: "Tìm dự án   ·   Ctrl+F"
                rightPadding: 32
                onAccepted: if (home.items.length === 1) home.controls.store.open(home.items[0].file)
                ToolButton {
                    anchors.right: parent.right
                    height: parent.height
                    visible: search.text.length > 0
                    text: "×"
                    Accessible.name: "Xóa tìm kiếm"
                    onClicked: { search.clear(); search.forceActiveFocus() }
                }
            }
            ComboBox {
                id: order
                objectName: "projectOrder"
                model: ["Gần đây", "Tên A–Z"]
                Layout.preferredWidth: 130
            }
            Button {
                id: compact
                objectName: "compactView"
                checkable: true
                text: checked ? "Dạng lưới" : "Danh sách"
                Layout.preferredWidth: 100
            }
        }
        GridView {
            id: grid
            objectName: "projectGrid"
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            cellWidth: compact.checked ? width : width / Math.max(1, Math.floor(width / 280))
            cellHeight: compact.checked ? 96 : Math.round((cellWidth - 16) * 9 / 16) + 82
            model: home.items
            ScrollBar.vertical: ScrollBar {}
            delegate: AbstractButton {
                width: grid.cellWidth - 16
                height: grid.cellHeight - 16
                text: modelData.name
                onClicked: home.controls.store.open(modelData.file)
                id: card
                Button {
                    z: 3
                    anchors.top: parent.top
                    anchors.right: parent.right
                    anchors.margins: 10
                    implicitWidth: 64
                    implicitHeight: 30
                    text: "Xóa"
                    Accessible.name: "Xóa dự án " + card.text
                    background: Rectangle { radius: 6; color: parent.hovered ? "#aa354d" : "#dd242b3a" }
                    onClicked: {
                        confirmDelete.projectFile = modelData.file
                        confirmDelete.projectName = card.text
                        confirmDelete.open()
                    }
                }
                padding: 5
                hoverEnabled: true
                background: Rectangle { color: card.hovered ? Theme.panelRaised : Theme.panel; radius: 8; border.color: parent.hovered || parent.visualFocus ? Theme.accent : Theme.border }
                contentItem: Item {
                    Rectangle {
                        id: poster
                        width: compact.checked ? 124 : parent.width
                        height: compact.checked ? parent.height : parent.height - 56
                        color: "#101319"
                        radius: 5
                        Label { anchors.centerIn: parent; visible: cover.status !== Image.Ready; text: "▶"; font.pixelSize: 20; color: Theme.muted }
                        Image { id: cover; sourceSize.width: 480; cache: false; anchors.fill: parent; source: modelData.thumb; fillMode: Image.PreserveAspectFit; asynchronous: true }
                        Label {
                            anchors.right: parent.right; anchors.bottom: parent.bottom; anchors.margins: 5
                            padding: 3; text: modelData.duration; color: "white"; font.pixelSize: 11
                            background: Rectangle { color: "#c0000000"; radius: 3 }
                        }
                    }
                    Column {
                        x: compact.checked ? poster.width + 16 : 8
                        y: compact.checked ? (parent.height-height)/2 : poster.height + 7
                        width: parent.width - x - (compact.checked ? 98 : 8)
                        spacing: 3
                        Label { width: parent.width; text: modelData.name; textFormat: Text.PlainText; font.bold: true; elide: Text.ElideMiddle }
                        Label { width: parent.width; text: modelData.resolution + "    ·    " + modelData.date; elide: Text.ElideRight; color: Theme.muted; font.pixelSize: 12 }
                    }
                }
            }
            Column {
                anchors.centerIn: parent
                visible: !grid.count
                spacing: 16
                Label { anchors.horizontalCenter: parent.horizontalCenter; text: home.query ? "Không tìm thấy dự án" : "Chưa có dự án gần đây"; color: Theme.text; font.pixelSize: 18 }
                Label { anchors.horizontalCenter: parent.horizontalCenter; color: Theme.muted; text: home.query ? "Thử tên khác hoặc xóa từ khóa." : "Dự án đã mở sẽ xuất hiện tại đây." }
            }
        }
    }
    DropArea {
        anchors.fill: parent
        onDropped: drop => { if (home.controls.store && drop.hasUrls && drop.urls.length === 1) home.controls.store.open(drop.urls[0]) }
        Rectangle { anchors.fill: parent; visible: parent.containsDrag; color: "#334c8dff"; border.color: Theme.accent; border.width: 2 }
    }
}
