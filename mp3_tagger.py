#!/usr/bin/env python3
"""Interactive MP3 tag editor and background YouTube audio downloader."""

from dataclasses import dataclass
import importlib.util
import os
import queue
import re
import shutil
import sys
import threading
import time

from mutagen.easyid3 import EasyID3
from mutagen.id3 import ID3NoHeaderError
from mutagen.mp3 import MP3

EasyID3.RegisterTXXXKey("edited", "EDITED")

EDITABLE_FIELDS = [
    ("title", "Title"),
    ("artist", "Artist"),
    ("album", "Album"),
    ("genre", "Genre"),
]
FIELD_LABELS = dict(EDITABLE_FIELDS)
TRACKED_KEYS = ["title", "artist", "album", "genre", "edited"]
STICKY_FIELDS = {"artist", "album", "genre"}

GENRES = [
    "Pop",
    "Rock",
    "Hip-Hop",
    "R&B",
    "Jazz",
    "Classical",
    "Folk",
    "Indie",
    "Soundtrack",
    "Musical",
    "J-Pop",
    "Vocaloid",
]

MP3_BITRATE = "192"
USE_COLOR = sys.stdout.isatty() and "NO_COLOR" not in os.environ


def _style(text: str, code: str) -> str:
    return f"\033[{code}m{text}\033[0m" if USE_COLOR else text


def green(text: str) -> str:
    return _style(text, "32")


def dim(text: str) -> str:
    return _style(text, "90")


def bold(text: str) -> str:
    return _style(text, "1")


def yellow(text: str) -> str:
    return _style(text, "33")


def red(text: str) -> str:
    return _style(text, "31")


# ---------- File & Tag Helpers ----------


def clean_path(raw: str) -> str:
    """Normalize paths dragged from Finder or wrapped in quotes/escapes."""
    cleaned = raw.strip().strip("'\"")
    cleaned = cleaned.replace("\\ ", " ")
    return os.path.expanduser(cleaned)


def list_mp3_files(root_dir: str) -> list[str]:
    """Return sorted relative MP3 paths under root_dir, skipping hidden entries."""
    matches = []
    for current_root, dirs, files in os.walk(root_dir):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for name in files:
            lower = name.lower()
            if lower.endswith(".mp3") and not name.startswith(".") and not lower.endswith(".temp.mp3"):
                matches.append(os.path.relpath(os.path.join(current_root, name), root_dir))
    return sorted(matches, key=str.lower)


def load_tags(path: str) -> EasyID3:
    try:
        return EasyID3(path)
    except ID3NoHeaderError:
        audio = MP3(path)
        audio.add_tags()
        audio.save()
        return EasyID3(path)


def get_tag_value(tags: EasyID3, key: str) -> str:
    values = tags.get(key)
    return ", ".join(values) if values else ""


def is_marked_edited(path: str) -> bool:
    try:
        return EasyID3(path).get("edited") == ["1"]
    except Exception:
        return False


def sanitize_filename(name: str) -> str:
    """Sanitize a target filename and ensure a .mp3 extension."""
    cleaned = name.strip().replace("/", "-").replace(":", "-")
    if not cleaned.lower().endswith(".mp3"):
        cleaned += ".mp3"
    return cleaned


def sanitize_dirname(name: str) -> str:
    """Sanitize a subfolder name without path separators or leading dots."""
    cleaned = name.strip().replace("/", "-").replace(os.sep, "-").replace(":", "-")
    return cleaned.lstrip(". ").rstrip()


def save_tags(tags: EasyID3, changes: dict[str, str], mark_edited: bool) -> None:
    for key, value in changes.items():
        if value == "":
            tags.pop(key, None)
        else:
            tags[key] = [value]
    if mark_edited:
        tags["edited"] = ["1"]
    tags.save(v2_version=4)


def confirm_action(prompt: str = "Save changes? (Y/n): ") -> bool:
    while True:
        answer = input(prompt).strip().lower()
        if answer in ("", "y", "yes"):
            return True
        if answer in ("n", "no"):
            return False
        print("Enter y or n (or press Enter for yes).")


def format_genre_menu() -> str:
    entries = [f"{idx}={genre}" for idx, genre in enumerate(GENRES)]
    midpoint = (len(entries) + 1) // 2
    line_one = "  ".join(entries[:midpoint])
    line_two = "  ".join(entries[midpoint:])
    return f"  Genre: {line_one}\n         {line_two}"


