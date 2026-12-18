from unittest.mock import patch
from desktop_ui import worker


def test_install_missing_only_and_retry():
    installed = set(worker.STARTUP_MODELS) - {"voice:pack", "sensevoice:model"}
    calls = []
    def download(rid, progress_cb):
        calls.append(rid)
        progress_cb(40, "Downloading")
        if len(calls) == 1:
            raise OSError("offline")
        installed.add(rid)
    with patch("services.resource_download_service.ResourceDownloadService") as service:
        service.return_value.is_resource_installed.side_effect = installed.__contains__
        service.return_value.download_resource.side_effect = download
        job = {"task":"setup_resources", "options":{}}
        first = worker.run(job, None)
        assert calls == ["sensevoice:model", "voice:pack"]
        assert first["failed"][0]["id"] == "sensevoice:model"
        assert not worker.run(job, None)["failed"]
        assert worker.run(job, None) == {"downloaded":[], "failed":[]}
        assert calls == ["sensevoice:model", "voice:pack", "sensevoice:model"]


def test_unusable_download_reports_error():
    with patch("services.resource_download_service.ResourceDownloadService") as service:
        service.return_value.is_resource_installed.side_effect = lambda rid: rid != "ocr:engine"
        result = worker.download_resources({}, startup=True)
        assert not result["downloaded"]
        assert result["failed"][0]["id"] == "ocr:engine"
