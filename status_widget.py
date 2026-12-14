"""Widget desktop: status tayang hari ini + stok antrean Threads.

Jalankan dengan `pythonw status_widget.py` (tanpa jendela hitam).
Widget selalu di atas, bisa digeser dengan klik-tahan, dan memperbarui
angka tiap 30 detik dari `threads_queue.json`.
"""

import json
import subprocess
import tkinter as tk
from datetime import datetime, timedelta, timezone
from pathlib import Path

WIB = timezone(timedelta(hours=7))
SLOTS_PER_DAY = 10
REFRESH_MS = 30_000
QUEUE_PATH = Path(__file__).with_name("threads_queue.json")

BG = "#0f1115"
CARD = "#1a1d24"
TEXT = "#e6e9ef"
MUTED = "#8b93a1"
GREEN = "#35d07f"
YELLOW = "#f2c14e"
RED = "#ff5d5d"
FONT = "Segoe UI"


def parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value).astimezone(WIB)
    except ValueError:
        return None


def read_stats() -> dict:
    queue = json.loads(QUEUE_PATH.read_text(encoding="utf-8"))
    now = datetime.now(WIB)
    today = now.date()

    posted_today = 0
    pending = 0
    upcoming: list[tuple[datetime, str]] = []

    for item in queue:
        status = item.get("status")
        if status == "posted":
            dt = parse_dt(item.get("posted_at"))
            if dt and dt.date() == today:
                posted_today += 1
        elif status == "pending":
            pending += 1
            dt = parse_dt(item.get("scheduled_at"))
            upcoming.append((dt or now, str(item.get("id", ""))))

    upcoming.sort(key=lambda pair: pair[0])
    slots_today = posted_today + sum(1 for dt, _ in upcoming if dt.date() == today)
    days = pending / SLOTS_PER_DAY if SLOTS_PER_DAY else 0.0

    return {
        "posted_today": posted_today,
        "slots_today": slots_today,
        "pending": pending,
        "days": days,
        "next": upcoming[0] if upcoming else None,
        "now": now,
    }


def stock_color(days: float) -> str:
    if days <= 0:
        return RED
    if days < 1:
        return RED
    if days < 2:
        return YELLOW
    return GREEN


def fmt_days(days: float) -> str:
    return f"{days:.1f}".replace(".", ",")


class Widget:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.queue_path = QUEUE_PATH
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        root.configure(bg=BG)

        width, height = 322, 146
        screen_w = root.winfo_screenwidth()
        screen_h = root.winfo_screenheight()
        root.geometry(f"{width}x{height}+{screen_w - width - 24}+{screen_h - height - 70}")

        box = tk.Frame(root, bg=CARD, highlightthickness=1, highlightbackground="#2a2f3a")
        box.pack(fill="both", expand=True, padx=1, pady=1)

        header = tk.Frame(box, bg=CARD)
        header.pack(fill="x", padx=14, pady=(10, 0))
        tk.Label(header, text="Status Threads", bg=CARD, fg=TEXT, font=(FONT, 10, "bold")).pack(side="left")
        self.updated = tk.Label(header, text="", bg=CARD, fg=MUTED, font=(FONT, 8))
        self.updated.pack(side="left", padx=(8, 0))
        close = tk.Label(header, text="✕", bg=CARD, fg=MUTED, font=(FONT, 10), cursor="hand2")
        close.pack(side="right")
        close.bind("<Button-1>", lambda _event: root.destroy())

        stats = tk.Frame(box, bg=CARD)
        stats.pack(fill="x", padx=14, pady=(8, 0))

        left = tk.Frame(stats, bg=CARD)
        left.pack(side="left", fill="x", expand=True)
        self.posted_value = tk.Label(left, text="–", bg=CARD, fg=TEXT, font=(FONT, 26, "bold"), anchor="w")
        self.posted_value.pack(anchor="w")
        tk.Label(left, text="tayang hari ini", bg=CARD, fg=MUTED, font=(FONT, 8), anchor="w").pack(anchor="w")

        right = tk.Frame(stats, bg=CARD)
        right.pack(side="right", fill="x", expand=True)
        self.stock_value = tk.Label(right, text="–", bg=CARD, fg=GREEN, font=(FONT, 26, "bold"), anchor="e")
        self.stock_value.pack(anchor="e")
        tk.Label(right, text="utas stok konten", bg=CARD, fg=MUTED, font=(FONT, 8), anchor="e").pack(anchor="e")

        self.footer = tk.Label(box, text="", bg=CARD, fg=MUTED, font=(FONT, 8), anchor="w")
        self.footer.pack(fill="x", padx=14, pady=(4, 10))

        self.menu = tk.Menu(root, tearoff=0)
        self.menu.add_command(label="Muat ulang", command=self.refresh)
        self.menu.add_command(label="Buka folder gambar", command=self.open_images)
        self.menu.add_separator()
        self.menu.add_command(label="Keluar", command=root.destroy)

        for widget in (root, box, stats, left, right, header):
            widget.bind("<Button-1>", self.start_drag)
            widget.bind("<B1-Motion>", self.do_drag)
            widget.bind("<Button-3>", self.show_menu)

        self.refresh()
        root.after(REFRESH_MS, self.tick)

    def start_drag(self, event: tk.Event) -> None:
        self._drag_x = event.x_root - self.root.winfo_x()
        self._drag_y = event.y_root - self.root.winfo_y()

    def do_drag(self, event: tk.Event) -> None:
        self.root.geometry(f"+{event.x_root - self._drag_x}+{event.y_root - self._drag_y}")

    def show_menu(self, event: tk.Event) -> None:
        try:
            self.menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.menu.grab_release()

    def open_images(self) -> None:
        folder = Path(__file__).with_name("images")
        if folder.is_dir():
            subprocess.Popen(["explorer", str(folder)])

    def tick(self) -> None:
        self.refresh()
        self.root.after(REFRESH_MS, self.tick)

    def refresh(self) -> None:
        try:
            stats = read_stats()
        except (OSError, ValueError) as exc:
            self.posted_value.config(text="–", fg=MUTED)
            self.stock_value.config(text="–", fg=MUTED)
            self.footer.config(text=f"Gagal membaca antrean: {exc}")
            self.updated.config(text="")
            return

        self.posted_value.config(text=str(stats["posted_today"]), fg=TEXT)
        self.stock_value.config(text=str(stats["pending"]), fg=stock_color(stats["days"]))
        self.updated.config(text=f"dari {stats['slots_today']} jadwal")

        parts = [f"cukup ~{fmt_days(stats['days'])} hari"]
        nxt = stats["next"]
        if nxt is not None:
            when, item_id = nxt
            parts.append(f"berikutnya {when.strftime('%H:%M')} · {item_id}")
        self.footer.config(text=" · ".join(parts))


def main() -> None:
    root = tk.Tk()
    Widget(root)
    root.mainloop()


if __name__ == "__main__":
    main()
