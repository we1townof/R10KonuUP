"""Gerçek Chrome/Edge — Playwright yok, normal tarayıcı gibi."""

from __future__ import annotations

import json
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Optional

ROOT = Path(__file__).resolve().parent
PROFILE_DIR = ROOT / ".r10_browser_profile"
LOGIN_URL = "https://www.r10.net/login.php"
DEBUG_PORT = 9333

CHROME_CANDIDATES = [
    Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
    Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
    Path.home() / r"AppData\Local\Google\Chrome\Application\chrome.exe",
    Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
    Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
]


def find_browser() -> Path:
    for path in CHROME_CANDIDATES:
        if path.is_file():
            return path
    raise FileNotFoundError(
        "Chrome veya Edge bulunamadı. Lütfen Google Chrome kurun."
    )


def _port_open(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.5)
        return sock.connect_ex(("127.0.0.1", port)) == 0


class BrowserManager:
    """Sistem Chrome'unu kendi profiliyle açar; giriş/UP aynı oturumu kullanır."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._proc: Optional[subprocess.Popen] = None
        self._browser = find_browser()
        self._port = DEBUG_PORT

    def start(self) -> None:
        with self._lock:
            self._ensure_chrome()

    def stop(self) -> None:
        with self._lock:
            if self._proc is not None and self._proc.poll() is None:
                try:
                    self._proc.terminate()
                    self._proc.wait(timeout=5)
                except Exception:
                    try:
                        self._proc.kill()
                    except Exception:
                        pass
            self._proc = None

    def open_login(self) -> None:
        with self._lock:
            self._ensure_chrome()
            tab = self._new_tab(LOGIN_URL)
            self._activate(tab.get("id"))

    def visit(self, url: str) -> None:
        with self._lock:
            self._ensure_chrome()
            tab = self._new_tab(url)
            tab_id = tab.get("id")
            time.sleep(2.5)
            if tab_id:
                self._close_tab(tab_id)

    def _ensure_chrome(self) -> None:
        if _port_open(self._port):
            return

        PROFILE_DIR.mkdir(parents=True, exist_ok=True)
        args = [
            str(self._browser),
            f"--user-data-dir={PROFILE_DIR}",
            f"--remote-debugging-port={self._port}",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-session-crashed-bubble",
            "--hide-crash-restore-bubble",
            "about:blank",
        ]
        self._proc = subprocess.Popen(
            args,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

        deadline = time.time() + 30
        while time.time() < deadline:
            if _port_open(self._port):
                time.sleep(0.4)
                return
            if self._proc.poll() is not None:
                raise RuntimeError(
                    "Chrome/Edge hemen kapandı. "
                    "Eski profil kilitli olabilir — uygulamayı kapatıp "
                    ".r10_browser_profile klasörünü silip tekrar deneyin."
                )
            time.sleep(0.25)

        raise TimeoutError("Tarayıcı hata ayıklama portu açılmadı.")

    def _cdp(self, path: str, method: str = "GET") -> Any:
        url = f"http://127.0.0.1:{self._port}{path}"
        req = urllib.request.Request(url, method=method)
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as exc:
            # Eski Chrome'larda /json/new GET ister
            if method == "PUT" and exc.code in (404, 405):
                req2 = urllib.request.Request(url, method="GET")
                with urllib.request.urlopen(req2, timeout=15) as resp:
                    raw = resp.read().decode("utf-8", errors="replace")
                    return json.loads(raw) if raw else None
            raise

    def _new_tab(self, target_url: str) -> dict:
        # /json/new?URL — gerçek Chrome sekmesi (Playwright yok)
        encoded = urllib.parse.quote(target_url, safe=":/?&=#%+")
        data = self._cdp(f"/json/new?{encoded}", method="PUT")
        if not isinstance(data, dict):
            raise RuntimeError("Yeni sekme açılamadı")
        return data

    def _activate(self, tab_id: Optional[str]) -> None:
        if not tab_id:
            return
        try:
            self._cdp(f"/json/activate/{tab_id}")
        except Exception:
            pass

    def _close_tab(self, tab_id: str) -> None:
        try:
            self._cdp(f"/json/close/{tab_id}")
        except Exception:
            pass
