"""VietDub Studio v1. Public verification material only, no administration secret."""
import base64
import json
import secrets
import sys
import time
import uuid
from urllib.parse import urlparse

import keyring
import requests
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from packaging.version import Version

SERVER = "https://tool.igourmet.io.vn"
PUBLIC_KEY = "fMmq3flUMkxSblB4PXzssqLNHxfsEEmUtkhW472Fmqg"
SERVICE = "VietDub Studio"


def decode(value):
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def verify(envelope, kind):
    data = decode(envelope["payload"])
    Ed25519PublicKey.from_public_bytes(decode(PUBLIC_KEY)).verify(decode(envelope["signature"]), data)
    claims = json.loads(data)
    if claims["type"] != "vietdub." + kind + ".v1":
        raise ValueError("Sai loại chữ ký")
    return claims


def request(path, credentials=None):
    with requests.Session() as client:
        client.trust_env = False
        return client.request("POST" if credentials else "GET", SERVER + path,
                              json=credentials, allow_redirects=False, timeout=(3, 6))


def release(version):
    platform = "windows-x64" if sys.platform == "win32" else "linux-x64"
    reply = request("/v1/updates/latest?platform=" + platform)
    if reply.status_code == 404:
        return None
    reply.raise_for_status()
    info = verify(reply.json(), "update")
    if info["platform"] != platform or urlparse(info["url"]).scheme != "https":
        raise ValueError("Sai nền tảng hoặc đường dẫn")
    if Version(info["version"]) <= Version(version):
        return {}
    return info


def update(version):
    info = release(version)
    if info is None:
        return {"message": "Chưa có bản phát hành."}
    if not info:
        return {"message": "Bạn đang dùng phiên bản mới nhất."}
    return {"message": "Có bản mới " + info["version"], "nextVersion": info["version"], "download": info["url"], "sha256": info["sha256"]}


def save(name, data):
    keyring.set_password(SERVICE, name, json.dumps(data))


def load(name):
    return json.loads(keyring.get_password(SERVICE, name) or "{}")


def check(key=None):
    state = load("license")
    if key is not None:
        key = key.strip()
        if not key.startswith("VDUB-") or len(key) != 27:
            return {"error": "Key không đúng định dạng VDUB-…"}
        identity = load("identity")
        if not identity:
            identity = {"device_id": str(uuid.uuid4()), "device_secret": secrets.token_urlsafe(32)}
            save("identity", identity)
        credentials = dict(identity, key=key)
    elif state:
        credentials = state["credentials"]
    else:
        return {"active": False, "message": "Bản miễn phí · Xuất video tối đa 10 phút. Nhập key để nâng cấp PRO."}
    offline = False
    try:
        reply = request("/v1/licenses/" + ("activate" if key else "status"), credentials)
        if reply.status_code in (403, 409):
            if not key or state.get("credentials") == credentials:
                save("license", {})
            reason = "Key đã đủ số thiết bị." if reply.status_code == 409 else "Key không hợp lệ, hết hạn hoặc đã bị thu hồi."
            return {"error": reason, "active": False} if not key else {"error": reason}
        reply.raise_for_status()
        envelope = reply.json()
    except (requests.ConnectionError, requests.Timeout):
        if key:
            return {"error": "Không kết nối được máy chủ kích hoạt."}
        envelope = state["grant"]
        offline = True
    claims = verify(envelope, "license")
    now = int(time.time())
    expiry = claims["expires_at"]
    until = claims["valid_until"]
    if (claims["device_id"] != credentials["device_id"] or "export" not in claims["permissions"]
            or not claims["issued_at"] <= now < until or (expiry is not None and now >= expiry)):
        return {"active": False, "error": "Giấy phép không còn hiệu lực. Hãy kiểm tra kết nối và giờ hệ thống."}
    if not offline:
        save("license", {"credentials": credentials, "grant": envelope})
    label = "Vĩnh viễn" if expiry is None else "Hạn " + time.strftime("%d/%m/%Y", time.localtime(expiry))
    if offline:
        label += " · Offline đến " + time.strftime("%H:%M %d/%m",time.localtime(until))
    return {"active": True, "message": "PRO · " + label, "licenseId": claims["license_id"]}


def handle(task, opts):
    try:
        if task == "license_update":
            return update(opts["version"])
        return check(opts["key"] if task == "license_activate" else None)
    except keyring.errors.KeyringError:
        return {"error": "Không mở được kho bảo mật. Hãy mở khóa Keyring hoặc Windows Credential Manager."}
    except requests.RequestException:
        return {"error": "Không thể kiểm tra với VietDub Server."}
    except Exception:
        return {"error": "Không thể xác minh dữ liệu hoặc chữ ký của VietDub Server."}
