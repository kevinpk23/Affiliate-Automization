import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

WIB = timezone(timedelta(hours=7))
SLOTS_PER_DAY = 10
ENV_PATH = Path(".env")
DAILY_MARKER_PATH = Path("logs") / "telegram_daily_report.txt"
DEFAULT_REPORT_HOUR_WIB = 20  # Pukul 20:00 WIB (rekap harian 1x sehari)


def load_env_file(path: Path = ENV_PATH) -> None:
    """Muat KEY=VALUE dari file .env lokal bila tersedia."""
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        key = key.strip()
        if key and key not in os.environ:
            os.environ[key] = val.strip().strip('"').strip("'")


def upsert_env_vars(updates: dict[str, str], path: Path = ENV_PATH) -> None:
    """Simpan atau perbarui variabel di file .env lokal tanpa menghapus kunci lain."""
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    remaining = dict(updates)
    new_lines: list[str] = []

    for line in lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            key, _, _ = stripped.partition("=")
            key = key.strip()
            if key in remaining:
                new_lines.append(f"{key}={remaining.pop(key)}")
                continue
        new_lines.append(line)

    for key, val in remaining.items():
        new_lines.append(f"{key}={val}")

    path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")


def send_telegram(message: str, token: str | None = None, chat_id: str | None = None) -> bool:
    bot_token = (token or os.getenv("TELEGRAM_BOT_TOKEN") or "").strip()
    target_chat = (chat_id or os.getenv("TELEGRAM_CHAT_ID") or "").strip()
    if not bot_token or not target_chat:
        return False
    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    resp = requests.post(url, json={"chat_id": target_chat, "text": message}, timeout=15)
    return resp.ok


def already_sent_today(marker_path: Path = DAILY_MARKER_PATH, now: datetime | None = None) -> bool:
    today = (now or datetime.now(WIB)).strftime("%Y-%m-%d")
    if not marker_path.is_file():
        return False
    return marker_path.read_text(encoding="utf-8").strip() == today


def mark_sent_today(marker_path: Path = DAILY_MARKER_PATH, now: datetime | None = None) -> None:
    today = (now or datetime.now(WIB)).strftime("%Y-%m-%d")
    marker_path.parent.mkdir(parents=True, exist_ok=True)
    marker_path.write_text(today + "\n", encoding="utf-8")


def should_send_daily_report(
    pending_count: int,
    report_hour: int,
    marker_path: Path = DAILY_MARKER_PATH,
    now: datetime | None = None,
) -> bool:
    """Kirim maksimal 1x sehari (mulai jam report_hour WIB, atau langsung bila stok = 0)."""
    current = now or datetime.now(WIB)
    if already_sent_today(marker_path=marker_path, now=current):
        return False
    if pending_count == 0:
        return True
    return current.hour >= report_hour


def setup_telegram(cli_token: str | None, queue_path: Path, min_pending: int) -> int:
    """Deteksi TELEGRAM_CHAT_ID otomatis dari pesan terakhir ke bot, simpan ke .env, dan kirim tes."""
    token = (cli_token or os.getenv("TELEGRAM_BOT_TOKEN") or "").strip()
    if not token:
        print(
            "ERROR: TELEGRAM_BOT_TOKEN belum ada.\n"
            "Isi TELEGRAM_BOT_TOKEN di file .env atau jalankan:\n"
            "  python queue_health_check.py --setup-telegram --token <TOKEN_DARI_BOTFATHER>",
            file=sys.stderr,
        )
        return 2

    resp = requests.get(f"https://api.telegram.org/bot{token}/getUpdates", timeout=15)
    if not resp.ok:
        print(
            f"ERROR: Token bot ditolak oleh Telegram (HTTP {resp.status_code}). Periksa kembali token dari @BotFather.",
            file=sys.stderr,
        )
        return 2

    payload = resp.json()
    results = payload.get("result") or []
    chat_id = None
    sender_label = ""
    for update in reversed(results):
        msg = update.get("message") or update.get("edited_message") or {}
        chat = msg.get("chat") or {}
        if chat.get("id"):
            chat_id = str(chat["id"])
            username = chat.get("username") or ""
            first_name = chat.get("first_name") or ""
            sender_label = f"{first_name} (@{username})".strip() if username else first_name
            break

    if not chat_id:
        print(
            "BELUM TERDETEKSI: Bot belum menerima pesan apa pun.\n"
            "Buka bot baru Anda di aplikasi Telegram, tekan tombol START (atau kirim pesan 'halo'),\n"
            "lalu jalankan ulang perintah ini.",
            file=sys.stderr,
        )
        return 1

    upsert_env_vars({"TELEGRAM_BOT_TOKEN": token, "TELEGRAM_CHAT_ID": chat_id})
    os.environ["TELEGRAM_BOT_TOKEN"] = token
    os.environ["TELEGRAM_CHAT_ID"] = chat_id

    print(f"Berhasil mendeteksi Chat ID: {chat_id}" + (f" [{sender_label}]" if sender_label else ""))
    print("Kredensial Telegram tersimpan aman di file .env (di-gitignore).")

    summary, _, _ = build_queue_summary(queue_path, min_pending)
    ok = send_telegram(f"Notifikasi Threads AutoPost aktif!\n\n{summary}", token=token, chat_id=chat_id)
    if ok:
        print("Pesan uji coba berhasil dikirim ke Telegram Anda!")
        return 0
    print("ERROR: Gagal mengirim pesan uji coba ke Telegram.", file=sys.stderr)
    return 1


