import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtMultimedia
import CapCap

StudioDialog {
    id: picker
    objectName: "ocrAreaDialog"
    required property var host
    property bool loadingFrame: false
    parent: Overlay.overlay
    anchors.centerIn: parent
    modal: true
    focus: true
    width: Math.min(980, host.width - 40)
    height: Math.min(720, host.height - 40)
    title: "Khoanh vùng quét chữ (OCR) trên video"

    property rect area: Qt.rect(0, 0.75, 1, 0.25)
    property string failure: ""

    onAboutToShow: {
        host.playerView.pause()
        failure = ""
        const r = host.workspace.ocrRect
        area = r?.length === 4 ? Qt.rect(...r) : Qt.rect(0, 0.75, 1, 0.25)
        loadingFrame = true
        player.source = host.project.sourceUrl
    }
    onClosed: player.source = ""

    function saveArea() {
        const ws = Object.assign({}, host.workspace, {ocrRect: [area.x, area.y, area.width, area.height], ocrRegion: "custom"})
        if (!host.store.saveContext(ws)) { failure = "Không lưu được vùng OCR."; return }
        host.workspace = ws
        close()
    }

    MediaPlayer {
        id: player
        videoOutput: video
        onMediaStatusChanged: if (picker.loadingFrame && mediaStatus === MediaPlayer.LoadedMedia) {
            picker.loadingFrame = false
            const v = picker.host.playerView
            pause()
            position = Math.max(0, v.clip ? v.clip.start + v.position - v.clip.offset : 0)
        }
    }

    contentItem: ColumnLayout {
        spacing: 10
        Label {
            text: "Kéo chuột để khoanh vùng phụ đề gốc. Kéo bên trong khung để di chuyển hoặc kéo 4 góc để chỉnh kích thước."
            color: Theme.textSecondary
            wrapMode: Text.Wrap
            Layout.fillWidth: true
        }
        Rectangle {
            color: "#07090e"
            radius: 8
            border.color: Theme.borderSubtle
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true

            VideoOutput { id: video; anchors.fill: parent }

            Item {
                id: frame
                x: video.contentRect.x; y: video.contentRect.y
                width: video.contentRect.width; height: video.contentRect.height
                clip: true

                Rectangle {
                    id: box
                    x: picker.area.x * frame.width; y: picker.area.y * frame.height
                    width: picker.area.width * frame.width; height: picker.area.height * frame.height
                    color: "#224c8dff"
                    border.color: "#72c2ff"; border.width: 2
                    Repeater {
                        model: 4
                        Rectangle {
                            x: (index % 2 ? box.width : 0) - 5
                            y: (index > 1 ? box.height : 0) - 5
                            width: 10; height: 10; radius: 3; color: "white"
                            border.color: Theme.accent
                        }
                    }
                }

                MouseArea {
                    id: drag
                    objectName: "ocrAreaCanvas"
                    anchors.fill: parent
                    hoverEnabled: true
                    property point start
                    property rect prior
                    property bool moving
                    function corner(x,y) {
                        const right = Math.abs(x-box.x-box.width)<10
                        const bottom = Math.abs(y-box.y-box.height)<10
                        if ((!right && Math.abs(x-box.x)>=10) || (!bottom && Math.abs(y-box.y)>=10)) return -1
                        return (right ? 1 : 0) + (bottom ? 2 : 0)
                    }
                    function inside(x,y) { return x>box.x && x<box.x+box.width && y>box.y && y<box.y+box.height }
                    cursorShape: corner(mouseX,mouseY)>=0 ? Qt.SizeAllCursor : inside(mouseX,mouseY) ? Qt.OpenHandCursor : Qt.CrossCursor
                    onPressed: m => {
                        prior = picker.area
                        const c = corner(m.x,m.y)
                        moving = c<0 && inside(m.x,m.y) && !(m.modifiers & Qt.ShiftModifier)
                        start = c<0 ? Qt.point(m.x/width,m.y/height) :
                            Qt.point(prior.x+(c%2 ? 0 : prior.width),prior.y+(c>1 ? 0 : prior.height))
                    }
                    onPositionChanged: m => {
                        if (!pressed) return
                        const x = Math.max(0,Math.min(1,m.x/width)), y = Math.max(0,Math.min(1,m.y/height))
                        if (moving) {
                            picker.area = Qt.rect(Math.max(0,Math.min(1-prior.width,prior.x+x-start.x)),
                                Math.max(0,Math.min(1-prior.height,prior.y+y-start.y)),prior.width,prior.height)
                        } else if (Math.abs(x-start.x)*width>=10 && Math.abs(y-start.y)*height>=8) {
                            picker.area = Qt.rect(Math.min(x,start.x),Math.min(y,start.y),Math.abs(x-start.x),Math.abs(y-start.y))
                        }
                    }
                    onCanceled: picker.area = prior
                }
            }
        }
        RowLayout {
            spacing: 10
            Label { text: picker.host.playerView.clock(player.position); font.family: "Consolas"; color: "#8eb8ff" }
            StudioSlider { Layout.fillWidth: true; from: 0; to: Math.max(1, player.duration - 1); value: player.position; onMoved: player.position = Math.round(value) }
            Label { text: Math.round(picker.area.width*100) + "% × " + Math.round(picker.area.height*100) + "%"; font.family: "Consolas"; color: Theme.textSecondary }
        }
        RowLayout {
            spacing: 8
            Label { Layout.fillWidth: true; elide: Text.ElideRight; text: picker.failure || player.errorString || "Giữ Shift + kéo chuột để vẽ lại khung mới đè lên vùng hiện tại."; color: Theme.muted; font.pixelSize: 12 }
            StudioButton { text: "Hủy"; onClicked: picker.close() }
            StudioButton { text: "Lưu vùng quét này"; highlighted: true; enabled: !player.error && frame.width>0 && player.duration>0; onClicked: picker.saveArea() }
        }
    }
}
