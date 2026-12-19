"""Exercise the QML shell without launching the legacy editor."""
import os
import json
import shutil
import sys
import ctypes
import wave
from pathlib import Path
from tempfile import TemporaryDirectory, gettempdir
from statistics import median

os.environ["QT_QPA_PLATFORM"] = "offscreen"
if "WINDIR" in os.environ:
    os.environ["QT_QPA_FONTDIR"] = str(Path(os.environ["WINDIR"]) / "Fonts")
os.environ.setdefault("TEMP", gettempdir())
os.environ["QT_QUICK_CONTROLS_STYLE"] = "Basic"
os.environ.setdefault("QSG_RHI_BACKEND", "software")
from PySide6.QtCore import Qt, QPoint, QObject, QUrl, Slot, Signal, Property
from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput, QMediaDevices
from PySide6.QtGui import QGuiApplication, QWheelEvent
from PySide6.QtQuick import QQuickWindow
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtTest import QTest

app = QGuiApplication([])
app.setOrganizationName("CapCapTests")
app.setApplicationName("Layout")
class EditStore(QObject):
    translationPresets = Property("QVariantList", lambda self: json.loads(
        (Path(__file__).resolve().parents[1]/"app/translation/prompts/translation_prompt_presets.json").read_text(encoding="utf8")),constant=True)
    memory = {}
    @Slot(str, result=QUrl)
    def localFileUrl(self, path):
        return QUrl.fromLocalFile(path)

    @Slot(result="QVariantMap")
    def readMemory(self):
        return self.memory
    @Slot("QVariantList",result=bool)
    def updateMemory(self, changes):
        for change in changes:
            if self.memory.get(change["key"],"") != change["before"]:
                return False
            if change["after"]:
                self.memory[change["key"]] = change["after"]
            else:
                self.memory.pop(change["key"],None)
        return True
    resourceProgress = Signal("QVariantMap")
    apiKeyFinished = Signal(int, bool, bool)
    @Slot(int, "QVariantMap")
    def apiKeyAction(self, request, opts):
        if not hasattr(self, "vault"):
            self.vault = set()
        account = (opts["provider"], opts["base"])
        if opts["action"] == "save":
            self.vault.add(account)
        elif opts["action"] == "delete":
            self.vault.discard(account)
        self.apiKeyFinished.emit(request, True, account in self.vault)
    @Slot()
    def stopSharing(self):
        self.stoppedSharing = True
    @Slot()
    def refreshVoices(self):
        self.refreshed = True
    progress = Signal(str)
    completed = Signal("QVariantMap")
    catalog = Property("QVariantMap", lambda self: {"test": "Giọng thử"}, constant=True)
    @Slot()
    def cancel(self):
        self.completed.emit(dict(error="Đã hủy"))
    @Slot(str, "QVariantMap", QUrl)
    def run(self, task, options, source):
        self.calls.append((task, options))
        self.progress.emit("Đang thử " + task)
    opened = Signal("QVariantMap")
    failed = Signal(str)
    busy = Property(bool,lambda self: False,constant=True)
    recent = Property("QVariantList", lambda self: [
        dict(name=name, thumb="", duration="00:00:12", resolution="640 × 360", date="12/12/2026", file="")
        for name in ("Đường về", "Ánh sáng")
    ], constant=True)
    @Slot("QVariantMap",result=bool)
    def saveContext(self, workspace):
        self.workspace = workspace
        return True
    @Slot("QVariantList",result=bool)
    def saveLayers(self, rows):
        self.saved = rows
        return True

    @Slot("QVariantList", int, int, int, int, result="QVariantList")
    def edit(self, rows, limit, op, index, value):
        library = (Path(os.environ["LOCALAPPDATA"]) / "CapCapQt/build-studio/studio_edits.dll"
                   if os.name == "nt" else Path(os.getenv("STUDIO_EDITS_LIB", Path.home() / "CapCap/build-studio/libstudio_edits.so")))
        edit = ctypes.CDLL(str(library)).edit_clips
        edit.argtypes = [ctypes.POINTER(ctypes.c_int), ctypes.c_size_t, ctypes.c_int,
                         ctypes.c_int, ctypes.c_size_t, ctypes.c_int]
        edit.restype = ctypes.c_size_t
        values = (ctypes.c_int * (2 * len(rows) + 2))()
        for i, row in enumerate(rows):
            values[i*2:i*2+2] = [row["start"],row["end"]]
        count = edit(values, len(rows), limit, op, index, value)
        return [dict(start=values[2*i],end=values[2*i+1]) for i in range(count)]

