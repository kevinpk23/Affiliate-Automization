import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

WIB = timezone(timedelta(hours=7))
SLOTS_PER_DAY = 10


def send_telegram(message: str) -> None:
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        return
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    requests.post(url, json={"chat_id": chat_id, "text": message}, timeout=15)


def check_queue(queue_path: Path, min_pending: int, notify: bool) -> int:
    if not queue_path.exists():
        print(f"ERROR: {queue_path} tidak ditemukan.", file=sys.stderr)
        return 2

    queue = json.loads(queue_path.read_text(encoding="utf-8"))
    pending = [x for x in queue if x.get("status") == "pending"]
    posted = [x for x in queue if x.get("status") == "posted"]
    failed = [x for x in queue if x.get("status") == "failed"]

    est_days = len(pending) / SLOTS_PER_DAY
    alerts: list[str] = []

    if len(pending) == 0:
        alerts.append("HABIS: Antrean pending = 0. Segera isi dan setujui konten baru di Sheet!")
    elif len(pending) <= min_pending:
        alerts.append(
            f"MENIPIS: Sisa {len(pending)} utas pending (~{est_days:.1f} hari). "
            "Segera tulis konten baru di Google Sheet."
        )

    if failed:
        alerts.append(f"GAGAL: Ada {len(failed)} utas berstatus 'failed' yang perlu dicek.")

    # Cek indikasi spam (2 posting terakhir berjarak < 45 menit)
    posted_times = sorted(
        datetime.fromisoformat(x["posted_at"]).astimezone(WIB)
        for x in posted
        if x.get("posted_at")
    )
    if len(posted_times) >= 2:
        gap_min = (posted_times[-1] - posted_times[-2]).total_seconds() / 60
        if gap_min < 45:
            alerts.append(
                f"PERINGATAN SPAM: Jarak 2 posting terakhir hanya {gap_min:.1f} menit!"
            )

    summary = (
        f"[Threads Queue Health]\n"
        f"- Pending : {len(pending)} utas (~{est_days:.1f} hari)\n"
        f"- Posted  : {len(posted)} utas\n"
        f"- Failed  : {len(failed)} utas\n"
    )
    if alerts:
        summary += "\nPeringatan:\n" + "\n".join(f"- {a}" for a in alerts)
    else:
        summary += "\nStatus aman: stok cukup dan jadwal normal."

    print(summary)

    if notify and alerts:
        send_telegram(summary)

    return 1 if alerts else 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Cek kesehatan stok & jadwal Threads queue.")
    parser.add_argument("--queue", type=Path, default=Path("threads_queue.json"))
    parser.add_argument("--min-pending", type=int, default=10, help="Batas minimal stok (10 = 1 hari) sebelum alert.")
    parser.add_argument("--notify", action="store_true", help="Kirim alert ke Telegram jika ada peringatan.")
    args = parser.parse_args()

    sys.exit(check_queue(args.queue, args.min_pending, args.notify))


if __name__ == "__main__":
    main()
