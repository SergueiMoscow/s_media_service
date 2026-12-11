import os
import random
import re
import uuid
from datetime import datetime
from unittest.mock import patch

import pytest
from sqlalchemy import delete, select

from common.settings import settings
from db import models
from db.connector import AsyncSession, Session
from db.models import File
from repositories.catalog import (
    create_file,
    get_file_by_name,
    get_files_by_filter,
    get_items_for_main_page,
    get_total_count_by_filter,
    patch_file,
)
from schemas.catalog import CatalogContentRequest
from schemas.storage import MediaFilter


@pytest.mark.usefixtures('apply_migrations')
async def test_get_file_by_name_no_exists():
    async with AsyncSession() as session:
        result = await get_file_by_name(session=session, filename='/file_does_not_exist')
        assert result is None


@pytest.mark.usefixtures('apply_migrations')
async def test_create_file_catalog(created_temp_file):
    async with AsyncSession() as session:
        file = await create_file(session, created_temp_file['name'])
        await session.commit()
    assert created_temp_file['size'] == file.size
    assert file.id is not None


@pytest.mark.usefixtures('apply_migrations')
async def test_get_catalog_files(storage, create_file_with_tags_and_emoji, faker):
    number_of_records = faker.random_int(min=10, max=20)
    [
        create_file_with_tags_and_emoji()
        for _ in range(number_of_records)
    ]   # pylint: disable=expression-not-assigned
    request = CatalogContentRequest()
    with patch('repositories.catalog.get_storage_by_id') as mock:
        mock.return_value = storage
        async with AsyncSession() as session:
            result = await get_files_by_filter(session, storage.id, request)
        previous_created_at = None

    assert len(result) == settings.PER_PAGE
    for file in result:
        assert isinstance(file, File)
        if previous_created_at is None:
            previous_created_at = file.created_at
            continue
        previous_created_at = file.created_at
        assert previous_created_at >= file.created_at


@pytest.mark.usefixtures('apply_migrations')
async def test_get_catalog_files_filter_note(storage, create_file_with_tags_and_emoji, faker):
    number_of_records = faker.random_int(min=10, max=20)
    created_objects = [create_file_with_tags_and_emoji() for _ in range(number_of_records)]
    # Берём слово, которое будем искать
    test_note = created_objects[faker.random_int(min=0, max=len(created_objects) - 1)]['file'].note
    words = re.findall(r'\b\w{4,}\b', test_note)
    search_word = random.choice(words)
    request = CatalogContentRequest(
        search=search_word,
    )

    with patch('repositories.catalog.get_storage_by_id') as mock:
        mock.return_value = storage
        async with AsyncSession() as session:
            result = await get_files_by_filter(session, storage.id, request)

    assert len(result) <= settings.PER_PAGE
    for file in result:
        assert isinstance(file, File)
        assert search_word.lower() in file.note.lower()


@pytest.mark.usefixtures('apply_migrations')
async def test_get_catalog_files_filter_tags(storage, create_file_with_tags_and_emoji, faker):
    number_of_records = faker.random_int(min=10, max=20)
    created_objects = [create_file_with_tags_and_emoji() for _ in range(number_of_records)]
    # Берём тег, который будем искать
    search_tag = random.choice(
        created_objects[faker.random_int(min=0, max=len(created_objects) - 1)]['tags']
    ).name
    request = CatalogContentRequest(
        tags=[search_tag],
    )

    with patch('repositories.catalog.get_storage_by_id') as mock:
        mock.return_value = storage
        async with AsyncSession() as session:
            result = await get_files_by_filter(session, storage.id, request)

    assert len(result) <= settings.PER_PAGE
    for file in result:
        assert isinstance(file, File)
        assert search_tag in [tag.name for tag in file.tags]


