"""shared-users: общий слой + личные проекции (contracts/shared-users.md §4)."""
import os
import uuid
from datetime import datetime

import pytest
from sqlalchemy import select
from starlette import status

from db import models
from db.connector import Session

GUEST = uuid.uuid4()
OTHER_GUEST = uuid.uuid4()


def _add_file(name, note=None, note_created_by=None, status_='active'):
    file = models.File(
        size=1,
        name=name,
        type='jpg',
        note=note,
        note_created_by=note_created_by,
        is_public=False,
        status=status_,
        created=datetime.now(),
    )
    with Session() as session:
        session.add(file)
        session.commit()
        session.refresh(file)
    return file


def _add_tags(file_id, names, created_by):
    with Session() as session:
        session.add_all(
            [
                models.Tag(file_id=file_id, name=n, ip='1.1.1.1', created_by=created_by)
                for n in names
            ]
        )
        session.commit()


def _tags(file_id):
    with Session() as session:
        rows = session.scalars(select(models.Tag).where(models.Tag.file_id == file_id)).all()
    return {t.name: t.created_by for t in rows}


def _file(file_id):
    with Session() as session:
        return session.get(models.File, file_id)


def _headers(storage, actor=None):
    headers = {'X-USER-ID': str(storage.user_id)}
    if actor is not None:
        headers['X-ACTOR-ID'] = str(actor)
    return headers


def _post(client, storage, actor, **body):
    body.setdefault('ip', '127.0.0.1')
    return client.post('/storage/fileinfo', json=body, headers=_headers(storage, actor))


def _info(client, storage, file_id, actor=None):
    response = client.get(
        '/catalog/info', params={'ids': str(file_id)}, headers=_headers(storage, actor)
    )
    assert response.status_code == status.HTTP_200_OK
    return response.json()['files'][0]


@pytest.fixture
def photo(created_storage):
    return _add_file(os.path.join(created_storage.path, 'photo.jpg'))


# --- описание ---------------------------------------------------------------


@pytest.mark.usefixtures('apply_migrations')
def test_guest_note_on_empty_base_goes_to_base(client, created_storage, photo):
    response = _post(client, created_storage, GUEST, id=str(photo.id), note='Испания')
    assert response.status_code == status.HTTP_200_OK
    result = response.json()['result']
    assert result['note'] == 'Испания'
    assert result['note_is_personal'] is False
    assert result['note_created_by'] == str(GUEST)

    fresh = _file(photo.id)
    assert fresh.note == 'Испания'
    assert fresh.note_created_by == GUEST
    # Владелец видит то же
    assert _info(client, created_storage, photo.id)['note'] == 'Испания'


@pytest.mark.usefixtures('apply_migrations')
def test_guest_edits_own_base_note(client, created_storage):
    photo = _add_file(
        os.path.join(created_storage.path, 'photo.jpg'), note='Испаниа', note_created_by=GUEST
    )
    response = _post(client, created_storage, GUEST, id=str(photo.id), note='Испания')
    assert response.status_code == status.HTTP_200_OK
    assert _file(photo.id).note == 'Испания'
    assert response.json()['result']['note_is_personal'] is False


@pytest.mark.usefixtures('apply_migrations')
def test_guest_edits_foreign_note_goes_personal(client, created_storage):
    photo = _add_file(os.path.join(created_storage.path, 'photo.jpg'), note='Отец на пляже')

    response = _post(client, created_storage, GUEST, id=str(photo.id), note='Дед на пляже')
    assert response.status_code == status.HTTP_200_OK
    assert response.json()['result']['note'] == 'Дед на пляже'
    assert response.json()['result']['note_is_personal'] is True

    assert _file(photo.id).note == 'Отец на пляже'
    assert _info(client, created_storage, photo.id)['note'] == 'Отец на пляже'
    guest_view = _info(client, created_storage, photo.id, GUEST)
    assert guest_view['note'] == 'Дед на пляже'
    assert guest_view['note_is_personal'] is True
    assert _info(client, created_storage, photo.id, OTHER_GUEST)['note'] == 'Отец на пляже'

    # Поиск каталога — по проекции
    params = {'storage_id': str(created_storage.id), 'search': 'Дед'}
    found = client.get('/catalog/content', params=params, headers=_headers(created_storage, GUEST))
    assert [f['id'] for f in found.json()['files']] == [str(photo.id)]
    assert found.json()['pagination']['items'] == 1
    not_found = client.get('/catalog/content', params=params, headers=_headers(created_storage))
    assert not_found.json()['files'] == []

    # Пустое описание — личное удаляется, снова видно общее
    response = _post(client, created_storage, GUEST, id=str(photo.id), note='')
    assert response.json()['result']['note'] == 'Отец на пляже'
    assert response.json()['result']['note_is_personal'] is False
    assert _file(photo.id).note == 'Отец на пляже'


