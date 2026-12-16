from pathlib import Path

from PIL import Image
import pytest

from chtabber.converter import convert
from chtabber.metadata import (MusicMetadata, complete_metadata, lookup_metadata, normalized,
                               prepare_art, retrieve_art, search_metadata)
from chtabber.model import Note, Song, Track
from chtabber.workflow import export_song
from test_conversion import read_sng


def test_catalog_title_cleanup_preserves_recording_versions():
    assert normalized("Picking Clothes to Die In (complete)") == "picking clothes to die in"
    assert normalized("Song (2015 Remastered)") == "song"
    assert normalized("Song (Live)") != normalized("Song")


def test_deezer_album_details_and_confident_artist_title_match(monkeypatch):
    urls = []

    def catalog(url):
        urls.append(url)
        if "/album/" in url:
            return {"title": "Dear Diary", "release_date": "2004-06-29", "genres": {"data": [{"name": "Rock"}]},
                    "cover_big": "https://example.com/cover.jpg"}
        return {"data": [{"title": "Picking Clothes to Die In", "artist": {"name": "From First to Last"},
                          "album": {"id": 42, "title": "Dear Diary", "cover_big": "https://example.com/cover.jpg"},
                          "link": "https://www.deezer.com/track/1"}]}
    monkeypatch.setattr("chtabber.metadata._json", catalog)
    result = lookup_metadata("From First to Last", "Picking Clothes to Die In (complete)")
    assert (result.album, result.year, result.genre) == ("Dear Diary", "2004", "Rock")
    assert len(urls) == 2 and result.source == "Deezer"


def test_musicbrainz_fallback_and_genre_lookup(monkeypatch):
    def catalog(url):
        if "deezer.com" in url:
            raise ValueError("unavailable")
        if "/release-group/" in url:
            return {"first-release-date": "2001-02-03", "genres": [{"name": "alternative rock", "count": 3}]}
        return {"recordings": [{"id": "recording-id", "title": "Song", "artist-credit": [{"name": "Artist"}],
                                "first-release-date": "2001", "releases": [{"id": "release-id", "status": "Official", "title": "Album",
                                "release-group": {"id": "group-id", "title": "Album"}}]}]}
    monkeypatch.setattr("chtabber.metadata._json", catalog)
    result = lookup_metadata("Artist", "Song")
    assert result.source == "MusicBrainz"
    assert result.year == "2001" and result.genre == "alternative rock"
    assert result.artwork_url == "https://coverartarchive.org/release-group/group-id/front-500"


def test_close_or_wrong_artist_match_never_autofills(monkeypatch):
    monkeypatch.setattr("chtabber.metadata.search_metadata", lambda *args: [MusicMetadata("Song", "Cover Band", score=0.8)])
    with pytest.raises(ValueError, match="No confident"):
        lookup_metadata("Original Artist", "Song")


def test_cover_validation_conversion_and_cache(tmp_path, monkeypatch):
    source = tmp_path / "transparent.png"
    Image.new("RGBA", (800, 800), (255, 0, 0, 128)).save(source)
    calls = []
    monkeypatch.setattr("chtabber.metadata._bytes", lambda url: calls.append(url) or source.read_bytes())
    match = MusicMetadata("Song", "Artist", artwork_url="https://example.com/cover.png")
    output = retrieve_art(match, tmp_path / "cache")
    assert retrieve_art(match, tmp_path / "cache") == output
    assert len(calls) == 1
    with Image.open(output) as image:
        assert image.format == "JPEG" and image.size == (512, 512) and image.mode == "RGB"
    with pytest.raises(ValueError, match="Could not read"):
        prepare_art(b"<html>not an image</html>", tmp_path / "invalid.jpg")
    assert not (tmp_path / "invalid.jpg").exists()


def test_sng_and_editable_folder_contain_cover_and_album_tags(tmp_path):
    cover = tmp_path / "cover.png"
    Image.new("RGB", (32, 32), "blue").save(cover)
    song = Song("Song", "Artist", tracks=[Track(1, "Guitar", [Note(0, 1920, 60)])])
    result = convert("virtual.gp", tmp_path / "tagged.sng", song=song, silent=True,
                     album="Album", year="2004", genre="Rock", cover_art=cover, chart_offset_ms=-80)
    metadata, files = read_sng(result.package)
    assert {key: metadata[key] for key in ("album", "year", "genre", "delay")} == {
        "album": "Album", "year": "2004", "genre": "Rock", "delay": "-80"}
    assert files["album.jpg"] == (result.chart_folder / "album.jpg").read_bytes()
    assert files["album.jpg"].startswith(b"\xff\xd8")
    ini = (result.chart_folder / "song.ini").read_text()
    assert "album = Album" in ini and "year = 2004" in ini and "genre = Rock" in ini
    assert "delay = -80" in ini
    # Delay belongs to song.ini/SNG metadata exactly once, not also chart Offset.
    assert "Offset = 0" in files["notes.chart"].decode()


def test_automatic_enrichment_preserves_manual_overrides(tmp_path, monkeypatch):
    cover = tmp_path / "cover.jpg"
    Image.new("RGB", (32, 32), "red").save(cover)
    details = MusicMetadata("Song", "Artist", "Fetched Album", "2005", "Rock", source="Deezer")
    monkeypatch.setattr("chtabber.workflow.lookup_metadata", lambda *args: details)
    monkeypatch.setattr("chtabber.workflow.retrieve_art", lambda *args: cover)
    song = Song("Song", "Artist", tracks=[Track(1, "Guitar", [Note(0, 480, 60)])])
    result = export_song("local.gp", tmp_path / "auto.sng", song=song, silent=True,
                         auto_metadata=True, album="Chosen Album")
    metadata, files = read_sng(result.package)
    assert metadata["album"] == "Chosen Album" and metadata["year"] == "2005"
    assert "album.jpg" in files


def test_catalog_outage_does_not_block_chart_export(tmp_path, monkeypatch):
    def unavailable(*args):
        raise ValueError("catalog unavailable")
    monkeypatch.setattr("chtabber.workflow.lookup_metadata", unavailable)
    song = Song("Song", "Artist", tracks=[Track(1, "Guitar", [Note(0, 480, 60)])])
    result = export_song("local.gp", tmp_path / "outage.sng", song=song, silent=True, auto_metadata=True)
    assert result.package.exists()
    assert any("catalog unavailable" in warning for warning in result.warnings)


def test_optional_album_detail_failure_keeps_search_cover_and_year(monkeypatch):
    match = MusicMetadata("Song", "Artist", "Known Album", "2001", artwork_url="https://example.com/cover.jpg",
                          source="MusicBrainz", album_id="some-group")
    def unavailable(url):
        raise ValueError("temporary catalog outage")
    monkeypatch.setattr("chtabber.metadata._json", unavailable)
    result = complete_metadata(match)
    assert result.album == "Known Album" and result.year == "2001"
    assert result.artwork_url == match.artwork_url and result.warning
