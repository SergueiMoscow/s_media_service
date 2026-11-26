import pytest
from starlette import status

from common.settings import settings


@pytest.mark.usefixtures('apply_migrations')
@pytest.mark.parametrize(
    'api_key, header_value, expected_status',
    [
        ('', None, status.HTTP_200_OK),  # пустой ключ — проверка выключена
        ('secret', 'secret', status.HTTP_200_OK),
        ('secret', 'wrong', status.HTTP_403_FORBIDDEN),
        ('secret', None, status.HTTP_403_FORBIDDEN),
    ],
)
def test_api_key_gate(client, monkeypatch, api_key, header_value, expected_status):
    monkeypatch.setattr(settings, 'API_KEY', api_key)
    headers = {'X-API-Key': header_value} if header_value is not None else {}
    response = client.get('/catalog/main', headers=headers)
    assert response.status_code == expected_status
    if expected_status == status.HTTP_403_FORBIDDEN:
        assert response.json()['error']['error_code'] == 'invalid_key'
