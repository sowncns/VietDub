import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtCore
import CapCap

Popup {
    id: consent
    objectName: "trainingConsent"
    parent: Overlay.overlay
    anchors.centerIn: parent
    width: Math.min(480, parent.width - 48)
    padding: 24
    modal: true
    focus: true
    closePolicy: Popup.CloseOnEscape
    Settings { id: prefs; category: "Privacy" }
    // A changed data scope must ask again instead of inheriting consent.
    property string decision: prefs.value("subtitleTrainingV3", prefs.value("subtitleTrainingV2", prefs.value("subtitleTrainingV1", "")) === "decline" ? "decline" : "")
    readonly property bool sharingAllowed: decision === "allow"
    function askOnce() {
        if (!sharingAllowed && decision !== "decline") open()
    }
    function choose(allow) {
        decision = allow ? "allow" : "decline"
        prefs.setValue("subtitleTrainingV3", decision)
        prefs.sync()
        close()
    }
    background: Rectangle { color: Theme.panel; border.color: Theme.border; radius: 16 }
    Overlay.modal: Rectangle { color: "#b310131b" }
    contentItem: ColumnLayout {
        spacing: 14
        Label {
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            horizontalAlignment: Text.AlignHCenter
            font.pixelSize: 16
            font.bold: true
            text: "Bạn có đồng ý gửi phụ đề gốc, câu trước và sau, bản dịch AI (kể cả khi dùng API key riêng), bản sửa và phong cách dịch cho VietDub sau khi xuất video để train AI không?"
        }
        RowLayout {
            Layout.topMargin: 4
            Layout.fillWidth: true
            uniformCellSizes: true
            spacing: 10
            Choice { objectName: "declineTraining"; text: "Không chia sẻ"; onClicked: consent.choose(false) }
            Choice { objectName: "allowTraining"; text: "Đồng ý"; onClicked: consent.choose(true) }
        }
    }
    component Choice: Button {
        Layout.fillWidth: true
        implicitHeight: 38
        background: Rectangle {
            radius: 8
            border.color: parent.visualFocus ? Theme.accent : Theme.border
            color: parent.down ? Theme.accentSoft : parent.hovered ? Theme.border : Theme.panelRaised
        }
    }
}