def build_queue_summary(
    queue_path: Path,
    min_pending: int,
    now: datetime | None = None,
) -> tuple[str, list[str], int]:
    current = now or datetime.now(WIB)
    today = current.date()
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

    posted_times = sorted(
        datetime.fromisoformat(x["posted_at"]).astimezone(WIB)
        for x in posted
        if x.get("posted_at")
    )
    posted_today = sum(1 for dt in posted_times if dt.date() == today)

    if len(posted_times) >= 2:
        gap_min = (posted_times[-1] - posted_times[-2]).total_seconds() / 60
        if gap_min < 45:
            alerts.append(
                f"PERINGATAN SPAM: Jarak 2 posting terakhir hanya {gap_min:.1f} menit!"
            )

    summary = (
        f"[Laporan Harian Threads — {current.strftime('%d/%m/%Y')}]\n"
        f"- Tayang hari ini : {posted_today} utas\n"
        f"- Sisa stok       : {len(pending)} utas (~{est_days:.1f} hari)\n"
        f"- Total tayang    : {len(posted)} utas\n"
        f"- Gagal           : {len(failed)} utas\n"
    )
    if alerts:
        summary += "\nPeringatan:\n" + "\n".join(f"- {a}" for a in alerts)
    else:
        summary += "\nStatus aman: stok cukup dan jadwal normal."

    return summary, alerts, len(pending)


def check_queue(
    queue_path: Path,
    min_pending: int,
    notify: bool,
    force_notify: bool = False,
    daily_report: bool = False,
    report_hour: int = DEFAULT_REPORT_HOUR_WIB,
) -> int:
    if not queue_path.exists():
        print(f"ERROR: {queue_path} tidak ditemukan.", file=sys.stderr)
        return 2

    summary, alerts, pending_count = build_queue_summary(queue_path, min_pending)
    print(summary)

    if force_notify:
        if send_telegram(summary):
            print("Ringkasan berhasil dikirim ke Telegram.")
        else:
            print(
                "Gagal kirim Telegram: pastikan TELEGRAM_BOT_TOKEN & TELEGRAM_CHAT_ID sudah terisi di .env.",
                file=sys.stderr,
            )
            return 2
    elif daily_report:
        if should_send_daily_report(pending_count=pending_count, report_hour=report_hour):
            if send_telegram(summary):
                mark_sent_today()
                print("Laporan harian Telegram terkirim (1x hari ini).")
    elif notify and alerts and not already_sent_today():
        if send_telegram(summary):
            mark_sent_today()
            print("Alert harian Telegram terkirim (maksimal 1x/hari).")

    return 1 if alerts else 0


def main() -> None:
    load_env_file()
    default_hour = int(os.getenv("TELEGRAM_REPORT_HOUR", str(DEFAULT_REPORT_HOUR_WIB)))
    parser = argparse.ArgumentParser(description="Cek kesehatan stok & jadwal Threads queue.")
    parser.add_argument("--queue", type=Path, default=Path("threads_queue.json"))
    parser.add_argument(
        "--min-pending",
        type=int,
        default=10,
        help="Batas minimal stok (10 = 1 hari) sebelum alert.",
    )
    parser.add_argument(
        "--notify",
        action="store_true",
        help="Kirim alert ke Telegram jika ada peringatan (dibatasi maksimal 1x sehari).",
    )
    parser.add_argument(
        "--daily-report",
        action="store_true",
        help="Kirim laporan rekap harian ke Telegram tepat 1x sehari (default mulai pukul 20:00 WIB).",
    )
    parser.add_argument(
        "--report-hour",
        type=int,
        default=default_hour,
        help=f"Jam pengiriman laporan harian WIB, 0-23 (default: {default_hour}).",
    )
    parser.add_argument("--test-notify", action="store_true", help="Kirim status saat ini ke Telegram sekarang.")
    parser.add_argument(
        "--setup-telegram",
        action="store_true",
        help="Deteksi otomatis TELEGRAM_CHAT_ID dari bot, simpan ke .env, dan kirim pesan tes.",
    )
    parser.add_argument("--token", help="Token bot Telegram dari @BotFather (dipakai bersama --setup-telegram).")
    args = parser.parse_args()

    if args.setup_telegram:
        sys.exit(setup_telegram(args.token, args.queue, args.min_pending))

    sys.exit(
        check_queue(
            args.queue,
            args.min_pending,
            args.notify,
            force_notify=args.test_notify,
            daily_report=args.daily_report,
            report_hour=args.report_hour,
        )
    )


if __name__ == "__main__":
    main()
