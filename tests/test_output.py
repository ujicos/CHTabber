from pathlib import Path
from unittest.mock import patch

import pytest

from chtabber import __version__
from chtabber.converter import convert
from chtabber.model import Song, Track, Note
from chtabber.output import output_path
from chtabber.workflow import export_song


def test_names_include_app_version_and_increment_without_overwriting(tmp_path):
    path = tmp_path / 'A song-CH.sng'
    first = output_path(path, auto_version=True)
    assert first.name == f'A song-CH (CHTabber v{__version__}).sng'
    first.with_suffix('').mkdir()
    second = output_path(path, auto_version=True)
    assert second.name == f'A song-CH (CHTabber v{__version__}) - 2.sng'
    assert output_path(first, auto_version=True) == second
    assert output_path(path, auto_version=True, overwrite=True) == path


def test_overwrite_replaces_pair_keeps_extra_files_and_failed_build_keeps_original(tmp_path):
    song = Song('First', tracks=[Track(1, 'Lead', [Note(0, 480, 60)])])
    path = tmp_path / 'song.sng'
    result = convert('virtual.mid', path, song=song, silent=True)
    extra = result.chart_folder / 'my-review.txt'
    extra.write_text('Keep this')
    old = path.read_bytes()
    with patch('chtabber.converter.write_sng', side_effect=ValueError('Test packaging failure')):
        with pytest.raises(ValueError, match='packaging'):
            convert('virtual.mid', path, song=song, silent=True, overwrite=True, title='Second')
    assert path.read_bytes() == old
    convert('virtual.mid', path, song=song, silent=True, overwrite=True, title='Second')
    assert path.read_bytes() != old
    assert 'name = Second' in (result.chart_folder / 'song.ini').read_text()
    assert extra.read_text() == 'Keep this'


def test_overwrite_refuses_unrelated_folder(tmp_path):
    path = tmp_path / 'unrelated.sng'
    path.with_suffix('').mkdir()
    with pytest.raises(ValueError, match='song folder'):
        output_path(path, overwrite=True)


def test_publication_failure_restores_original_pair(tmp_path, monkeypatch):
    song = Song('First', tracks=[Track(1, 'Lead', [Note(0, 480, 60)])])
    path = tmp_path / 'song.sng'
    result = convert('virtual.mid', path, song=song, silent=True)
    original = path.read_bytes()
    original_chart = (result.chart_folder / 'notes.chart').read_bytes()
    rename = Path.rename
    def fail_new_package(self, target):
        if self.name == 'output.sng':
            raise OSError('Test publication failure')
        return rename(self, target)
    monkeypatch.setattr(Path, 'rename', fail_new_package)
    with pytest.raises(OSError, match='publication'):
        convert('virtual.mid', path, song=song, silent=True, overwrite=True, title='Second')
    assert path.read_bytes() == original
    assert (result.chart_folder / 'notes.chart').read_bytes() == original_chart


def test_cli_versions_by_default(tmp_path, monkeypatch):
    from chtabber.cli import main
    song = Song('Test', tracks=[Track(1, 'Lead', [Note(0, 480, 60)])])
    monkeypatch.setattr('chtabber.cli.load_song', lambda path: song)
    args = ['convert', 'virtual.mid', '-o', str(tmp_path / 'song.sng'), '--silent', '--no-metadata', '--no-lyrics']
    main(args)
    main(args)
    assert len(list(tmp_path.glob('*.sng'))) == 2


def test_game_folder_receives_only_package_and_versions_collisions(tmp_path):
    song = Song('Test', tracks=[Track(1, 'Lead', [Note(0, 480, 60)])])
    working = tmp_path / 'working' / 'song.sng'
    destination = tmp_path / 'Clone Hero Songs'
    first = export_song('virtual.mid', working, song=song, silent=True, auto_version=True, sng_directory=destination)
    assert first.package.parent == destination.resolve()
    assert first.chart_folder.parent == working.parent.resolve()
    assert list(destination.iterdir()) == [first.package]
    assert first.package.read_bytes() == (working.parent / first.package.name).read_bytes()
    second = export_song('virtual.mid', working, song=song, silent=True, auto_version=True, sng_directory=destination)
    assert first.package != second.package
    assert len(list(destination.glob('*.sng'))) == 2
    overwritten = export_song('virtual.mid', working.parent / first.package.name, song=song, silent=True,
                              overwrite=True, sng_directory=destination, title='New title')
    assert overwritten.package == first.package


def test_destination_collision_is_considered_even_without_local_export(tmp_path):
    directory = tmp_path / 'game'
    directory.mkdir()
    initial = output_path(tmp_path/'working'/'song.sng', auto_version=True)
    (directory / initial.name).write_bytes(b'Existing chart')
    result = output_path(tmp_path/'working'/'song.sng', auto_version=True, extra_directory=directory)
    assert result.stem.endswith(' - 2')
