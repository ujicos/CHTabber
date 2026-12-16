"""Keyless catalogue metadata and cover art, with conservative automatic matching."""
from dataclasses import dataclass
from difflib import SequenceMatcher
import hashlib
import io
import json
from pathlib import Path
import re
import threading
import time
import unicodedata
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen

from PIL import Image, ImageOps

_mb_lock = threading.Lock()
_mb_last = 0.0


@dataclass
class MusicMetadata:
    title: str
    artist: str
    album: str = ""
    year: str = ""
    genre: str = ""
    artwork_url: str = ""
    source: str = ""
    source_url: str = ""
    album_id: str = ""
    score: float = 0.0
    warning: str = ""

    @property
    def label(self):
        return f"{self.artist} — {self.title} · {self.album}" + (f" ({self.year})" if self.year else "")


def normalized(value):
    value = unicodedata.normalize("NFKD", str(value)).casefold()
    value = "".join(c for c in value if not unicodedata.combining(c))
    # Tab bookkeeping and remaster labels aren't part of a composition's title.
    value = re.sub(r"\((?:complete|full|test|\d{4}\s*remaster(?:ed)?|remaster(?:ed)?(?:\s*\d{4})?)\)", "", value)
    return " ".join(re.findall(r"\w+", value))


def _score(match, artist, title):
    return (SequenceMatcher(None, normalized(match.artist), normalized(artist)).ratio() * 0.45 +
            SequenceMatcher(None, normalized(match.title), normalized(title)).ratio() * 0.55)


def _bytes(url, limit=8 * 1024 * 1024):
    if urlparse(url).scheme != "https":
        raise ValueError("Catalog resources must use HTTPS.")
    try:
        with urlopen(Request(url, headers={"User-Agent": "CHTabber/0.3", "Accept": "application/json, image/*",
                                          "Accept-Encoding": "identity"}), timeout=15) as response:
            data = response.read(limit + 1)
        if len(data) > limit:
            raise ValueError("Catalog response exceeded its size limit.")
        return data
    except (OSError, TimeoutError) as exc:
        raise ValueError(f"Music catalog request failed: {exc}") from exc


def _fetch_json(url):
    if urlparse(url).hostname == "musicbrainz.org":
        global _mb_last
        with _mb_lock:
            time.sleep(max(0, 1.05 - (time.monotonic() - _mb_last)))
            _mb_last = time.monotonic()
            data = _bytes(url)
    else:
        data = _bytes(url)
    try:
        result = json.loads(data)
    except (ValueError, UnicodeError) as exc:
        raise ValueError("Music catalog returned invalid data.") from exc
    if not isinstance(result, dict) or result.get("error"):
        raise ValueError("Music catalog did not return a usable result.")
    return result


def _json(url):
    cache = Path.cwd() / ".chtabber-cache" / "metadata"
    path = cache / (hashlib.sha256(url.encode()).hexdigest() + ".json")
    try:
        if path.is_file() and time.time() - path.stat().st_mtime < 7 * 86400:
            result = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(result, dict):
                return result
    except (OSError, ValueError):
        pass
    result = _fetch_json(url)
    try:
        cache.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(result), encoding="utf-8")
        temporary.replace(path)
    except OSError:
        pass  # A cache failure must not discard a usable catalog result.
    return result


