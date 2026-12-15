import io
import json
import urllib.error
import urllib.request

import pytest

from scribefold.updater import check_for_updates, is_newer_version, parse_version


def test_version_parsing_and_comparison() -> None:
    assert parse_version("v0.5.0") == (0, 5, 0)
    assert parse_version("0.4.1-beta") == (0, 4, 1)
    assert is_newer_version("v0.5.0", "0.4.0") is True
    assert is_newer_version("v0.5.0", "0.5.0") is False
    assert is_newer_version("v0.4.9", "0.5.0") is False


def test_check_for_updates_detects_new_version(monkeypatch: pytest.MonkeyPatch) -> None:
    payload = json.dumps(
        {
            "tag_name": "v0.6.0",
            "html_url": "https://github.com/rezerofgit/scribefold/releases/tag/v0.6.0",
        }
    ).encode("utf-8")

    class FakeResp(io.BytesIO):
        def __enter__(self) -> "FakeResp":
            return self

        def __exit__(self, *_args: object) -> None:
            self.close()

    monkeypatch.setattr(urllib.request, "urlopen", lambda *_a, **_kw: FakeResp(payload))

    res = check_for_updates("0.5.0")
    assert res.ok is True
    assert res.has_update is True
    assert res.latest_version == "0.6.0"


def test_check_for_updates_handles_network_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def raise_err(*_args: object, **_kwargs: object) -> object:
        raise urllib.error.URLError("offline")

    monkeypatch.setattr(urllib.request, "urlopen", raise_err)

    res = check_for_updates("0.5.0")
    assert res.ok is False
    assert "不影响本地功能使用" in res.error