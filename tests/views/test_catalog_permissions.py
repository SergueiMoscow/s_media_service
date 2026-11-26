import os
import uuid
from datetime import datetime

import pytest
from sqlalchemy import select
from starlette import status

from db import models
from db.connector import Session
from schemas.catalog import CatalogFileRequest


def _add_storage(user_id, path):
    storage = models.Storage(
        id=uuid.uuid4(),
        user_id=user_id,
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


def _add_file(name, note, status='active'):
    file = models.File(
        size=1,
        name=name,
        type='jpg',
        note=note,
        is_public=True,
        status=status,
        created=datetime.now(),
    )
    with Session() as session:
        session.add(file)
        session.commit()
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


def _get_tag_names(file_id):
    with Session() as session:
        tags = session.scalars(select(models.Tag).where(models.Tag.file_id == file_id)).all()
    return [t.name for t in tags]


@pytest.mark.usefixtures('apply_migrations')
def test_foreign_file_id_with_own_storage_id_forbidden(client, created_storage):
    victim_file = _add_file(
        os.path.join(created_storage.path, 'victim.jpg'), note='original'
    )
    attacker_user = uuid.uuid4()
    attacker_storage = _add_storage(attacker_user, '/tmp/attacker_storage')

    data = CatalogFileRequest(
        ip='127.0.0.1',
        id=victim_file.id,
        storage_id=attacker_storage.id,
        note='hacked',
    )
    headers = {'X-USER-ID': str(attacker_user)}
    response = client.post(
        '/storage/fileinfo', json=data.model_dump(mode='json'), headers=headers
    )

    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert response.json()['error']['error_code'] == 'not_allowed'

    with Session() as session:
        fresh = session.get(models.File, victim_file.id)
    assert fresh.note == 'original'


@pytest.mark.usefixtures('apply_migrations')
def test_foreign_note_empty_forbidden(client, created_storage):
    victim_file = _add_file(
        os.path.join(created_storage.path, 'victim.jpg'), note='original'
    )
    attacker_user = uuid.uuid4()
    _add_storage(attacker_user, '/tmp/attacker_storage')

    data = CatalogFileRequest(ip='127.0.0.1', id=victim_file.id, note='')
    headers = {'X-USER-ID': str(attacker_user)}
    response = client.post(
        '/storage/fileinfo', json=data.model_dump(mode='json'), headers=headers
    )

    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert response.json()['error']['error_code'] == 'not_allowed'

    with Session() as session:
        fresh = session.get(models.File, victim_file.id)
    assert fresh.note == 'original'


@pytest.mark.usefixtures('apply_migrations')
def test_add_tags_does_not_remove_existing(client, created_storage):
    file = _add_file(os.path.join(created_storage.path, 'victim.jpg'), note='n')
    _add_tags(file.id, ['a', 'b'], created_storage.user_id)

    headers = {'X-USER-ID': str(created_storage.user_id)}
    data = CatalogFileRequest(ip='127.0.0.1', id=file.id, add_tags=['Аня'])
    json = data.model_dump(mode='json')

    response = client.post('/storage/fileinfo', json=json, headers=headers)
    assert response.status_code == status.HTTP_200_OK
    assert set(_get_tag_names(file.id)) == {'a', 'b', 'Аня'}

    # Повтор не создаёт дубль
    response = client.post('/storage/fileinfo', json=json, headers=headers)
    assert response.status_code == status.HTTP_200_OK
    assert _get_tag_names(file.id).count('Аня') == 1
    assert set(_get_tag_names(file.id)) == {'a', 'b', 'Аня'}


@pytest.mark.usefixtures('apply_migrations')
def test_inactive_to_active_with_add_tags(client, created_storage):
    file = _add_file(
        os.path.join(created_storage.path, 'victim.jpg'),
        note='original note',
        status='inactive',
    )
    _add_tags(file.id, ['a', 'b'], created_storage.user_id)

    headers = {'X-USER-ID': str(created_storage.user_id)}
    data = CatalogFileRequest(
        ip='127.0.0.1', id=file.id, status='active', add_tags=['Аня']
    )
    response = client.post(
        '/storage/fileinfo', json=data.model_dump(mode='json'), headers=headers
    )
    assert response.status_code == status.HTTP_200_OK
    assert response.json()['result']['status'] == 'active'

    response = client.get(
        '/catalog/content', params={'storage_id': str(created_storage.id)}
    )
    assert response.status_code == status.HTTP_200_OK
    target = [f for f in response.json()['files'] if f['id'] == str(file.id)]
    assert len(target) == 1
    assert target[0]['note'] == 'original note'
    assert set(target[0]['tags']) == {'a', 'b', 'Аня'}
