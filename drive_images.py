"""Unduh dan petakan gambar dari link Google Drive di Google Sheet ke folder lokal.

Mendukung fleksibel berbagai cara penulisan di kolom `Link Gambar` pada tab
copywriting (`Batch *`):
1. Satu link folder Google Drive (`https://drive.google.com/drive/folders/<ID>`):
   - Bila di dalam folder Drive ada subfolder `post1`, `reply1`, `reply2`, gambar
     diunduh mengikuti subfolder tersebut.
   - Bila gambar ditaruh langsung di folder Drive, bagian tujuan ditentukan dari:
     a) Nama file yang memuat `Reply 1` / `Replay 1` / `Reply 2`, atau
     b) Petunjuk di kolom `Catatan` (mis. `Gambar di Reply 1`), atau
     c) Default ke `post1` (Post 1 / Hook).
2. Satu atau beberapa link file Google Drive (`https://drive.google.com/file/d/<ID>/view`),
   boleh dipisah baris baru, `|`, atau `,`, serta boleh diberi awalan bagian:
   `post1: https://... | reply1: https://...`
3. Kolom terpisah opsional (`Link Gambar Post 1`, `Link Gambar Reply 1`, `Link Gambar Reply 2`).

Pengunduhan memakai CLI `gdrive` bila tersedia (mendukung folder privat akun Google
yang sudah login), dan otomatis fallback ke HTTP langsung (`requests`) untuk file
atau folder Google Drive berstatus "Siapa saja yang memiliki link" (Anyone with the link).
"""

from __future__ import annotations

import html
import json
import re
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import requests

ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
MIME_TO_EXT = {
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
}
SUBFOLDER_BY_SLOT = {0: "post1", 1: "reply1", 2: "reply2"}
EMPTY_MARKERS = {"", "-", "--", "n/a", "na", "none", "tidak ada"}

REPLY_SLOT_PATTERN = re.compile(r"\bre(?:p)?l(?:a)?y\s*[-_.]?\s*([12])\b", re.I)
POST_SLOT_PATTERN = re.compile(r"\bpost\s*[-_.]?\s*1?\b|\bhook\b", re.I)

SLOT_PREFIX_PATTERN = re.compile(
    r"^\s*(post\s*1?|hook|re(?:p)?l(?:a)?y\s*1|isi|re(?:p)?l(?:a)?y\s*2|cta)\s*[:=\-]\s*(.+)$",
    re.I,
)
NOTE_SLOT_PATTERN = re.compile(
    r"gambar\s+(?:di|pada|untuk)?\s*(post\s*1?|hook|re(?:p)?l(?:a)?y\s*1|re(?:p)?l(?:a)?y\s*2)",
    re.I,
)

DRIVE_FOLDER_RE = re.compile(
    r"https?://drive\.google\.com/(?:drive/(?:u/\d+/)?)?folders/([A-Za-z0-9_-]{10,})"
)
DRIVE_FILE_D_RE = re.compile(
    r"https?://drive\.google\.com/file/d/([A-Za-z0-9_-]{10,})"
)
DRIVE_ID_PARAM_RE = re.compile(
    r"https?://drive\.google\.com/(?:open|uc|thumbnail)\?[^)\s\"'<>]*?\bid=([A-Za-z0-9_-]{10,})"
)


@dataclass(frozen=True)
class DriveRef:
    kind: str  # "folder" | "file"
    drive_id: str
    slot: int | None = None  # None = ikuti deteksi nama file / catatan / default post1


def slot_from_label(label: str) -> int | None:
    norm = re.sub(r"\s+", " ", label.strip().lower())
    if re.search(r"re(?:p)?l(?:a)?y\s*2|\bcta\b", norm):
        return 2
    if re.search(r"re(?:p)?l(?:a)?y\s*1|\bisi\b", norm):
        return 1
    if re.search(r"post\s*1?|\bhook\b", norm):
        return 0
    return None