with TemporaryDirectory() as root:
    module = Path(root) / "CapCap"
    module.mkdir()
    entries = ["module CapCap"]
    shutil.copy(Path(__file__).with_name("qml") / "components/vietdub.png", module)
    for file in Path(__file__).with_name("qml").rglob("*.qml"):
        shutil.copy(file, module)
        prefix = "singleton " if file.stem == "Theme" else ""
        entries.append(f"{prefix}{file.stem} 1.0 {file.name}")
    (module / "qmldir").write_text("\n".join(entries))
    from PySide6.QtCore import QSettings
    QSettings().remove("Privacy")
    engine = QQmlApplicationEngine()
    engine.warnings.connect(lambda messages: print(*[m.toString() for m in messages]))
    engine.addImportPath(root)
    engine.loadFromModule("CapCap", "Main")
    window = engine.rootObjects()[0]
    mode = window.findChild(QObject, "performanceMode")
    assert mode and mode.property("count") == 5
    previous = mode.property("currentIndex")
    for selection in (4, previous):
        mode.setProperty("currentIndex", selection)
        mode.activated.emit(selection)
        QTest.qWait(650)
        assert int(QSettings().value("Performance/mode", 0)) == selection
    print("Performance settings OK")
    window.requestActivate()
    for width, height in [(1040, 600), (1280, 720), (1920, 1080)]:
        window.resize(width, height)
        QTest.qWait(100)
        for index in range(6):
            QTest.keyClick(window, Qt.Key_1 + index, Qt.AltModifier)
            assert window.property("tool") == index
        for key, prop in [(Qt.Key_BracketLeft, "showTools"), (Qt.Key_BracketRight, "showProps")]:
            for expected in (False, True):
                QTest.keyClick(window, key, Qt.ControlModifier)
                assert window.property(prop) == expected
        QTest.keyClick(window, Qt.Key_F11)
        assert window.property("focusView")
        QTest.keyClick(window, Qt.Key_Escape)
        QTest.qWait(60)
        assert not window.property("focusView")
        for name, delta in [("toolsPane", QPoint(35, 0)), ("tracksPane", QPoint(0, -28))]:
            pane = window.findChild(QObject, name)
            before = pane.width() if delta.x() else pane.height()
            start = pane.mapToScene(QPoint(int(before)+2, 90) if delta.x() else QPoint(300, -2)).toPoint()
            QTest.mousePress(window, Qt.LeftButton, Qt.NoModifier, start)
            QTest.mouseMove(window, start + delta, 30)
            QTest.mouseRelease(window, Qt.LeftButton, Qt.NoModifier, start + delta)
            QTest.qWait(50)
            assert (pane.width() if delta.x() else pane.height()) > before, name
        shot = window.grabWindow()
        assert not shot.isNull()
        shot.scaledToWidth(850).save(str(Path(os.environ["TEMP"]) / f"capcap-layout-{width}.png"))
        print(width, height, "OK")
    if len(sys.argv) > 1:
        source = Path(sys.argv[1]).resolve(strict=True)
        voice_file = str(Path(root) / "voice.wav")
        manual_file = str(Path(root) / "manual.wav")
        for path in (voice_file, manual_file):
            with wave.open(path, "wb") as wav:
                wav.setparams((1, 2, 16000, 0, "NONE", ""))
                wav.writeframes(bytes(32000))
        player = window.findChild(QMediaPlayer, "studioPlayer")
        audio = window.findChild(QAudioOutput, "studioSound")
        devices = window.findChild(QObject, "outputDevices")
        audio.setMuted(True)
        window.setProperty("project", {"sourceUrl": QUrl.fromLocalFile(str(source)), "resolution":"640 × 360",
                           "name": source.stem, "video": str(source), "thumb": ""})
        def wait_until(condition):
            for _ in range(200):
                QTest.qWait(50)
                if condition():
                    return
            raise AssertionError((player.errorString(), player.position(), player.mediaStatus()))
        wait_until(lambda: player.isSeekable() and player.hasAudio() and player.hasVideo())
        QTest.keyClick(window, Qt.Key_Space)
        wait_until(lambda: player.position() > 300 and player.videoSink().videoFrame().isValid())
        QTest.keyClick(window, Qt.Key_Space)
        wait_until(lambda: player.playbackState() == QMediaPlayer.PausedState)
        paused = player.position()
        QTest.qWait(200)
        assert player.position() == paused
        QTest.keyClick(window, Qt.Key_Right)
        wait_until(lambda: abs(player.position() - paused - 5000) < 150)
        outputs = QMediaDevices.audioOutputs()
        for i, output in enumerate(outputs):
            devices.setProperty("currentIndex", i + 1)
            QTest.qWait(100)
            assert audio.device().id() == output.id()
            assert abs(player.position() - paused - 5000) < 150
        devices.setProperty("currentIndex", 0)
        assert audio.device().id() == QMediaDevices.defaultAudioOutput().id()
        QTest.keyClick(window, Qt.Key_Home)
        wait_until(lambda: player.position() < 100)
        QTest.keyClick(window, Qt.Key_Space)
        wait_until(lambda: player.position() > 250)
        window.setProperty("home", True)
        wait_until(lambda: player.playbackState() == QMediaPlayer.PausedState)
        print("Playback OK", player.duration(), "ms, outputs:", len(outputs))
        store = EditStore()
        window.setProperty("store", store)
        window.setProperty("home", False)
        timeline = window.findChild(QObject, "tracksPane")
        slider = window.findChild(QObject, "timelineZoom")
        QTest.mouseClick(window,Qt.LeftButton,Qt.NoModifier,slider.mapToScene(QPoint(46,12)).toPoint())
        QTest.qWait(80)
        assert timeline.property("zoom") > 1
        QTest.mouseClick(window,Qt.LeftButton,Qt.NoModifier,slider.mapToScene(QPoint(5,12)).toPoint())
        QTest.qWait(80)
        assert timeline.property("zoom") == 1
        lane = window.findChild(QObject,"timelineLane")
        point = lane.mapToScene(QPoint(225,40))
        for delta,factor in [(120,2),(120,4),(-120,2),(-120,1)]:
            event = QWheelEvent(point,window.mapToGlobal(point.toPoint()),QPoint(),QPoint(0,delta),
                                Qt.NoButton,Qt.NoModifier,Qt.NoScrollPhase,False)
            app.sendEvent(window,event)
            QTest.qWait(60)
            assert timeline.property("zoom")==factor
            assert abs(lane.property("contentX")-(factor-1)*225)<2
        player.setPosition(5000)
        QTest.qWait(150)
        print("Timeline",timeline.property("editable"),timeline.property("canSplit"),window.property("home"),player.position(),window.isActive())
        QTest.keyClick(window, Qt.Key_B, Qt.ControlModifier)
        QTest.qWait(100)
        assert timeline.property("selected") == 1
        QTest.keyClick(window, Qt.Key_Delete)
        QTest.qWait(100)
        assert timeline.property("selected") == 0
        QTest.keyClick(window, Qt.Key_Z, Qt.ControlModifier)
        QTest.qWait(100)
        assert timeline.property("selected") == 1
        QTest.keyClick(window, Qt.Key_Y, Qt.ControlModifier)
        QTest.qWait(100)
        assert timeline.property("selected") == 0
        print("Split, delete, undo and redo OK")
        QTest.keyClick(window, Qt.Key_Z, Qt.ControlModifier)
        QTest.qWait(100)
        def drag_clip(start, end, y=75, preview=False):
            a = timeline.mapToScene(QPoint(start, y)).toPoint()
            b = timeline.mapToScene(QPoint(end, y)).toPoint()
            QTest.mousePress(window, Qt.LeftButton, Qt.NoModifier, a)
            QTest.mouseMove(window,b,50)
            if preview:
                assert lane.property("moving") == 0 and lane.property("destination") == 1
                assert lane.property("displacement") > 0
            QTest.mouseRelease(window, Qt.LeftButton, Qt.NoModifier,b)
            QTest.qWait(100)
        def click_block(x, y, modifier=Qt.NoModifier):
            point = timeline.mapToScene(QPoint(x, y)).toPoint()
            QTest.mouseClick(window, Qt.LeftButton, modifier, point)
            QTest.qWait(60)
        player.setPosition(12000)
        QTest.qWait(150)
        QTest.keyClick(window, Qt.Key_B, Qt.ControlModifier)
        QTest.qWait(100)
        def starts():
            return [c["start"] for c in timeline.property("rows").toVariant()]
        assert starts() == [0,5000,12000], starts()
        timeline.setProperty("zoom", 2)
        QTest.qWait(60)
        start = lane.mapToScene(QPoint(35,40)).toPoint()
        edge = lane.mapToScene(QPoint(round(lane.width())-4,40)).toPoint()
        QTest.mousePress(window,Qt.LeftButton,Qt.NoModifier,start)
        QTest.mouseMove(window,edge,40)
        QTest.qWait(150)
        assert lane.property("contentX") > 0
        QTest.mouseRelease(window,Qt.LeftButton,Qt.NoModifier,edge)
        QTest.qWait(80)
        assert lane.property("dragOwner") is None
        QTest.keyClick(window,Qt.Key_Z,Qt.ControlModifier)
        timeline.setProperty("zoom", 1)
        lane.setProperty("contentX", 0)
        QTest.qWait(100)
        assert starts() == [0,5000,12000]
        scale = timeline.property("scaleMs")
        click_block(185,75)
        click_block(round(155+8000*scale),75,Qt.ShiftModifier)
        assert timeline.property("selectionCount") == 2
        drag_clip(185,round(timeline.width()-60))
        assert starts() == [12000,0,5000], starts()
        for _ in range(2):
            QTest.keyClick(window, Qt.Key_Z, Qt.ControlModifier)
            QTest.qWait(100)
        assert starts() == [0,5000]
        drag_clip(165,round(timeline.width()-60),preview=True)
        assert lane.property("moving") == -1
        QTest.keyClick(window, Qt.Key_Z, Qt.ControlModifier)
        QTest.qWait(100)
        drag_clip(165,round(timeline.width()-60),round(61+3.5*timeline.property("trackHeight")),True)
        assert timeline.property("selected")==1
        QTest.keyClick(window, Qt.Key_Home)
        wait_until(lambda: player.position()==5000)
        drag_clip(157,180)
        assert player.position()>5000
        trimmed = player.position()
        drag_clip(157, 142)
        assert 5000 <= player.position() < trimmed
        drag_clip(157, 172)
        player.setPosition(player.duration()-350)
        QTest.keyClick(window, Qt.Key_Space)
        wait_until(lambda: 60 < player.position()<3000 and player.isPlaying() and player.videoSink().videoFrame().isValid())
        player.pause()
        print("Reorder, trim and source-end transition OK")
        canvas = window.findChild(QObject,"layerCanvas")
        QTest.qWait(100)
        assert canvas.width() > 0 and canvas.height() > 0
        def correct_aspect():
            frame = player.videoSink().videoFrame().size()
            return frame.height()>0 and canvas.height()>0 and abs(canvas.width()/canvas.height()-frame.width()/frame.height()) < .01
        wait_until(correct_aspect)
        window.addLayer(0,"")
        window.change("caption","Chào Việt Nam")
        QTest.qWait(100)
        assert store.saved[0]["caption"] == "Chào Việt Nam"
        def cue_point(fraction):
            row = store.saved[0]
            ms = row["begin"] + (row["finish"] - row["begin"]) * fraction
            return timeline.mapToScene(QPoint(round(155 + ms * timeline.property("scaleMs")),
                round(60 + 1.5 * timeline.property("trackHeight")))).toPoint()
        def drag_cue(fraction, dx):
            start = cue_point(fraction)
            end = start + QPoint(dx,0)
            QTest.mousePress(window, Qt.LeftButton, Qt.NoModifier, start)
            QTest.mouseMove(window, end, 50)
            QTest.mouseRelease(window, Qt.LeftButton, Qt.NoModifier, end)
            QTest.qWait(80)
        initial = store.saved[0].copy()
        drag_cue(.5, 50)
        moved = store.saved[0].copy()
        assert moved["begin"] > initial["begin"] and moved["finish"]-moved["begin"] == 3000, moved
        drag_cue(.995, 40)
        assert store.saved[0]["finish"] > moved["finish"] and store.saved[0]["begin"] == moved["begin"]
        drag_cue(.005, -20)
        assert store.saved[0]["begin"] < moved["begin"]
        QTest.mouseDClick(window, Qt.LeftButton, Qt.NoModifier, cue_point(.5))
        QTest.qWait(150)
        field = window.findChild(QObject, "timelineCaption")
        assert field.hasActiveFocus()
        field.setProperty("text","Sửa trực tiếp")
        QTest.keyClick(window, Qt.Key_Return)
        QTest.qWait(150)
        assert store.saved[0]["caption"] == "Sửa trực tiếp",store.saved
        QTest.keyClick(window, Qt.Key_Delete)
        QTest.qWait(70)
        assert not store.saved
        for _ in range(5):
            QTest.keyClick(window, Qt.Key_Z, Qt.ControlModifier)
            QTest.qWait(60)
        assert store.saved[0] == initial,store.saved
        window.choose(0,True)
        QTest.qWait(100)
        print("Timeline subtitle move, resize, edit, delete and undo OK")
        window.addLayer(0,"")
        window.change("finish",12000)
        window.change("begin",9000)
        QTest.qWait(100)
        before_group = [dict(r) for r in store.saved]
        # A near miss should snap the first cue's end to the next cue.
        dx = round((9000 - before_group[0]["finish"]) * timeline.property("scaleMs")) - 3
        drag_cue(.5, dx)
        assert store.saved[0]["finish"] == 9000, store.saved
        QTest.keyClick(window, Qt.Key_Z, Qt.ControlModifier)
        QTest.qWait(100)
        window.choose(1,True)
        QTest.qWait(80)
        QTest.mouseClick(window, Qt.LeftButton, Qt.ControlModifier, cue_point(.5))
        assert timeline.property("multiple")
        drag_cue(.5, 50)
        shifts = [r["begin"]-old["begin"] for r,old in zip(store.saved,before_group)]
        assert shifts[0] == shifts[1] > 0, shifts
        QTest.keyClick(window, Qt.Key_Z, Qt.ControlModifier)
        QTest.qWait(80)
        assert store.saved == before_group
        for _ in range(3):
            QTest.keyClick(window, Qt.Key_Z, Qt.ControlModifier)
            QTest.qWait(60)
        assert store.saved == [initial],store.saved
        window.choose(0,True)
        QTest.qWait(100)
        print("Media and caption multi-select, move and undo OK")
        a = canvas.mapToScene(QPoint(round(canvas.width()*.5),round(canvas.height()*.82))).toPoint()
        QTest.mousePress(window,Qt.LeftButton,Qt.NoModifier,a)
        QTest.mouseMove(window,a+QPoint(0,-35),40)
        QTest.mouseRelease(window,Qt.LeftButton,Qt.NoModifier,a+QPoint(0,-35))
        QTest.qWait(100)
        assert abs(store.saved[0]["py"] - (.75-35/canvas.height())) < .015,store.saved
        corner = canvas.mapToScene(QPoint(round(canvas.width()*.85)-4,round(canvas.height()*.90)-39)).toPoint()
        QTest.mousePress(window,Qt.LeftButton,Qt.NoModifier,corner)
        QTest.mouseMove(window,corner+QPoint(-20,15),40)
        QTest.mouseRelease(window,Qt.LeftButton,Qt.NoModifier,corner+QPoint(-20,15))
        assert abs(store.saved[0]["pw"]-(.70-20/canvas.width())) < .01
        image = Path(root)/"logo thử #1.png"
        marker = window.grabWindow().scaledToWidth(64)
        marker.fill(Qt.magenta)
        assert marker.save(str(image))
        for kind in (1,2,3):
            before = window.grabWindow()
            window.addLayer(kind,QUrl.fromLocalFile(str(image)).toString() if kind==3 else "")
            QTest.qWait(250)
            if kind == 3:
                at = canvas.mapToScene(QPoint(round(canvas.width()*.85), round(canvas.height()*.125))).toPoint()
                frame = window.grabWindow()
                pixel = frame.pixelColor(at * frame.devicePixelRatio())
                assert pixel.red()>240 and pixel.blue()>240 and pixel.green()<15, pixel.name()
                print("Logo pixels visible")
            if kind==1 and os.environ["QSG_RHI_BACKEND"]=="d3d11":
                after = window.grabWindow()
                at = canvas.mapToScene(QPoint(int(canvas.width()*.25),int(canvas.height()*.85))).toPoint()
                assert before.copy(at.x(),at.y(),100,15) != after.copy(at.x(),at.y(),100,15), "No blur change"
                print("Blur pixels changed")
        assert [r["kind"] for r in store.saved]==[0,1,2,3]
        logo = store.saved[3].copy()
        fx_y = round(61 + 2.5 * timeline.property("trackHeight"))
        right = round(155 + logo["finish"] * timeline.property("scaleMs")) - 4
        drag_clip(right, right-90, fx_y)
        shortened = store.saved[3].copy()
        assert shortened["finish"] < logo["finish"]
        drag_clip(right-150, right-110, fx_y)
        moved_logo = store.saved[3]
        assert moved_logo["begin"] > shortened["begin"]
        assert moved_logo["finish"] - moved_logo["begin"] == shortened["finish"] - shortened["begin"]
        for _ in range(2):
            QTest.keyClick(window, Qt.Key_Z, Qt.ControlModifier)
            QTest.qWait(80)
        assert store.saved[3] == logo
        print("Linked clip drag preview, FX resize, move and undo OK")
        for kind in (1,2):
            window.choose(kind,False)
            original = store.saved[kind].copy()
            window.setSubtitleCover(True)
            QTest.qWait(80)
            assert store.saved[kind]["coverSubtitles"]
            windows = window.property("subtitleWindows").toVariant()
            assert windows == [dict(begin=store.saved[0]["begin"]-50,finish=store.saved[0]["finish"]+50)]
            window.setSubtitleCover(False)
            assert store.saved[kind] == original
        window.choose(3,False)
        print("Layers, subtitle cover and restore OK",canvas.width(),canvas.height())
        window.openContext()
        dialog = window.findChild(QObject,"contextEditor")
        QTest.qWait(100)
        dialog.addPerson()
        dialog.addPerson()
        dialog.findChild(QObject,"sharedContext").setProperty("text","Ngữ cảnh thử")
        dialog.save()
        assert len(store.workspace["profiles"])==2 and store.workspace["context"]=="Ngữ cảnh thử"
        window.openContext()
        QTest.qWait(100)
        assert dialog.findChild(QObject,"sharedContext").property("text")=="Ngữ cảnh thử"
        dialog.close()
        jobs = window.findChild(QObject,"studioJobs")
        store.calls = []
        jobs.showTask("context")
        roles = jobs.findChild(QObject,"dialogueRoles")
        roles.setProperty("checked",True)
        jobs.run("")
        assert store.calls[-1][1]["dialogueRoles"]
        row = store.saved[0]
        suggestion = dict(index=0,begin=row["begin"],finish=row["finish"],caption=row["caption"],
                          previousSpeaker="",speaker="SPEAKER_00",listener="SPEAKER_01",relationship="Đệ tử")
        store.completed.emit(dict(suggestions=[suggestion],sourceTrack=1,message="Gợi ý"))
        jobs.applySuggestions()
        QTest.qWait(80)
        assert store.saved[0]["roleSuggestion"] and not store.saved[0]["listener"]
        confirm = next(obj for obj in window.findChildren(QObject,"confirmDialogue") if obj.isVisible())
        confirm.clicked.emit()
        QTest.qWait(60)
        assert store.saved[0]["listener"]=="SPEAKER_01" and store.saved[0]["dialogueConfirmed"]
        assert store.saved[0]["relationship"]=="Đệ tử" and not store.saved[0]["roleSuggestion"]
        window.history(True)
        window.history(True)
        window.choose(3,False)
        roles.setProperty("checked",False)
        print("Context, suggested listener, confirmation and undo OK")
        window.bulk("replace","Việt Nam","Studio",0)
        assert store.saved[0]["caption"]=="Chào Studio"
        window.history(True)
        assert store.saved[0]["caption"]=="Chào Việt Nam"
        window.history(False)
        assert store.saved[0]["caption"]=="Chào Studio"
        window.choose(0,False)
        player.setPosition(player.position()+350)
        QTest.qWait(100)
        window.editDialogue(True,4)
        assert len(store.saved)==5 and store.saved[1]["caption"]=="Studio",store.saved
        window.choose(0,False)
        window.editDialogue(False,0)
        assert len(store.saved)==4 and store.saved[0]["caption"]=="Chào Studio"
        jobs = window.findChild(QObject,"studioJobs")
        store.calls = []
        jobs.showTask("export")
        resolution = jobs.property("resolutionIndex")
        enhancement = jobs.property("enhancementIndex")
        jobs.setProperty("resolutionIndex",3)
        jobs.setProperty("enhancementIndex",2)
        assert jobs.property("pixels")=="2560 × 1440", jobs.property("pixels")
        jobs.submit("",True)
        assert store.calls[-1][0]=="preview" and store.calls[-1][1]["height"]==1440
        assert store.calls[-1][1]["enhance"]=="anime"
        store.completed.emit(dict(_task="preview",message="OK"))
        jobs.setProperty("resolutionIndex",resolution)
        jobs.setProperty("enhancementIndex",enhancement)
        print("Export pixels and preview configuration OK")
        for task in ("ocr","stt","translate","voice","summary","review","export","draft","mux","join","split","speakers","clone","dictionary","identity"):
            jobs.showTask(task)
            QTest.qWait(35)
            assert jobs.property("visible") and jobs.property("task")==task
        jobs.showTask("ocr")
        assert "hybrid" not in jobs.property("menuItems").toVariant()
        speech = jobs.findChild(QObject, "ocrWithSpeech")
        previous_speech = speech.property("checked")
        speech.setProperty("checked", True)
        assert jobs.property("combinedScan")
        speech.setProperty("checked", previous_speech)
        jobs.showTask("translate")
        source_box = jobs.findChild(QObject, "sourceLanguage")
        source_box.setProperty("currentIndex", 1)
        QTest.qWait(120)
        origin = source_box.mapToScene(QPoint(0, 0)).toPoint()
        QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, origin + QPoint(30, 15))
        QTest.qWait(120)
        row = origin + QPoint(30, int(source_box.height()) + 20)
        QTest.mouseMove(window, row)
        QTest.qWait(100)
        if source_box.property("highlightedIndex") == 1:
            QTest.keyClick(window, Qt.Key_Up)
        QTest.qWait(60)
        assert source_box.property("highlightedIndex") == 0
        shot = window.grabWindow()
        scale = shot.devicePixelRatio()
        for pos in (origin + QPoint(140, 15), row + QPoint(110, 0)):
            # Sample the background across the row, avoiding font-dependent glyph pixels.
            y = int(pos.y()*scale)
            assert median(shot.pixelColor(int((origin.x()+x)*scale), y).lightness()
                          for x in range(8, int(source_box.width())-8, 3)) < 125
        shot.copy(int(origin.x()*scale), int(origin.y()*scale), int(source_box.width()*scale), int(300*scale)).save(
            str(Path(os.environ["TEMP"]) / "studio-language.png"))
        QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, row)
        assert source_box.property("currentIndex") == 0
        jobs.close()
        print("Bulk, history, dialogue, jobs OK")
        window.resize(1040, 600)
        window.setProperty("home", True)
        QTest.qWait(200)
        grid = window.findChild(QObject, "projectGrid")
        search = window.findChild(QObject, "projectSearch")
        window.grabWindow().save(str(Path(os.environ["TEMP"]) / "studio-home.png"))
        assert grid.property("count") == 2
        window.findChild(QObject, "projectOrder").setProperty("currentIndex", 1)
        assert grid.property("model")[0]["name"] == "Ánh sáng"
        search.setProperty("text", "duong")
        assert grid.property("count") == 1
        window.findChild(QObject, "compactView").setProperty("checked", True)
        assert grid.property("cellHeight") == 96
        window.setProperty("home", False)
        for tool, task in enumerate(("import", "ocr", "translate", "voice")):
            window.selectTool(tool)
            QTest.qWait(250)
            window.grabWindow().scaledToWidth(850).save(str(Path(os.environ["TEMP"]) / f"studio-tool-{tool}.png"))
            pane = window.findChild(QObject, "toolsPane")
            def descendants(item):
                for child in item.childItems():
                    yield child
                    yield from descendants(child)
            action = next(i for i in descendants(pane) if i.objectName() == "action_" + task)
            assert action.width() > 100
            QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, action.mapToScene(QPoint(30, 15)).toPoint())
            QTest.qWait(60)
            assert jobs.property("visible") and jobs.property("task") == task
            jobs.close()
        categories = jobs.property("groups").toVariant()
        keys = [key for group in categories for key in group["items"] + group.get("advanced", [])]
        assert sorted(keys + ["hybrid"]) == sorted(jobs.property("tasks").toVariant())
        menu = window.findChild(QObject, "jobMenu")
        jobs.showTask("ocr")
        assert menu.property("count") == 2
        jobs.showTask("region")
        assert menu.property("count") == 5 and menu.property("currentIndex") >= 0
        jobs.close()
        print("Library and inspector actions OK")
        QTest.qWait(250)
        store.calls = []
        window.setProperty("project", dict(name="Studio", sourceUrl=QUrl.fromLocalFile(str(source)), layers=[], thumb="",video=str(source)))
        QTest.qWait(300)
        auto = window.findChild(QObject, "automaticButton")
        QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, auto.mapToScene(QPoint(30, 15)).toPoint())
        QTest.qWait(250)
        pipeline = window.findChild(QObject, "pipeline")
        assert pipeline.property("visible")
        window.grabWindow().save(str(Path(os.environ["TEMP"]) / "studio-auto.png"))
        method = window.findChild(QObject, "recognitionMethod")
        method.setProperty("currentIndex", 1)
        QTest.qWait(120)
        window.grabWindow().save(str(Path(os.environ["TEMP"]) / "studio-ocr-dialog.png"))
        jobs.selectRegion(3)
        picker = window.findChild(QObject,"ocrAreaDialog")
        area = window.findChild(QObject,"ocrAreaCanvas")
        wait_until(lambda: picker.property("visible") and area.width()>100)
        QTest.qWait(250)
        a = area.mapToScene(QPoint(round(area.width()*.2),round(area.height()*.3))).toPoint()
        b = area.mapToScene(QPoint(round(area.width()*.8),round(area.height()*.6))).toPoint()
        QTest.mousePress(window,Qt.LeftButton,Qt.NoModifier,a)
        QTest.mouseMove(window,b,50)
        QTest.mouseRelease(window,Qt.LeftButton,Qt.NoModifier,b)
        picker.saveArea()
        assert jobs.property("regionIndex")==3
        assert all(abs(x-y)<.01 for x,y in zip(store.workspace["ocrRect"],[.2,.3,.6,.3]))
        jobs.selectRegion(0)
        print("Custom OCR rectangle OK")
        recognizer = window.findChild(QObject, "stepRecognizer")
        manual_model = window.findChild(QObject, "jobRecognizer")
        assert not recognizer.isVisible()
        method.setProperty("currentIndex", 2)
        assert recognizer.isVisible() and recognizer.property("count") == 5
        previous_model = manual_model.property("currentIndex")
        recognizer.activated.emit(2)
        assert manual_model.property("currentText") == "Whisper Small"
        method.setProperty("currentIndex", 0)
        assert recognizer.isVisible()
        pipeline.start()
        assert store.calls[-1][1]["asr"] == "small"
        manual_model.setProperty("currentIndex", previous_model)
        assert recognizer.property("currentIndex") == previous_model
        for task, result in [
            ("stt", dict(cues=[dict(start=0,end=1,text="Hello")])),
            ("translate", dict(cues=[dict(start=0,end=1,text="Xin chào")])),
            ("voice", dict(path=voice_file)),
            ("export", dict(path="out.mp4")),
        ]:
            assert store.calls[-1][0] == task,store.calls
            store.completed.emit(result)
            QTest.qWait(50)
        assert store.calls[-1][1]["voice"] == voice_file
        assert [r["caption"] for r in store.saved] == ["Hello","Xin chào"]
        assert store.saved[1]["subtitleTrack"] == 4
        assert not pipeline.property("active")
        assert "Đang thử stt" in jobs.property("historyText")
        pipeline.prepare()
        pipeline.start()
        assert store.calls[-1][0] == "voice"
        store.completed.emit(dict(error="Test failure"))
        QTest.qWait(100)
        assert not pipeline.property("active") and len(store.calls) == 5
        assert "Test failure" in jobs.property("historyText")
        pipeline.start()
        pipeline.cancelRun()
        QTest.qWait(100)
        assert not pipeline.property("active") and len(store.calls) == 6
        assert "Đã hủy" in jobs.property("historyText")
        pipeline.close()
        QTest.qWait(200)
        jobs.showTask("translate")
        keyField = jobs.findChild(QObject,"apiKey")
        modelBox = jobs.findChild(QObject,"aiModel")
        for index, provider in [(6,"deepseek"),(7,"claude"),(3,"google_ai_studio"),(8,"openai_api")]:
            jobs.switchProvider(index)
            QTest.qWait(70)
            assert jobs.property("providerId")==provider and modelBox.property("count") >= 2
            assert not keyField.property("text")
            jobs.setProperty("sessionKey","test-dummy")
            assert jobs.property("keyReady")
            jobs.checkConnection()
            assert store.calls[-1][0] == "check_api" and set(store.calls[-1][1]) == {"key","model","provider","base","useSavedKey"}
            store.completed.emit(dict(message="OK"))
            assert jobs.property("checkPassed") and jobs.property("checkMessage")=="OK"
            jobs.setProperty("styleText","Giữ tên nhân vật")
            QTest.qWait(80)
            if index==6:
                window.grabWindow().save(str(Path(os.environ["TEMP"]) / "studio-style.png"))
            jobs.run("")
            assert store.calls[-1][1]["style"]=="Giữ tên nhân vật" and store.calls[-1][1]["memoryPrefix"]!="auto → vi:"
            assert store.calls[-1][1]["model"] and store.calls[-1][1]["key"]=="test-dummy"
            store.completed.emit(dict(error="test-dummy"))
            assert "test-dummy" not in jobs.property("historyText")
        jobs.keyAction("save")
        assert jobs.property("savedKey") and not jobs.property("sessionKey")
        jobs.switchProvider(6)
        QTest.qWait(450)
        assert not jobs.property("savedKey")
        jobs.switchProvider(8)
        QTest.qWait(450)
        assert jobs.property("savedKey") and jobs.property("keyReady")
        jobs.checkConnection()
        assert store.calls[-1][1]["useSavedKey"] and not store.calls[-1][1]["key"]
        store.completed.emit(dict(message="OK"))
        jobs.keyAction("delete")
        assert not jobs.property("keyReady")
        jobs.switchProvider(0)
        jobs.close()
        QTest.qWait(180)
        window.setProperty("project", dict(name="Learn", sourceUrl=QUrl.fromLocalFile(str(source)), layers=[], thumb="",video=str(source)))
        QTest.qWait(200)
        assert jobs.property("styleText") == ""
        manual = window.findChild(QObject, "manualButton")
        QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, manual.mapToScene(QPoint(25, 15)).toPoint())
        QTest.qWait(100)
        assert pipeline.property("manual") and pipeline.property("visible") and not jobs.property("visible")
        # A programmatic close bypasses popup hit testing on small screens.
        previous_size = window.size()
        method_box = pipeline.findChild(QObject, "recognitionMethod")
        previous_method = method_box.property("currentIndex")
        method_box.setProperty("currentIndex", 2)
        for w, h in [(1176, 786), (1040, 600)]:
            window.resize(w, h)
            QTest.qWait(150)
            close = pipeline.findChild(QObject, "closePipeline")
            center = close.mapToScene(QPoint(int(close.width()/2), int(close.height()/2))).toPoint()
            assert center.y() + close.height()/2 <= pipeline.property("y") + pipeline.property("height")
            QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, center)
            QTest.qWait(150)
            assert not pipeline.property("visible")
            pipeline.prepareManual()
        method_box.setProperty("currentIndex", previous_method)
        window.resize(previous_size)
        QTest.qWait(150)
        jobs.setProperty("sourceIndex",0)
        jobs.setProperty("targetIndex",2)
        QTest.qWait(100)
        assert len(jobs.property("styleOptions").toVariant()) == 11
        jobs.chooseStyle(2)
        assert store.workspace["translationPreset"]=="zh_wuxia_xianxia"
        jobs.setProperty("styleText","Cổ trang")
        QTest.qWait(100)
        window.grabWindow().save(str(Path(os.environ["TEMP"]) / "studio-manual.png"))
        start_count = len(store.calls)
        def run_manual(number):
            button = window.findChild(QObject,"runStep"+str(number))
            assert button and button.isVisible() and button.isEnabled(),number
            QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, button.mapToScene(QPoint(30,15)).toPoint())
            QTest.qWait(80)
        run_manual(1)
        assert store.calls[-1][0]=="stt"
        store.completed.emit(dict(cues=[dict(start=0,end=3,text="Welcome")]))
        QTest.qWait(120)
        assert len(store.calls)==start_count+1 and not pipeline.property("active")
        selector = pipeline.findChild(QObject,"stepProvider")
        def choose_provider(index):
            QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, selector.mapToScene(QPoint(30,15)).toPoint())
            QTest.qWait(100)
            assert selector.property("down")
            if index==6:
                window.grabWindow().save(str(Path(os.environ["TEMP"]) / "studio-provider-dropdown.png"))
            QTest.keyClick(window, Qt.Key_Home)
            for _ in range(index):
                QTest.keyClick(window, Qt.Key_Down)
            QTest.keyClick(window, Qt.Key_Return)
            QTest.qWait(100)
            assert jobs.property("selectedProvider") == index, jobs.property("selectedProvider")
        choose_provider(6)
        assert not window.findChild(QObject,"runStep2").isEnabled()
        key = pipeline.findChild(QObject,"apiKey")
        assert key.isVisible()
        QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, key.mapToScene(QPoint(15,15)).toPoint())
        QTest.keyClick(window, Qt.Key_X)
        assert jobs.property("sessionKey") == "x"
        choose_provider(7)
        assert not key.property("text")
        choose_provider(8)
        QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, key.mapToScene(QPoint(15,15)).toPoint())
        QTest.keyClick(window, Qt.Key_Y)
        QTest.qWait(80)
        window.grabWindow().save(str(Path(os.environ["TEMP"]) / "studio-api-settings.png"))
        run_manual(2)
        assert store.calls[-1][0]=="translate"
        params = store.calls[-1][1]
        assert params["ai"] and params["provider"] == "openai_api" and params["key"] == "y" and params["model"] == "gpt-5-mini"
        store.progress.emit("Đang dịch câu 13–24 · Đã dịch 12/30 câu (40%)")
        store.progress.emit("Dịch [13/30] 100% → 100%")
        assert jobs.property("exportPercent") == 40
        assert "12/30" in jobs.property("translationProgress")
        print("Step 2 AI dropdown, provider change and API key input OK")
        assert store.calls[-1][1]["translationPreset"]=="zh_wuxia_xianxia"
        assert store.calls[-1][1]["style"]=="Cổ trang"
        # Changing the dropdown while a request is in flight must not relabel its results.
        jobs.setProperty("stylePreset", "general_default")
        assert jobs.property("effectivePreset") == "general_default"
        store.completed.emit(dict(cues=[dict(text="Chào",sourceCaption="你好")],
            translationPreset=params["translationPreset"],sourceLanguage="zh",language="vi",shareEligible=True))
        QTest.qWait(80)
        translated = next(r for r in store.saved if r.get("sourceType")=="translation")
        assert translated["translationStyleId"]=="zh_wuxia_xianxia" and translated["draftCaption"]=="Chào"
        assert not translated["shareEligible"]
        QTest.qWait(120)
        assert len(store.calls)==start_count+2 and not pipeline.property("active")
        run_manual(3)
        assert store.calls[-1][0]=="voice"
        store.completed.emit(dict(path=manual_file))
        QTest.qWait(100)
        assert len(store.calls)==start_count+3 and not pipeline.property("active")
        folder = QUrl.fromLocalFile(root).toString()
        jobs.setProperty("exportFolder", folder)
        run_manual(4)
        assert store.calls[-1][1]["exportFolder"] == folder
        jobs.setProperty("exportFolder", "")
        assert store.calls[-1][0]=="export" and store.calls[-1][1]["voice"]==manual_file
        assert len({item[1]["runId"] for item in store.calls[start_count:]})==1
        store.completed.emit(dict(path="manual.mp4"))
        QTest.qWait(100)
        assert not pipeline.property("active")
        pipeline.close()
        window.setProperty("project",dict(name="Learn2",sourceUrl=QUrl.fromLocalFile(str(source)),layers=[],thumb="",video=str(source)))
        QTest.qWait(150)
        print("Manual step gating, style and API checks OK")
        jobs.setProperty("task","ocr")
        jobs.setProperty("sourceIndex",2)
        def ocr():
            jobs.run("")
            store.completed.emit(dict(cues=[dict(start=0,end=3,text=store.memory.get("OCR en:Welcom","Welcom"),memoryKey="OCR en:Welcom")]))
            jobs.applyCues(True)
            QTest.qWait(80)
        ocr()
        assert store.saved[0]["memoryKey"] == "OCR en:Welcom", store.saved
        def edit_first(text, index=0):
            timeline.editCaption(index)
            QTest.qWait(100)
            assert window.findChild(QObject,"rememberCaption").property("checked")
            field.setProperty("text",text)
            QTest.keyClick(window, Qt.Key_Return)
            QTest.qWait(100)
        edit_first("Welcome")
        assert store.memory == {"OCR en:Welcom":"Welcome"},store.memory
        window.history(True)
        assert not store.memory
        window.history(False)
        ocr()
        assert store.saved[1]["caption"] == "Welcome"
        jobs.setProperty("task","translate")
        jobs.run("")
        pair = "en → vi:Welcome"
        store.completed.emit(dict(cues=[dict(text="Xin chào",memoryKey=pair)]*2,
                                  learned=[dict(key=pair,text="Xin chào")]))
        jobs.applyCues(True)
        assert len(store.saved)==4 and store.saved[0]["caption"]=="Welcome"
        timeline.selectTrack(4)
        QTest.qWait(100)
        size = next(i for i in window.findChildren(QObject,"captionSize") if i.property("visible"))
        size.setProperty("value",8)
        size.moved.emit()
        assert [r["size"] for r in store.saved]==[5,5,8,8]
        window.toggleTrack(4,False)
        assert store.workspace["hiddenTracks"]["4"] and window.property("activeSubtitle")==1
        window.toggleTrack(4,False)
        window.toggleTrack(1,True)
        timeline.selectTrack(1)
        assert not timeline.property("canDelete")
        window.toggleTrack(1,True)
        edit_first("Chào mừng", 2)
        assert store.memory[pair]=="Chào mừng" and store.memory["OCR en:Welcom"]=="Welcome"
        print("API presets, key reset, OCR and translation learning OK")
        export = window.findChild(QObject, "exportButton")
        for width in (1040, 1150, 1240, 1280, 1440, 1920):
            window.resize(width, 720)
            QTest.qWait(75)
            assert export.mapToScene(QPoint(int(export.width()), 0)).x() <= width
        print("Automatic steps, result transfer, log, cancel, error stop and toolbar OK")
    store = EditStore()
    store.calls = []
    window.setProperty("store", store)
    jobs = window.findChild(QObject, "studioJobs")
    for task in ("dictionary", "identity", "ocr"):
        jobs.showTask(task)
        QTest.qWait(40)
        assert jobs.property("visible") and jobs.property("task") == task
    jobs.run("")
    window.minimizeJob(jobs)
    QTest.qWait(60)
    assert jobs.property("running") and not jobs.property("visible")
    window.openLog()
    store.progress.emit("OCR: 42% (42/100 frames)")
    QTest.qWait(60)
    assert jobs.property("exportPercent") == 42 and window.property("logVisible")
    store.completed.emit(dict(cues=[dict(start=0,end=1,text="OCR")]))
    window.findChild(QObject, "largeLog").close()
    QTest.qWait(80)
    assert jobs.property("visible") and not jobs.property("running")
    assert "42/100" in jobs.property("historyText")
    jobs.close()
    print("Hide, live log and restore OK")
    setup = window.findChild(QObject,"startupSetup")
    setup.begin()
    QTest.qWait(60)
    assert store.calls[-1][0]=="setup_resources" and setup.property("visible")
    store.resourceProgress.emit(dict(index=2,total=4,name="SenseVoice",percent=50,message="Downloading..."))
    QTest.qWait(50)
    assert setup.property("fraction")==0.375
    store.completed.emit(dict(_task="setup_resources",failed=[dict(name="SenseVoice",error="offline")]))
    assert "offline" in setup.property("errorText")
    setup.begin()
    store.completed.emit(dict(_task="setup_resources",downloaded=[dict(id="sensevoice:model")]))
    QTest.qWait(60)
    assert store.refreshed and not setup.property("visible")
    consent = window.findChild(QObject,"trainingConsent")
    assert consent.property("visible") and not consent.property("sharingAllowed")
    def answer_consent(name, expected):
        button = window.findChild(QObject,name)
        QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, button.mapToScene(QPoint(20,15)).toPoint())
        QTest.qWait(80)
        assert not consent.property("visible")
        assert QSettings().value("Privacy/subtitleTrainingV3") == expected
        assert consent.property("sharingAllowed") == (expected == "allow")
    answer_consent("declineTraining","decline")
    setup.begin()
    setup.skip()
    store.completed.emit(dict(_task="setup_resources",error="Đã hủy"))
    QTest.qWait(60)
    assert not setup.property("visible")
    print("Startup model installation, progress, retry and skip OK")
    assert not consent.property("visible")
    window.findChild(QObject,"privacySettings").clicked.emit()
    QTest.qWait(80)
    answer_consent("allowTraining","allow")
    consent.askOnce()
    assert not consent.property("visible")
    consent.open()
    QTest.qWait(80)
    answer_consent("declineTraining","decline")
    print("Training consent opt-in, persistence and withdrawal OK")
    window.close()
