"""Pengaman jadwal antrean: cooldown dan pemilihan satu utas yang jatuh tempo.

Modul ini tidak memposting apa pun. `post_threads_playwright.py` memakainya
supaya satu eksekusi hanya mungkin memposting satu utas, dan tidak memposting
beruntun setelah posting terakhir.
"""

import re
from datetime import date, datetime, time, timedelta, timezone
from typing import Any

# Waktu Indonesia Barat (UTC+7), zona waktu akun Threads.
WIB = timezone(timedelta(hours=7))

# Jeda minimal antar utas berbeda (menit). Ini batas bawah keras: dua utas tidak
# boleh tayang lebih rapat dari ini, baik lewat jalur otomatis maupun `--item`.
MIN_GAP_MINUTES = 30

# Mode otomatis memakai jeda lebih longgar dari batas bawah, karena slot jadwal
# berjarak 90 menit. Tujuannya menjaga pola tayang tetap manusiawi.
DEFAULT_COOLDOWN_MINUTES = 60

# 'Hari 2 - 11:30' / 'hari 12 - 09:05'
SCHEDULE_PATTERN = re.compile(r"^Hari\s+(\d+)\s*-\s*(\d{1,2}):(\d{2})$", re.I)


def parse_iso_wib(value: str | None) -> datetime | None:
    """Baca timestamp ISO; timestamp tanpa zona waktu dianggap WIB."""
    if not value:
        return None
    text = str(value).strip()
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    dt = datetime.fromisoformat(text)
    return dt if dt.tzinfo else dt.replace(tzinfo=WIB)


def parse_target_schedule(jadwal_str: str, start_date: date) -> str | None:
    """Konversi 'Hari 2 - 11:30' menjadi ISO timestamp WIB.

    `start_date` adalah tanggal untuk Hari 1.
    """
    match = SCHEDULE_PATTERN.match(str(jadwal_str).strip())
    if not match:
        return None
    day_num = int(match.group(1))
    hour = int(match.group(2))
    minute = int(match.group(3))
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    target_date = start_date + timedelta(days=day_num - 1)
    dt = datetime.combine(target_date, time(hour, minute), tzinfo=WIB)
    return dt.isoformat()


def is_cooldown_active(
    queue: list[dict[str, Any]],
    min_cooldown_minutes: int = MIN_GAP_MINUTES,
    now: datetime | None = None,
) -> tuple[bool, str]:
    """Cegah dua utas tayang terlalu rapat setelah posting terakhir.

    Default memakai `MIN_GAP_MINUTES` (30 menit).
    """
    now = now or datetime.now(WIB)
    posted_times = [
        dt
        for item in queue
        if item.get("status") == "posted"
        if (dt := parse_iso_wib(item.get("posted_at"))) is not None
    ]
    if not posted_times:
        return False, ""

    latest = max(posted_times)
    elapsed = now - latest
    if elapsed < timedelta(minutes=min_cooldown_minutes):
        sisa = int((timedelta(minutes=min_cooldown_minutes) - elapsed).total_seconds() // 60) + 1
        return True, (
            f"Cooldown aktif: posting terakhir {latest.isoformat()}, "
            f"tunggu ~{sisa} menit lagi."
        )
    return False, ""


def manual_post_block_reason(
    queue: list[dict[str, Any]],
    item: dict[str, Any],
    min_gap_minutes: int = MIN_GAP_MINUTES,
    now: datetime | None = None,
) -> str | None:
    """Alasan utas ini tidak boleh diposting manual sekarang, atau None.

    Dua pengaman: `scheduled_at` belum tiba, dan jeda minimal sejak posting
    terakhir belum lewat. `--force` di pemanggil bisa menimpa keduanya.
    """
    now = now or datetime.now(WIB)

    scheduled = parse_iso_wib(item.get("scheduled_at"))
    if scheduled is not None and scheduled > now:
        sisa_menit = int((scheduled - now).total_seconds() // 60) + 1
        return (
            f"Belum waktunya: jadwal {item.get('id')} "
            f"{scheduled.strftime('%d-%m-%Y %H:%M')} WIB, masih ~{sisa_menit} menit lagi."
        )

    blocked, reason = is_cooldown_active(
        queue, min_cooldown_minutes=min_gap_minutes, now=now
    )
    return reason if blocked else None


def pick_next_due_thread(
    queue: list[dict[str, Any]],
    now: datetime | None = None,
) -> dict[str, Any] | None:
    """Ambil TEPAT 1 utas 'pending' yang jadwalnya sudah tiba (atau tanpa scheduled_at)."""
    now = now or datetime.now(WIB)
    due_items: list[tuple[datetime, int, dict[str, Any]]] = []

    for idx, item in enumerate(queue):
        if item.get("status") != "pending":
            continue
        scheduled_dt = parse_iso_wib(item.get("scheduled_at"))
        if scheduled_dt is not None and scheduled_dt > now:
            continue
        sort_key = scheduled_dt or datetime.min.replace(tzinfo=WIB)
        due_items.append((sort_key, idx, item))

    if not due_items:
        return None

    due_items.sort(key=lambda x: (x[0], x[1]))
    return due_items[0][2]
