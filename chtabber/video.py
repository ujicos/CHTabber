"""Optional song background video retrieval and portable VP8 WebM export."""
from pathlib import Path
import subprocess
import tempfile

from .audio import _options, ffmpeg_executable, youtube_id

MAX_VIDEO_BYTES = 512 * 1024 * 1024


def validate_video_offset(value):
    if type(value) is not int or abs(value) > 3_600_000:
        raise ValueError('Video offset must be whole milliseconds between -3600000 and 3600000.')


def download_video(url, cache, progress=None):
    from yt_dlp import YoutubeDL
    video_id = youtube_id(url)
    cache = Path(cache)
    cache.mkdir(parents=True,exist_ok=True)
    cached = sorted(p for p in cache.glob(f'{video_id}-720p.source.*') if p.suffix in {'.mp4','.webm','.mkv','.mov'} and p.stat().st_size > 0)
    if cached:
        if progress:
            progress('Using the previously retrieved music video…')
        return cached[0]
    def hook(data):
        if progress and data.get('status') == 'downloading':
            total = data.get('total_bytes') or data.get('total_bytes_estimate')
            percent = f" {100*data.get('downloaded_bytes',0)/total:.0f}%" if total else ''
            progress('Retrieving optional music video…'+percent)
    def match_filter(info, *, incomplete=False):
        if info.get('is_live'):
            return 'Live music videos are not supported.'
        if (info.get('duration') or 0) > 4*3600:
            return 'Music videos longer than four hours are not supported.'
        return None
    try:
        with tempfile.TemporaryDirectory(prefix='video-',dir=cache) as temporary:
            directory=Path(temporary)
            options={**_options(),'format':'bestvideo[height<=720]/best[height<=720]',
                     'outtmpl':str(directory/'source.%(ext)s'),'progress_hooks':[hook],
                     'match_filter':match_filter,'max_filesize':MAX_VIDEO_BYTES}
            if progress:
                progress('Retrieving optional music video (up to 720p)…')
            with YoutubeDL(options) as downloader:
                downloader.extract_info(f'https://www.youtube.com/watch?v={video_id}',download=True)
            sources=[p for p in directory.glob('source.*') if p.suffix in {'.mp4','.webm','.mkv','.mov'}]
            if len(sources)!=1 or not 0 < sources[0].stat().st_size <= MAX_VIDEO_BYTES:
                raise ValueError('The music video was unavailable or exceeded the 512 MB limit.')
            target=cache/f'{video_id}-720p.source{sources[0].suffix}'
            sources[0].replace(target)
            return target
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError(f'Music video retrieval failed: {exc}. Choose another video or a local video file.') from exc


def prepare_video(source, destination):
    """Encode once, drop its audio, and preserve its video-frame timeline."""
    try:
        result=subprocess.run([ffmpeg_executable(),'-hide_banner','-loglevel','error','-nostdin','-y',
             '-i',str(source),'-map','0:v:0','-an','-sn','-dn',
             '-vf',"scale=w='min(1280,iw)':h='min(720,ih)':force_original_aspect_ratio=decrease:force_divisible_by=2,setsar=1",
             '-r','30','-c:v','libvpx','-b:v','1800k','-crf','12','-deadline','good','-cpu-used','4',
             '-pix_fmt','yuv420p','-threads','2','-fs',str(MAX_VIDEO_BYTES),str(destination)],
             capture_output=True,timeout=1800,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    except (OSError,subprocess.TimeoutExpired) as exc:
        raise ValueError(f'Could not prepare music video: {exc}') from exc
    if result.returncode or not Path(destination).is_file() or not 0 < Path(destination).stat().st_size < MAX_VIDEO_BYTES:
        raise ValueError('Could not prepare VP8 music video, or it exceeded the 512 MB limit: '+result.stderr.decode(errors='replace')[:300])
