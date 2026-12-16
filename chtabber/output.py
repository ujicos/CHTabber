"""Versioned export names and staged replacement of an existing export pair."""
from pathlib import Path
import re
import shutil
import os
import tempfile

from . import __version__


def output_path(output, *, auto_version=False, overwrite=False, extra_directory=None):
    output = Path(output)
    if output.suffix.lower() != '.sng':
        raise ValueError('Output filename must end with .sng.')
    if overwrite:
        if output.is_symlink() or output.with_suffix('').is_symlink():
            raise ValueError('Cannot overwrite a linked output file or folder.')
        if output.exists() and not output.is_file():
            raise ValueError('The output package path is not a file.')
        folder = output.with_suffix('')
        if folder.exists() and (not folder.is_dir() or not (folder / 'notes.chart').is_file() or not (folder / 'song.ini').is_file()):
            raise ValueError('Overwrite requires an existing CHTabber song folder with notes.chart and song.ini.')
        return output
    if auto_version:
        stem = re.sub(r' \(CHTabber v[^()]+\)(?: - \d+)?$', '', output.stem)
        base = f'{stem} (CHTabber v{__version__})'
        for number in range(1, 100000):
            candidate = output.with_name(base + (f' - {number}' if number > 1 else '') + '.sng')
            extra = Path(extra_directory) / candidate.name if extra_directory else None
            if not candidate.exists() and not candidate.with_suffix('').exists() and (extra is None or not extra.exists()):
                return candidate
        raise ValueError('Too many exports with this name.')
    if output.exists() or output.with_suffix('').exists():
        raise ValueError(f'Output already exists. Choose a new name: {output}')
    return output


def deliver_package(package, directory, *, overwrite=False):
    """Publish only the SNG into a game song directory; keep editable files local."""
    package, directory = Path(package), Path(directory).expanduser()
    target = directory / package.name
    if package.resolve() == target.resolve():
        return package.resolve()
    if target.is_symlink() or (target.exists() and not target.is_file()):
        raise ValueError('The export destination must be a regular .sng file.')
    directory.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.chtabber-delivery-', dir=directory) as staging:
        staged = Path(staging) / 'package.sng'
        shutil.copyfile(package, staged)
        if overwrite:
            os.replace(staged, target)
        else:
            try:
                target.hardlink_to(staged)
            except FileExistsError:
                raise ValueError(f'Export destination already exists: {target}') from None
            except OSError:
                created = False
                try:
                    with target.open('xb') as output, staged.open('rb') as source:
                        created = True
                        shutil.copyfileobj(source, output)
                except BaseException:
                    if created:
                        target.unlink(missing_ok=True)
                    raise
    return target.resolve()


def publish_overwrite(package, payload, output, staging):
    """Keep originals until the complete replacements are ready; roll back on failure."""
    output_path(output, overwrite=True)
    folder = output.with_suffix('')
    backup_package = staging / 'previous.sng'
    backup_folder = staging / 'previous-song'
    had_package = had_folder = new_folder = new_package = False
    if folder.exists():
        for item in folder.iterdir():
            if item.name not in {'notes.chart', 'song.ini', 'album.jpg', 'song.ogg', 'song.opus', 'song.mp3', 'song.wav', 'video.webm', 'chtabber-source.json'}:
                target = payload / item.name
                if not target.exists():
                    if item.is_dir():
                        shutil.copytree(item, target)
                    else:
                        shutil.copy2(item, target)
    try:
        if output.exists():
            output.rename(backup_package)
            had_package = True
        if folder.exists():
            folder.rename(backup_folder)
            had_folder = True
        payload.rename(folder)
        new_folder = True
        package.rename(output)
        new_package = True
    except BaseException:
        if new_package:
            output.rename(package)
        if new_folder:
            folder.rename(payload)
        if had_folder:
            backup_folder.rename(folder)
        if had_package:
            backup_package.rename(output)
        raise
