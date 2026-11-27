import os
import random
import uuid
from datetime import datetime
from unittest.mock import patch

import pytest

from common.settings import settings
from db import models
from db.connector import Session
from schemas.catalog import CatalogFileRequest, CatalogContentRequest
from schemas.storage import StorageFile
from services.catalog import (
    file_add_data_service,
    get_file_data_from_catalog_by_fullname,
    ListCatalogFileResponse,
    get_catalog_file_service,
    get_files_data_from_catalog_by_names_list,
)


@pytest.mark.usefixtures('apply_migrations')
async def test_catalog_add_data_service(created_storage):
    full_file_name = 'folder.png'
    new_file = CatalogFileRequest(
        user_id=created_storage.user_id,
        ip='127.0.0.1',
        filename=full_file_name,
        storage_id=created_storage.id,
        folder_path='',
        note='test',
    )
    result = await file_add_data_service(new_file)
    assert result is not None
    assert result.id is not None
    assert result.note == 'test'
    assert result.status == 'active'


@pytest.mark.usefixtures('apply_migrations')
async def test_catalog_update_status_by_id(created_storage):
    new_file = CatalogFileRequest(
        user_id=created_storage.user_id,
        ip='127.0.0.1',
        filename='folder.png',
        storage_id=created_storage.id,
        folder_path='',
    )
    result = await file_add_data_service(new_file)
    assert result.status == 'active'

    update = CatalogFileRequest(
        user_id=created_storage.user_id,
        ip='127.0.0.1',
        id=result.id,
        status='inactive',
    )
    updated = await file_add_data_service(update)
    assert updated.status == 'inactive'
    assert updated.id == result.id


@pytest.mark.usefixtures('apply_migrations')
@pytest.mark.parametrize(
    'attribute_name, attribute_value, assert_function',
    [
        ('note', 'test', lambda result, _: result.note == 'test'),
        ('tags', ['test'], lambda result, _: 'test' in result.tags),
        (
            'emoji',
            'ok',
            lambda result, value: any(
                e.name.value == value and e.quantity == 1 for e in result.emoji
            ),
        ),
    ],
)
async def test_catalog_add_data_service_ok(
    created_storage, attribute_name, attribute_value, assert_function
):
    full_file_name = 'folder.png'
    new_file_data = {
        'user_id': created_storage.user_id,
        'ip': '127.0.0.1',
        'filename': full_file_name,
        'storage_id': created_storage.id,
        'folder_path': '',
        attribute_name: attribute_value,
    }
    new_file = CatalogFileRequest(**new_file_data)
    result = await file_add_data_service(new_file)

    assert result is not None
    assert result.id is not None
    assert assert_function(result, attribute_value)


@pytest.mark.usefixtures('apply_migrations')
async def test_get_file_data_from_catalog_by_fullname(
    created_storage,
    created_file_with_tags_and_emoji
):
    full_path_file_name = str(
        os.path.join(created_storage.path, created_file_with_tags_and_emoji['file'].name)
    )
    result = await get_file_data_from_catalog_by_fullname(full_path_file_name)
    assert result is not None
    assert created_file_with_tags_and_emoji['file'].note == result['note']
    assert created_file_with_tags_and_emoji['file'].is_public == result['is_public']
    tag_names = [tag.name for tag in created_file_with_tags_and_emoji['tags']]
    assert set(tag_names).issubset(set(result['tags']))


@pytest.mark.usefixtures('apply_migrations')
async def test_list_catalog_file_response(faker, storage, create_file_with_tags_and_emoji):
    number_of_records = faker.random_int(min=10, max=20)
    created_objects = [create_file_with_tags_and_emoji() for _ in range(number_of_records)]
    request = CatalogContentRequest()
    with patch('repositories.catalog.get_storage_by_id') as mock:
        mock.return_value = storage
        files, pagination = await ListCatalogFileResponse().get_files(storage_id=storage.id, params=request)
    assert len(files) <= settings.PER_PAGE
    assert pagination.items == len(created_objects)


