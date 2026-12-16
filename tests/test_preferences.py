import json
from unittest.mock import patch

import pytest

from chtabber.preferences import Preferences


def test_preferences_roundtrip_and_clear(tmp_path):
    path = tmp_path / 'settings' / 'preferences.json'
    Preferences(path).save(author='Vämp / Charts', sng_directory='D:\\Clone Hero\\Songs')
    assert Preferences(path).load() == {'author': 'Vämp / Charts', 'sng_directory': 'D:\\Clone Hero\\Songs'}
    Preferences(path).save(author='', sng_directory='')
    assert Preferences(path).load() == {'author': '', 'sng_directory': ''}


@pytest.mark.parametrize('content', ['broken json', '[]', 'null', '{"author": 123, "sng_directory": false}', 'x' * 70000])
def test_invalid_preferences_fall_back_to_blank_fields(tmp_path, content):
    path = tmp_path / 'preferences.json'
    path.write_text(content, encoding='utf-8')
    assert Preferences(path).load() == {}


def test_failed_atomic_save_preserves_previous_preferences(tmp_path):
    path = tmp_path / 'preferences.json'
    settings = Preferences(path)
    settings.save(author='Original', sng_directory='D:\\Charts')
    original = path.read_bytes()
    with patch('chtabber.preferences.os.replace', side_effect=OSError('Test write failure')):
        with pytest.raises(OSError, match='write failure'):
            settings.save(author='New', sng_directory='E:\\Charts')
    assert path.read_bytes() == original
    assert not list(tmp_path.glob('*.tmp'))
