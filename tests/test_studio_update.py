import hashlib
import subprocess
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from services import studio_update as update


@pytest.fixture(autouse=True)
def linux(monkeypatch):
    monkeypatch.setattr(update,"WINDOWS",False)


def test_corrupt_download_keeps_selected_build(tmp_path,monkeypatch):
    current = tmp_path/"current.json"
    current.write_text("previous")
    digest = hashlib.sha256(b"expected").hexdigest()
    info = dict(version="1.0.1",sha256=digest,url="https://example.org/verified.deb")
    monkeypatch.setattr(update,"release",lambda v:info)
    reply = MagicMock(status_code=200,headers={})
    reply.__enter__.return_value=reply
    reply.iter_content.return_value=[b"corrupt"]
    fake = MagicMock()
    fake.get.return_value = reply
    monkeypatch.setattr(update.requests.Session, "__enter__", lambda self: fake)
    opts=dict(updates=str(tmp_path),version="1.0.0",nextVersion="1.0.1",sha256=digest)
    with pytest.raises(ValueError,match="SHA-256"):
        update.stage(opts,lambda _:None)
    assert current.read_text()=="previous" and list(tmp_path.iterdir())==[current]
    info["version"]="1.0.2"
    with pytest.raises(ValueError,match="thay đổi"):
        update.stage(opts,lambda _:None)


ASSET = "https://github.com/example/releases/releases/download/v1.0.2/VietDub-1.0.2-linux-x64.deb"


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


@pytest.mark.parametrize("windows", [True, False])
def test_installer(tmp_path, monkeypatch, windows):
    monkeypatch.setattr(update, "WINDOWS", windows)
    blob = b"MZtest" if windows else b"!<arch>\nfixture"
    digest = hashlib.sha256(blob).hexdigest()
    info = dict(version="1.0.2", sha256=digest, url=ASSET.replace("linux-x64.deb", "windows-x64-setup.exe") if windows else ASSET)
    monkeypatch.setattr(update, "release", lambda _:info)
    response = MagicMock(status_code=200, headers={})
    response.iter_content.return_value = [blob]
    client = MagicMock()
    client.get.return_value.__enter__.return_value = response
    monkeypatch.setattr(update.requests.Session, "__enter__", lambda self:client)
    opts = dict(version="1.0.1",nextVersion="1.0.2",sha256=digest,updates=str(tmp_path),workspace=str(tmp_path))
    monkeypatch.setenv("SystemRoot", "C:/Windows")
    monkeypatch.setattr(subprocess, "CREATE_NO_WINDOW", 0, raising=False)
    launch = MagicMock()
    monkeypatch.setattr(subprocess, "Popen", launch)
    monkeypatch.setattr(Path,"is_file",lambda self:True)
    invoke = MagicMock(side_effect=[MagicMock(returncode=0,stdout=v) for v in ("vietdub","amd64","1.0.2","")])
    monkeypatch.setattr(subprocess,"run",invoke)
    result = update.install(opts,lambda *_:None)
    if windows:
        assert result["installerStarted"]
        assert launch.call_args.kwargs["env"]["VD_SETUP"].endswith(".exe")
        assert launch.call_args.kwargs["env"]["VD_HASH"] == digest
    else:
        assert result["installed"]
        command = invoke.call_args.args[0]
        assert command[:3]==["/usr/bin/pkexec","/usr/bin/apt-get","install"] and command[-1].endswith(".deb")
        assert launch.call_args.args[0] == ["/usr/bin/vietdub"]
        assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("extension",["zip","exe"])
def test_wrong_format(tmp_path,monkeypatch,extension):
    info=dict(version="1.0.2",sha256="1"*64,url=ASSET[:-3]+extension)
    monkeypatch.setattr(update,"release",lambda _:info)
    with pytest.raises(ValueError,match="loại bộ cài"):
        update.stage(dict(version="1.0.1",nextVersion="1.0.2",sha256=info["sha256"],updates=tmp_path),print)


def test_limits(tmp_path):
    assert update.LIMIT > 817104054
    with pytest.raises(ValueError,match="2 GiB"):
        update.save_stream([],tmp_path/"test.deb",update.LIMIT+1,print)


@pytest.mark.skipif(not Path("/usr/bin/dpkg-deb").exists(), reason="requires dpkg-deb")
def test_real_deb_version_before_install(tmp_path, monkeypatch):
    package = tmp_path/"package"
    (package/"DEBIAN").mkdir(parents=True)
    (package/"DEBIAN/control").write_text(
        "Package: vietdub\nVersion: 1.0.2\nArchitecture: amd64\nMaintainer: Test <test@example.org>\nDescription: test\n")
    run = subprocess.run
    calls = []
    def safe_run(command, **kwargs):
        if command[0] == "/usr/bin/dpkg-deb":
            return run(command, **kwargs)
        calls.append(command)
        return subprocess.CompletedProcess(command, 126)
    monkeypatch.setattr(subprocess, "run", safe_run)
    monkeypatch.setattr(Path, "is_file", lambda self: True)
    for target in ("1.0.3", "1.0.2"):
        directory = tmp_path/target
        directory.mkdir()
        file = directory/"VietDub.deb"
        run(["/usr/bin/dpkg-deb","--build",str(package),str(file)],check=True)
        monkeypatch.setattr(update,"stage",lambda *_:file)
        with pytest.raises(ValueError, match="không khớp" if target=="1.0.3" else "Đã hủy"):
            update.install({"nextVersion":target},lambda _:None)
        assert not directory.exists()
    assert len(calls)==1 and calls[0][:2]==["/usr/bin/pkexec","/usr/bin/apt-get"]


def test_private_release_stream(tmp_path,monkeypatch):
    import io
    data=b"!<arch>\nfixture"
    sha=hashlib.sha256(data).hexdigest()
    monkeypatch.setattr(update,"release",lambda _:dict(version="1.0.2",url=ASSET,sha256=sha))
    client=MagicMock()
    client.get.return_value.__enter__.return_value.status_code=404
    monkeypatch.setattr(update.requests.Session,"__enter__",lambda self:client)
    monkeypatch.setattr(update.shutil,"which",lambda _: "/usr/bin/gh")
    process=MagicMock()
    proc=process.return_value.__enter__.return_value
    proc.stdout=io.BytesIO(data)
    proc.wait.return_value=0
    monkeypatch.setattr(subprocess,"Popen",process)
    path=update.stage(dict(version="1.0.1",nextVersion="1.0.2",sha256=sha,updates=tmp_path),print)
    assert path.read_bytes()==data
    assert process.call_args.args[0][1:6]==["release","download","v1.0.2","--repo","example/releases"]
