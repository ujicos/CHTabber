"""Retrieve a selected YouTube recording and transcode it locally to MP3."""
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from urllib.parse import parse_qs, urlparse

from .songsterr import Video


def youtube_id(value: str) -> str:
    parsed = urlparse(value.strip())
    if parsed.scheme not in {"https", "http"}:
        raise ValueError("Paste a YouTube video URL.")
    if parsed.hostname == "youtu.be":
        candidate = parsed.path.strip("/").split("/")[0]
    elif parsed.hostname in {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"}:
        candidate = parse_qs(parsed.query).get("v", [""])[0]
        if not candidate and parsed.path.startswith(("/shorts/", "/embed/", "/live/")):
            candidate = parsed.path.split("/")[2]
    else:
        raise ValueError("Choose a video URL from youtube.com or youtu.be.")
    if not re.fullmatch(r"[A-Za-z0-9_-]{11}", candidate):
        raise ValueError("The YouTube link does not contain a valid video ID.")
    return candidate


class _Logger:
    def __init__(self):
        self.last_error = ""

    def debug(self, message):
        pass

    def warning(self, message):
        pass

    def error(self, message):
        self.last_error = message


def _options():
    return {"quiet": True, "no_warnings": True, "noplaylist": True, "socket_timeout": 20,
            "retries": 2, "fragment_retries": 2, "logger": _Logger(),
            "js_runtimes": {"node": {}}, "cachedir": False}


def search_recordings(artist: str, title: str) -> list[Video]:
    from yt_dlp import YoutubeDL
    if not title.strip():
        raise ValueError("Enter a song title before searching for audio.")
    options = {**_options(), "extract_flat": True, "skip_download": True}
    try:
        with YoutubeDL(options) as ydl:
            data = ydl.extract_info(f"ytsearch5:{artist.strip()} {title.strip()} official audio", download=False)
        results = []
        for entry in (data or {}).get("entries", []):
            if entry and re.fullmatch(r"[A-Za-z0-9_-]{11}", entry.get("id", "")):
                results.append(Video(entry["id"], f"Search: {entry.get('title', entry['id'])} · {entry.get('channel') or entry.get('uploader') or ''}"))
        if not results:
            raise ValueError("No matching recordings found. Paste the recording's YouTube URL instead.")
        return results
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError(f"Audio search failed: {exc}. Paste a YouTube URL or use a local audio file.") from exc


def ffmpeg_executable() -> str:
    system = shutil.which("ffmpeg")
    if system:
        return system
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except (ImportError, RuntimeError) as exc:
        raise ValueError("FFmpeg is unavailable. Run Setup CHTabber.cmd to install the bundled audio converter.") from exc


def download_mp3(url: str, cache: Path, progress=None) -> Path:
    from yt_dlp import YoutubeDL
    video_id = youtube_id(url)
    cache = Path(cache)
    cache.mkdir(parents=True, exist_ok=True)
    destination = cache / f"{video_id}.mp3"
    if destination.is_file() and destination.stat().st_size > 0:
        if progress:
            progress("Using the previously retrieved MP3…")
        return destination
    ffmpeg = ffmpeg_executable()

    def hook(data):
        if progress and data.get("status") == "downloading":
            total = data.get("total_bytes") or data.get("total_bytes_estimate")
            percent = f" {100 * data.get('downloaded_bytes', 0) / total:.0f}%" if total else ""
            progress("Retrieving selected YouTube audio…" + percent)

    def match_filter(info, *, incomplete=False):
        if info.get("is_live"):
            return "Live streams are not supported. Choose a finished song recording."
        if (info.get("duration") or 0) > 4 * 3600:
            return "Recordings longer than four hours are not supported."
        return None

    try:
        with tempfile.TemporaryDirectory(prefix="audio-", dir=cache) as directory:
            directory = Path(directory)
            options = {**_options(), "format": "bestaudio/best", "outtmpl": str(directory / "source.%(ext)s"),
                       "progress_hooks": [hook], "match_filter": match_filter, "max_filesize": 256 * 1024 * 1024}
            if progress:
                progress("Retrieving selected YouTube recording…")
            with YoutubeDL(options) as ydl:
                ydl.extract_info(f"https://www.youtube.com/watch?v={video_id}", download=True)
            sources = [path for path in directory.glob("source.*") if path.suffix not in {".part", ".ytdl"}]
            if len(sources) != 1:
                raise ValueError("The recording was unavailable, filtered, or exceeded the 256 MB download limit.")
            if progress:
                progress("Converting the recording to MP3…")
            result = subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
                                     "-i", str(sources[0]), "-vn", "-codec:a", "libmp3lame", "-q:a", "2",
                                     str(directory / "song.mp3")], capture_output=True, timeout=240,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if result.returncode or not (directory / "song.mp3").is_file():
                raise ValueError("FFmpeg could not convert this recording to MP3: " + result.stderr.decode(errors="replace")[:350])
            # A completed file replaces the cache entry atomically.
            (directory / "song.mp3").replace(destination)
        return destination
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError(f"MP3 retrieval failed: {exc}. Choose another recording or a local audio file.") from exc
