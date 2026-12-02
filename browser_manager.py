"""Giriş görünür; UP headless — çerezler dosyaya kaydedilip aktarılır."""

from __future__ import annotations

import base64
import json
import os
import socket
import struct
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
COOKIES_FILE = ROOT / ".r10_session_cookies.json"
UA_FILE = ROOT / ".r10_user_agent.json"  # görünür Chrome kimliği; headless aynısını kullanır
HOME_URL = "https://www.r10.net/"
DEVICE_CHECK_TEXTS = ("bu cihazı doğrulayın", "henüz doğrulanmadı", "bu tarayıcıyı doğrulayın")
LOGIN_URL = "https://www.r10.net/login.php"
DEBUG_PORT = 9333
UP_SUCCESS_TEXT = "Konunuz başarıyla üste taşınmıştır"

CHROME_CANDIDATES = [
    Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
    Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
    Path.home() / r"AppData\Local\Google\Chrome\Application\chrome.exe",
    Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
    Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
]


class LoginWindowOpen(RuntimeError):
    """visit() giriş penceresi açıkken çağrıldı."""


class DeviceVerificationNeeded(RuntimeError):
    """r10 «Bu cihazı doğrulayın» sayfası çıktı; kullanıcı görünür pencerede doğrulamalı."""


def find_browser() -> Path:
    for path in CHROME_CANDIDATES:
        if path.is_file():
            return path
    raise FileNotFoundError(
        "Chrome veya Edge bulunamadı. Lütfen Google Chrome kurun."
    )


def encode_json_new_path(target_url: str) -> str:
    return "/json/new?" + urllib.parse.quote(target_url, safe="")


def extract_up_token(url: str) -> Optional[str]:
    qs = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
    values = qs.get("t") or []
    return values[0] if values else None


