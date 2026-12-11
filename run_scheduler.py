"""Penjadwal lokal: panggil post_threads_playwright.py tiap N menit.

Poster sendiri yang memilih satu utas yang jatuh tempo, jadi skrip ini hanya
memutar ulang pemanggilan. Berguna bila tidak memakai GitHub Actions.
Hentikan dengan Ctrl+C.
"""

import argparse
import subprocess
import sys
import time
from datetime import datetime

from schedule_guard import WIB


def main() -> None:
    parser = argparse.ArgumentParser(description="Putar poster Threads tiap N menit.")
    parser.add_argument("--interval", type=int, default=60, help="Jeda antar-jalan (detik).")
    parser.add_argument("--queue", default="threads_queue.json", help="Path file antrean.")
    parser.add_argument(
        "--once",
        action="store_true",
        help="Jalankan satu kali lalu keluar (untuk uji coba).",
    )
    args = parser.parse_args()

    if args.interval < 15:
        print("Interval minimal 15 detik.", file=sys.stderr)
        sys.exit(2)

    while True:
        stamp = datetime.now(WIB).strftime("%Y-%m-%d %H:%M:%S WIB")
        print(f"[{stamp}] Cek antrean...")
        subprocess.run(
            [sys.executable, "-X", "utf8", "post_threads_playwright.py", "--queue", args.queue],
            check=False,
        )
        if args.once:
            return
        try:
            time.sleep(args.interval)
        except KeyboardInterrupt:
            print("\nPenjadwal dihentikan.")
            return


if __name__ == "__main__":
    main()
