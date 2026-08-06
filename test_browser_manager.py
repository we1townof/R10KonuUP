"""browser_manager testleri."""

from __future__ import annotations

import tempfile
import urllib.parse
from pathlib import Path

from browser_manager import (
    UP_SUCCESS_TEXT,
    cookies_to_set_params,
    encode_json_new_path,
    extract_up_token,
    load_session_file,
    save_session_file,
    verify_up_page_text,
    verify_up_result_url,
)


def test_up_url_token_not_truncated() -> None:
    url = "https://www.r10.net/up.php?do=up&t=rokitoMRWpZqoJmJwmlYYGU5qgw"
    path = encode_json_new_path(url)
    assert "&" not in path[len("/json/new?") :]
    assert urllib.parse.unquote(path[len("/json/new?") :]) == url


def test_extract_up_token() -> None:
    assert (
        extract_up_token("https://www.r10.net/up.php?do=up&t=km6mdOR108srokito5OcZzbP3OGbA")
        == "km6mdOR108srokito5OcZzbP3OGbA"
    )


def test_cookies_to_set_params_keeps_all_domains() -> None:
    cookies = [
        {"name": "sessionhash", "value": "abc", "domain": ".r10.net", "path": "/", "expires": -1},
        {"name": "cf_clearance", "value": "tok", "domain": ".r10.net", "path": "/", "secure": True},
        {"name": "other", "value": "1", "domain": ".example.com", "path": "/"},
    ]
    params = cookies_to_set_params(cookies)
    assert len(params) == 3
    domains = {p["domain"] for p in params}
    assert ".example.com" in domains
    assert ".r10.net" in domains


def test_session_file_roundtrip_includes_browser() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "sess.json"
        browser = Path(tmp) / "chrome.exe"
        browser.write_text("", encoding="utf-8")
        cookies = [{"name": "a", "value": "1", "domain": ".r10.net", "path": "/"}]
        save_session_file(cookies, browser, path)
        saved_browser, loaded = load_session_file(path)
        assert saved_browser == str(browser)
        assert loaded == cookies


def test_verify_up_page_text_ok() -> None:
    verify_up_page_text(UP_SUCCESS_TEXT)


def test_verify_up_result_rejects_truncated() -> None:
    try:
        verify_up_result_url(
            "https://www.r10.net/up.php?do=up&t=TOKEN",
            "https://www.r10.net/up.php?do=up",
        )
        raise AssertionError("fail")
    except RuntimeError:
        pass


if __name__ == "__main__":
    test_up_url_token_not_truncated()
    test_extract_up_token()
    test_cookies_to_set_params_keeps_all_domains()
    test_session_file_roundtrip_includes_browser()
    test_verify_up_page_text_ok()
    test_verify_up_result_rejects_truncated()
    print("ok")