def cookies_to_set_params(cookies: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Storage.getCookies çıktısını Storage.setCookies parametresine çevir (tüm çerezler)."""
    params: list[dict[str, Any]] = []
    for c in cookies:
        name = c.get("name")
        value = c.get("value")
        domain = c.get("domain")
        if name is None or value is None or not domain:
            continue
        item: dict[str, Any] = {
            "name": name,
            "value": value,
            "domain": domain,
            "path": c.get("path") or "/",
        }
        expires = c.get("expires")
        if isinstance(expires, (int, float)) and expires > 0:
            item["expires"] = expires
        if c.get("httpOnly"):
            item["httpOnly"] = True
        if c.get("secure"):
            item["secure"] = True
        same_site = c.get("sameSite")
        if same_site in ("Strict", "Lax", "None"):
            item["sameSite"] = same_site
        if c.get("priority"):
            item["priority"] = c["priority"]
        if c.get("sameParty"):
            item["sameParty"] = True
        if c.get("sourceScheme"):
            item["sourceScheme"] = c["sourceScheme"]
        if isinstance(c.get("sourcePort"), int) and c["sourcePort"] > 0:
            item["sourcePort"] = c["sourcePort"]
        if c.get("partitionKey"):
            item["partitionKey"] = c["partitionKey"]
        params.append(item)
    return params


def load_session_file(path: Path = COOKIES_FILE) -> tuple[Optional[str], list[dict[str, Any]]]:
    """(browser_path, cookies) — eski format sadece liste olabilir."""
    if not path.exists():
        return None, []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None, []
    if isinstance(data, list):
        return None, data
    if isinstance(data, dict):
        cookies = data.get("cookies") or []
        browser = data.get("browser")
        return (str(browser) if browser else None), (cookies if isinstance(cookies, list) else [])
    return None, []


def save_session_file(
    cookies: list[dict[str, Any]],
    browser: Path,
    path: Path = COOKIES_FILE,
) -> None:
    path.write_text(
        json.dumps(
            {
                "browser": str(browser),
                "cookies": cookies,
                "saved_at": int(time.time()),
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

def verify_up_result_url(requested: str, final: str) -> None:
    final = final or ""
    final_l = final.lower()
    if not final or final_l.startswith("about:"):
        raise RuntimeError(f"UP sayfası yüklenmedi. Gerçek URL: {final!r}")
    if "login.php" in final_l:
        raise RuntimeError(f"UP yerine giriş sayfasına düşüldü. Gerçek URL: {final}")
    if "r10.net" not in final_l:
        raise RuntimeError(f"Beklenmeyen site. İstenen: {requested} | Gerçek: {final}")
    token = extract_up_token(requested)
    if "up.php" in final_l and token and token not in final:
        raise RuntimeError(
            f"UP linkine gidilmedi (token yok). İstenen: {requested} | Gerçek: {final}"
        )


def verify_up_page_text(page_text: str) -> None:
    text = page_text or ""
    if UP_SUCCESS_TEXT in text:
        return
    lower = text.lower()
    snippet = " ".join(text.split())[:180]
    if any(t in lower for t in DEVICE_CHECK_TEXTS):
        raise DeviceVerificationNeeded(
            "r10 cihaz doğrulaması istiyor. Açılan pencerede doğrulayıp «Oturumu Kaydet»e basın. "
            f"Sayfa: {snippet!r}"
        )
    if "giriş" in lower or "giris" in lower or "login" in lower:
        raise RuntimeError(
            "UP sayfasında oturum yok. «R10'a Giriş Yap» → giriş → "
            "«Oturumu Kaydet» ile çerezleri kaydedin. "
            f"Sayfa: {snippet!r}"
        )
    raise RuntimeError(
        f"UP başarısız — «{UP_SUCCESS_TEXT}» yok. Sayfa: {snippet!r}"
    )


def _port_open(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.5)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def _recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise RuntimeError("WebSocket bağlantısı koptu")
        buf.extend(chunk)
    return bytes(buf)


def _ws_recv_frame(sock: socket.socket) -> bytes:
    header = _recv_exact(sock, 2)
    opcode = header[0] & 0x0F
    masked = (header[1] & 0x80) != 0
    length = header[1] & 0x7F
    if length == 126:
        length = struct.unpack("!H", _recv_exact(sock, 2))[0]
    elif length == 127:
        length = struct.unpack("!Q", _recv_exact(sock, 8))[0]
    mask = _recv_exact(sock, 4) if masked else b""
    payload = _recv_exact(sock, length)
    if masked:
        payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
    if opcode == 0x8:
        raise RuntimeError("WebSocket kapandı")
    if opcode != 0x1:
        raise RuntimeError(f"Beklenmeyen WS opcode: {opcode}")
    return payload


def _ws_send_text(sock: socket.socket, text: str) -> None:
    payload = text.encode("utf-8")
    header = bytearray([0x81])
    mask_bit = 0x80
    n = len(payload)
    if n < 126:
        header.append(mask_bit | n)
    elif n < 65536:
        header.append(mask_bit | 126)
        header.extend(struct.pack("!H", n))
    else:
        header.append(mask_bit | 127)
        header.extend(struct.pack("!Q", n))
    mask = os.urandom(4)
    header.extend(mask)
    masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
    sock.sendall(header + masked)


class CdpConnection:
    def __init__(self, ws_url: str, timeout: float = 30.0) -> None:
        self.timeout = timeout
        parsed = urllib.parse.urlparse(ws_url)
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or 80
        path = parsed.path or "/"
        if parsed.query:
            path += "?" + parsed.query

        key = base64.b64encode(os.urandom(16)).decode("ascii")
        req = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {host}:{port}\r\n"
            f"Upgrade: websocket\r\n"
            f"Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            f"Sec-WebSocket-Version: 13\r\n"
            f"\r\n"
        )
        self._sock = socket.create_connection((host, port), timeout=timeout)
        self._sock.settimeout(timeout)
        self._sock.sendall(req.encode("ascii"))
        raw = b""
        while b"\r\n\r\n" not in raw:
            chunk = self._sock.recv(4096)
            if not chunk:
                raise RuntimeError("CDP WebSocket handshake başarısız")
            raw += chunk
        if b"101" not in raw.split(b"\r\n", 1)[0]:
            raise RuntimeError("CDP WS upgrade reddedildi")
        self._next_id = 0

    def close(self) -> None:
        try:
            self._sock.close()
        except Exception:
            pass

    def call(
        self,
        method: str,
        params: Optional[dict] = None,
        session_id: Optional[str] = None,
        timeout: Optional[float] = None,
    ) -> Any:
        self._next_id += 1
        msg_id = self._next_id
        payload: dict[str, Any] = {
            "id": msg_id,
            "method": method,
            "params": params or {},
        }
        if session_id:
            payload["sessionId"] = session_id
        _ws_send_text(self._sock, json.dumps(payload))
        return self._wait_result(msg_id, timeout or self.timeout)

    def wait_event(
        self,
        event_method: str,
        session_id: Optional[str] = None,
        timeout: Optional[float] = None,
    ) -> dict:
        deadline = time.time() + (timeout or self.timeout)
        while time.time() < deadline:
            remaining = max(0.1, deadline - time.time())
            self._sock.settimeout(remaining)
            try:
                frame = _ws_recv_frame(self._sock)
            except socket.timeout:
                break
            data = json.loads(frame.decode("utf-8"))
            if data.get("method") != event_method:
                continue
            if session_id and data.get("sessionId") != session_id:
                continue
            return data
        raise TimeoutError(f"CDP event beklenmedi: {event_method}")

    def _wait_result(self, msg_id: int, timeout: float) -> Any:
        deadline = time.time() + timeout
        while time.time() < deadline:
            remaining = max(0.1, deadline - time.time())
            self._sock.settimeout(remaining)
            try:
                frame = _ws_recv_frame(self._sock)
            except socket.timeout:
                break
            data = json.loads(frame.decode("utf-8"))
            if data.get("id") != msg_id:
                continue
            if "error" in data:
                raise RuntimeError(data["error"])
            return data.get("result")
        raise TimeoutError(f"CDP yanıtı gelmedi (id={msg_id})")


class BrowserManager:
    """Aynı Chrome + aynı profil. Oturum: tüm çerezler dosyaya → headless'e geri yazılır."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._proc: Optional[subprocess.Popen] = None
        self._browser = find_browser()
        self._port = DEBUG_PORT
        self._mode: Optional[str] = None

    def start(self) -> None:
        pass

    def stop(self) -> None:
        with self._lock:
            # Kapanırken canlı oturumu kaydetmeyi dene
            try:
                if _port_open(self._port):
                    self._export_cookies_unlocked()
            except Exception:
                pass
            self._stop_chrome_unlocked()

    def login_open(self) -> bool:
        """Görünür giriş penceresi açık mı? (Açıkken UP döngüsü pencereyi kapatmamalı.)"""
        return self._mode == "headed" and _port_open(self._port)

    def open_login(self, url: str = LOGIN_URL) -> None:
        with self._lock:
            self._ensure_chrome(mode="headed")
            tab = self._new_tab(url)
            self._activate(tab.get("id"))
            self._bring_window_forward()

    def save_session(self) -> int:
        """Aynı tarayıcıdaki TÜM çerezleri diske yazar; profil aynı kalır. Chrome kapanır."""
        with self._lock:
            if not _port_open(self._port):
                raise RuntimeError(
                    "Chrome açık değil. Önce giriş yapın, sonra oturumu kaydedin."
                )
            if self._mode == "headed":
                try:
                    self._capture_user_agent_unlocked()
                except Exception:
                    pass
            cookies = self._export_cookies_unlocked()
            self._stop_chrome_unlocked()
            return len(cookies)

    def visit(self, url: str) -> str:
        """Aynı tarayıcı + profil, headless; kayıtlı tüm çerezler yüklenir."""
        with self._lock:
            # Görünür giriş penceresi açıksa ASLA kapatma (kullanıcı giriş yapıyor olabilir).
            if self._mode == "headed" and _port_open(self._port):
                raise LoginWindowOpen("Giriş penceresi açık; UP ertelendi.")
            if _port_open(self._port) and self._mode != "headless":
                try:
                    self._export_cookies_unlocked()
                except Exception:
                    pass
                self._stop_chrome_unlocked()

            saved_browser, cookies = load_session_file()
            if saved_browser:
                path = Path(saved_browser)
                if path.is_file():
                    self._browser = path
            if not cookies:
                raise RuntimeError(
                    "Kayıtlı oturum yok. «R10'a Giriş Yap» → giriş yap → "
                    "«Oturumu Kaydet» butonuna bas."
                )

            try:
                self._ensure_chrome(mode="headless")
                self._import_cookies_unlocked(cookies)
                try:
                    return self._navigate_and_verify(url)
                finally:
                    # r10 bazı çerezleri (cihazkanit vb.) her ziyarette yeniler; dosyayı güncel tut.
                    try:
                        self._export_cookies_unlocked()
                    except Exception:
                        pass
            finally:
                self._stop_chrome_unlocked()

    def _export_cookies_unlocked(self) -> list[dict[str, Any]]:
        cdp = CdpConnection(self._browser_ws_url(), timeout=20.0)
        try:
            try:
                result = cdp.call("Storage.getCookies")
            except Exception:
                result = cdp.call("Network.getAllCookies")
            cookies = list((result or {}).get("cookies") or [])
            if not cookies:
                raise RuntimeError(
                    "Hiç çerez bulunamadı. Giriş yaptığınızdan emin olun."
                )
            save_session_file(cookies, self._browser)
            return cookies
        finally:
            cdp.close()

    def _capture_user_agent_unlocked(self) -> None:
        """Görünür Chrome'un userAgent + client hints bilgisini kaydet (headless aynısını gösterir)."""
        pages = [t for t in (self._cdp("/json/list") or []) if t.get("type") == "page"]
        page = next((t for t in pages if "r10.net" in (t.get("url") or "")), None)
        if not page or not page.get("webSocketDebuggerUrl"):
            return
        cdp = CdpConnection(page["webSocketDebuggerUrl"], timeout=15.0)
        try:
            res = cdp.call(
                "Runtime.evaluate",
                {
                    "expression": "(async()=>{const d=navigator.userAgentData;"
                    "const h=d?await d.getHighEntropyValues(['architecture','bitness','model',"
                    "'platformVersion','fullVersion','fullVersionList','wow64']):{};"
                    "return {ua:navigator.userAgent,lang:navigator.language,"
                    "brands:d?d.brands:[],mobile:d?d.mobile:false,platform:d?d.platform:'Windows',h:h};})()",
                    "awaitPromise": True,
                    "returnByValue": True,
                },
            )
        finally:
            cdp.close()
        info = ((res or {}).get("result") or {}).get("value")
        if isinstance(info, dict) and info.get("ua") and "Headless" not in info["ua"]:
            UA_FILE.write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")

    def _user_agent_override(self, cdp: "CdpConnection") -> Optional[dict]:
        """Headless için Emulation.setUserAgentOverride parametresi (HeadlessChrome izini sil)."""
        info: dict = {}
        try:
            info = json.loads(UA_FILE.read_text(encoding="utf-8"))
        except Exception:
            info = {}
        if not info.get("ua"):
            try:
                ver = cdp.call("Browser.getVersion") or {}
                ua = str(ver.get("userAgent") or "").replace("HeadlessChrome", "Chrome")
            except Exception:
                ua = ""
            if not ua:
                return None
            return {"userAgent": ua, "acceptLanguage": "tr-TR,tr", "platform": "Win32"}
        h = info.get("h") or {}
        meta = {
            "brands": info.get("brands") or [],
            "fullVersionList": h.get("fullVersionList") or [],
            "fullVersion": h.get("fullVersion") or "",
            "platform": info.get("platform") or "Windows",
            "platformVersion": h.get("platformVersion") or "",
            "architecture": h.get("architecture") or "",
            "model": h.get("model") or "",
            "mobile": bool(info.get("mobile")),
            "bitness": h.get("bitness") or "",
            "wow64": bool(h.get("wow64")),
        }
        lang = info.get("lang") or "tr-TR"
        return {
            "userAgent": info["ua"],
            "acceptLanguage": f"{lang},{lang.split('-')[0]}",
            "platform": "Win32",
            "userAgentMetadata": meta,
        }

    def _import_cookies_unlocked(self, cookies: list[dict[str, Any]]) -> None:
        params = cookies_to_set_params(cookies)
        if not params:
            raise RuntimeError("Aktarılacak çerez yok")
        cdp = CdpConnection(self._browser_ws_url(), timeout=20.0)
        try:
            cdp.call("Storage.setCookies", {"cookies": params})
        finally:
            cdp.close()

    def _navigate_and_verify(self, url: str) -> str:
        cdp = CdpConnection(self._browser_ws_url(), timeout=45.0)
        target_id: Optional[str] = None
        try:
            created = cdp.call(
                "Target.createTarget",
                {"url": "about:blank", "background": True, "newWindow": False},
            )
            target_id = (created or {}).get("targetId")
            if not target_id:
                raise RuntimeError("Headless sekme oluşturulamadı")

            attached = cdp.call(
                "Target.attachToTarget",
                {"targetId": target_id, "flatten": True},
            )
            session_id = (attached or {}).get("sessionId")
            if not session_id:
                raise RuntimeError("Headless sekmeye bağlanılamadı")

            cdp.call("Page.enable", session_id=session_id)
            cdp.call("Runtime.enable", session_id=session_id)
            override = self._user_agent_override(cdp)
            if override:
                cdp.call("Emulation.setUserAgentOverride", override, session_id=session_id)

            nav = cdp.call(
                "Page.navigate",
                {"url": url},
                session_id=session_id,
                timeout=30.0,
            )
            if (nav or {}).get("errorText"):
                raise RuntimeError(f"Navigasyon hatası: {nav['errorText']}")

            try:
                cdp.wait_event("Page.loadEventFired", session_id=session_id, timeout=25.0)
            except TimeoutError:
                pass
            time.sleep(1.5)

            href_result = cdp.call(
                "Runtime.evaluate",
                {"expression": "location.href", "returnByValue": True},
                session_id=session_id,
            )
            final = ((href_result or {}).get("result") or {}).get("value") or ""
            if not isinstance(final, str) or not final:
                info = cdp.call("Target.getTargetInfo", {"targetId": target_id})
                final = ((info or {}).get("targetInfo") or {}).get("url") or ""

            verify_up_result_url(url, str(final))

            text_result = cdp.call(
                "Runtime.evaluate",
                {
                    "expression": "document.body ? (document.body.innerText || '') : ''",
                    "returnByValue": True,
                },
                session_id=session_id,
            )
            page_text = ((text_result or {}).get("result") or {}).get("value") or ""
            verify_up_page_text(str(page_text))
            return str(final)
        finally:
            if target_id:
                try:
                    cdp.call("Target.closeTarget", {"targetId": target_id})
                except Exception:
                    pass
            cdp.close()

    def _ensure_chrome(self, mode: str) -> None:
        if _port_open(self._port):
            if self._mode == mode:
                return
            self._stop_chrome_unlocked()

        PROFILE_DIR.mkdir(parents=True, exist_ok=True)
        args = [
            str(self._browser),
            f"--user-data-dir={PROFILE_DIR}",
            f"--remote-debugging-port={self._port}",
            "--remote-allow-origins=*",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-session-crashed-bubble",
            "--hide-crash-restore-bubble",
        ]
        if mode == "headless":
            args += ["--headless=new", "--disable-gpu", "--window-size=1280,720"]
        else:
            args.append("--start-maximized")
        args.append("about:blank")

        self._proc = subprocess.Popen(
            args,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        self._mode = mode

        deadline = time.time() + 30
        while time.time() < deadline:
            if _port_open(self._port):
                time.sleep(0.6)
                return
            if self._proc.poll() is not None:
                self._proc = None
                self._mode = None
                raise RuntimeError(
                    "Chrome/Edge hemen kapandı. "
                    ".r10_browser_profile klasörünü silip tekrar deneyin."
                )
            time.sleep(0.25)
        raise TimeoutError("Tarayıcı hata ayıklama portu açılmadı.")

    def _stop_chrome_unlocked(self) -> None:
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
        self._mode = None

        if _port_open(self._port):
            try:
                subprocess.run(
                    [
                        "powershell",
                        "-NoProfile",
                        "-Command",
                        f"$c = Get-NetTCPConnection -LocalPort {self._port} -ErrorAction SilentlyContinue | "
                        f"Select-Object -First 1 -ExpandProperty OwningProcess; "
                        f"if ($c) {{ Stop-Process -Id $c -Force -ErrorAction SilentlyContinue }}",
                    ],
                    capture_output=True,
                    timeout=10,
                    check=False,
                )
                time.sleep(0.6)
            except Exception:
                pass

    def _cdp(self, path: str, method: str = "GET") -> Any:
        url = f"http://127.0.0.1:{self._port}{path}"
        req = urllib.request.Request(url, method=method)
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as exc:
            if method == "PUT" and exc.code in (404, 405):
                req2 = urllib.request.Request(url, method="GET")
                with urllib.request.urlopen(req2, timeout=15) as resp:
                    raw = resp.read().decode("utf-8", errors="replace")
                    return json.loads(raw) if raw else None
            raise

    def _browser_ws_url(self) -> str:
        version = self._cdp("/json/version")
        if not isinstance(version, dict) or not version.get("webSocketDebuggerUrl"):
            raise RuntimeError("Browser WebSocket adresi alınamadı")
        return version["webSocketDebuggerUrl"]

    def _new_tab(self, target_url: str) -> dict:
        data = self._cdp(encode_json_new_path(target_url), method="PUT")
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

    def _bring_window_forward(self) -> None:
        try:
            import ctypes

            user32 = ctypes.windll.user32  # type: ignore[attr-defined]
            pid = self._proc.pid if self._proc else None
            if not pid:
                return
            targets: list[int] = []

            @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
            def enum_cb(hwnd, _lparam):  # type: ignore[misc]
                proc_id = ctypes.c_ulong()
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(proc_id))
                if proc_id.value == pid and user32.GetWindow(hwnd, 4) == 0:
                    targets.append(hwnd)
                return True

            user32.EnumWindows(enum_cb, 0)
            for hwnd in targets:
                user32.ShowWindow(hwnd, 9)
                user32.SetForegroundWindow(hwnd)
        except Exception:
            pass
