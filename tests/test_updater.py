"""OTA 更新测试（mock 网络）。"""

import io
import json
from typing import ClassVar

from dbsnapshot import updater


class _FakeResp(io.BytesIO):
    headers: ClassVar[dict] = {}

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def _fake_urlopen(payload: dict):
    def _open(request, timeout=0):
        return _FakeResp(json.dumps(payload).encode())
    return _open


def test_parse_version():
    assert updater.parse_version("v0.2.0") == (0, 2, 0)
    assert updater.parse_version("1.10") == (1, 10)


def test_is_newer():
    assert updater.is_newer("0.2.1", "0.2.0")
    assert not updater.is_newer("0.2.0", "0.2.0")
    assert not updater.is_newer("0.1.9", "0.2.0")
    assert updater.is_newer("0.2", "0.1.9")


def test_check_update_has_new(monkeypatch):
    payload = {
        "tag_name": "v9.9.9",
        "body": "release notes",
        "html_url": "https://github.com/x/y/releases/v9.9.9",
        "assets": [{"name": "OracleSchemaTool-v9.9.9-win64.zip",
                    "browser_download_url": "https://example.com/x.zip"}],
    }
    monkeypatch.setattr(updater.urllib.request, "urlopen", _fake_urlopen(payload))
    info = updater.check_update()
    assert info is not None
    assert info.version == "9.9.9"
    assert info.asset_url.endswith(".zip")


def test_check_update_up_to_date(monkeypatch):
    payload = {"tag_name": "v0.0.1", "assets": []}
    monkeypatch.setattr(updater.urllib.request, "urlopen", _fake_urlopen(payload))
    assert updater.check_update() is None


def test_check_update_no_asset(monkeypatch):
    payload = {"tag_name": "v9.9.9", "assets": [{"name": "notes.txt",
                                                "browser_download_url": "u"}]}
    monkeypatch.setattr(updater.urllib.request, "urlopen", _fake_urlopen(payload))
    assert updater.check_update() is None
