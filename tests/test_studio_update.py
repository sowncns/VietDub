import hashlib
import zipfile
from unittest.mock import MagicMock

import pytest
from services import studio_update as update


def test_corrupt_download_keeps_selected_build(tmp_path,monkeypatch):
    current = tmp_path/"current.json"
    current.write_text("previous")
    digest = hashlib.sha256(b"expected").hexdigest()
    info = dict(version="1.0.1",sha256=digest,url="https://example.org/verified.zip")
    monkeypatch.setattr(update,"release",lambda v:info)
    reply = MagicMock(status_code=200,headers={})
    reply.__enter__.return_value=reply
    reply.iter_content.return_value=[b"corrupt"]
    monkeypatch.setattr(update.requests,"get",lambda *a,**kw:reply)
    opts=dict(updates=str(tmp_path),version="1.0.0",nextVersion="1.0.1",sha256=digest)
    with pytest.raises(ValueError,match="SHA-256"):
        update.stage(opts,lambda _:None)
    assert current.read_text()=="previous" and list(tmp_path.iterdir())==[current]
    info["version"]="1.0.2"
    with pytest.raises(ValueError,match="thay đổi"):
        update.stage(opts,lambda _:None)


@pytest.mark.parametrize("name",["../outside","app/../outside.py","app/extra.exe","data/admin.token","app/test.py"])
def test_reject_invalid_package(tmp_path,name):
    with zipfile.ZipFile(tmp_path/"invalid.zip","w") as z:
        z.writestr(name,b"test")
    dest=tmp_path/"build"
    dest.mkdir()
    with pytest.raises(ValueError):
        update.unpack(tmp_path/"invalid.zip",dest)
    assert not (tmp_path/"outside.py").exists()


def test_native_package_and_source_exclusion(tmp_path):
    import sys
    import sysconfig

    suffix = sysconfig.get_config_var("EXT_SUFFIX")
    files = ["capcap_ui.exe", "studio_edits.dll"] if sys.platform == "win32" else ["capcap_ui", "libstudio_edits.so"]
    files += ["app/translation/prompts/translation_prompt_presets.json",
              "app/voice_download_catalog.json", "app/voice_preview_catalog.json",
              "app/voice_preview_catalog.release.json"]
    files += [name + suffix for name in (
        "desktop_ui/worker", "app/services/studio_license", "app/services/studio_update",
        "app/runtime_paths", "app/translation/_studio_prompts", "app/translation/__init__")]
    for index, extra in enumerate(["", "app/worker.py", "app/worker.pyc", "desktop_ui/worker.py",
                                   "app/translation/prompts/raw.md", "app/extra.wrong-abi.so"]):
        dest = tmp_path/str(index)
        dest.mkdir()
        archive = tmp_path/f"{index}.zip"
        with zipfile.ZipFile(archive, "w") as bundle:
            for name in files:
                bundle.writestr(name, b"test")
            if extra:
                bundle.writestr(extra, b"not allowed")
        if extra:
            with pytest.raises(ValueError, match="Cấu trúc"):
                update.unpack(archive, dest)
        else:
            update.unpack(archive, dest)
            assert (dest/("desktop_ui/worker" + suffix)).is_file()


ASSET = "https://github.com/example/releases/releases/download/v1.0.2/VietDub-1.0.2-linux-x64.zip"


def test_github_download_checks_signed_hash(tmp_path, monkeypatch):
    url = "https://release-assets.githubusercontent.com/github-production-release-asset/123?sig=abc"
    first = MagicMock(status_code=302, headers={"Location": url})
    second = MagicMock(status_code=200, headers={})
    second.iter_content.return_value = [b"changed"]
    client = MagicMock()
    client.get.return_value.__enter__.side_effect = [first, second]
    monkeypatch.setattr(update.requests.Session, "__enter__", lambda self: client)
    info = dict(version="1.0.2", sha256=hashlib.sha256(b"original").hexdigest(), url=ASSET)
    monkeypatch.setattr(update, "release", lambda version: info)
    with pytest.raises(ValueError, match="SHA-256"):
        update.stage(dict(version="1.0.1", nextVersion="1.0.2", sha256=info["sha256"],
                          updates=str(tmp_path)), lambda _: None)
    assert [call.args[0] for call in client.get.call_args_list] == [ASSET, url]
    assert all(not call.kwargs["allow_redirects"] for call in client.get.call_args_list)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("target", ["http://release-assets.githubusercontent.com/file",
    "https://release-assets.githubusercontent.com.example.org/file", "https://example.org/file", ""])
def test_github_rejects_other_hosts(monkeypatch, target):
    client = MagicMock()
    client.get.return_value.__enter__.return_value = MagicMock(status_code=302, headers={"Location": target})
    monkeypatch.setattr(update.requests.Session, "__enter__", lambda self: client)
    with pytest.raises(ValueError, match="chuyển hướng"):
        with update.download(ASSET):
            pytest.fail("unexpected redirect")
    assert client.get.call_count == 1