# ---------- YouTube Downloader ----------


def is_youtube_url(url: str) -> bool:
    return bool(re.match(r"^https?://([\w-]+\.)?(youtube\.com|youtu\.be)/", url.strip(), re.I))


def prompt_playlist_mode(url: str) -> bool:
    """Ask whether to download only the video or the full playlist. Returns True for single video."""
    has_list = "list=" in url
    has_video = "v=" in url or "youtu.be/" in url
    if has_list and has_video:
        choice = input(
            "URL contains a playlist: [1] This video only (default)  [2] Entire playlist: "
        ).strip()
        return choice != "2"
    return False


def check_dependencies() -> tuple[bool, list[str]]:
    warnings = []
    if importlib.util.find_spec("yt_dlp") is None:
        print(red('Missing yt-dlp. Install with: pip install -U "yt-dlp[default]"'))
        return False, warnings
    if shutil.which("ffmpeg") is None:
        print(red("Missing ffmpeg. Install with: brew install ffmpeg"))
        return False, warnings
    if importlib.util.find_spec("yt_dlp_ejs") is None:
        warnings.append('Missing yt-dlp-ejs. Install with: pip install -U "yt-dlp[default]"')
    if not any(shutil.which(runtime) for runtime in ("deno", "node", "bun")):
        warnings.append("No JS runtime found (YouTube requires one). Install with: brew install deno")
    return True, warnings


def resolve_js_runtimes() -> dict[str, dict] | None:
    if shutil.which("deno"):
        return None
    for runtime in ("node", "bun"):
        if shutil.which(runtime):
            return {runtime: {}}
    return None


def _cancel_exception_type():
    try:
        from yt_dlp.utils import DownloadCancelled

        return DownloadCancelled
    except ImportError:
        return type("DownloadCancelledFallback", (BaseException,), {})


def prefill_metadata(path: str, entry: dict) -> None:
    """Populate empty tags from extracted video metadata."""
    tags = load_tags(path)
    title = entry.get("track") or entry.get("title")
    artist = (
        entry.get("artist")
        or entry.get("creator")
        or entry.get("uploader")
        or entry.get("channel")
    )
    if artist:
        artist = re.sub(r"\s*-\s*Topic$", "", artist)
    album = entry.get("album")

    for key, value in (("title", title), ("artist", artist), ("album", album)):
        if value and not tags.get(key):
            tags[key] = [value]
    tags.save(v2_version=4)