def default_slot_from_note(note: str | None) -> int:
    """Baca petunjuk bagian gambar dari kolom Catatan, mis. 'Gambar di Reply 1' -> 1."""
    if not note:
        return 0
    match = NOTE_SLOT_PATTERN.search(note)
    if not match:
        return 0
    inferred = slot_from_label(match.group(1))
    return inferred if inferred is not None else 0


def slot_from_name(name: str, fallback_slot: int = 0) -> int:
    """Tentukan slot dari nama file atau nama subfolder."""
    stem = Path(name).stem
    match = REPLY_SLOT_PATTERN.search(stem)
    if match:
        return int(match.group(1))
    if POST_SLOT_PATTERN.search(stem):
        return 0
    return fallback_slot


def extract_drive_refs(text: str | None, forced_slot: int | None = None) -> list[DriveRef]:
    """Ekstrak daftar referensi folder/file Google Drive unik dari teks sel Sheet.

    Menangani teks biasa, multi-baris, pemisah `|`, maupun format Markdown `[teks](url)`
    tanpa menduplikasi ID yang sama pada slot yang sama.
    """
    if not text:
        return []
    cleaned = str(text).strip()
    if cleaned.lower() in EMPTY_MARKERS:
        return []

    refs: list[DriveRef] = []
    seen: set[tuple[str, str, int | None]] = set()

    segments = re.split(r"[\r\n|]+", cleaned)
    for raw_seg in segments:
        seg = raw_seg.strip()
        if not seg:
            continue

        seg_slot = forced_slot
        prefix_match = SLOT_PREFIX_PATTERN.match(seg)
        if prefix_match and forced_slot is None:
            seg_slot = slot_from_label(prefix_match.group(1))
            seg = prefix_match.group(2).strip()

        for m in DRIVE_FOLDER_RE.finditer(seg):
            key = ("folder", m.group(1), seg_slot)
            if key not in seen:
                seen.add(key)
                refs.append(DriveRef("folder", m.group(1), seg_slot))

        for pattern in (DRIVE_FILE_D_RE, DRIVE_ID_PARAM_RE):
            for m in pattern.finditer(seg):
                key = ("file", m.group(1), seg_slot)
                if key not in seen:
                    seen.add(key)
                    refs.append(DriveRef("file", m.group(1), seg_slot))

    return refs


def collect_item_drive_refs(item: dict[str, Any]) -> list[DriveRef]:
    """Kumpulkan semua referensi Google Drive dari satu baris draf Sheet."""
    refs: list[DriveRef] = []
    seen: set[tuple[str, str, int | None]] = set()

    def _add_many(items: list[DriveRef]) -> None:
        for r in items:
            key = (r.kind, r.drive_id, r.slot)
            if key not in seen:
                seen.add(key)
                refs.append(r)

    slot_keys = {
        0: ("link_gambar_post1", "link_gambar_post_1", "gambar_post_1", "gambar_post1"),
        1: ("link_gambar_reply1", "link_gambar_reply_1", "gambar_reply_1", "gambar_reply1"),
        2: ("link_gambar_reply2", "link_gambar_reply_2", "gambar_reply_2", "gambar_reply2"),
    }
    for slot, keys in slot_keys.items():
        for key in keys:
            if item.get(key):
                _add_many(extract_drive_refs(str(item[key]), forced_slot=slot))

    for general_key in ("link_gambar", "Link Gambar", "Link Gambar Produk", "gambar"):
        if item.get(general_key):
            _add_many(extract_drive_refs(str(item[general_key]), forced_slot=None))

    return refs


def sanitize_filename(name: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\r\n]+', "_", name).strip()
    return cleaned or "image.jpg"


def is_valid_image_bytes(header: bytes) -> str | None:
    """Deteksi ekstensi gambar asli dari magic bytes; kembalikan None bila HTML/bukan gambar."""
    if header.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"WEBP":
        return ".webp"
    return None


