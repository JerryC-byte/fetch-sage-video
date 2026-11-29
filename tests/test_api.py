"""Unit + smoke tests. No network required except one marked integration test."""

import time

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

import app as app_module
import downloader


# ---------------------------------------------------------------- units
def test_presets_have_format_strings():
    for preset_id, preset in downloader.PRESETS.items():
        assert preset["format"], preset_id
        assert isinstance(preset["audio"], bool)
    assert set(downloader.PRESETS) == {"best", "1080p", "720p", "audio"}


def test_audio_preset_uses_postprocessor():
    opts_format = downloader.PRESETS["audio"]["format"]
    assert opts_format == "ba/b"


def test_safe_filename_strips_separators():
    name = downloader.safe_filename('a/b\\c:d*e?f"g<h>i|j', "mp4")
    assert "/" not in name and "\\" not in name and ":" not in name
    assert name.endswith(".mp4")


def test_safe_filename_caps_length():
    name = downloader.safe_filename("长" * 200, "mp3")
    assert len(name) <= 80 + len(".mp3")


def test_safe_filename_falls_back():
    assert downloader.safe_filename("///", "mp4") == "video.mp4"


def test_friendly_error_maps_known_cases():
    assert "不支持" in downloader.friendly_error(Exception("ERROR: Unsupported URL: https://x"))
    assert "登录" in downloader.friendly_error(Exception("Sign in to confirm you're not a bot"))
    assert "404" in downloader.friendly_error(Exception("HTTP Error 404: Not Found"))
    # unknown errors are passed through, truncated
    msg = downloader.friendly_error(Exception("x" * 500))
    assert len(msg) <= 200


# ---------------------------------------------------------------- url validation
def test_validate_url_accepts_public_https():
    assert app_module.validate_url("https://www.bilibili.com/video/BV1xx411c7mD").startswith("https://")


@pytest.mark.parametrize("bad", [
    "", "   ",
    "ftp://example.com/a",
    "www.bilibili.com/video/x",
    "http://localhost/x",
    "http://127.0.0.1/x",
    "http://192.168.1.5/x",
    "http://10.0.0.1/x",
    "http://172.20.1.1/x",
])
def test_validate_url_rejects_bad_input(bad):
    with pytest.raises(HTTPException):
        app_module.validate_url(bad)


def test_validate_url_rejects_too_long():
    with pytest.raises(HTTPException):
        app_module.validate_url("https://example.com/" + "a" * 3000)


# ---------------------------------------------------------------- proxy split
def test_is_domestic_hosts():
    for url in [
        "https://www.bilibili.com/video/BV1x",
        "https://b23.tv/abc",
        "https://v.douyin.com/abc",
        "https://www.iqiyi.com/v/abc",
        "https://video.qq.com/x",
        "https://some.site.cn/x",
    ]:
        assert downloader._is_domestic(url), url


def test_is_not_domestic_hosts():
    for url in [
        "https://www.youtube.com/watch?v=x",
        "https://x.com/a",
        "https://www.tiktok.com/@a",
    ]:
        assert not downloader._is_domestic(url), url


def test_proxy_for_url_split(monkeypatch):
    monkeypatch.setattr(downloader, "PROXY_URL", "http://127.0.0.1:7890")
    # domestic: forced direct even when a proxy is configured
    assert downloader._proxy_for_url("https://www.bilibili.com/v") == ""
    # foreign: the configured proxy
    assert downloader._proxy_for_url("https://www.youtube.com/v") == "http://127.0.0.1:7890"
    # no proxy configured: foreign follows environment (None), still direct for domestic
    monkeypatch.setattr(downloader, "PROXY_URL", "")
    assert downloader._proxy_for_url("https://www.youtube.com/v") is None
    assert downloader._proxy_for_url("https://www.bilibili.com/v") == ""


# ---------------------------------------------------------------- api smoke
@pytest.fixture()
def client():
    with TestClient(app_module.app) as c:
        yield c


def test_health(client):
    data = client.get("/api/health").json()
    assert data["ok"] is True
    assert data["lan_url"].startswith("http://")
    assert data["proxy_foreign"] in ("", "env") or data["proxy_foreign"].startswith("http")


def test_create_task_rejects_unknown_preset(client):
    resp = client.post("/api/tasks", json={"url": "https://example.com/v", "preset": "8k"})
    assert resp.status_code == 400


def test_create_task_rejects_local_url(client):
    resp = client.post("/api/tasks", json={"url": "http://127.0.0.1/x"})
    assert resp.status_code == 400


def test_get_missing_task_404(client):
    assert client.get("/api/tasks/YD00000000-0000").status_code == 404


def test_file_endpoint_rejects_unfinished(client):
    # create against an unreachable public URL, then check the file gate
    resp = client.post("/api/tasks", json={"url": "https://example.invalid/a", "preset": "best"})
    assert resp.status_code == 200
    task_id = resp.json()["id"]
    assert client.get(f"/api/tasks/{task_id}/file").status_code == 400


def test_index_page_served(client):
    resp = client.get("/")
    assert resp.status_code == 200
    assert "万能取件" in resp.text
    assert client.get("/style.css").status_code == 200
    assert client.get("/app.js").status_code == 200