@pytest.mark.usefixtures('apply_migrations')
async def test_get_catalog_files_filter_status(storage, create_file_with_tags_and_emoji):
    create_file_with_tags_and_emoji(status='active')
    create_file_with_tags_and_emoji(status='inactive')
    create_file_with_tags_and_emoji(status='active')

    request = CatalogContentRequest()
    with patch('repositories.catalog.get_storage_by_id') as mock:
        mock.return_value = storage
        async with AsyncSession() as session:
            result = await get_files_by_filter(session, storage.id, request)

    assert len(result) == 2
    for file in result:
        assert file.status == 'active'


@pytest.mark.usefixtures('apply_migrations')
async def test_get_items_for_main_page_filter_status(create_file_with_tags_and_emoji):
    create_file_with_tags_and_emoji(is_public=True, status='active')
    create_file_with_tags_and_emoji(is_public=True, status='inactive')
    create_file_with_tags_and_emoji(is_public=True, status='active')

    async with AsyncSession() as session:
        result = await get_items_for_main_page(session)

    assert len(result) == 2
    for file in result:
        assert file.status == 'active'


def _add_file_with_tags(name, tag_names):
    file = File(
        size=1, name=name, type='jpg', note=None,
        is_public=True, status='active', created=datetime.now(),
    )
    with Session() as session:
        session.add(file)
        session.commit()
    if tag_names:
        with Session() as session:
            session.add_all(
                [
                    models.Tag(file_id=file.id, name=t, ip='1.1.1.1', created_by=uuid.uuid4())
                    for t in tag_names
                ]
            )
            session.commit()
    return file


def _add_storage(path):
    storage = models.Storage(
        id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        name='test',
        path=path,
        can_add=False,
        created_at=datetime.now(),
        created_by=uuid.uuid4(),
    )
    with Session() as session:
        session.add(storage)
        session.commit()
    return storage


@pytest.mark.usefixtures('apply_migrations')
async def test_filter_two_tags_count_matches_files(storage):
    base = storage.path
    f1 = _add_file_with_tags(os.path.join(base, 'f1.jpg'), ['a', 'b'])
    _add_file_with_tags(os.path.join(base, 'f2.jpg'), ['a'])
    _add_file_with_tags(os.path.join(base, 'f3.jpg'), ['b'])
    f4 = _add_file_with_tags(os.path.join(base, 'f4.jpg'), ['a', 'b'])

    request = CatalogContentRequest(tags=['a', 'b'])
    with patch('repositories.catalog.get_storage_by_id') as mock:
        mock.return_value = storage
        async with AsyncSession() as session:
            files = await get_files_by_filter(session, storage.id, request)
            count = await get_total_count_by_filter(session, storage.id, request)

    assert len(files) == 2
    assert count == 2
    assert {f.name for f in files} == {f1.name, f4.name}


@pytest.mark.usefixtures('apply_migrations')
async def test_filter_two_tags_with_duplicates(storage):
    base = storage.path
    f1 = _add_file_with_tags(os.path.join(base, 'f1.jpg'), ['a', 'b'])
    _add_file_with_tags(os.path.join(base, 'f2.jpg'), ['a'])

    request = CatalogContentRequest(tags=['a', 'a', 'b'])
    with patch('repositories.catalog.get_storage_by_id') as mock:
        mock.return_value = storage
        async with AsyncSession() as session:
            files = await get_files_by_filter(session, storage.id, request)
            count = await get_total_count_by_filter(session, storage.id, request)

    assert len(files) == 1
    assert count == 1
    assert files[0].name == f1.name


@pytest.mark.usefixtures('apply_migrations')
async def test_storage_path_filter_boundary():
    _add_storage('/x/photos')
    s_private = _add_storage('/x/photos_private')
    _add_file_with_tags('/x/photos/1.jpg', None)
    _add_file_with_tags('/x/photos_private/2.jpg', None)
    _add_file_with_tags('/x/photos/3.jpg', None)

    async with AsyncSession() as session:
        files_private = await get_files_by_filter(
            session, s_private.id, CatalogContentRequest()
        )

    assert {f.name for f in files_private} == {'/x/photos_private/2.jpg'}


