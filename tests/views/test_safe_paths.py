import pytest
from starlette import status

from schemas.catalog import CatalogFileRequest


@pytest.mark.usefixtures('apply_migrations')
@pytest.mark.parametrize(
    'folder,filename',
    [
        ('', '/app/.env'),
        ('../x', 'file.jpg'),
        ('a/../../x', 'file.jpg'),
        ('', '\x00'),
    ],
)
def test_preview_invalid_path(client, created_storage, folder, filename):
    response = client.get(
        f'/storage/preview/{created_storage.id}',
        params={'folder': folder, 'filename': filename},
    )
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.json()['error']['error_code'] == 'invalid_path'


@pytest.mark.usefixtures('apply_migrations')
@pytest.mark.parametrize(
    'folder,filename',
    [
        ('', '/app/.env'),
        ('../x', 'file.jpg'),
        ('a/../../x', 'file.jpg'),
        ('', '\x00'),
    ],
)
def test_file_invalid_path(client, created_storage, folder, filename):
    response = client.get(
        f'/storage/file/{created_storage.id}',
        params={'folder': folder, 'filename': filename},
    )
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.json()['error']['error_code'] == 'invalid_path'


@pytest.mark.usefixtures('apply_migrations')
@pytest.mark.parametrize('folder', ['../x', 'a/../../x', '\x00'])
def test_listing_invalid_path(client, created_storage, folder):
    response = client.get(
        f'/storage/{created_storage.id}', params={'folder': folder}
    )
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.json()['error']['error_code'] == 'invalid_path'


@pytest.mark.usefixtures('apply_migrations')
@pytest.mark.parametrize('folder', ['../x', 'a/../../x', '\x00'])
def test_collage_invalid_path(client, created_storage, folder):
    response = client.get(
        f'/storage/collage/{created_storage.id}', params={'folder': folder}
    )
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.json()['error']['error_code'] == 'invalid_path'


@pytest.mark.usefixtures('apply_migrations')
@pytest.mark.parametrize(
    'folder_path,filename',
    [
        ('', '/app/.env'),
        ('../x', 'file.jpg'),
        ('a/../../x', 'file.jpg'),
        ('', '\x00'),
    ],
)
def test_fileinfo_invalid_path(client, created_storage, folder_path, filename):
    data = CatalogFileRequest(
        ip='127.0.0.1',
        filename=filename,
        storage_id=created_storage.id,
        folder_path=folder_path,
    )
    headers = {'X-USER-ID': str(created_storage.user_id)}
    response = client.post(
        '/storage/fileinfo', json=data.model_dump(mode='json'), headers=headers
    )
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.json()['error']['error_code'] == 'invalid_path'
