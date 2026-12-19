import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import CapCap

Rectangle {
    id: home
    required property var controls
    signal browse(bool projectOnly)
    color: Theme.window

    StudioDialog {
        id: confirmDelete
        property url projectFile
        property string projectName
        anchors.centerIn: parent
        modal: true
        focus: true
        width: 440
        title: "Xóa dự án?"
        contentItem: ColumnLayout {
            spacing: 14
            Label {
                Layout.fillWidth: true
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                color: Theme.textSecondary
                text: "Chuyển “" + confirmDelete.projectName + "” vào Thùng rác? Video gốc và các tệp đã xuất vẫn được giữ nguyên."
            }
            RowLayout {
                Layout.alignment: Qt.AlignRight
                spacing: 8
                StudioButton { text: "Hủy"; onClicked: confirmDelete.close() }
                StudioButton {
                    text: "Xóa dự án"
                    danger: true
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
        anchors.margins: Math.round(Math.min(56, home.width * 0.036))
        spacing: 18

        // Top Navigation Bar
        RowLayout {
            spacing: 8
            Image { source: "vietdub.png"; Layout.preferredWidth: 38; Layout.preferredHeight: 38; mipmap: true }
            Label { Layout.leftMargin: 4; text: "VietDub"; font.bold: true; font.pixelSize: 21; color: Theme.text }
            Label { text: "Studio"; font.pixelSize: 21; color: "#72b4ff" }
            Rectangle {
                Layout.leftMargin: 4
                implicitWidth: verLabel.implicitWidth + 12
                implicitHeight: 20
                radius: 10
                color: Theme.panelRaised
                border.color: Theme.borderSubtle
                Label {
                    id: verLabel
                    anchors.centerIn: parent
                    text: "v" + Qt.application.version
                    font.pixelSize: 11
                    color: Theme.muted
                }
            }
            Item { Layout.fillWidth: true }
            StudioButton {
                visible: !!home.controls.license.available
                text: "Cập nhật " + (home.controls.license.available?.nextVersion || "")
                highlighted: true
                onClicked: home.controls.license.showUpdate()
            }
            StudioButton {
                visible: !!home.controls.project
                text: "Tiếp tục chỉnh sửa ›"
                onClicked: home.controls.home = false
            }
            ProButton { license: home.controls.license }
            ResourceButton { compact: home.width < 1160; onClicked: home.controls.openResources() }
            SettingsButton { compact: home.width < 1260; onClicked: home.controls.openSettings() }
        }

        // Hero Banner
        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: home.height < 700 ? 148 : 176
            radius: 16
            clip: true
            border.width: 1
            border.color: "#2c3d5e"
            gradient: Gradient {
                orientation: Gradient.Horizontal
                GradientStop { position: 0.0; color: "#152642" }
                GradientStop { position: 0.58; color: "#191f36" }
                GradientStop { position: 1.0; color: "#241f42" }
            }

            Row {
                anchors.verticalCenter: parent.verticalCenter
                anchors.right: parent.right
                anchors.rightMargin: 36
                spacing: 5
                height: 104
                Repeater {
                    model: 44
                    Rectangle {
                        anchors.verticalCenter: parent.verticalCenter
                        width: 4; radius: 2
                        height: 10 + 86 * Math.abs(Math.sin(index * 0.31) * Math.cos(index * 0.13))
                        color: index < 22 ? "#6caeff" : "#9d8cff"
                        opacity: 0.18 + 0.38 * Math.abs(Math.sin(index * 0.09))
                    }
                }
            }

            Column {
                anchors.verticalCenter: parent.verticalCenter
                x: 30
                spacing: 8
                Label {
                    text: "Bắt đầu dự án lồng tiếng mới"
                    font.pixelSize: 23
                    font.bold: true
                    color: "white"
                }
                Label {
                    text: "Kéo thả video vào cửa sổ này hoặc chọn tệp từ máy tính (Ctrl+O)."
                    color: "#b7c6e0"
                    bottomPadding: 6
                }
                Row {
                    spacing: 10
                    StudioButton {
                        text: "＋  Nhập video"
                        highlighted: true
                        implicitWidth: 148
                        implicitHeight: 38
                        onClicked: home.browse(false)
                    }
                    StudioButton {
                        text: "Mở dự án"
                        implicitWidth: 122
                        implicitHeight: 38
                        onClicked: home.browse(true)
                    }
                }
            }
        }

        // Library Toolbar
        RowLayout {
            spacing: 10
            Label { text: "Dự án gần đây"; font.pixelSize: 18; font.bold: true; color: Theme.text }
            Rectangle {
                implicitWidth: countLabel.implicitWidth + 14
                implicitHeight: 22
                radius: 11
                color: Theme.panelRaised
                Label {
                    id: countLabel
                    anchors.centerIn: parent
                    text: home.items.length
                    font.pixelSize: 11
                    font.bold: true
                    color: Theme.textSecondary
                }
            }
            Item { Layout.fillWidth: true }
            StudioField {
                id: search
                objectName: "projectSearch"
                Layout.preferredWidth: 270
                placeholderText: "Tìm dự án   ·   Ctrl+F"
                rightPadding: 32
                onAccepted: if (home.items.length === 1) home.controls.store.open(home.items[0].file)
                ToolButton {
                    anchors.right: parent.right
                    anchors.rightMargin: 2
                    width: 28
                    height: parent.height
                    visible: search.text.length > 0
                    Accessible.name: "Xóa tìm kiếm"
                    background: Rectangle { color: "transparent" }
                    contentItem: Label {
                        text: "×"
                        font.pixelSize: 16
                        color: Theme.muted
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                    }
                    onClicked: { search.clear(); search.forceActiveFocus() }
                }
            }
            StudioComboBox {
                id: order
                objectName: "projectOrder"
                model: ["Gần đây", "Tên A–Z"]
                Layout.preferredWidth: 132
            }
            StudioButton {
                id: compact
                objectName: "compactView"
                checkable: true
                text: checked ? "Dạng lưới" : "Danh sách"
                Layout.preferredWidth: 102
            }
        }

        // Project Grid / List
        GridView {
            id: grid
            objectName: "projectGrid"
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            cellWidth: compact.checked ? width : width / Math.max(1, Math.floor(width / 276))
            cellHeight: compact.checked ? 96 : Math.round((cellWidth - 16) * 9 / 16) + 78
            model: home.items
            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

            delegate: AbstractButton {
                id: card
                width: grid.cellWidth - 14
                height: grid.cellHeight - 14
                text: modelData.name
                hoverEnabled: true
                padding: 7
                onClicked: home.controls.store.open(modelData.file)

                StudioButton {
                    id: delBtn
                    z: 3
                    anchors.top: parent.top
                    anchors.right: parent.right
                    anchors.margins: compact.checked ? 26 : 12
                    implicitWidth: 56
                    implicitHeight: 28
                    text: "Xóa"
                    danger: true
                    visible: card.hovered || card.visualFocus || delBtn.hovered || compact.checked
                    Accessible.name: "Xóa dự án " + card.text
                    onClicked: {
                        confirmDelete.projectFile = modelData.file
                        confirmDelete.projectName = card.text
                        confirmDelete.open()
                    }
                }

                background: Rectangle {
                    color: card.hovered ? Theme.panelRaised : Theme.panel
                    radius: 10
                    border.width: 1
                    border.color: card.hovered || card.visualFocus ? Theme.accentBorder : Theme.borderSubtle
                }

                contentItem: Item {
                    Rectangle {
                        id: poster
                        width: compact.checked ? 132 : parent.width
                        height: compact.checked ? parent.height : parent.height - 52
                        color: Theme.surface
                        radius: 7
                        clip: true
                        Label {
                            anchors.centerIn: parent
                            visible: cover.status !== Image.Ready
                            text: "▶"
                            font.pixelSize: 20
                            color: Theme.muted
                        }
                        Image {
                            id: cover
                            sourceSize.width: 480
                            cache: false
                            anchors.fill: parent
                            source: modelData.thumb
                            fillMode: Image.PreserveAspectFit
                            asynchronous: true
                        }
                        Rectangle {
                            anchors.right: parent.right
                            anchors.bottom: parent.bottom
                            anchors.margins: 6
                            implicitWidth: durText.implicitWidth + 10
                            implicitHeight: 20
                            radius: 5
                            color: "#cc0b0e14"
                            Label {
                                id: durText
                                anchors.centerIn: parent
                                text: modelData.duration
                                color: "white"
                                font.family: "Consolas"
                                font.pixelSize: 11
                            }
                        }
                    }
                    Column {
                        x: compact.checked ? poster.width + 16 : 6
                        y: compact.checked ? (parent.height - height) / 2 : poster.height + 8
                        width: parent.width - x - (compact.checked ? 92 : 6)
                        spacing: 3
                        Label {
                            width: parent.width
                            text: modelData.name
                            textFormat: Text.PlainText
                            font.bold: true
                            color: Theme.text
                            elide: Text.ElideMiddle
                        }
                        Label {
                            width: parent.width
                            text: modelData.resolution + "   ·   " + modelData.date
                            elide: Text.ElideRight
                            color: Theme.muted
                            font.pixelSize: 12
                        }
                    }
                }
            }

            Column {
                anchors.centerIn: parent
                visible: !grid.count
                spacing: 8
                Label {
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: home.query ? "Không tìm thấy dự án phù hợp" : "Chưa có dự án gần đây"
                    color: Theme.textSecondary
                    font.bold: true
                    font.pixelSize: 16
                }
                Label {
                    anchors.horizontalCenter: parent.horizontalCenter
                    color: Theme.muted
                    text: home.query ? "Thử từ khóa khác hoặc xóa bộ lọc tìm kiếm." : "Nhập một tệp video để bắt đầu dự án đầu tiên."
                }
            }
        }
    }

    DropArea {
        anchors.fill: parent
        onDropped: drop => { if (home.controls.store && drop.hasUrls && drop.urls.length === 1) home.controls.store.open(drop.urls[0]) }
        Rectangle {
            anchors.fill: parent
            anchors.margins: 10
            radius: 14
            visible: parent.containsDrag
            color: "#2b4c8dff"
            border.color: Theme.accent
            border.width: 2
        }
    }
}
