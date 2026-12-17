from unittest.mock import Mock, patch

from PySide6.QtWidgets import QApplication
from ui.utils import preview_audio as audio


class FakeSink:
    def __init__(self, device, fmt, parent):
        self.start = Mock(return_value=Mock(isOpen=lambda: True))
        self.setBufferSize = Mock()
        self.bufferSize = Mock(return_value=8192)
        self.bytesFree = Mock(return_value=8192)
        self.reset = Mock()
        self.stop = Mock()
        self.deleteLater = Mock()


def output(name, rate):
    fmt = audio.QAudioFormat()
    fmt.setSampleRate(rate)
    fmt.setChannelCount(2)
    fmt.setSampleFormat(audio.QAudioFormat.SampleFormat.Float)
    return Mock(id=lambda: name, isNull=lambda: not name, preferredFormat=lambda: fmt)


def test_switch_rebases_audio_and_preserves_pause_after_disconnect():
    app = QApplication.instance() or QApplication([])
    worker = audio._PreviewAudioWorker()
    with patch.object(audio, "QAudioSink", FakeSink), patch.object(
        audio.QMediaDevices, "defaultAudioOutput"
    ) as default:
        try:
            default.return_value = output(b"speakers", 48000)
            worker.init_sink()
            original = worker._sink
            worker._refresh_output()
            assert worker._sink is original
            worker._is_playing = True
            worker._timeline_pos_exact_ms = 8410
            # 5 ms in the output buffer and 5 ms waiting to be written.
            original.bytesFree.return_value = 8192 - 1920
            worker._pending_write_bytes = bytes(1920)
            default.return_value = output(b"headphones", 44100)
            worker._refresh_output()
            original.reset.assert_called_once()
            assert worker._output_id == b"headphones"
            assert worker._timer.isActive()
            assert worker._media_read_sample == 8400 * 44100 // 1000
            assert not worker._pending_write_bytes
            worker.pause()
            default.return_value = output(b"", 0)
            worker._refresh_output()
            assert worker._sink is None
            default.return_value = output(b"speakers", 48000)
            worker._refresh_output()
            assert worker._output_id == b"speakers"
            assert worker._timeline_pos_ms == 8400
            assert not worker._timer.isActive()
        finally:
            worker.close()
