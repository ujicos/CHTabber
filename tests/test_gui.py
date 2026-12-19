"""Exercise real Tk callbacks and the background import/export workflow."""
import time
import json
import os
import subprocess
import sys
import tkinter as tk
from unittest.mock import patch

import mido
import pytest

from chtabber.gui import App
from chtabber import __version__
from chtabber.model import Note, Song, Track
from chtabber.songsterr import SongsterrInfo, Video
from chtabber.metadata import MusicMetadata
from PIL import Image


@pytest.mark.parametrize('label,mode,chord',[('Moderate accents','moderate','2'),('Synth (extreme Expert)','synth','3')])
def test_audio_only_desktop_import_selects_original_audio_and_arrangement(tmp_path,monkeypatch,label,mode,chord):
    import wave
    from test_conversion import read_sng
    path=tmp_path/'fixture.wav'
    with wave.open(str(path),'wb') as stream:
        stream.setparams((1,2,8000,0,'NONE','not compressed'))
        stream.writeframes(b'\x01\x00'*16000)
    captured={}
    def load_audio(value,**options):
        captured.update(options)
        return Song('Synth','Fixture',[Track(1,'Inferred melody',[Note(0,480,60),Note(480,480,64)])],
                    end_tick=1920,source_info={'kind':'Audio','audio_arrangement':mode,'audio_tags':{'album':'Tagged album'}})
    monkeypatch.setattr('chtabber.gui.load_song',load_audio)
    try:
        root=tk.Tk()
    except tk.TclError:
        pytest.skip('Tk display unavailable')
    root.withdraw();app=App(root,preferences_path=tmp_path/'preferences.json')
    app.audio_import_mode.set(label);app.audio_bpm.set('142')
    app.auto_metadata.set(False);app.auto_lyrics.set(False);app.overwrite.set(True)
    def pump(predicate):
        deadline=time.monotonic()+10
        while not predicate() and time.monotonic()<deadline:
            root.update();time.sleep(.01)
        assert predicate()
    try:
        app.import_local(path)
        pump(lambda:app.song is not None)
        assert captured['audio_mode']==mode and captured['audio_bpm']==142
        assert app.audio.get()==str(path) and app.chart_profile.get()=='Electronic / synth'
        assert app.album.get()=='Tagged album' and app.chord.get()==chord
        app.output.set(str(tmp_path/'generated.sng'))
        assert app.auto_align.get()
        app.auto_align.set(False)
        from chtabber.workflow import export_song as real_export
        def export_with_capture(*args,**kwargs):
            captured['export_auto_align']=kwargs.get('auto_align')
            return real_export(*args,**kwargs)
        monkeypatch.setattr('chtabber.gui.export_song',export_with_capture)
        app.export();pump(lambda:(tmp_path/'generated.sng').is_file())
        assert captured['export_auto_align'] is False
        meta,files=read_sng(tmp_path/'generated.sng')
        assert files['song.ogg'].startswith(b'OggS')
        assert json.loads(files['chtabber-source.json'])['source']['kind']=='Audio'
    finally:
        app.executor.shutdown(wait=True);root.destroy()


def test_desktop_preselects_merge_when_rhythm_covers_empty_lead_sections(tmp_path):
    try:
        root=tk.Tk()
    except tk.TclError:
        pytest.skip('Tk display unavailable')
    root.withdraw();app=App(root,preferences_path=tmp_path/'preferences.json')
    try:
        lead=Track(1,'Lead Guitar',[Note(i*480,480,60+i%3) for i in range(8)])
        rhythm=Track(2,'Rhythm Guitar',[Note(3840+i*240,240,p) for i in range(48) for p in (40,47)])
        song=Song('Full guitars',tracks=[lead,rhythm],end_tick=15360,measure_ticks=list(range(0,15361,1920)))
        app.set_song(song)
        assert app.merge.get() and app.tracks.current()!=app.rhythm.current()
        app.merge.set(False)
        assert not app.merge.get()  # Selection stays under the user's control.
    finally:
        app.executor.shutdown(wait=True);root.destroy()
from test_video import clip


