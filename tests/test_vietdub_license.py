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


def test_free_blocks_video_outputs(store,tmp_path):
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
        admin("publish",version="1.0.2",platform="linux-x64",url="https://example.org/vd",sha256="a"*64)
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
        assert worker.run(job,tmp_path)["licenseRequired"]
        assert not lic.check()["active"]
    finally:
        process.terminate()
        process.wait()
