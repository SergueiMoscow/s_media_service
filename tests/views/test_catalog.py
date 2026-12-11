import uuid
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.responses import StreamingResponse

from common.settings import settings
from db.connector import Session
from db.models import File
from schemas.catalog import CatalogFileRequest
from schemas.storage import Emoji


@pytest.mark.asyncio
@pytest.mark.parametrize(
    'key, value, func',
    (
        ('note', 'test note', lambda result, key, value: result[key] == value),
        ('is_public', True, lambda result, key, value: result[key] == value),
        ('tags', ['test tag'], lambda result, key, value: value[0] in result['tags']),
        (
            'tags',
            ['test tag1', 'test tag2'],
            lambda result, key, value: value[0] in result['tags'] and value[1] in result['tags'],
        ),
        (
            'emoji',
            Emoji.OK.value,
            lambda result, key, value: {'name': value, 'quantity': 1} in result[key],
        ),
    ),
)
@pytest.mark.usefixtures('apply_migrations')
async def test_add_or_change_data_by_file_name(client, created_storage, key, value, func):
    extra_param = {key: value}
    data = CatalogFileRequest(
        ip='127.0.0.1',
        filename='folder.png',
        storage_id=created_storage.id,
        folder_path='',
        **extra_param,
    )

    json = data.model_dump(mode='json')
    headers = {'X-USER-ID': str(created_storage.user_id)}
    response = client.post('/catalog', json=json, headers=headers)
    response_result = response.json()['result']
    assert func(response_result, key, value)


@pytest.mark.usefixtures('apply_migrations')
def test_user_tags(client, create_file_with_tags_and_emoji):
    number_of_requests = 3
    created_objects = [create_file_with_tags_and_emoji() for _ in range(number_of_requests)]
    headers = {
        'Content-Type': 'application/json',
        'Accept': 'application/json',
    }
    for obj in range(number_of_requests):
        headers['X-USER-ID'] = str(created_objects[obj]['tags'][0].created_by)
        response = client.get('/catalog/tags', headers=headers)
        assert response.json()['results'][0] == created_objects[obj]['tags'][0].name


@pytest.mark.usefixtures('apply_migrations')
def test_get_main_page(client, create_file_with_tags_and_emoji, faker):
    number_of_files = faker.random_int(min=4, max=20)
    for counter in range(number_of_files):
        create_file_with_tags_and_emoji(is_public=counter % 2)
    response = client.get('/catalog/main')
    assert response.status_code == 200
    result = response.json()
    assert result is not None

    assert len(result['files']) == number_of_files // 2


@pytest.mark.usefixtures('apply_migrations')
def test_add_multiple_tags_and_delete_tag(client, created_storage, faker):
    data = CatalogFileRequest(
        ip='127.0.0.1',
        filename='folder.png',
        storage_id=created_storage.id,
        folder_path='',
        tags=[f'test_{counter}' for counter in range(faker.random_int(min=2, max=10))],
    )

    headers = {'X-USER-ID': str(created_storage.user_id)}
    response = client.post('/catalog', json=data.model_dump(mode='json'), headers=headers)
    response_result = response.json()['result']
    for _, tag_name in enumerate(data.tags):
        assert tag_name in response_result['tags']

    tag_to_remove = data.tags[faker.random_int(min=0, max=len(data.tags) - 1)]
    # remove_tag применяется сам по себе (без tags)
    update = CatalogFileRequest(
        ip='127.0.0.1',
        filename='folder.png',
        storage_id=created_storage.id,
        folder_path='',
        remove_tag=tag_to_remove,
    )
    response = client.post('/catalog', json=update.model_dump(mode='json'), headers=headers)
    response_result = response.json()['result']
    assert tag_to_remove not in response_result['tags']
    assert set(response_result['tags']) == set(data.tags) - {tag_to_remove}


@pytest.mark.parametrize(
    'public, is_public',
    (
        ('true', [True]),
        ('false', [False]),
        ('', [True, False]),
    )
)
@pytest.mark.usefixtures('apply_migrations')
def test_catalog_content(client, faker, storage, create_file_with_tags_and_emoji, public, is_public):
    #  http://127.0.0.1:8081/catalog/content?storage_id=960e70e6-98c7-42e1-9b51-723723650042&page=1&per_page=10&public=false
    number_of_records = faker.random_int(min=10, max=20)
    created_objects = [create_file_with_tags_and_emoji() for _ in range(number_of_records)]
    url = f'/catalog/content?storage_id={storage.id}&page=1&per_page=5&public={public}'
    with patch('repositories.catalog.get_storage_by_id') as mock:
        mock.return_value = storage
        response = client.get(url)
    response_result = response.json()
    assert len(response_result['files']) > 0
    for file in response_result['files']:
        assert file['is_public'] in is_public


@pytest.mark.usefixtures('apply_migrations')
def test_get_file_original_image(client, create_file_with_tags_and_emoji):
    filename = str(settings.ROOT_DIR / 'images' / 'folder.png')
    created = create_file_with_tags_and_emoji(name=filename)
    response = client.get(f'/catalog/file/{created["file"].id}')
    assert response.status_code == 200
    assert response.headers['content-type'] == 'image/png'


@pytest.mark.usefixtures('apply_migrations')
def test_get_file_original_not_found(client):
    response = client.get('/catalog/file/11111111-1111-1111-1111-111111111111')
    assert response.status_code == 404