def has_gdrive_cli() -> bool:
    return shutil.which("gdrive") is not None


def _run_gdrive_json(args: list[str], retries: int = 3) -> Any:
    """Jalankan perintah `gdrive ... --json` dengan retry ringan saat terkena rate limit."""
    delay = 1.5
    last_err = ""
    for attempt in range(retries):
        proc = subprocess.run(
            ["gdrive", *args, "--json"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if proc.returncode == 0 and proc.stdout.strip():
            try:
                return json.loads(proc.stdout)
            except json.JSONDecodeError:
                last_err = proc.stdout.strip()[:200]
        else:
            last_err = (proc.stderr or proc.stdout or "").strip()
        if "rateLimitExceeded" in last_err or "Quota exceeded" in last_err:
            time.sleep(delay)
            delay *= 2
            continue
        break
    raise RuntimeError(f"gdrive {' '.join(args)} gagal: {last_err}")


def _gdrive_download_file(file_id: str, dest_path: Path) -> Path:
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        ["gdrive", "readonly", "download", file_id, "--out", str(dest_path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if proc.returncode != 0 or not dest_path.is_file():
        err = (proc.stderr or proc.stdout or "").strip()
        raise RuntimeError(f"Gagal mengunduh file Drive {file_id} via gdrive: {err}")
    return dest_path


def _http_download_file(file_id: str, target_dir: Path, preferred_name: str | None = None) -> Path:
    """Unduh file Google Drive yang dibagikan publik ('Anyone with the link') lewat HTTP."""
    url = f"https://drive.google.com/uc?export=download&id={file_id}"
    session = requests.Session()
    resp = session.get(url, stream=True, timeout=45)
    resp.raise_for_status()

    # Tangani halaman konfirmasi virus scan Google Drive bila ada
    content_type = (resp.headers.get("Content-Type") or "").lower()
    if "text/html" in content_type:
        body = resp.text
        confirm_match = re.search(r'name="confirm"\s+value="([^"]+)"', body)
        uuid_match = re.search(r'name="uuid"\s+value="([^"]+)"', body)
        if confirm_match:
            params = {"id": file_id, "export": "download", "confirm": confirm_match.group(1)}
            if uuid_match:
                params["uuid"] = uuid_match.group(1)
            resp = session.get("https://drive.usercontent.google.com/download", params=params, stream=True, timeout=45)
            resp.raise_for_status()
        else:
            raise PermissionError(
                f"File Google Drive '{file_id}' bersifat privat atau butuh login. "
                "Ubah akses folder/file di Drive menjadi 'Siapa saja yang memiliki link' (Viewer), "
                "atau jalankan sync dari lingkungan yang terhubung ke gdrive CLI."
            )

    chunks = []
    for chunk in resp.iter_content(chunk_size=65536):
        if chunk:
            chunks.append(chunk)
    raw = b"".join(chunks)
    detected_ext = is_valid_image_bytes(raw[:16])
    if not detected_ext:
        raise ValueError(
            f"File Google Drive '{file_id}' bukan gambar (.jpg/.png/.webp) yang valid atau aksesnya privat."
        )

    filename = preferred_name
    if not filename:
        cd = resp.headers.get("Content-Disposition") or ""
        m_utf8 = re.search(r"filename\*=UTF-8''([^;\r\n]+)", cd, re.I)
        m_plain = re.search(r'filename="?([^";\r\n]+)"?', cd, re.I)
        if m_utf8:
            filename = requests.utils.unquote(m_utf8.group(1))
        elif m_plain:
            filename = m_plain.group(1)
        else:
            filename = f"{file_id}{detected_ext}"

    filename = sanitize_filename(filename)
    if Path(filename).suffix.lower() not in ALLOWED_IMAGE_EXTENSIONS:
        filename = f"{Path(filename).stem}{detected_ext}"

    target_dir.mkdir(parents=True, exist_ok=True)
    out_path = target_dir / filename
    out_path.write_bytes(raw)
    return out_path


def _http_list_public_folder(folder_id: str) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    """Baca daftar file dan subfolder dari folder Google Drive publik lewat embeddedfolderview."""
    url = f"https://drive.google.com/embeddedfolderview?id={folder_id}#list"
    resp = requests.get(url, timeout=30)
    if resp.status_code in (401, 403):
        raise PermissionError(
            f"Folder Google Drive '{folder_id}' bersifat privat. "
            "Buka akses 'Siapa saja yang memiliki link' (Viewer) di Google Drive."
        )
    resp.raise_for_status()
    page = resp.text
    if "ServiceLogin" in page or "accounts.google.com" in page and "flip-entry" not in page:
        raise PermissionError(
            f"Folder Google Drive '{folder_id}' meminta login Google. "
            "Ubah akses folder menjadi 'Siapa saja yang memiliki link' (Viewer)."
        )

    files: list[tuple[str, str]] = []
    subfolders: list[tuple[str, str]] = []

    entry_pattern = re.compile(
        r'<a\s+href="https://drive\.google\.com/(file/d/([A-Za-z0-9_-]+)|drive/folders/([A-Za-z0-9_-]+))[^"]*"[^>]*>'
        r".*?<div\s+class=\"flip-entry-title\">(.*?)</div>",
        re.S,
    )
    for match in entry_pattern.finditer(page):
        file_id = match.group(2)
        sub_id = match.group(3)
        title = html.unescape(re.sub(r"<[^>]+>", "", match.group(4))).strip()
        if file_id:
            files.append((file_id, title))
        elif sub_id:
            subfolders.append((sub_id, title))

    return files, subfolders


def _download_single_file_ref(
    file_id: str,
    batch_dir: Path,
    target_slot: int,
    use_gdrive: bool,
    dry_run: bool = False,
) -> Path | None:
    slot_dir = batch_dir / SUBFOLDER_BY_SLOT[target_slot]
    if use_gdrive:
        try:
            info = _run_gdrive_json(["readonly", "info", file_id])
            name = sanitize_filename(str(info.get("name") or f"{file_id}.jpg"))
            mime = str(info.get("mimeType") or "").lower()
            ext = Path(name).suffix.lower()
            if ext not in ALLOWED_IMAGE_EXTENSIONS:
                mapped = MIME_TO_EXT.get(mime)
                if not mapped:
                    return None
                name = f"{Path(name).stem}{mapped}"
            dest = slot_dir / name
            if dry_run:
                return dest
            if dest.is_file() and dest.stat().st_size > 0:
                return dest
            return _gdrive_download_file(file_id, dest)
        except Exception:
            if dry_run:
                return slot_dir / f"{file_id}.jpg"
    if dry_run:
        return slot_dir / f"{file_id}.jpg"
    return _http_download_file(file_id, slot_dir)


def _download_folder_ref(
    folder_id: str,
    batch_dir: Path,
    forced_slot: int | None,
    note_default_slot: int,
    use_gdrive: bool,
    dry_run: bool = False,
) -> dict[int, list[Path]]:
    downloaded: dict[int, list[Path]] = {}

    if use_gdrive:
        try:
            entries = _run_gdrive_json(["readonly", "ls", folder_id])
            if isinstance(entries, list):
                for entry in sorted(entries, key=lambda x: str(x.get("name") or "")):
                    eid = str(entry.get("id") or "")
                    ename = str(entry.get("name") or "")
                    emime = str(entry.get("mimeType") or "").lower()
                    if not eid or not ename:
                        continue
                    if emime == "application/vnd.google-apps.folder":
                        sub_slot = forced_slot if forced_slot is not None else slot_from_name(ename, note_default_slot)
                        sub_res = _download_folder_ref(
                            eid, batch_dir, forced_slot=sub_slot, note_default_slot=sub_slot, use_gdrive=True, dry_run=dry_run
                        )
                        for s, paths in sub_res.items():
                            downloaded.setdefault(s, []).extend(paths)
                        continue

                    ext = Path(ename).suffix.lower()
                    if ext not in ALLOWED_IMAGE_EXTENSIONS:
                        mapped = MIME_TO_EXT.get(emime)
                        if not mapped:
                            continue
                        ename = f"{Path(ename).stem}{mapped}"

                    slot = forced_slot if forced_slot is not None else slot_from_name(ename, note_default_slot)
                    dest = batch_dir / SUBFOLDER_BY_SLOT[slot] / sanitize_filename(ename)
                    if not dry_run:
                        if not (dest.is_file() and dest.stat().st_size > 0):
                            _gdrive_download_file(eid, dest)
                    downloaded.setdefault(slot, []).append(dest)
                return downloaded
        except Exception:
            pass

    # Fallback HTTP publik untuk folder "Anyone with the link"
    files, subfolders = _http_list_public_folder(folder_id)
    for sub_id, sub_title in sorted(subfolders, key=lambda x: x[1]):
        sub_slot = forced_slot if forced_slot is not None else slot_from_name(sub_title, note_default_slot)
        sub_res = _download_folder_ref(
            sub_id, batch_dir, forced_slot=sub_slot, note_default_slot=sub_slot, use_gdrive=False, dry_run=dry_run
        )
        for s, paths in sub_res.items():
            downloaded.setdefault(s, []).extend(paths)

    for file_id, title in sorted(files, key=lambda x: x[1]):
        ext = Path(title).suffix.lower()
        if ext and ext not in ALLOWED_IMAGE_EXTENSIONS:
            continue
        slot = forced_slot if forced_slot is not None else slot_from_name(title, note_default_slot)
        slot_dir = batch_dir / SUBFOLDER_BY_SLOT[slot]
        dest = slot_dir / sanitize_filename(title)
        if dry_run:
            downloaded.setdefault(slot, []).append(dest)
            continue
        if dest.is_file() and dest.stat().st_size > 0:
            downloaded.setdefault(slot, []).append(dest)
            continue
        saved = _http_download_file(file_id, slot_dir, preferred_name=title)
        downloaded.setdefault(slot, []).append(saved)

    return downloaded


def sync_drive_images_for_item(
    batch_id: str,
    batch_dir: Path,
    refs: list[DriveRef],
    note: str | None = None,
    dry_run: bool = False,
) -> dict[int, list[str]]:
    """Unduh seluruh referensi Drive untuk 1 utas dan kembalikan peta slot -> [folder_slot]."""
    if not refs:
        return {}

    note_slot = default_slot_from_note(note)
    use_gdrive = has_gdrive_cli()
    per_slot_files: dict[int, list[Path]] = {}

    for ref in refs:
        if ref.kind == "folder":
            res = _download_folder_ref(
                ref.drive_id,
                batch_dir=batch_dir,
                forced_slot=ref.slot,
                note_default_slot=note_slot,
                use_gdrive=use_gdrive,
                dry_run=dry_run,
            )
            for slot, files in res.items():
                per_slot_files.setdefault(slot, []).extend(files)
        elif ref.kind == "file":
            slot = ref.slot if ref.slot is not None else note_slot
            saved = _download_single_file_ref(
                ref.drive_id,
                batch_dir=batch_dir,
                target_slot=slot,
                use_gdrive=use_gdrive,
                dry_run=dry_run,
            )
            if saved is not None:
                per_slot_files.setdefault(slot, []).append(saved)

    mapping: dict[int, list[str]] = {}
    for slot, files in sorted(per_slot_files.items()):
        if files:
            slot_dir = batch_dir / SUBFOLDER_BY_SLOT[slot]
            mapping[slot] = [slot_dir.as_posix()]
            print(f"  [Drive -> {batch_id}] {SUBFOLDER_BY_SLOT[slot]}: {len(files)} gambar siap")
    return mapping
