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
    background: Rectangle { color: Theme.panel; border.width: 1; border.color: Theme.borderStrong; radius: 16 }
    Overlay.modal: Rectangle { color: "#bf090c12" }
    contentItem: ColumnLayout {
        spacing: 12
        Label {
            Layout.fillWidth: true
            text: "Cải thiện chất lượng dịch AI"
            font.pixelSize: 17
            font.bold: true
            horizontalAlignment: Text.AlignHCenter
        }
        Label {
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            horizontalAlignment: Text.AlignHCenter
            color: Theme.textSecondary
            text: "Bạn có đồng ý chia sẻ phụ đề gốc, ngữ cảnh câu liền kề, bản dịch AI, bản chỉnh sửa và phong cách dịch cho VietDub sau khi xuất video để huấn luyện cải thiện AI không?"
        }
        RowLayout {
            Layout.topMargin: 6
            Layout.fillWidth: true
            uniformCellSizes: true
            spacing: 10
            StudioButton { objectName: "declineTraining"; Layout.fillWidth: true; implicitHeight: 38; text: "Không chia sẻ"; onClicked: consent.choose(false) }
            StudioButton { objectName: "allowTraining"; Layout.fillWidth: true; implicitHeight: 38; highlighted: true; text: "Đồng ý chia sẻ"; onClicked: consent.choose(true) }
        }
    }
}
