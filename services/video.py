"""Подготовка видео к воспроизведению в браузере.

Браузеры нативно играют ограниченный набор кодеков (H.264/AAC в MP4/MOV,
VP8/VP9/AV1 в WebM). Остальные форматы (avi, mkv, mov со старыми кодеками)
при первом запросе транскодируются в MP4 (H.264/AAC) через ffmpeg и
кэшируются; повторные запросы отдают кэш с поддержкой Range.
"""
import asyncio
import json
import logging
import os
import subprocess

from common.settings import settings

logger = logging.getLogger(__name__)

# Пары (видеокодек, аудиокодек), воспроизводимые браузерами.
_PLAYABLE_CODECS = {
    ('h264', 'aac'),
    ('h264', 'mp3'),
    ('vp8', 'vorbis'),
    ('vp8', 'opus'),
    ('vp9', 'vorbis'),
    ('vp9', 'opus'),
    ('av1', 'opus'),
    ('av1', 'aac'),
}
_H264_CONTAINERS = {'mp4', 'm4v', 'mov'}
_VP_CONTAINERS = {'webm'}
_PLAYABLE_CONTAINERS = _H264_CONTAINERS | _VP_CONTAINERS

PROBE_TIMEOUT = 30
TRANSCODE_TIMEOUT = 3600

# Одна транскодировка на файл в рамках процесса (uvicorn — один воркер).
_transcode_locks: dict[str, asyncio.Lock] = {}


def _run(cmd: list[str], timeout: int) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, timeout=timeout, check=False)


def probe_codecs(path: str) -> tuple[str, str] | None:
    """(видеокодек, аудиокодек) через ffprobe; None если определить не удалось."""
    try:
        result = _run(
            ['ffprobe', '-v', 'error', '-show_streams', '-of', 'json', path],
            PROBE_TIMEOUT,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0:
        return None
    try:
        streams = json.loads(result.stdout).get('streams', [])
    except ValueError:
        return None
    video = next(
        (s.get('codec_name', '') for s in streams if s.get('codec_type') == 'video'), ''
    )
    audio = next(
        (s.get('codec_name', '') for s in streams if s.get('codec_type') == 'audio'), ''
    )
    return video, audio


def probe_duration_sync(path: str) -> float | None:
    """Длительность видео в секундах через ffprobe; None если определить не удалось."""
    try:
        result = _run(
            ['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'json', path],
            PROBE_TIMEOUT,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0:
        return None
    try:
        value = json.loads(result.stdout).get('format', {}).get('duration')
        return float(value) if value is not None else None
    except (ValueError, TypeError):
        return None


def is_browser_playable(path: str) -> bool:
    extension = os.path.splitext(path)[1].lstrip('.').lower()
    if extension not in _PLAYABLE_CONTAINERS:
        return False
    codecs = probe_codecs(path)
    if codecs is None:
        # ffprobe недоступен или не смог прочитать — ориентируемся на контейнер.
        return extension in {'mp4', 'm4v', 'webm'}
    video, audio = codecs
    if (video, audio or 'aac') not in _PLAYABLE_CODECS:
        return False
    if video == 'h264':
        return extension in _H264_CONTAINERS
    return extension in _VP_CONTAINERS


def transcoded_path(path: str) -> str:
    """Путь кэша транскодированного MP4 (рядом с кэшем превью, вне хранилища)."""
    cache_dir = os.path.join(settings.CACHE_DIR, os.path.dirname(path)[1:])
    os.makedirs(cache_dir, mode=0o777, exist_ok=True)
    stem = os.path.splitext(os.path.basename(path))[0]
    return os.path.join(cache_dir, f'{stem}.transcoded.mp4')


def _cache_fresh(dst: str, src: str) -> bool:
    return os.path.exists(dst) and os.path.getmtime(dst) >= os.path.getmtime(src)


def _transcode_sync(src: str, dst: str) -> None:
    tmp = f'{dst}.part'
    result = _run(
        [
            'ffmpeg', '-y', '-i', src,
            '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '23', '-pix_fmt', 'yuv420p',
            '-c:a', 'aac', '-b:a', '128k',
            '-movflags', '+faststart',
            # Расширение .part не определяет формат — задаём явно.
            '-f', 'mp4',
            tmp,
        ],
        TRANSCODE_TIMEOUT,
    )
    if result.returncode != 0:
        if os.path.exists(tmp):
            os.remove(tmp)
        stderr = result.stderr.decode(errors='replace')[-500:]
        raise ValueError(f'Could not transcode video file {src}: {stderr}')
    os.replace(tmp, dst)


async def ensure_playable(path: str) -> str:
    """Путь к воспроизводимому в браузере файлу: оригинал или кэш транскодировки."""
    if is_browser_playable(path):
        return path
    dst = transcoded_path(path)
    if _cache_fresh(dst, path):
        return dst
    lock = _transcode_locks.setdefault(path, asyncio.Lock())
    async with lock:
        if _cache_fresh(dst, path):
            return dst
        logger.info('Transcoding video %s', path)
        await asyncio.to_thread(_transcode_sync, path, dst)
    return dst


def extract_poster_sync(src: str, dst: str) -> None:
    """Первый кадр видео в JPEG (превью карточки)."""
    result = _run(
        ['ffmpeg', '-y', '-i', src, '-frames:v', '1', '-q:v', '2', dst],
        PROBE_TIMEOUT,
    )
    if result.returncode != 0 or not os.path.exists(dst):
        raise ValueError(f'Could not read frame from video file {src}')


def video_content_type(extension: str) -> str:
    return {
        'webm': 'video/webm',
        'ogv': 'video/ogg',
        'mov': 'video/quicktime',
    }.get(extension, 'video/mp4')
