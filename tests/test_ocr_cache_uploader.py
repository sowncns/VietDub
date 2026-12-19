import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import sys
from threading import Thread

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / "app"), str(Path(__file__).resolve().parents[1])]
from desktop_ui import worker
import ocr_cache_uploader as uploader
from ocr_batch import write_frame


def test_worker_upload(tmp_path, monkeypatch):
    batches = []
    status = 503

    class Server(BaseHTTPRequestHandler):
        def do_POST(self):
            assert self.path == "/store"
            body = self.rfile.read(int(self.headers["Content-Length"]))
            assert len(body) < 1048576
            items = json.loads(body)["items"]
            batches.append(items)
            self.send_response(status)
            self.end_headers()
            self.wfile.write(json.dumps({"ok": True, "stored": len(items)}).encode())

    server = HTTPServer(("127.0.0.1", 0), Server)
    monkeypatch.setenv("VIETDUB_OCR_CACHE_URL", f"http://127.0.0.1:{server.server_port}")
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        for i in range(130):
            write_frame(tmp_path / f"{i:064x}.json", [["你好"], [["你好", 0, 0, 1, 1]], [0.8]])
        write_frame(tmp_path / ("f"*64 + ".json"), [["bad"], [], [float("nan")]])
        write_frame(tmp_path / ("e"*64 + ".json"), [["bad"], [], [True]])
        write_frame(tmp_path / ("d"*64 + ".json"), [["bad"], [], [1], "image"])
        monkeypatch.setenv("VIETDUB_OCR_UPLOAD", "0")
        assert worker.start_ocr_upload(tmp_path).wait(timeout=10) == 0
        assert not batches
        monkeypatch.setenv("VIETDUB_OCR_UPLOAD", "1")
        assert worker.start_ocr_upload(tmp_path).wait(timeout=10) == 1
        status = 200
        batches.clear()
        assert worker.start_ocr_upload(tmp_path).wait(timeout=10) == 0
        assert worker.start_ocr_upload(tmp_path).wait(timeout=10) == 0
        assert list(map(len, batches)) == [128, 2]
        write_frame(tmp_path / f"{0:064x}.json", [["你好"], [["你好", 0, 0, 1, 1]], [0.8]])
        write_frame(tmp_path / f"{1:064x}.json", [["updated"], [], [0.9]])
        assert worker.start_ocr_upload(tmp_path).wait(timeout=10) == 0
        assert list(batches[-1]) == [f"{1:064x}"]
        assert batches[0][next(iter(batches[0]))] == {
            "text": ["你好"], "regions": [["你好", 0, 0, 1, 1]], "scores": [0.8]}
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def test_user_setting(tmp_path, monkeypatch):
    monkeypatch.delenv("VIETDUB_OCR_UPLOAD", raising=False)
    monkeypatch.delenv("OCR_IGOURMET_CACHE", raising=False)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    assert not uploader.upload_enabled()
    marker = tmp_path / ".config/VietDub/ocr-upload.enabled"
    marker.parent.mkdir(parents=True)
    marker.touch()
    assert uploader.upload_enabled()
