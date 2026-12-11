import os
import uuid
from unittest import mock

import pytest

from common.settings import settings
from schemas.storage import MediaFilter
from services.storage_content import get_storages_summary_service
from services.storage_manager import FolderManager, OrderFolder


@pytest.mark.usefixtures('apply_migrations')
async def test_folder_count_and_size(created_temp_storage_folder):
    folder = FolderManager(created_temp_storage_folder.root_dir, order_by=OrderFolder.SIZE)
    content = await folder.get_folder_content(order_by=OrderFolder.SIZE)
    assert content.folders_count.total == created_temp_storage_folder.folders_count
    assert content.files_count.total == created_temp_storage_folder.files_count
    assert content.size == created_temp_storage_folder.size


@pytest.fixture
def media_folder(tmp_path):
    for name in ('photo.jpg', 'clip.mov', 'video.mp4', 'report.ppt', 'thumbs.db', 'check.crc'):
        (tmp_path / name).write_bytes(b'x')
    (tmp_path / 'nested').mkdir()
    (tmp_path / 'nested' / 'deep.png').write_bytes(b'x')
    (tmp_path / 'nested' / 'notes.txt').write_bytes(b'x')
    return tmp_path


@pytest.mark.usefixtures('apply_migrations')
async def test_folder_content_hides_non_media(media_folder):
    folder = FolderManager(str(media_folder))
    with mock.patch('services.storage_manager.probe_duration_sync', return_value=5.4):
        content = await folder.get_folder_content()
    assert {file.name for file in content.files} == {'photo.jpg', 'clip.mov', 'video.mp4'}
    assert content.files_count.direct == 3
    assert content.files_count.total == 4  # + nested/deep.png
    assert content.size == 4  # размер только медиафайлов
    # Длительность — только у видео.
    durations = {file.name: file.duration for file in content.files}
    assert durations == {'photo.jpg': None, 'clip.mov': 5.4, 'video.mp4': 5.4}


@pytest.mark.usefixtures('apply_migrations')
@pytest.mark.parametrize(
    'media, expected',
    [
        (MediaFilter.PHOTO, {'photo.jpg'}),
        (MediaFilter.VIDEO, {'clip.mov', 'video.mp4'}),
    ],
)
async def test_folder_content_media_filter(media_folder, media, expected):
    folder = FolderManager(str(media_folder), media=media)
    content = await folder.get_folder_content()
    assert {file.name for file in content.files} == expected
    assert content.files_count.direct == len(expected)


@pytest.mark.usefixtures('apply_migrations')
async def test_folder_content_custom_extensions(media_folder, monkeypatch):
    monkeypatch.setattr(settings, 'MEDIA_EXTENSIONS', 'jpg, ppt')
    folder = FolderManager(str(media_folder))
    content = await folder.get_folder_content()
    assert {file.name for file in content.files} == {'photo.jpg', 'report.ppt'}


async def test_get_storages_summary(storage):
    with mock.patch('services.storage_content.get_list_storages') as storages:
        user_id = uuid.uuid4()
        storage.user_id = user_id
        storage.path = os.path.join(os.path.expanduser('~'), 'Downloads')
        storages.return_value = [storage]
        result = await get_storages_summary_service(user_id=user_id)
        assert result is not None
        assert result[0].name == '/'
        assert result[0].size >= 0
        assert result[0].files_count.total >= 0
        assert isinstance(result[0].folders, list)
        assert isinstance(result[0].files, list)