@pytest.mark.usefixtures('apply_migrations')
async def test_get_catalog_file_service(faker, storage, create_file_with_tags_and_emoji):
    number_of_records = faker.random_int(min=10, max=20)
    created_objects = [create_file_with_tags_and_emoji() for _ in range(number_of_records)]
    search_file_id = random.choice(created_objects)['file'].id
    result = get_catalog_file_service(file_id=search_file_id, width=settings.PREVIEW_WIDTH)
    assert result is not None


@pytest.mark.usefixtures('apply_migrations')
async def test_tags_empty_removes_all_and_status_unchanged(created_storage):
    create = CatalogFileRequest(
        user_id=created_storage.user_id,
        ip='127.0.0.1',
        filename='folder.png',
        storage_id=created_storage.id,
        folder_path='',
        tags=['a', 'b'],
    )
    result = await file_add_data_service(create)
    assert set(result.tags) == {'a', 'b'}
    assert result.status == 'active'

    update = CatalogFileRequest(
        user_id=created_storage.user_id, ip='127.0.0.1', id=result.id, tags=[]
    )
    result = await file_add_data_service(update)
    assert result.tags == []
    assert result.status == 'active'


@pytest.mark.usefixtures('apply_migrations')
async def test_remove_tag_without_tags(created_storage):
    create = CatalogFileRequest(
        user_id=created_storage.user_id,
        ip='127.0.0.1',
        filename='folder.png',
        storage_id=created_storage.id,
        folder_path='',
        tags=['a', 'b'],
    )
    result = await file_add_data_service(create)
    assert set(result.tags) == {'a', 'b'}

    update = CatalogFileRequest(
        user_id=created_storage.user_id, ip='127.0.0.1', id=result.id, remove_tag='a'
    )
    result = await file_add_data_service(update)
    assert result.tags == ['b']


@pytest.mark.usefixtures('apply_migrations')
async def test_tags_with_remove_tag(created_storage):
    create = CatalogFileRequest(
        user_id=created_storage.user_id,
        ip='127.0.0.1',
        filename='folder.png',
        storage_id=created_storage.id,
        folder_path='',
        tags=['a', 'b'],
    )
    result = await file_add_data_service(create)
    assert set(result.tags) == {'a', 'b'}

    update = CatalogFileRequest(
        user_id=created_storage.user_id,
        ip='127.0.0.1',
        id=result.id,
        tags=['a'],
        remove_tag='a',
    )
    result = await file_add_data_service(update)
    assert result.tags == []


@pytest.mark.usefixtures('apply_migrations')
async def test_get_files_data_from_catalog_by_names_list_emoji():
    now = datetime.now()
    f1 = models.File(
        size=1, name='/tmp/emoji/f1.jpg', type='jpg', note=None,
        is_public=True, status='active', created=now,
    )
    f2 = models.File(
        size=1, name='/tmp/emoji/f2.jpg', type='jpg', note=None,
        is_public=True, status='active', created=now,
    )
    with Session() as session:
        session.add_all([f1, f2])
        session.commit()
        session.add_all(
            [
                models.Emoji(file_id=f1.id, name='heart', created_by=uuid.uuid4(), ip='1.1.1.1'),
                models.Emoji(file_id=f1.id, name='heart', created_by=uuid.uuid4(), ip='1.1.1.2'),
                models.Emoji(file_id=f2.id, name='fire', created_by=uuid.uuid4(), ip='1.1.1.3'),
            ]
        )
        session.commit()

    sf1 = StorageFile(
        name='f1.jpg', type='jpg', full_path='/tmp/emoji/f1.jpg',
        size=1, created=now, updated=now,
    )
    sf2 = StorageFile(
        name='f2.jpg', type='jpg', full_path='/tmp/emoji/f2.jpg',
        size=1, created=now, updated=now,
    )

    result = await get_files_data_from_catalog_by_names_list([sf1, sf2])
    by_path = {f.full_path: f for f in result}
    assert [(e.name.value, e.quantity) for e in by_path['/tmp/emoji/f1.jpg'].emoji] == [
        ('heart', 2)
    ]
    assert [(e.name.value, e.quantity) for e in by_path['/tmp/emoji/f2.jpg'].emoji] == [
        ('fire', 1)
    ]
