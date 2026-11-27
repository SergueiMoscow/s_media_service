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
        ('TXT', FileGroup.DOC),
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