class AudioDownloader:
    """Downloads audio in a background thread and pushes completed MP3 paths to inbox."""

    def __init__(self, folder: str, url: str, noplaylist: bool, subdir: str | None = None):
        # subdir=None creates a subfolder named after the playlist; "" puts files at folder root.
        self.folder = folder
        self.url = url
        self.noplaylist = noplaylist
        self.subdir = subdir
        self.inbox: queue.Queue[tuple[str, str | None]] = queue.Queue()
        self.cancel_event = threading.Event()
        self.seen_paths: set[str] = set()
        self.completed_count = 0
        self.errors: list[str] = []
        self.thread = threading.Thread(target=self._run, daemon=True)

    def start(self) -> None:
        self.thread.start()

    def is_running(self) -> bool:
        return self.thread.is_alive()

    def _progress_hook(self, status_dict: dict) -> None:
        if self.cancel_event.is_set():
            raise _cancel_exception_type()("Download cancelled")

    def _postprocessor_hook(self, status_dict: dict) -> None:
        if status_dict.get("status") == "finished":
            info = status_dict.get("info_dict") or {}
            path = info.get("filepath") or info.get("_filename")
            if path:
                self._emit_file(info, path)

    def _emit_file(self, info: dict, path: str) -> None:
        if path:
            path = os.path.abspath(path)
        if (
            not path
            or not path.lower().endswith(".mp3")
            or not os.path.isfile(path)
            or path in self.seen_paths
        ):
            return
        self.seen_paths.add(path)
        try:
            prefill_metadata(path, info)
        except Exception as exc:
            print(f"\n  Could not prefill tags for {os.path.basename(path)}: {exc}", flush=True)
        self.completed_count += 1
        print(
            f"\n  {green('✓')} Downloaded: {os.path.basename(path)}  ({self.completed_count} ready)",
            flush=True,
        )
        self.inbox.put(("file", path))

    class _Logger:
        def __init__(self, owner: "AudioDownloader"):
            self.owner = owner

        def debug(self, msg: str) -> None:
            pass

        def info(self, msg: str) -> None:
            pass

        def warning(self, msg: str) -> None:
            pass

        def error(self, msg: str) -> None:
            cleaned = str(msg).replace("ERROR: ", "")
            self.owner.errors.append(cleaned)
            print(f"\n  {red('✗')} Skipped: {cleaned[:150]}", flush=True)

    def _run(self) -> None:
        import yt_dlp

        escaped_root = self.folder.replace("%", "%%")
        if self.subdir is None:
            outtmpl = os.path.join(escaped_root, "%(playlist_title|)s/%(title)s.%(ext)s")
        else:
            outtmpl = os.path.join(
                escaped_root, self.subdir.replace("%", "%%"), "%(title)s.%(ext)s"
            )

        ydl_opts: dict = {
            "format": "bestaudio/best",
            "outtmpl": outtmpl,
            "noplaylist": self.noplaylist,
            "ignoreerrors": True,
            "quiet": True,
            "no_warnings": True,
            "noprogress": True,
            "logger": self._Logger(self),
            "progress_hooks": [self._progress_hook],
            "postprocessor_hooks": [self._postprocessor_hook],
            "postprocessors": [
                {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "mp3",
                    "preferredquality": MP3_BITRATE,
                }
            ],
        }
        runtimes = resolve_js_runtimes()
        if runtimes:
            ydl_opts["js_runtimes"] = runtimes

        cancel_exc = _cancel_exception_type()
        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(self.url, download=True)
                if info:
                    entries = info.get("entries") or [info]
                    for entry in entries:
                        if not entry:
                            continue
                        requested = entry.get("requested_downloads") or []
                        path = requested[0].get("filepath") if requested else None
                        if not path:
                            path = os.path.splitext(ydl.prepare_filename(entry))[0] + ".mp3"
                        self._emit_file(entry, path)
        except cancel_exc:
            pass
        except Exception as exc:
            self.errors.append(str(exc))
            print(f"\n  {red('✗')} Download failed: {str(exc)[:150]}", flush=True)
        finally:
            self.inbox.put(("done", None))


# ---------- Application ----------


@dataclass
class UndoSnapshot:
    rel_path: str
    original_rel_path: str
    tags: dict[str, list[str]]
    last_values: dict[str, str]
    was_in_queue: bool


