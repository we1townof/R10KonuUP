"""İsteğe bağlı Telegram bildirimi (yalnız bu bilgisayarda yapılandırılmışsa)."""

from __future__ import annotations

import time
import urllib.parse
import urllib.request
from pathlib import Path

_CFG = Path.home() / ".config" / "telegram"
_last: dict[str, float] = {}


def notify(text: str, min_gap: float = 3600.0) -> None:
    """Aynı metni en çok saatte bir gönderir; yapılandırma yoksa sessizce geçer."""
    now = time.time()
    if now - _last.get(text, 0) < min_gap:
        return
    try:
        token = (_CFG / "bot-token").read_text(encoding="utf-8").strip()
        chat = (_CFG / "chat-id").read_text(encoding="utf-8").strip()
    except OSError:
        return
    _last[text] = now
    try:
        data = urllib.parse.urlencode({"chat_id": chat, "text": text}).encode()
        urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage", data=data, timeout=15)
    except Exception:
        pass
