"""Keep Qt media players on the current system playback device."""
from PySide6.QtCore import QTimer, Slot
from PySide6.QtMultimedia import QAudioOutput, QMediaDevices


class SystemAudioOutput(QAudioOutput):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._devices = QMediaDevices(self)
        self._refresh = QTimer(self)
        self._refresh.setSingleShot(True)
        self._refresh.setInterval(200)
        self._refresh.timeout.connect(self.sync_device)
        self._devices.audioOutputsChanged.connect(self._refresh.start)
        self.sync_device()

    @Slot()
    def sync_device(self):
        output = QMediaDevices.defaultAudioOutput()
        if not output.isNull() and output.id() != self.device().id():
            self.setDevice(output)