def test_preferences_survive_desktop_process_restart(tmp_path):
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip('Tk display is unavailable')
    root.withdraw()
    path = tmp_path / 'preferences.json'
    app = App(root, preferences_path=path)
    app.author.set('Restart Tester')
    app.sng_directory.set(str(tmp_path / 'Game Songs'))
    app.close()  # Closing immediately must flush before the debounce callback.
    script = '''import json,sys,tkinter as tk
from chtabber.gui import App
root=tk.Tk();root.withdraw()
app=App(root,preferences_path=sys.argv[1])
print(json.dumps({'author':app.author.get(),'sng_directory':app.sng_directory.get()}))
app.close()
'''
    result = subprocess.run([sys.executable, '-c', script, str(path)], capture_output=True, text=True,
                            encoding='utf-8', env={**os.environ, 'PYTHONIOENCODING': 'utf-8'},
                            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0), timeout=20, check=True)
    assert json.loads(result.stdout) == {'author': 'Restart Tester', 'sng_directory': str(tmp_path / 'Game Songs')}


def test_desktop_import_select_and_export(tmp_path, clip):
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("Tk display is unavailable")
    root.withdraw()
    app = App(root, preferences_path=tmp_path / 'preferences.json')
    assert not app.dense_beat_lines.get()
    assert not app.octave_doubles.get()
    app.auto_metadata.set(False)
    app.auto_lyrics.set(False)
    app.overwrite.set(True)

    def pump_until(predicate):
        deadline = time.monotonic() + 10
        while not predicate():
            root.update()
            if time.monotonic() > deadline:
                pytest.fail("Desktop workflow did not finish")
            time.sleep(0.01)

    try:
        source = tmp_path / "input.mid"
        midi = mido.MidiFile()
        midi.tracks.append(mido.MidiTrack([
            mido.MetaMessage("track_name", name="Guitar"),
            mido.Message("note_on", note=60, velocity=90),
            mido.Message("note_off", note=60, time=480),
        ]))
        midi.save(source)
        with patch("chtabber.gui.filedialog.askopenfilename", return_value=str(source)):
            app.browse_input()
        pump_until(lambda: app.song is not None)
        assert app.tracks.current() == 0
        assert app.title.get() == "input"
        app.silent.set(True)
        app.author.set("Desktop Tester")
        app.tab_author.set('Original Tabber')
        app.chart_profile.set('Electronic / synth')
        app.difficulty_rating.set("4")
        app.output.set(str(tmp_path / "gui-result.sng"))
        with patch('chtabber.gui.filedialog.askopenfilename',return_value=str(clip)):
            app.browse_music_video()
        assert app.bundle_video.get() and app.music_video_file.get()==str(clip)
        app.video_offset.set('100')
        destination = tmp_path / 'Game Songs'
        with patch('chtabber.gui.filedialog.askdirectory', return_value=str(destination)):
            app.browse_sng_directory()
        with patch("chtabber.gui.messagebox.showerror") as errors:
            app.export()
            pump_until(lambda: "Created " in app.status.get("1.0", "end"))
            errors.assert_not_called()
        assert (tmp_path / "gui-result.sng").is_file()
        assert (destination / 'gui-result.sng').is_file()
        assert list(destination.iterdir()) == [destination / 'gui-result.sng']
        assert app.output.get() == str(tmp_path / 'gui-result.sng')
        assert (tmp_path / "gui-result" / "notes.chart").is_file()
        assert f"charter = Desktop Tester | Tab revision: Original Tabber (CHTabber v{__version__})" in (tmp_path / "gui-result" / "song.ini").read_text()
        assert "diff_guitar = 4" in (tmp_path / "gui-result" / "song.ini").read_text()
        assert (tmp_path/'gui-result'/'video.webm').is_file()
        assert 'video_start_time = -2900' in (tmp_path/'gui-result'/'song.ini').read_text()
        chart = (tmp_path / "gui-result" / "notes.chart").read_text()
        assert all(f"[{name}Single]" in chart for name in ("Easy", "Medium", "Hard", "Expert"))
        assert 'Chart profile: electronic.' in app.status.get('1.0', 'end')
        assert str(app.button["state"]) == "normal"
    finally:
        app.executor.shutdown(wait=True)
        root.destroy()