def test_get_file_original_forwards_range_header(client):
    mock_response = StreamingResponse(iter([b'video']), media_type='video/mp4')
    with patch(
        'api.views.catalog.get_catalog_original_file_service',
        AsyncMock(return_value=mock_response),
    ) as mock:
        response = client.get(
            '/catalog/file/11111111-1111-1111-1111-111111111111',
            headers={'Range': 'bytes=0-99'},
        )
    assert response.status_code == 200
    assert response.headers['content-type'] == 'video/mp4'
    assert mock.await_args.kwargs['range_header'] == 'bytes=0-99'


@pytest.mark.usefixtures('apply_migrations')
def test_get_files_info_returns_existing_with_metadata(client, create_file_with_tags_and_emoji):
    created = [
        create_file_with_tags_and_emoji(note='first note'),
        create_file_with_tags_and_emoji(note='second note'),
    ]

    ids = ','.join(str(obj['file'].id) for obj in created)
    response = client.get(f'/catalog/info?ids={ids}')

    assert response.status_code == 200
    files = response.json()['files']
    assert len(files) == len(created)

    by_id = {file['id']: file for file in files}
    for obj in created:
        file_id = str(obj['file'].id)
        assert file_id in by_id
        assert by_id[file_id]['note'] == obj['file'].note
        assert by_id[file_id]['type'] == obj['file'].type
        assert set(by_id[file_id]['tags']) == {tag.name for tag in obj['tags']}


@pytest.mark.usefixtures('apply_migrations')
def test_get_files_info_skips_missing_ids(client, create_file_with_tags_and_emoji):
    created = create_file_with_tags_and_emoji(note='exists')
    missing_id = '11111111-1111-1111-1111-111111111111'

    response = client.get(f"/catalog/info?ids={created['file'].id},{missing_id}")

    assert response.status_code == 200
    files = response.json()['files']
    assert [file['id'] for file in files] == [str(created['file'].id)]


@pytest.mark.usefixtures('apply_migrations')
def test_get_files_info_empty_ids_returns_400(client):
    response = client.get('/catalog/info?ids=')
    assert response.status_code == 400
    assert response.json()['detail']


@pytest.mark.usefixtures('apply_migrations')
def test_get_files_info_invalid_ids_returns_400(client):
    response = client.get('/catalog/info?ids=not-a-uuid')
    assert response.status_code == 400
    assert response.json()['detail']


@pytest.mark.asyncio
@pytest.mark.usefixtures('apply_migrations')
async def test_fileinfo_update_status(client, created_storage):
    headers = {'X-USER-ID': str(created_storage.user_id)}
    create_data = CatalogFileRequest(
        ip='127.0.0.1',
        filename='folder.png',
        storage_id=created_storage.id,
        folder_path='',
    )
    response = client.post(
        '/storage/fileinfo', json=create_data.model_dump(mode='json'), headers=headers
    )
    assert response.status_code == 200
    result = response.json()['result']
    assert result['status'] == 'active'
    created_id = result['id']

    update_data = CatalogFileRequest(
        ip='127.0.0.1',
        id=created_id,
        status='inactive',
    )
    response = client.post(
        '/storage/fileinfo', json=update_data.model_dump(mode='json'), headers=headers
    )
    assert response.status_code == 200
    result = response.json()['result']
    assert result['status'] == 'inactive'
    assert result['id'] == created_id


@pytest.mark.usefixtures('apply_migrations')
def test_fileinfo_rotation(client, created_storage):
    headers = {'X-USER-ID': str(created_storage.user_id)}
    data = CatalogFileRequest(
        ip='127.0.0.1',
        filename='folder.png',
        storage_id=created_storage.id,
        folder_path='',
        rotation=90,
    )
    response = client.post(
        '/storage/fileinfo', json=data.model_dump(mode='json'), headers=headers
    )
    assert response.status_code == 200
    assert response.json()['result']['rotation'] == 90

    # Повторное сохранение без rotation не сбрасывает поворот.
    note_data = CatalogFileRequest(
        ip='127.0.0.1',
        filename='folder.png',
        storage_id=created_storage.id,
        folder_path='',
        note='заметка',
    )
    response = client.post(
        '/storage/fileinfo', json=note_data.model_dump(mode='json'), headers=headers
    )
    assert response.status_code == 200
    assert response.json()['result']['rotation'] == 90


@pytest.mark.usefixtures('apply_migrations')
def test_fileinfo_rotation_invalid(client, created_storage):
    headers = {'X-USER-ID': str(created_storage.user_id)}
    data = CatalogFileRequest(
        ip='127.0.0.1',
        filename='folder.png',
        storage_id=created_storage.id,
        folder_path='',
    )
    payload = data.model_dump(mode='json')
    payload['rotation'] = 45
    response = client.post('/storage/fileinfo', json=payload, headers=headers)
    assert response.status_code == 400


@pytest.mark.usefixtures('apply_migrations')
def test_catalog_video_duration(client, created_storage):
    headers = {'X-USER-ID': str(created_storage.user_id)}
    data = CatalogFileRequest(
        ip='127.0.0.1',
        filename='folder.png',
        storage_id=created_storage.id,
        folder_path='',
    )
    response = client.post(
        '/storage/fileinfo', json=data.model_dump(mode='json'), headers=headers
    )
    file_id = response.json()['result']['id']
    with Session() as session:
        file = session.get(File, uuid.UUID(file_id))
        file.type = 'mp4'
        session.commit()

    with patch('services.catalog.probe_duration_sync', return_value=0.08) as probe:
        content = client.get(f'/catalog/content?storage_id={created_storage.id}')
        info = client.get(f'/catalog/info?ids={file_id}')

    assert content.status_code == 200
    files = content.json()['files']
    assert len(files) == 1
    assert files[0]['duration'] == 0.08
    assert info.status_code == 200
    assert info.json()['files'][0]['duration'] == 0.08
    assert probe.call_count == 2
