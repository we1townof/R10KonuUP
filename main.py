"""R10 Konu UP — giriş noktası."""

from __future__ import annotations

from browser_manager import BrowserManager
from gui import App
from worker import UpWorker


def main() -> None:
    browser = BrowserManager()
    app_holder: dict = {}

    def on_login() -> None:
        browser.open_login()

    def on_save_session() -> int:
        return browser.save_session()

    def on_close() -> None:
        worker.stop()
        browser.stop()

    app = App(on_login=on_login, on_save_session=on_save_session, on_close=on_close)
    app_holder["app"] = app

    worker = UpWorker(
        browser=browser,
        on_log=lambda msg, t: app.ui_log(msg, t),
        on_jobs_updated=lambda jobs: app.ui_jobs(jobs),
    )
    worker.start()
    app.mainloop()


if __name__ == "__main__":
    main()
