"""Small per-user desktop preferences, independent of charts and recordings."""
import json
import os
from pathlib import Path
import tempfile


def default_preferences_path():
    base = Path(os.environ.get('LOCALAPPDATA') or os.environ.get('APPDATA') or Path.home() / '.config')
    return base / 'CHTabber' / 'preferences.json'


class Preferences:
    def __init__(self, path=None):
        self.path = Path(path) if path is not None else default_preferences_path()

    def load(self):
        try:
            if self.path.stat().st_size > 65536:
                return {}
            data = json.loads(self.path.read_text(encoding='utf-8'))
            if not isinstance(data, dict):
                return {}
            return {key: data[key] for key in ('author', 'sng_directory') if isinstance(data.get(key), str)}
        except (OSError, ValueError, UnicodeError):
            return {}

    def save(self, *, author, sng_directory):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # Atomic replacement keeps the previous preferences on interrupted writes.
        name = None
        try:
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=self.path.parent,
                                             prefix='.preferences-', suffix='.tmp', delete=False) as stream:
                name = stream.name
                json.dump({'author': author, 'sng_directory': sng_directory}, stream, ensure_ascii=False, indent=2)
                stream.write('\n')
            os.replace(name, self.path)
        finally:
            if name is not None:
                Path(name).unlink(missing_ok=True)