def test_songsterr_gui_import_merge_and_mp3_export(tmp_path):
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("Tk display is unavailable")
    root.withdraw()
    app = App(root, preferences_path=tmp_path / 'preferences.json')
    app.dense_beat_lines.set(False)  # Existing transport assertions use original ticks.
    app.auto_metadata.set(False)
    app.auto_lyrics.set(False)
    app.overwrite.set(True)
    song = Song("Linked Song", "Linked Artist", tracks=[
        Track(1, "Lead Guitar", [Note(0, 480, 72), Note(1920, 480, 76)]),
        Track(2, "Rhythm Guitar", [Note(0, 480, 48), Note(960, 480, 52), Note(2880, 480, 55)])],
        measure_ticks=[0, 1920, 3840], end_tick=3840)
    info = SongsterrInfo(42, 100, song.title, song.artist, {}, [Video("abcdefghijk", "Linked recording", [1, 3, 5])])
    song.vocal_tracks = [Track(8, 'Lead Vocals', [Note(3000, 240, 65)])]
    backing = tmp_path / "downloaded.mp3"
    backing.write_bytes(b"mocked audio transport")

    def pump_until(predicate):
        deadline = time.monotonic() + 10
        while not predicate():
            root.update()
            if time.monotonic() > deadline:
                pytest.fail("Songsterr desktop workflow did not finish")
            time.sleep(0.01)

    try:
        with patch("chtabber.gui.fetch_info", return_value=info), patch("chtabber.gui.fetch_tab", return_value=song):
            app.link.set("https://songsterr.com/a/wsa/test-tab-s42")
            app.import_link()
            pump_until(lambda: app.song is not None)
        assert app.title.get() == "Linked Song" and app.artist.get() == "Linked Artist"
        assert app.tracks.current() == 0 and app.rhythm.current() == 1
        assert app.youtube.get() == "https://www.youtube.com/watch?v=abcdefghijk"
        assert app.hopo_mode.get() == "Guitar-aware" and app.auto_sections.get()
        assert app.merge_mode.get() == "Follow musical part" and app.lead_in.get() == "3"
        assert app.vocal_choices.current() == 0
        app.chart_vocals.set(True)
        app.lead_in.set("0")  # This transport fixture is not real encoded audio.
        lyrics = tmp_path / "words.lrc"
        lyrics.write_text("[00:01.00]Bright blue lights\n[00:02.00]", encoding="utf-8")
        with patch("chtabber.gui.filedialog.askopenfilename", return_value=str(lyrics)):
            app.browse_lyrics()
        app.lyric_offset.set("250")
        cover = tmp_path / "cover.jpg"
        Image.new("RGB", (32, 32), "blue").save(cover)
        details = MusicMetadata(song.title, song.artist, "Linked Album", "2026", "Rock", source="Test catalog")
        with patch("chtabber.gui.search_metadata", return_value=[details]), \
             patch("chtabber.gui.complete_metadata", return_value=details), \
             patch("chtabber.gui.retrieve_art", return_value=cover):
            app.find_metadata()
            pump_until(lambda: app.cover_art.get() == str(cover))
        assert app.album.get() == "Linked Album" and app.year.get() == "2026"
        app.merge.set(True)
        app.technique_ranges.set("1-1.25=tap")
        app.output.set(str(tmp_path / "linked.sng"))
        with patch("chtabber.workflow.download_mp3", return_value=backing), patch("chtabber.gui.messagebox.showerror") as errors:
            app.export()
            pump_until(lambda: "Created " in app.status.get("1.0", "end"))
            errors.assert_not_called()
        chart = (tmp_path / "linked" / "notes.chart").read_text()
        assert "960 = N" in chart  # First lead attack after synced pre-roll.
        assert "1920 = N" in chart  # Rhythm fills the lead's silent gap.
        assert "960 = N 6 0" in chart  # The program's technique override is wired through.
        assert '1200 = E "lyric Bright blue lights"' in chart
        assert "lyrics = True" in (tmp_path / "linked" / "song.ini").read_text()
        assert "Merge lead + rhythm" in app.status.get("1.0", "end")
        assert 'Chart vocals to guitar:' in app.status.get('1.0', 'end')
        assert (tmp_path / "linked" / "song.mp3").read_bytes() == backing.read_bytes()
        assert (tmp_path / "linked" / "album.jpg").is_file()
        assert "album = Linked Album" in (tmp_path / "linked" / "song.ini").read_text()
        app.title.set("Different song")
        assert app.album.get() == "" and app.cover_art.get() == ""
    finally:
        app.executor.shutdown(wait=True)
        root.destroy()



