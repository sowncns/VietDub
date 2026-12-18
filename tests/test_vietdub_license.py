import os
from pathlib import Path
import subprocess
import requests
import pytest
from desktop_ui import worker
from services import studio_license as lic


@pytest.fixture
def store(monkeypatch):
    records = {}
    monkeypatch.setattr(lic.keyring, "get_password", lambda service, key: records.get(key))
    monkeypatch.setattr(lic.keyring, "set_password", lambda service, key, value: records.update({key:value}))
    return records


def test_free_blocks_unknown_duration_and_pro_tools(store,tmp_path):
    for task in ("export","draft","split","mux","join"):
        assert worker.run_task(dict(task=task,options={}),tmp_path)["licenseRequired"]


def test_local_server_export(store,monkeypatch,tmp_path):
    exe = Path(os.environ.get("VIETDUB_TEST_SERVER","../VietDub-Server/target/debug/vietdub-server")).resolve()
    if not exe.is_file():
        pytest.skip("Build VietDub-Server for the integration test")
    env = dict(os.environ,VIETDUB_DATA=str(tmp_path/"server"),VIETDUB_BIND="127.0.0.1:0")
    public = subprocess.check_output([exe,"init"],text=True,env=env).strip()
    monkeypatch.setattr(lic,"PUBLIC_KEY",public)
    monkeypatch.setattr(worker,"ROOT",tmp_path)
    monkeypatch.setattr(worker,"device_settings",lambda:(None,"cpu"))
    monkeypatch.setenv("CAPCAP_DEVICE","cpu")
    process = subprocess.Popen([exe,"serve"],stdout=subprocess.PIPE,text=True,env=env)
    try:
        url = "http://" + process.stdout.readline().split()[-1]
        monkeypatch.setattr(lic,"SERVER",url)
        token = (tmp_path/"server/admin.token").read_text().strip()
        def admin(action,**kw):
            res = requests.post(url+"/admin/api",json=dict(action=action,**kw),
                                headers={"Authorization":"Bearer "+token},timeout=3)
            res.raise_for_status()
            return res.json()
        assert requests.post(url+"/admin/api",json={"action":"list"},timeout=3).status_code==401
        assert "VietDub Studio" in requests.get(url+"/admin",timeout=3).text
        issue = admin("issue",label="Thử",days=30,slots=1)
        key = issue["key"]
        assert lic.check(key)["active"]
        row = admin("list")["licenses"][0]
        assert row["used"]==1 and row["label"]=="Thử"
        admin("renew",id=issue["id"],days=7)
        assert admin("list")["licenses"][0]["expires"]==row["expires"]+7*86400
        admin("publish",version="1.0.2",platform="linux-x64",url="https://example.org/vd.deb",sha256="a"*64)
        if os.name!="nt":
            assert lic.update("1.0.0")["sha256"]=="a"*64
        video=tmp_path/"test.mp4"
        subprocess.run([worker.FFMPEG,"-v","error","-f","lavfi","-i","color=size=320x180:duration=1",str(video)],check=True)
        job=dict(task="export",video=str(video),options={},layers=[],clips=[])
        result=worker.run(job,tmp_path)
        assert Path(result["path"]).stat().st_size>0
        with monkeypatch.context() as m:
            def offline(*args):
                raise requests.ConnectionError()
            m.setattr(lic,"request",offline)
            assert lic.check()["active"]
            state=lic.load("license")
            state["grant"]["signature"]="bad"
            lic.save("license",state)
            assert "error" in lic.handle("license_status",{})
        admin("reset",id=issue["id"])
        assert not lic.check()["active"]
        assert lic.check(key)["active"]
        admin("revoke",id=issue["id"])
        folder = tmp_path / "Thư mục xuất #1"
        folder.mkdir()
        job["options"]["exportFolder"] = folder.as_uri()
        exported = Path(worker.run(job,tmp_path)["path"])
        assert exported.parent == folder and exported.stat().st_size > 0
        job["clips"] = [{"start": 0, "end": 600001}]
        assert worker.run(job,tmp_path)["licenseRequired"]
        assert not lic.check()["active"]
    finally:
        process.terminate()
        process.wait()


@pytest.mark.parametrize("length", [599999, 600000, 600001])
@pytest.mark.parametrize("edited", [True, False])
def test_export_limit(store, monkeypatch, tmp_path, length, edited):
    monkeypatch.setattr(worker, "ROOT", tmp_path)
    monkeypatch.setattr(worker, "device_settings", lambda: (None, "cpu"))
    monkeypatch.setattr(worker, "prepare_fonts", lambda work: None)
    monkeypatch.setattr(worker, "render", lambda job, work, target, **kw: target.write_bytes(b"video"))
    monkeypatch.setattr(subprocess, "check_output", lambda cmd: '{"format":{"duration":"%.3f"}}' % (length / 1000))
    clips = [{"start": 30000, "end": 330000}, {"start": 0, "end": length - 300000}] if edited else []
    job = dict(task="export", video="test.mp4", options={"duration": 1}, layers=[], clips=clips)
    result = worker.run(job, tmp_path)
    if length > 600000:
        assert result["licenseRequired"] and "10 phút" in result["error"]
        monkeypatch.setattr(lic, "handle", lambda *args: {"active": True})
        result = worker.run(job, tmp_path)
    assert Path(result["path"]).is_file()


def test_video_export_directory(tmp_path, monkeypatch):
    monkeypatch.setattr(worker, "ROOT", tmp_path)
    folder = tmp_path / "Video đã dịch #1"
    folder.mkdir()
    job = dict(task="export", video="clip.mp4", options={"exportFolder": folder.as_uri(), "runId": "test"})
    first = worker.output_path(job, "04-video.mp4")
    assert first.parent == folder
    first.touch()
    assert worker.output_path(job, "04-video.mp4") != first
    job["options"]["exportFolder"] = (folder / "missing").as_uri()
    with pytest.raises(ValueError, match="thư mục"):
        worker.output_path(job, "04-video.mp4")
    job["options"]["exportFolder"] = ""
    assert worker.output_path(job, "04-video.mp4").parent == tmp_path / "output" / "Studio"