class TaggerApp:
    def __init__(self, folder: str):
        self.folder = folder
        self.files = list_mp3_files(folder)
        self.index = 0
        self.review_queue: list[str] = []
        self.edited_set = {rel for rel in self.files if is_marked_edited(self._abs(rel))}
        self.last_values: dict[str, str] = {}
        self.undo_state: UndoSnapshot | None = None
        self.downloader: AudioDownloader | None = None
        self.last_target_dir = ""

    def _abs(self, rel_path: str) -> str:
        return os.path.join(self.folder, rel_path)

    def _marker(self, rel_path: str) -> str:
        return green("✓ ") if rel_path in self.edited_set else "  "

    def _render_card(self, tags: EasyID3) -> None:
        total = len(self.files)
        idx = self.index
        current = self.files[idx]

        prev_text = (
            self._marker(self.files[idx - 1]) + self.files[idx - 1]
            if idx > 0
            else dim("(none - first track)")
        )
        next_text = (
            self._marker(self.files[idx + 1]) + self.files[idx + 1]
            if idx < total - 1
            else dim("(none - last track)")
        )
        status = green("Edited ✓") if current in self.edited_set else yellow("Unedited")
        edited_count = sum(1 for f in self.files if f in self.edited_set)
        dl_badge = (
            f"  ⬇ Downloading ({self.downloader.completed_count} done)" if self.downloader else ""
        )

        print("\n  ▲ Prev : " + prev_text)
        print("=" * 60)
        print(
            bold(f"Track {idx + 1}/{total}")
            + f"  [{status}]   Edited {edited_count}/{total}{dl_badge}"
        )
        print(f"  File         : {current}")
        print("-" * 60)
        for key, label in EDITABLE_FIELDS:
            value = get_tag_value(tags, key) or dim("(empty)")
            print(f"  {label:<13}: {value}")
        print("=" * 60)
        print("  ▼ Next : " + next_text)
        if self.review_queue:
            print(f"  (Download queue remaining: {len(self.review_queue)})")

    def _prompt_menu(self) -> str:
        print(
            "[Enter] Edit/Next  [e] Edit  [n] Next  [p] Prev  [u] Next unedited  "
            "[l] List  [g] Jump to #"
        )
        print(
            "[d] Download YT  [a] Apply to queue  [z] Undo  [r] Clear ✓  "
            "[f] Rescan  [q] Quit"
        )
        return input("Action: ").strip().lower()

    def _ingest_downloads(self) -> None:
        if not self.downloader:
            return

        arrived: list[str] = []
        finished = False
        while True:
            try:
                kind, payload = self.downloader.inbox.get_nowait()
            except queue.Empty:
                break
            if kind == "file" and payload:
                arrived.append(os.path.relpath(payload, self.folder))
            elif kind == "done":
                finished = True

        if arrived:
            if self.downloader.subdir is None:
                self.last_target_dir = os.path.dirname(arrived[0])
            current = self.files[self.index] if self.files else None
            self.files = list_mp3_files(self.folder)
            self.index = self.files.index(current) if current in self.files else 0
            for rel in arrived:
                if rel in self.files and rel not in self.review_queue:
                    self.review_queue.append(rel)

        if finished:
            dl = self.downloader
            self.downloader = None
            print()
            if dl.completed_count:
                summary = f"Download finished: {dl.completed_count} track(s) ready"
                if dl.errors:
                    summary += f", {len(dl.errors)} skipped"
                print(green(summary))
            else:
                print(red("No tracks downloaded."))
            if dl.errors:
                print(
                    dim(
                        'If errors repeat across tracks, try: pip install -U "yt-dlp[default]" '
                        "and brew install deno"
                    )
                )

    def _ask_target_folder(self) -> str:
        subdirs = sorted(
            (
                d
                for d in os.listdir(self.folder)
                if os.path.isdir(self._abs(d)) and not d.startswith(".")
            ),
            key=str.lower,
        )
        options = [""] + subdirs
        default = self.last_target_dir if self.last_target_dir else ""
        print("Where should this track be saved?")
        for idx, sub in enumerate(options):
            label = f"(root) {os.path.basename(self.folder)}" if sub == "" else sub
            suffix = "   <- Enter" if sub == default else ""
            print(f"  {idx}. {label}{suffix}")
        if default and default not in options:
            print(f"  (new folder: {default}   <- Enter)")

        while True:
            choice = input("Pick a number or enter a folder name (Enter = default): ").strip()
            if choice == "":
                return default
            if choice.isdigit():
                idx = int(choice)
                if 0 <= idx < len(options):
                    return options[idx]
                print(f"  Invalid index {idx} (valid: 0-{len(options) - 1}).")
                continue
            cleaned = sanitize_dirname(choice)
            if cleaned:
                return cleaned
            print("  Invalid folder name.")

    def _start_download(self) -> None:
        if self.downloader:
            print("A download is already in progress.")
            return
        ok, warnings = check_dependencies()
        if not ok:
            return
        for warning in warnings:
            print(yellow("Warning: " + warning))

        url = input("YouTube URL (Enter to cancel): ").strip()
        if not url:
            return
        if "spotify.com" in url:
            print("Spotify links cannot be downloaded directly; use a YouTube link instead.")
            return
        if not is_youtube_url(url):
            print("Only YouTube URLs (youtube.com / youtu.be) are supported.")
            return

        noplaylist = prompt_playlist_mode(url)
        subdir: str | None = None
        if noplaylist or "list=" not in url:
            subdir = self._ask_target_folder()
            self.last_target_dir = subdir

        self.downloader = AudioDownloader(self.folder, url, noplaylist, subdir)
        self.downloader.start()
        print("Download started. Switching to editor once the first track finishes (Ctrl+C to skip waiting).")
        try:
            while (
                self.downloader
                and self.downloader.inbox.empty()
                and self.downloader.is_running()
            ):
                time.sleep(0.3)
        except KeyboardInterrupt:
            print()

        self._ingest_downloads()
        if self.review_queue:
            self.index = self.files.index(self.review_queue[0])

    def _ask_field_value(self, key: str, current_value: str) -> str | None:
        """Return new string value ('' to clear) or None to leave unchanged."""
        label = FIELD_LABELS.get(key, key)
        hint = ""
        if key == "genre":
            print(format_genre_menu())
        if key in STICKY_FIELDS and self.last_values.get(key):
            hint = f" (. = {self.last_values[key]})"

        raw = input(f"  {label} [{current_value}]{hint}: ").strip()
        if raw == "":
            return None
        if raw == "." and key in STICKY_FIELDS:
            previous = self.last_values.get(key)
            if not previous:
                print("    (No previous value recorded yet.)")
                return None
            return previous
        if key == "genre" and raw.isdigit():
            idx = int(raw)
            if str(idx) == raw and 0 <= idx < len(GENRES):
                return GENRES[idx]
            print(f"    No genre at index {raw} (0-{len(GENRES) - 1}); keeping current value.")
            return None
        return "" if raw == "-" else raw

    def _prompt_track_edit(
        self, tags: EasyID3, current_basename: str
    ) -> tuple[dict[str, str], str | None]:
        print("Enter new value  |  Enter = keep  |  - = clear  |  . = copy previous")
        changes: dict[str, str] = {}
        for key, _ in EDITABLE_FIELDS:
            val = self._ask_field_value(key, get_tag_value(tags, key))
            if val is not None:
                changes[key] = val

        new_basename: str | None = None
        filename_input = input(
            f"  Filename [{current_basename}]  (t = Title,  = = 'Artist - Title'): "
        ).strip()
        if filename_input.lower() in ("t", "="):
            title = changes.get("title", get_tag_value(tags, "title"))
            artist = changes["artist"] if "artist" in changes else get_tag_value(tags, "artist")
            if not title:
                print("    Cannot auto-name file without a Title.")
                filename_input = ""
            elif filename_input == "=" and artist:
                filename_input = f"{artist} - {title}"
            else:
                filename_input = title

        if filename_input:
            candidate = sanitize_filename(filename_input)
            if candidate != current_basename:
                new_basename = candidate

        return changes, new_basename

    def _edit_current_track(self) -> None:
        rel_path = self.files[self.index]
        abs_path = self._abs(rel_path)
        tags = load_tags(abs_path)
        snapshot = {k: list(tags.get(k, [])) for k in TRACKED_KEYS}
        prev_sticky = dict(self.last_values)

        changes, new_basename = self._prompt_track_edit(tags, os.path.basename(rel_path))

        print("\nPending changes:")
        if not changes and not new_basename:
            print(dim("  (No tag or filename changes; marking track as reviewed.)"))
        for key, val in changes.items():
            print(f"  {FIELD_LABELS[key]:<13}: {val or '(clear)'}")
        if new_basename:
            print(f"  {'Filename':<13}: {new_basename}")

        if not confirm_action():
            print("Cancelled. No changes saved.")
            return

        save_tags(tags, changes, mark_edited=True)

        updated_rel = rel_path
        if new_basename:
            target_rel = os.path.join(os.path.dirname(rel_path), new_basename)
            if os.path.exists(self._abs(target_rel)):
                print(
                    f"Target filename '{new_basename}' already exists; kept original filename "
                    "(tags saved)."
                )
            else:
                os.rename(abs_path, self._abs(target_rel))
                updated_rel = target_rel
                self.files[self.index] = updated_rel
                self.review_queue = [
                    updated_rel if item == rel_path else item for item in self.review_queue
                ]
                self.files.sort(key=str.lower)
                self.index = self.files.index(updated_rel)

        was_queued = updated_rel in self.review_queue
        self.edited_set.discard(rel_path)
        self.edited_set.add(updated_rel)

        for key in STICKY_FIELDS:
            val = get_tag_value(tags, key)
            if val:
                self.last_values[key] = val

        self.undo_state = UndoSnapshot(
            rel_path=updated_rel,
            original_rel_path=rel_path,
            tags=snapshot,
            last_values=prev_sticky,
            was_in_queue=was_queued,
        )
        print(green("Saved ✓"))

        if updated_rel in self.review_queue:
            self.review_queue.remove(updated_rel)
        self.review_queue = [item for item in self.review_queue if item in self.files]

        if not self.review_queue and was_queued and self.downloader:
            print("Waiting for next downloaded track... (Ctrl+C to stop waiting)")
            try:
                while (
                    self.downloader
                    and self.downloader.inbox.empty()
                    and self.downloader.is_running()
                ):
                    time.sleep(0.3)
            except KeyboardInterrupt:
                print()
            self._ingest_downloads()

        if self.review_queue:
            self.index = self.files.index(self.review_queue[0])
        elif was_queued:
            print(green("All queued downloads edited ✓") + "  (staying on last edited track)")
        else:
            next_idx = next(
                (j for j in range(self.index + 1, len(self.files)) if self.files[j] not in self.edited_set),
                None,
            )
            if next_idx is None:
                print("No unedited tracks remaining after this one.")
            else:
                self.index = next_idx

    def _undo_last_edit(self) -> None:
        snap = self.undo_state
        if not snap:
            print("Nothing to undo (only the most recent save in this session can be undone).")
            return

        current_abs = self._abs(snap.rel_path)
        if not os.path.isfile(current_abs):
            print("Original file is missing; cannot undo.")
            self.undo_state = None
            return

        tags = load_tags(current_abs)
        for key in TRACKED_KEYS:
            tags.pop(key, None)
            if snap.tags.get(key):
                tags[key] = snap.tags[key]
        tags.save(v2_version=4)

        restored_rel = snap.rel_path
        orig_abs = self._abs(snap.original_rel_path)
        if snap.original_rel_path != restored_rel and not os.path.exists(orig_abs):
            os.rename(current_abs, orig_abs)
            restored_rel = snap.original_rel_path
            if snap.rel_path in self.files:
                self.files[self.files.index(snap.rel_path)] = restored_rel

        self.edited_set.discard(snap.rel_path)
        self.edited_set.discard(restored_rel)
        if is_marked_edited(self._abs(restored_rel)):
            self.edited_set.add(restored_rel)

        if snap.was_in_queue and restored_rel not in self.review_queue:
            self.review_queue.insert(0, restored_rel)

        self.last_values = snap.last_values
        if restored_rel in self.files:
            self.index = self.files.index(restored_rel)
        self.undo_state = None
        print(green("Reverted last save."))

    def _apply_to_queue(self) -> None:
        if not self.review_queue:
            print("Download queue is empty.")
            return

        print(f"Apply shared fields to {len(self.review_queue)} queued track(s) (Enter = skip):")
        changes: dict[str, str] = {}
        for key in ("artist", "album", "genre"):
            val = self._ask_field_value(key, "")
            if val is not None:
                changes[key] = val

        if not changes:
            print("No changes specified.")
            return

        print(f"\nWill update {len(self.review_queue)} track(s):")
        for key, val in changes.items():
            print(f"  {FIELD_LABELS[key]:<13}: {val or '(clear)'}")
        print(dim("  (Does not mark tracks as ✓; review each track individually afterwards.)"))

        if not confirm_action():
            print("Cancelled. No changes saved.")
            return

        updated = 0
        for rel in list(self.review_queue):
            abs_path = self._abs(rel)
            if not os.path.isfile(abs_path):
                continue
            try:
                save_tags(load_tags(abs_path), changes, mark_edited=False)
                updated += 1
            except Exception as exc:
                print(f"  Could not update {rel}: {exc}")

        for key, val in changes.items():
            if val and key in STICKY_FIELDS:
                self.last_values[key] = val

        print(green(f"Updated {updated} track(s) ✓"))

    def _list_tracks(self) -> None:
        print()
        for num, rel in enumerate(self.files, 1):
            try:
                tags = load_tags(self._abs(rel))
            except Exception:
                tags = {}
            pointer = "►" if num - 1 == self.index else " "
            check = green("✓") if rel in self.edited_set else " "
            title = get_tag_value(tags, "title")[:24] or "-"
            artist = get_tag_value(tags, "artist")[:18] or "-"
            genre = get_tag_value(tags, "genre") or "-"
            print(f"{pointer}{num:>3} {check} {rel[:34]} | {title} | {artist} | {genre}")

        choice = input("Jump to track # (Enter to return): ").strip()
        if choice.isdigit() and 1 <= int(choice) <= len(self.files):
            self.index = int(choice) - 1

    def _rescan_files(self) -> None:
        current = self.files[self.index] if self.files else None
        self.files = list_mp3_files(self.folder)
        if current in self.files:
            self.index = self.files.index(current)
        else:
            self.index = min(self.index, max(len(self.files) - 1, 0))
        self.edited_set = {
            rel for rel in self.files if rel in self.edited_set or is_marked_edited(self._abs(rel))
        }
        self.review_queue = [item for item in self.review_queue if item in self.files]
        self.undo_state = None
        print(f"Rescanned folder: {len(self.files)} MP3 file(s) found.")

    def _jump_next_unedited(self) -> None:
        search_order = list(range(self.index + 1, len(self.files))) + list(range(0, self.index))
        target = next((idx for idx in search_order if self.files[idx] not in self.edited_set), None)
        if target is None:
            msg = (
                "All tracks are already marked edited."
                if self.files[self.index] in self.edited_set
                else "Only the current track is unedited."
            )
            print(msg)
        else:
            self.index = target

    def _confirm_quit(self) -> bool:
        if not self.downloader:
            return True

        choice = input(
            f"Download still running ({self.downloader.completed_count} done): "
            "[w] Wait  [c] Cancel download  [Enter] Keep editing: "
        ).strip().lower()
        if choice == "w":
            print("Waiting for download to finish... (Ctrl+C to cancel)")
            try:
                while self.downloader and self.downloader.is_running():
                    time.sleep(0.3)
            except KeyboardInterrupt:
                if self.downloader:
                    self.downloader.cancel_event.set()
            return True
        if choice == "c":
            self.downloader.cancel_event.set()
            self.downloader.thread.join(timeout=5)
            print("Download cancelled (partial files such as .part may remain in folder).")
            return True
        return False

    def run(self) -> None:
        while True:
            self._ingest_downloads()
            if not self.files:
                print("No .mp3 files found in this folder. Press 'd' to download from YouTube or 'q' to quit.")
                cmd = input("Action: ").strip().lower()
                if cmd == "d":
                    self._start_download()
                elif cmd == "q" and self._confirm_quit():
                    print("Exiting.")
                    return
                continue

            current_rel = self.files[self.index]
            current_abs = self._abs(current_rel)
            if not os.path.exists(current_abs):
                print(f"\nFile moved or deleted: {current_rel} — rescanning.")
                self._rescan_files()
                continue

            try:
                tags = load_tags(current_abs)
            except Exception as exc:
                print(f"\nUnable to read tags for {current_rel}: {exc}")
                tags = None

            if tags is not None:
                self._render_card(tags)

            cmd = self._prompt_menu()
            if cmd == "":
                cmd = "n" if current_rel in self.edited_set else "e"

            if cmd == "q":
                if self._confirm_quit():
                    print("Exiting.")
                    return
            elif cmd == "e" and tags is not None:
                self._edit_current_track()
            elif cmd == "n":
                if self.index < len(self.files) - 1:
                    self.index += 1
                else:
                    print("Already at the last track.")
            elif cmd == "p":
                if self.index > 0:
                    self.index -= 1
                else:
                    print("Already at the first track.")
            elif cmd == "g":
                raw_num = input(f"Track number (1-{len(self.files)}): ").strip()
                if raw_num.isdigit() and 1 <= int(raw_num) <= len(self.files):
                    self.index = int(raw_num) - 1
                else:
                    print("Invalid track number.")
            elif cmd == "u":
                self._jump_next_unedited()
            elif cmd == "l":
                self._list_tracks()
            elif cmd == "d":
                self._start_download()
            elif cmd == "a":
                self._apply_to_queue()
            elif cmd == "z":
                self._undo_last_edit()
            elif cmd == "f":
                self._rescan_files()
            elif cmd == "r" and tags is not None:
                if "edited" in tags:
                    tags.pop("edited", None)
                    tags.save(v2_version=4)
                    self.edited_set.discard(current_rel)
                    print("Cleared edited mark for this track.")
                else:
                    print("Track is not marked as edited.")
            else:
                print("Unknown command.")


def main() -> None:
    raw_dir = sys.argv[1] if len(sys.argv) > 1 else input("Enter music folder path: ")
    folder = os.path.abspath(clean_path(raw_dir))
    if not os.path.isdir(folder):
        print(f"Folder not found: {folder}")
        return
    TaggerApp(folder).run()


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print("\nExiting.")