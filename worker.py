"""Arka plan UP worker'ı."""

from __future__ import annotations

import random
import threading
import time
from typing import Any, Callable, Optional

import storage
from browser_manager import HOME_URL, BrowserManager, DeviceVerificationNeeded, LoginWindowOpen
from notify import notify

LogCallback = Callable[[str, str], None]
JobsCallback = Callable[[list[dict[str, Any]]], None]


class UpWorker:
    def __init__(
        self,
        browser: BrowserManager,
        on_log: Optional[LogCallback] = None,
        on_jobs_updated: Optional[JobsCallback] = None,
        check_interval: float = 10.0,
    ) -> None:
        self.browser = browser
        self.on_log = on_log or (lambda _m, _t: None)
        self.on_jobs_updated = on_jobs_updated or (lambda _j: None)
        self.check_interval = check_interval
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="up-worker", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=5)

    def _pick_target(self, job: dict[str, Any]) -> tuple[Optional[str], str]:
        urls = job.get("urls") or []
        if urls:
            selected = random.choice(urls)
            if isinstance(selected, str):
                return selected, "Bilinmeyen Konu"
            return selected.get("url"), selected.get("label") or "İsimsiz Konu"
        return job.get("url"), "Bilinmeyen Konu"

    def _run(self) -> None:
        waiting_logged = False
        while not self._stop.is_set():
            # Giriş penceresi açıkken UP yapma: visit() pencereyi kapatıp girişi yarıda keserdi.
            if self.browser.login_open():
                if not waiting_logged:
                    self.on_log("Giriş penceresi açık; giriş yapıp «Oturumu Kaydet»e basınca UP başlayacak.", "info")
                    waiting_logged = True
                self._stop.wait(self.check_interval)
                continue
            waiting_logged = False
            try:
                jobs = storage.load_jobs()
                now = int(time.time() * 1000)
                updated = False

                for job in jobs:
                    interval_min = int(job.get("interval") or 120)
                    interval_ms = interval_min * 60 * 1000
                    last_run = int(job.get("lastRun") or 0)
                    if now - last_run < interval_ms:
                        continue

                    if self.browser.login_open():
                        break  # giriş penceresi tur ortasında açıldı; kalan konular sonra
                    target_url, target_label = self._pick_target(job)
                    if not target_url:
                        continue

                    try:
                        final_url = self.browser.visit(target_url)
                        job["lastRun"] = now
                        updated = True
                        self.on_log(
                            f"Konu Yükseltildi: {target_label} | {final_url}",
                            "success",
                        )
                    except LoginWindowOpen:
                        break
                    except DeviceVerificationNeeded as exc:
                        # Pencere açık kalır; kullanıcı doğrulayıp «Oturumu Kaydet»e basınca UP sürer.
                        self.on_log(f"{exc}", "error")
                        notify("R10 Konu UP: r10 cihaz doğrulaması istiyor. Bilgisayarda açılan "
                               "Chrome penceresinde doğrulayıp «Oturumu Kaydet»e basın.")
                        try:
                            self.browser.open_login(HOME_URL)
                        except Exception as open_exc:
                            self.on_log(f"Doğrulama penceresi açılamadı: {open_exc}", "error")
                        break
                    except Exception as exc:
                        self.on_log(f"Hata ({target_label}): {exc}", "error")

                if updated:
                    storage.save_jobs(jobs)
                    self.on_jobs_updated(jobs)
            except Exception as exc:
                self.on_log(f"Worker hatası: {exc}", "error")

            self._stop.wait(self.check_interval)
