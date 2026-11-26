import os

import pytest

from common.exceptions import BadRequest
from common.paths import safe_storage_path


@pytest.mark.parametrize(
    'folder,filename',
    [
        ('2024/06', 'IMG_0001.jpg'),
        ('/2024', 'IMG_0001.jpg'),
        ('', 'photo..jpg'),
        ('', 'a.jpg'),
        ('a/b', 'c.jpg'),
    ],
)
def test_safe_storage_path_matches_os_join(folder, filename):
    root = '/root/storage'
    assert safe_storage_path(root, folder, filename) == os.path.join(
        root, folder.lstrip('/'), filename
    )


@pytest.mark.parametrize(
    'folder',
    ['2024/06', '/2024', '', 'a/b'],
)
def test_safe_storage_path_folder_only_matches_os_join(folder):
    root = '/root/storage'
    assert safe_storage_path(root, folder) == os.path.join(root, folder.lstrip('/'))


@pytest.mark.parametrize(
    'folder,filename',
    [
        ('../x', 'a.jpg'),
        ('a/../../x', 'a.jpg'),
        ('..', 'a.jpg'),
        ('a/..', 'a.jpg'),
        ('', '/app/.env'),
        ('', 'app/.env'),
        ('', '..'),
        ('', '.'),
        ('', ''),
        ('', '\x00'),
        ('a/\x00', 'a.jpg'),
    ],
)
def test_safe_storage_path_rejects(folder, filename):
    with pytest.raises(BadRequest) as exc:
        safe_storage_path('/root/storage', folder, filename)
    assert exc.value.error_code == 'invalid_path'