@pytest.mark.usefixtures('apply_migrations')
def test_owner_note_keeps_guest_personal(client, created_storage):
    photo = _add_file(os.path.join(created_storage.path, 'photo.jpg'), note='a')
    _post(client, created_storage, GUEST, id=str(photo.id), note='личное')
    response = _post(client, created_storage, None, id=str(photo.id), note='b')
    assert response.json()['result']['note'] == 'b'
    assert _file(photo.id).note_created_by is None
    assert _info(client, created_storage, photo.id, GUEST)['note'] == 'личное'


# --- права гостя ------------------------------------------------------------


@pytest.mark.usefixtures('apply_migrations')
def test_guest_cannot_change_is_public_or_remove_from_catalog(client, created_storage, photo):
    response = _post(client, created_storage, GUEST, id=str(photo.id), is_public=True)
    assert response.status_code == status.HTTP_403_FORBIDDEN
    response = _post(client, created_storage, GUEST, id=str(photo.id), status='inactive')
    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert _file(photo.id).status == 'active'


@pytest.mark.usefixtures('apply_migrations')
def test_guest_adds_file_to_catalog(client, created_storage):
    response = _post(
        client,
        created_storage,
        GUEST,
        storage_id=str(created_storage.id),
        folder_path='',
        filename='folder1.png',
        status='active',
        add_tags=['Испания'],
    )
    assert response.status_code == status.HTTP_200_OK
    file_id = uuid.UUID(response.json()['result']['id'])
    assert _tags(file_id) == {'Испания': GUEST}


# --- теги -------------------------------------------------------------------


@pytest.mark.usefixtures('apply_migrations')
def test_guest_new_tag_is_shared(client, created_storage, photo):
    response = _post(client, created_storage, GUEST, id=str(photo.id), add_tags=['Испания'])
    assert response.json()['result']['tags'] == ['Испания']
    assert _tags(photo.id) == {'Испания': GUEST}
    assert _info(client, created_storage, photo.id)['tags'] == ['Испания']


@pytest.mark.usefixtures('apply_migrations')
def test_guest_removes_foreign_tag_hides_it_for_himself(client, created_storage, photo):
    _add_tags(photo.id, ['Отец', 'Море'], created_storage.user_id)

    response = _post(client, created_storage, GUEST, id=str(photo.id), remove_tag='Отец')
    assert response.status_code == status.HTTP_200_OK
    assert response.json()['result']['tags'] == ['Море']

    assert set(_tags(photo.id)) == {'Отец', 'Море'}
    assert set(_info(client, created_storage, photo.id)['tags']) == {'Отец', 'Море'}
    assert _info(client, created_storage, photo.id, GUEST)['tags'] == ['Море']

    # Фильтр по тегу — без скрытых
    params = {'storage_id': str(created_storage.id), 'tags': 'Отец'}
    guest = client.get('/catalog/content', params=params, headers=_headers(created_storage, GUEST))
    assert guest.json()['files'] == []
    owner = client.get('/catalog/content', params=params, headers=_headers(created_storage))
    assert [f['id'] for f in owner.json()['files']] == [str(photo.id)]

    # Повторное добавление — снимает скрытие, новой строки нет
    response = _post(client, created_storage, GUEST, id=str(photo.id), add_tags=['Отец'])
    assert set(response.json()['result']['tags']) == {'Отец', 'Море'}
    assert _tags(photo.id)['Отец'] == created_storage.user_id


@pytest.mark.usefixtures('apply_migrations')
def test_guest_full_tags_list_against_visible_set(client, created_storage, photo):
    _add_tags(photo.id, ['Отец'], created_storage.user_id)
    _add_tags(photo.id, ['Испания'], GUEST)

    response = _post(client, created_storage, GUEST, id=str(photo.id), tags=['Море'])
    assert response.json()['result']['tags'] == ['Море']
    # Свой тег удалён из общего слоя, чужой — только скрыт
    assert set(_tags(photo.id)) == {'Отец', 'Море'}
    assert set(_info(client, created_storage, photo.id)['tags']) == {'Отец', 'Море'}