def search_metadata(artist: str, title: str) -> list[MusicMetadata]:
    if not normalized(title) or normalized(artist) in {"", "unknown artist"}:
        raise ValueError("Enter the artist and song title before looking up artwork and album information.")
    matches, errors = [], []
    # Search the normalized title so labels such as '(complete)' don't hide it.
    try:
        query = f"{artist.strip()} {normalized(title)}"
        result = _json("https://api.deezer.com/search?" + urlencode({"q": query, "limit": 12}))
        for entry in result.get("data", []):
            album = entry.get("album") or {}
            match = MusicMetadata(entry.get("title", ""), (entry.get("artist") or {}).get("name", ""),
                                  album=album.get("title", ""), artwork_url=album.get("cover_big", ""),
                                  source="Deezer", source_url=entry.get("link", ""), album_id=str(album.get("id", "")))
            match.score = _score(match, artist, title)
            matches.append(match)
    except ValueError as exc:
        errors.append(str(exc))
    if not any(match.score >= 0.99 for match in matches):
        try:
            escaped = lambda value: value.replace("\\", "\\\\").replace('"', '\\"')
            query = f'recording:"{escaped(normalized(title))}" AND artist:"{escaped(artist)}"'
            result = _json("https://musicbrainz.org/ws/2/recording/?" + urlencode({"query": query, "fmt": "json", "limit": 8}))
            seen = set()
            for recording in result.get("recordings", []):
                name = "".join(credit.get("name", "") + credit.get("joinphrase", "") for credit in recording.get("artist-credit", []) if isinstance(credit, dict))
                releases = sorted(recording.get("releases", []), key=lambda release: (release.get("status") != "Official",
                                  bool((release.get("release-group") or {}).get("secondary-types")), release.get("date") or "9999"))
                for release in releases[:2]:
                    group = release.get("release-group") or {}
                    group_id = group.get("id", "")
                    if (recording.get("title"), group_id) in seen:
                        continue
                    seen.add((recording.get("title"), group_id))
                    tags = recording.get("tags") or []
                    genre = max(tags, key=lambda tag: tag.get("count", 0)).get("name", "") if tags else ""
                    match = MusicMetadata(recording.get("title", ""), name, album=group.get("title") or release.get("title", ""),
                                          year=(recording.get("first-release-date") or release.get("date", ""))[:4], genre=genre,
                                          artwork_url=f"https://coverartarchive.org/release-group/{group_id}/front-500" if group_id else "",
                                          source="MusicBrainz", source_url=f"https://musicbrainz.org/recording/{recording['id']}", album_id=group_id)
                    match.score = _score(match, artist, title)
                    matches.append(match)
        except ValueError as exc:
            errors.append(str(exc))
    if not matches:
        raise ValueError("No catalog match found for this artist/title." + (" " + errors[0] if errors else ""))
    return sorted(matches, key=lambda match: match.score, reverse=True)


def _complete_metadata(match: MusicMetadata) -> MusicMetadata:
    from dataclasses import replace
    match = replace(match)
    if match.source == "Deezer" and match.album_id.isdigit():
        data = _json(f"https://api.deezer.com/album/{match.album_id}")
        match.album = data.get("title") or match.album
        match.year = str(data.get("release_date") or "")[:4]
        genres = (data.get("genres") or {}).get("data", [])
        match.genre = genres[0].get("name", "") if genres else ""
        match.artwork_url = data.get("cover_big") or match.artwork_url
    elif match.source == "MusicBrainz" and match.album_id:
        data = _json(f"https://musicbrainz.org/ws/2/release-group/{match.album_id}?inc=genres&fmt=json")
        match.year = (data.get("first-release-date") or match.year)[:4]
        genres = data.get("genres") or []
        if genres:
            match.genre = max(genres, key=lambda genre: genre.get("count", 0)).get("name", "")
    return match


def complete_metadata(match: MusicMetadata) -> MusicMetadata:
    from dataclasses import replace
    try:
        return _complete_metadata(match)
    except ValueError as exc:
        # Album/year/cover URLs from search remain useful if an optional detail
        # endpoint is temporarily down. Missing genre is preferable to no art.
        return replace(match, warning=f"Some release details were unavailable: {exc}")


def lookup_metadata(artist, title):
    matches = search_metadata(artist, title)
    selected = next((match for match in matches if normalized(match.artist) == normalized(artist)
                     and normalized(match.title) == normalized(title)), None)
    if selected is None:
        raise ValueError("No confident catalog match. Use Find artwork & tags to choose a release, or enter the fields manually.")
    return complete_metadata(selected)


def prepare_art(source: Path | bytes, output: Path):
    try:
        if isinstance(source, Path):
            if source.stat().st_size > 8 * 1024 * 1024:
                raise ValueError("Cover image must be smaller than 8 MB.")
            source = source.read_bytes()
        with Image.open(io.BytesIO(source)) as image:
            if image.width * image.height > 25_000_000 or image.format not in {"JPEG", "PNG", "WEBP"}:
                raise ValueError("Choose a JPEG, PNG, or WebP cover smaller than 25 megapixels.")
            image = ImageOps.exif_transpose(image)
            image.thumbnail((512, 512))
            rgba = image.convert("RGBA")
            result = Image.new("RGB", image.size, "white")
            result.paste(rgba, mask=rgba.getchannel("A"))
            result.save(output, format="JPEG", quality=90)
    except (OSError, Image.DecompressionBombError) as exc:
        raise ValueError(f"Could not read cover image: {exc}") from exc


def retrieve_art(match: MusicMetadata, cache: Path) -> Path:
    if not match.artwork_url:
        raise ValueError("No cover image was available for this release.")
    cache = Path(cache)
    cache.mkdir(parents=True, exist_ok=True)
    path = cache / (hashlib.sha256(match.artwork_url.encode()).hexdigest() + ".jpg")
    if not path.is_file():
        temporary = path.with_suffix(".tmp")
        try:
            prepare_art(_bytes(match.artwork_url), temporary)
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
    return path
