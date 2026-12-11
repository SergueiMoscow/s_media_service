from io import BytesIO

import pytest
from PIL import Image

from schemas.storage import FileGroup
from services.CacheManager import CacheManager
from services.storage_file import ResponseFile


@pytest.mark.parametrize(
    'ext, expected',
    [
        ('JPG', FileGroup.IMAGE),
        ('jpg', FileGroup.IMAGE),
        ('Jpg', FileGroup.IMAGE),
        ('PNG', FileGroup.IMAGE),
        ('MP4', FileGroup.VIDEO),
        ('Mp4', FileGroup.VIDEO),
        ('MOV', FileGroup.VIDEO),
        ('avi', FileGroup.VIDEO),
        ('mkv', FileGroup.VIDEO),
        ('webm', FileGroup.VIDEO),
        ('TXT', FileGroup.DOC),
        ('ppt', None),
        ('db', None),
        ('crc', None),
    ],
)
def test_file_group_case_insensitive(ext, expected):
    assert FileGroup.get_group(ext) == expected


def test_response_file_uppercase_extension(tmp_path):
    img_path = tmp_path / 'IMG.JPG'
    Image.new('RGB', (10, 10), color='red').save(img_path, format='JPEG')

    rf = ResponseFile(
        filename=str(img_path), cache_manager=CacheManager(str(img_path)), width=50
    )
    assert rf.group == FileGroup.IMAGE
    assert rf.extension == 'jpg'
    assert rf.get_media_type() == 'jpeg'


@pytest.mark.asyncio
async def test_response_file_uppercase_extension_preview(tmp_path):
    img_path = tmp_path / 'IMG.JPG'
    Image.new('RGB', (10, 10), color='red').save(img_path, format='JPEG')

    rf = ResponseFile(
        filename=str(img_path), cache_manager=CacheManager(str(img_path)), width=50
    )
    response = await rf.get_preview()
    assert response.media_type == 'image/jpeg'


@pytest.mark.asyncio
@pytest.mark.parametrize(
    'rotation, expected_size', [(90, (10, 20)), (180, (20, 10)), (270, (10, 20))]
)
async def test_rotation_preview(tmp_path, rotation, expected_size):
    img_path = tmp_path / f'photo_{rotation}.jpg'
    Image.new('RGB', (20, 10), color='red').save(img_path, format='JPEG')

    rf = ResponseFile(
        filename=str(img_path),
        cache_manager=CacheManager(str(img_path)),
        width=50,
        rotation=rotation,
    )
    response = await rf.get_preview()
    body = b''.join([chunk async for chunk in response.body_iterator])
    with Image.open(BytesIO(body)) as result:
        assert result.size == expected_size


@pytest.mark.asyncio
async def test_rotation_original(tmp_path):
    img_path = tmp_path / 'photo_orig.jpg'
    Image.new('RGB', (20, 10), color='red').save(img_path, format='JPEG')

    rf = ResponseFile(
        filename=str(img_path), cache_manager=CacheManager(str(img_path)), rotation=90
    )
    response = await rf.get_original()
    body = b''.join([chunk async for chunk in response.body_iterator])
    with Image.open(BytesIO(body)) as result:
        assert result.size == (10, 20)