@pytest.mark.usefixtures('apply_migrations')
def test_owner_removes_tag_clears_guest_hides(client, created_storage, photo):
    _add_tags(photo.id, ['Отец'], created_storage.user_id)
    _post(client, created_storage, GUEST, id=str(photo.id), remove_tag='Отец')

    _post(client, created_storage, None, id=str(photo.id), remove_tag='Отец')
    assert _tags(photo.id) == {}
    with Session() as session:
        assert session.scalars(select(models.FileTagHide)).all() == []

    # Тег вернули — гость снова его видит
    _post(client, created_storage, None, id=str(photo.id), add_tags=['Отец'])
    assert _info(client, created_storage, photo.id, GUEST)['tags'] == ['Отец']


@pytest.mark.usefixtures('apply_migrations')
def test_actor_header_overrides_body(client, created_storage, photo):
    """actor_id из тела запроса не учитывается."""
    response = client.post(
        '/storage/fileinfo',
        json={'ip': '1', 'id': str(photo.id), 'add_tags': ['x'], 'actor_id': str(GUEST)},
        headers=_headers(created_storage),
    )
    assert response.status_code == status.HTTP_200_OK
    assert _tags(photo.id) == {'x': created_storage.user_id}


# --- catalog/info, catalog/tags, rename ---------------------------------------


@pytest.mark.usefixtures('apply_migrations')
def test_catalog_info_has_storage_id(client, created_storage, photo):
    assert _info(client, created_storage, photo.id)['storage_id'] == str(created_storage.id)


@pytest.mark.usefixtures('apply_migrations')
def test_tags_by_storages(client, created_storage, photo):
    other = _add_file('/elsewhere/x.jpg')
    _add_tags(photo.id, ['Отец', 'Море'], created_storage.user_id)
    _add_tags(other.id, ['Чужой'], uuid.uuid4())

    response = client.get(
        '/catalog/tags',
        params={'storage_ids': str(created_storage.id)},
        headers=_headers(created_storage, GUEST),
    )
    assert response.status_code == status.HTTP_200_OK
    assert response.json()['results'] == ['Море', 'Отец']

    bad = client.get(
        '/catalog/tags', params={'storage_ids': 'nope'}, headers=_headers(created_storage)
    )
    assert bad.status_code == status.HTTP_400_BAD_REQUEST


def _rename(client, storage, actor, old, new):
    return client.post(
        '/catalog/tags/rename',
        json={'storage_ids': [str(storage.id)], 'old': old, 'new': new},
        headers=_headers(storage, actor),
    )


@pytest.mark.usefixtures('apply_migrations')
def test_owner_renames_tag_everywhere(client, created_storage, photo):
    second = _add_file(os.path.join(created_storage.path, 'second.jpg'))
    _add_tags(photo.id, ['Испаниа'], GUEST)
    _add_tags(second.id, ['Испаниа', 'Испания'], created_storage.user_id)
    _post(client, created_storage, OTHER_GUEST, id=str(photo.id), remove_tag='Испаниа')

    response = _rename(client, created_storage, None, 'Испаниа', 'Испания')
    assert response.status_code == status.HTTP_200_OK
    assert response.json() == {'renamed': 2}
    assert set(_tags(photo.id)) == {'Испания'}
    assert set(_tags(second.id)) == {'Испания'}  # дубль удалён
    # Скрытие перенесено на новое имя
    assert _info(client, created_storage, photo.id, OTHER_GUEST)['tags'] == []


@pytest.mark.usefixtures('apply_migrations')
def test_sole_author_renames_tag(client, created_storage, photo):
    _add_tags(photo.id, ['Испаниа'], GUEST)
    response = _rename(client, created_storage, GUEST, 'Испаниа', 'Испания')
    assert response.status_code == status.HTTP_200_OK
    assert set(_tags(photo.id)) == {'Испания'}


@pytest.mark.usefixtures('apply_migrations')
def test_not_sole_author_cannot_rename(client, created_storage, photo):
    second = _add_file(os.path.join(created_storage.path, 'second.jpg'))
    _add_tags(photo.id, ['Испания'], GUEST)
    _add_tags(second.id, ['Испания'], created_storage.user_id)

    response = _rename(client, created_storage, GUEST, 'Испания', 'Spain')
    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert response.json()['error']['error_code'] == 'not_author'
    assert set(_tags(photo.id)) == {'Испания'}


@pytest.mark.usefixtures('apply_migrations')
def test_rename_validates_name(client, created_storage):
    response = _rename(client, created_storage, None, 'a', '   ')
    assert response.status_code == status.HTTP_400_BAD_REQUEST