@pytest.mark.usefixtures('apply_migrations')
async def test_storage_path_special_chars_not_template():
    s_underscore = _add_storage('/x/my_photos')
    s_percent = _add_storage('/x/pct%')
    _add_file_with_tags('/x/my_photos/real.jpg', None)
    _add_file_with_tags('/x/myXphotos/evil.jpg', None)
    _add_file_with_tags('/x/pct%/real2.jpg', None)
    _add_file_with_tags('/x/pctX/evil2.jpg', None)

    async with AsyncSession() as session:
        files_underscore = await get_files_by_filter(
            session, s_underscore.id, CatalogContentRequest()
        )
        files_percent = await get_files_by_filter(
            session, s_percent.id, CatalogContentRequest()
        )

    assert {f.name for f in files_underscore} == {'/x/my_photos/real.jpg'}
    assert {f.name for f in files_percent} == {'/x/pct%/real2.jpg'}


@pytest.mark.usefixtures('apply_migrations')
async def test_large_size_and_ipv6_persist():
    ipv6 = '2001:0db8:85a3:0000:0000:8a2e:0370:7334'
    big = 3 * 1024**3
    file = File(
        size=big, name='/x/photos/big.jpg', type='jpg', note=None,
        is_public=True, status='active', created=datetime.now(),
    )
    with Session() as session:
        session.add(file)
        session.commit()
        file_id = file.id
        session.add(
            models.Tag(file_id=file_id, name='t', ip=ipv6, created_by=uuid.uuid4())
        )
        session.commit()

    with Session() as session:
        f = session.get(File, file_id)
        tag = session.scalars(
            select(models.Tag).where(models.Tag.file_id == file_id)
        ).first()
    assert f.size == big
    assert tag.ip == ipv6

    # Очищаем большие значения: teardown-миграция сужает колонки,
    # и эти данные не влезут обратно в Integer/varchar(15).
    with Session() as session:
        session.execute(delete(models.Tag).where(models.Tag.file_id == file_id))
        session.execute(delete(models.File).where(models.File.id == file_id))
        session.commit()


@pytest.mark.usefixtures('apply_migrations')
async def test_create_and_patch_file_rotation(created_temp_file):
    async with AsyncSession() as session:
        file = await create_file(session, created_temp_file['name'], rotation=90)
        await session.commit()
    assert file.rotation == 90

    async with AsyncSession() as session:
        await patch_file(session, file.id, rotation=270)
        await session.commit()
    async with AsyncSession() as session:
        updated = await get_file_by_name(session, created_temp_file['name'])
    assert updated.rotation == 270

    # rotation=None не меняет значение.
    async with AsyncSession() as session:
        await patch_file(session, file.id, note='x')
        await session.commit()
    async with AsyncSession() as session:
        updated = await get_file_by_name(session, created_temp_file['name'])
    assert updated.rotation == 270


@pytest.mark.usefixtures('apply_migrations')
async def test_catalog_media_filter(storage):
    with Session() as session:
        for name, type_ in [('a.jpg', 'jpg'), ('b.mp4', 'mp4'), ('c.mov', 'mov'), ('d.ppt', 'ppt')]:
            session.add(
                File(
                    name=f'{storage.path}/{name}', type=type_, size=1,
                    is_public=False, status='active', created=datetime.now(),
                )
            )
        session.commit()

    with patch('repositories.catalog.get_storage_by_id') as mock_storage:
        mock_storage.return_value = storage
        async with AsyncSession() as session:
            photos = await get_files_by_filter(
                session, storage.id, CatalogContentRequest(media=MediaFilter.PHOTO)
            )
            videos = await get_files_by_filter(
                session, storage.id, CatalogContentRequest(media=MediaFilter.VIDEO)
            )
            everything = await get_files_by_filter(
                session, storage.id, CatalogContentRequest(per_page=50)
            )
            total = await get_total_count_by_filter(
                session, storage.id, CatalogContentRequest(media=MediaFilter.VIDEO)
            )

    assert {f.name for f in photos} == {f'{storage.path}/a.jpg'}
    assert {f.name for f in videos} == {f'{storage.path}/b.mp4', f'{storage.path}/c.mov'}
    assert len(everything) == 4
    assert total == 2
