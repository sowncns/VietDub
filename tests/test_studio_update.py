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
