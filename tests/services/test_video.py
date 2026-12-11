import subprocess
from unittest import mock

import pytest

from services import video


def test_probe_duration_sync_parses_seconds():
    completed = subprocess.CompletedProcess(
        args=[], returncode=0, stdout=b'{"format": {"duration": "5.410000"}}'
    )
    with mock.patch.object(video, '_run', return_value=completed):
        assert video.probe_duration_sync('clip.mov') == 5.41


def test_probe_duration_sync_failure_returns_none():
    completed = subprocess.CompletedProcess(args=[], returncode=1, stdout=b'')
    with mock.patch.object(video, '_run', return_value=completed):
        assert video.probe_duration_sync('clip.mov') is None
    with mock.patch.object(video, '_run', side_effect=FileNotFoundError):
        assert video.probe_duration_sync('clip.mov') is None


@pytest.mark.parametrize(
    'extension, codecs, expected',
    [
        ('mp4', ('h264', 'aac'), True),
        ('mov', ('h264', 'aac'), True),
        ('mp4', ('h264', ''), True),  # без аудиодорожки
        ('webm', ('vp9', 'opus'), True),
        ('mp4', ('mpeg4', 'mp3'), False),  # старый кодек MPEG-4 Part 2
        ('avi', ('h264', 'aac'), False),  # контейнер не играется нативно
        ('mkv', ('h264', 'aac'), False),
        ('mov', ('mpeg4', 'mp3'), False),
        ('mp4', None, True),  # ffprobe недоступен — ориентируемся на контейнер
        ('avi', None, False),
    ],
)
def test_is_browser_playable(tmp_path, extension, codecs, expected):
    path = tmp_path / f'clip.{extension}'
    path.write_bytes(b'video')
    with mock.patch.object(video, 'probe_codecs', return_value=codecs):
        assert video.is_browser_playable(str(path)) is expected


@pytest.mark.asyncio
async def test_ensure_playable_returns_original(tmp_path):
    path = tmp_path / 'clip.mp4'
    path.write_bytes(b'video')
    with mock.patch.object(video, 'probe_codecs', return_value=('h264', 'aac')):
        assert await video.ensure_playable(str(path)) == str(path)


@pytest.mark.asyncio
async def test_ensure_playable_transcodes_and_caches(tmp_path, monkeypatch):
    monkeypatch.setattr(video.settings, 'CACHE_DIR', str(tmp_path / 'cache'))
    src = tmp_path / 'old.avi'
    src.write_bytes(b'video')

    def fake_transcode(source, dst):
        with open(dst, 'wb') as out:
            out.write(b'mp4')

    with mock.patch.object(video, 'probe_codecs', return_value=('mpeg4', 'mp3')), \
            mock.patch.object(video, '_transcode_sync', side_effect=fake_transcode) as transcode:
        result = await video.ensure_playable(str(src))
        assert result.endswith('.transcoded.mp4')
        assert transcode.call_count == 1

        # Повторный запрос — из кэша, без транскодировки.
        again = await video.ensure_playable(str(src))
        assert again == result
        assert transcode.call_count == 1


@pytest.mark.asyncio
async def test_ensure_playable_retranscodes_changed_file(tmp_path, monkeypatch):
    import os

    monkeypatch.setattr(video.settings, 'CACHE_DIR', str(tmp_path / 'cache'))
    src = tmp_path / 'old.avi'
    src.write_bytes(b'video')

    def fake_transcode(source, dst):
        with open(dst, 'wb') as out:
            out.write(b'mp4')

    with mock.patch.object(video, 'probe_codecs', return_value=('mpeg4', 'mp3')), \
            mock.patch.object(video, '_transcode_sync', side_effect=fake_transcode) as transcode:
        await video.ensure_playable(str(src))
        # Файл изменился после транскодировки — кэш устарел.
        os.utime(src, (os.path.getmtime(src) + 10, os.path.getmtime(src) + 10))
        await video.ensure_playable(str(src))
        assert transcode.call_count == 2