def test_vocal_import_warnings_and_reload_are_visible_in_arrangement(tmp_path,monkeypatch):
    root=tk.Tk();root.withdraw();app=App(root,preferences_path=tmp_path/'prefs.json')
    info=SongsterrInfo(42,99,'Vocal test','Artist',{},[])
    failed=Song('Vocal test',tracks=[Track(1,'Guitar',[Note(0,480,60)])],end_tick=1920,
                warnings=['Vocal part could not be imported: temporary transport failure'])
    ready=Song('Vocal test',tracks=failed.tracks,end_tick=1920,
               vocal_tracks=[Track(5,'Vocals',[Note(480,240,64)],role='vocal')])
    monkeypatch.setattr('chtabber.gui.fetch_info',lambda link:info)
    songs=iter([failed,ready]);monkeypatch.setattr('chtabber.gui.fetch_tab',lambda *args:next(songs))
    def pump(predicate):
        deadline=time.monotonic()+10
        while not predicate() and time.monotonic()<deadline:root.update();time.sleep(.01)
        assert predicate()
    try:
        app.link.set('https://www.songsterr.com/a/wsa/song-tab-s42/r99')
        app.import_link();pump(lambda:app.song is failed)
        assert not app.vocal_choices['values']
        assert 'temporary transport failure' in app.status.get('1.0','end')
        assert 'No pitched vocal' in app.vocal_status.get()
        app.reload_songsterr();pump(lambda:app.song is ready)
        assert app.vocal_choices.current()==0 and 'Vocals' in app.vocal_choices.get()
        assert '1 note' in app.vocal_choices.get() and '1 note loaded' in app.vocal_status.get()
    finally:
        app.executor.shutdown(wait=True);root.destroy()


def test_vocal_only_desktop_selects_vocal_charting(tmp_path):
    root=tk.Tk();root.withdraw();app=App(root,preferences_path=tmp_path/'prefs.json')
    try:
        song=Song('Vocals',vocal_tracks=[Track(5,'Voice',[Note(0,480,64)],role='vocal')],end_tick=1920)
        app.set_song(song)
        assert app.chart_vocals.get() and app.vocal_choices.current()==0
        assert app.playable[0].id==5
    finally:
        app.executor.shutdown(wait=True);root.destroy()



def test_vocals_are_selectable_in_main_and_rhythm_part_lists(tmp_path):
    root=tk.Tk();root.withdraw();app=App(root,preferences_path=tmp_path/'prefs.json')
    try:
        song=Song('All parts',tracks=[Track(1,'Lead Guitar',[Note(0,240,60)]),Track(2,'Rhythm Guitar',[Note(0,240,48)])],
                  vocal_tracks=[Track(5,'Vocals',[Note(480,240,64)]),Track(6,'Backing Voice',[Note(960,240,67)])],end_tick=1920)
        app.set_song(song)
        assert [t.id for t in app.playable]==[1,2,5,6]
        assert app.tracks['values']==app.rhythm['values']
        assert 'Vocals [vocal melody]' in app.rhythm['values'][2]
        app.rhythm.current(2);assert app.playable[app.rhythm.current()].id==5
        app.tracks.current(3);app.tracks.event_generate('<<ComboboxSelected>>');root.update()
        assert app.vocal_choices.current()==1
        app.tracks.current(2);app.tracks.event_generate('<<ComboboxSelected>>');root.update()
        assert app.playable[app.tracks.current()].role=='vocal' and app.vocal_choices.current()==0
        assert song.vocal_tracks[0].role=='instrument'
        app.source=tmp_path/'fixture.gp';app.silent.set(True);app.overwrite.set(True)
        app.auto_metadata.set(False);app.auto_lyrics.set(False)
        def pump(predicate):
            deadline=time.monotonic()+10
            while not predicate() and time.monotonic()<deadline:root.update();time.sleep(.01)
            assert predicate()
        app.output.set(str(tmp_path/'main-voice.sng'));app.export()
        pump(lambda:'Created ' in app.status.get('1.0','end'))
        assert '3360 = N' in (tmp_path/'main-voice'/'notes.chart').read_text()
        app.tracks.current(0);app.rhythm.current(2);app.merge.set(True);app.merge_mode.set('Layer both parts')
        app.output.set(str(tmp_path/'second-voice.sng'));app.export()
        pump(lambda:'second-voice.sng' in app.status.get('1.0','end') and 'Created ' in app.status.get('1.0','end'))
        assert '3360 = N' in (tmp_path/'second-voice'/'notes.chart').read_text()
    finally:
        app.executor.shutdown(wait=True);root.destroy()
