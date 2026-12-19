import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtMultimedia
import CapCap

Rectangle {
    id: viewer
    required property var controls
    color: Theme.surface

    component TrackSlider: Slider {
        id: slider
        implicitHeight: 22
        leftPadding: 6
        rightPadding: 6
        hoverEnabled: true
        background: Rectangle {
            x: slider.leftPadding
            y: (slider.height-height)/2
            width: slider.availableWidth
            height: 4
            radius: 2
            color: Theme.border
            Rectangle { width: parent.width * slider.visualPosition; height: 4; radius: 2; color: Theme.accent }
        }
        handle: Rectangle {
            width: slider.hovered || slider.pressed ? 14 : 11
            height: width
            radius: width/2
            x: slider.leftPadding + slider.visualPosition * (slider.availableWidth-width)
            y: (slider.height-height)/2
            color: slider.enabled ? "#d0e4ff" : Theme.muted
            border.width: 1
            border.color: Theme.accent
        }
    }

    property var edits: []
    property int activeClip: 0
    readonly property int sourceLength: player.duration
    readonly property var clips: {
        let offset = 0
        const rows = edits.length ? edits : (sourceLength ? [{start:0,end:sourceLength}] : [])
        return rows.map(c => {
            const row = {start:c.start, end:c.end, offset:offset}
            offset += c.end - c.start
            return row
        })
    }
    readonly property var clip: clips[activeClip] || null
    readonly property int duration: clips.reduce((sum,c) => sum + c.end - c.start, 0)
    readonly property int position: clip ? clip.offset + Math.max(0, Math.min(player.position,clip.end)-clip.start) : 0
    function locate(ms) {
        return Math.max(0, clips.findIndex(c => ms < c.offset + c.end - c.start || c === clips[clips.length-1]))
    }
    function resetSequence(rows) {
        pause()
        activeClip = 0
        edits = rows || []
        if (seekable) seek(0)
    }
    Connections {
        target: viewer.controls
        function onProjectChanged() { viewer.resetSequence(viewer.controls.project?.clips || []) }
    }
    readonly property bool seekable: player.seekable && duration > 0
    readonly property bool ready: visible && !controls.typing && duration > 0 && !player.error
    readonly property bool playing: player.playbackState === MediaPlayer.PlayingState
    readonly property string voicePath: controls.workspace.voicePath || ""
    property bool hearVoice: true
    readonly property bool voiceReady: !!voicePath && !voicePlayer.error && voicePlayer.seekable
    readonly property bool mixing: hearVoice && voiceReady && position < voicePlayer.duration
    onVoicePathChanged: hearVoice = true
    onPlayingChanged: syncVoice(true)
    onMixingChanged: syncVoice(true)
    function syncVoice(force) {
        if (!voicePlayer) return
        if (!mixing || !playing) {
            if (voicePlayer.playing) voicePlayer.pause()
            return
        }
        if (force || Math.abs(voicePlayer.position - position) > 150)
            voicePlayer.position = position
        if (!voicePlayer.playing) voicePlayer.play()
    }
    Timer {
        interval: 500
        repeat: true
        running: viewer.playing && viewer.mixing
        onTriggered: viewer.syncVoice(false)
    }
    MediaPlayer {
        id: voicePlayer
        objectName: "studioVoice"
        source: viewer.voicePath ? viewer.controls.store.localFileUrl(viewer.voicePath) : ""
        playbackRate: player.playbackRate
        audioOutput: AudioOutput {
            muted: sound.muted || viewer.controls.hidden(3)
            device: sound.device
            volume: volumeSlider.value
        }
        onErrorOccurred: (error, message) => viewer.controls.jobs.logLine("Không phát được giọng dịch · " + message)
    }
    function clock(ms) {
        const n = Math.floor(ms / 1000)
        return [Math.floor(n / 3600), Math.floor(n / 60) % 60, n % 60]
            .map(v => String(v).padStart(2, "0")).join(":")
    }
    function pause() { if (playing) player.pause() }
    function seek(ms) {
        if (!seekable) return
        const target = Math.round(Math.max(0, Math.min(ms, duration)))
        activeClip = locate(target)
        player.position = clip.start + target - clip.offset
        if (voiceReady) voicePlayer.position = Math.min(target, voicePlayer.duration)
    }
    function toggle() {
        if (!ready) return
        if (playing) player.pause()
        else {
            if (position >= duration) seek(0)
            player.play()
        }
    }
    onVisibleChanged: if (!visible) pause()
    Shortcut { sequence: "Space"; enabled: viewer.ready; onActivated: viewer.toggle() }
    Shortcut { sequence: "Left"; enabled: viewer.ready; onActivated: viewer.seek(viewer.position - 5000) }
    Shortcut { sequence: "Right"; enabled: viewer.ready; onActivated: viewer.seek(viewer.position + 5000) }
    Shortcut { sequence: "Home"; enabled: viewer.ready; onActivated: viewer.seek(0) }
    Shortcut { sequence: "M"; enabled: viewer.ready; onActivated: sound.muted = !sound.muted }
    MediaDevices {
        id: devices
        onAudioOutputsChanged: deviceList.currentIndex = 0
    }
    MediaPlayer {
        id: player
        onSeekableChanged: if (player.seekable && viewer.clip) player.position = viewer.clip.start
        onPositionChanged: {
            if (!viewer.playing || !viewer.clip || player.position < viewer.clip.end || viewer.clip.end === player.duration) return
            if (viewer.activeClip + 1 < viewer.clips.length) {
                const next = viewer.clips[viewer.activeClip+1]
                const contiguous = next.start === viewer.clip.end
                viewer.activeClip++
                if (!contiguous) player.position = next.start
            } else if (viewer.clip.end < duration) {
                pause()
                player.position = viewer.clip.end
            }
        }
        onMediaStatusChanged: {
            if (mediaStatus === MediaPlayer.EndOfMedia && viewer.activeClip+1 < viewer.clips.length) {
                viewer.activeClip++
                player.position = viewer.clip.start
                play()
            }
        }
        objectName: "studioPlayer"
        source: viewer.controls.project ? viewer.controls.project.sourceUrl : ""
        videoOutput: surface
        audioOutput: AudioOutput {
            id: sound
            objectName: "studioSound"
            volume: viewer.controls.hidden(3) ? 0 : volumeSlider.value * (viewer.mixing ? viewer.controls.pipeline.sourceVolume : 1)
            device: deviceList.currentIndex > 0 && deviceList.currentIndex <= devices.audioOutputs.length
                ? devices.audioOutputs[deviceList.currentIndex - 1] : devices.defaultAudioOutput
        }
    }

    // Video Stage
    Rectangle {
        anchors.fill: parent
        anchors.topMargin: 42
        anchors.bottomMargin: 66
        color: "#07090d"
        Item {
            id: footage
            transform: Scale {
                origin.x: footage.width/2; origin.y: footage.height/2
                xScale: viewer.controls.workspace.mirror ? -1 : 1
                yScale: viewer.controls.workspace.flipVertical ? -1 : 1
            }
            anchors.fill: parent
            VideoOutput { id: surface; visible: !viewer.controls.hidden(0); anchors.fill: parent }
            Image {
                id: poster
                cache: false
                sourceSize.width: 1920
                anchors.fill: parent
                fillMode: Image.PreserveAspectFit
                source: viewer.controls.project ? viewer.controls.project.thumb : ""
                visible: !viewer.controls.hidden(0) && !player.error && !player.position && !viewer.playing
            }
            TapHandler { onTapped: viewer.toggle() }
        }
        LayerCanvas {
            app: viewer.controls
            sourceItem: footage
            width: poster.visible && poster.paintedWidth ? poster.paintedWidth : surface.contentRect.width
            height: poster.visible && poster.paintedHeight ? poster.paintedHeight : surface.contentRect.height
            anchors.centerIn: parent
        }
        Label {
            anchors.centerIn: parent
            width: parent.width - 30
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.Wrap
            color: Theme.muted
            text: player.error ? player.errorString : !viewer.controls.project ? "Chưa có video" : ""
        }
    }

    // Preview Header Toolbar
    Rectangle {
        anchors.top: parent.top
        anchors.left: parent.left
        anchors.right: parent.right
        height: 42
        color: Theme.panel
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.borderSubtle }

        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: 12
            anchors.rightMargin: 10
            spacing: 6

            Label {
                visible: !viewer.voicePath
                text: "Xem trước"
                font.bold: true
                font.pixelSize: 13
                color: Theme.textSecondary
            }
            StudioCheckBox {
                objectName: "previewVoice"
                visible: !!viewer.voicePath
                enabled: viewer.voiceReady
                text: voicePlayer.error ? "Lỗi giọng" : "Nghe lồng tiếng"
                focusPolicy: Qt.NoFocus
                checked: viewer.hearVoice
                onToggled: viewer.hearVoice = checked
                ToolTip.visible: hovered
                ToolTip.text: "Bật hoặc tắt giọng dịch khi xem trước"
            }
            Item { Layout.fillWidth: true }
            StudioButton {
                objectName: "flipVideo"
                text: (viewer.controls.workspace.mirror || viewer.controls.workspace.flipVertical) ? "Lật (Đang bật) ▾" : "Lật khung ▾"
                checked: !!viewer.controls.workspace.mirror || !!viewer.controls.workspace.flipVertical
                enabled: !!viewer.controls.project && !viewer.controls.lockedTrack(0)
                flat: true
                implicitHeight: 28
                focusPolicy: Qt.NoFocus
                onClicked: flips.open()
                Menu {
                    id: flips
                    y: parent.height + 2
                    background: Rectangle {
                        implicitWidth: 150
                        color: "#171d2a"
                        radius: 8
                        border.color: Theme.borderStrong
                    }
                    MenuItem {
                        text: (viewer.controls.workspace.mirror ? "✓  " : "    ") + "Lật ngang"
                        onTriggered: viewer.controls.flip("mirror")
                    }
                    MenuItem {
                        text: (viewer.controls.workspace.flipVertical ? "✓  " : "    ") + "Lật dọc"
                        onTriggered: viewer.controls.flip("flipVertical")
                    }
                }
            }
            StudioComboBox {
                id: deviceList
                objectName: "outputDevices"
                Layout.preferredWidth: Math.min(210, Math.max(110, viewer.width - 340))
                Layout.minimumWidth: 100
                implicitHeight: 28
                focusPolicy: Qt.NoFocus
                model: ["Âm thanh hệ thống"].concat(devices.audioOutputs.map(d => d.description))
                displayText: currentIndex > 0 ? currentText : "Âm thanh hệ thống"
                ToolTip.visible: hovered
                ToolTip.text: sound.device.description
            }
            StudioButton {
                flat: true
                implicitHeight: 28
                focusPolicy: Qt.NoFocus
                text: viewer.controls.focusView ? "Thu nhỏ · F11" : "Toàn khung · F11"
                onClicked: viewer.controls.focusView = !viewer.controls.focusView
            }
        }
    }

    // Bottom Transport Controls
    Rectangle {
        anchors.bottom: parent.bottom
        anchors.left: parent.left
        anchors.right: parent.right
        height: 66
        color: Theme.panel
        Rectangle { anchors.top: parent.top; width: parent.width; height: 1; color: Theme.borderSubtle }

        ColumnLayout {
            anchors.fill: parent
            anchors.leftMargin: 10
            anchors.rightMargin: 10
            anchors.bottomMargin: 4
            spacing: 0

            TrackSlider {
                id: scrub
                Layout.fillWidth: true
                focusPolicy: Qt.NoFocus
                enabled: viewer.seekable
                to: Math.max(1, viewer.duration)
                value: viewer.position
                onMoved: viewer.seek(value)
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: 4
                Rectangle {
                    implicitWidth: timeRow.implicitWidth + 14
                    implicitHeight: 26
                    radius: 6
                    color: Theme.surface
                    border.color: Theme.borderSubtle
                    Row {
                        id: timeRow
                        anchors.centerIn: parent
                        Label { text: viewer.clock(viewer.position); font.family: "Consolas"; font.pixelSize: 12; color: "#8eb8ff" }
                        Label { text: " / " + viewer.clock(viewer.duration); visible: viewer.width > 510; font.family: "Consolas"; font.pixelSize: 12; color: Theme.muted }
                    }
                }

                Item { Layout.fillWidth: true }

                StudioComboBox {
                    visible: viewer.width > 640
                    Layout.preferredWidth: 78
                    implicitHeight: 28
                    focusPolicy: Qt.NoFocus
                    model: ["0.5×","0.75×","1×","1.25×","1.5×","2×"]
                    currentIndex: 2
                    onActivated: player.playbackRate = [0.5,0.75,1,1.25,1.5,2][currentIndex]
                }

                StudioButton {
                    implicitWidth: 42
                    implicitHeight: 28
                    text: "−5s"
                    flat: true
                    focusPolicy: Qt.NoFocus
                    enabled: viewer.seekable
                    onClicked: viewer.seek(viewer.position - 5000)
                }
                Button {
                    implicitWidth: 44
                    implicitHeight: 30
                    hoverEnabled: true
                    focusPolicy: Qt.NoFocus
                    enabled: viewer.ready
                    opacity: enabled ? 1.0 : 0.45
                    Accessible.name: viewer.playing ? "Tạm dừng" : "Phát"
                    background: Rectangle {
                        radius: 15
                        color: parent.down ? Theme.accentPressed : parent.hovered ? Theme.accentHover : Theme.accent
                    }
                    contentItem: Label {
                        text: viewer.playing ? "Ⅱ" : "▶"
                        color: "white"
                        font.bold: true
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                    }
                    onClicked: viewer.toggle()
                }
                StudioButton {
                    implicitWidth: 42
                    implicitHeight: 28
                    text: "+5s"
                    flat: true
                    focusPolicy: Qt.NoFocus
                    enabled: viewer.seekable
                    onClicked: viewer.seek(viewer.position + 5000)
                }

                Item { Layout.fillWidth: true }

                StudioButton {
                    implicitWidth: 66
                    implicitHeight: 28
                    text: sound.muted ? "Bật âm" : "Tắt âm"
                    checked: sound.muted
                    flat: true
                    focusPolicy: Qt.NoFocus
                    onClicked: sound.muted = !sound.muted
                }
                TrackSlider {
                    id: volumeSlider
                    Layout.preferredWidth: viewer.width < 500 ? 50 : 80
                    Layout.minimumWidth: 36
                    focusPolicy: Qt.NoFocus
                    value: 0.7
                    onMoved: sound.muted = false
                }
            }
        }
    }
}
