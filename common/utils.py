import hmac
import os
from urllib.parse import urlparse
from uuid import UUID
from fastapi import Request

from fastapi import Header, HTTPException

from common.exceptions import Forbidden
from common.settings import settings


def get_db_file_path(dsn):
    parsed = urlparse(dsn)
    return os.path.normpath(parsed.path)


async def get_header_user_id(x_user_id: str = Header(None)):
    if not x_user_id:
        return None
    try:
        # Try to convert the header to a UUID
        return UUID(x_user_id)
    except ValueError as e:
        # The header is not a valid UUID
        raise HTTPException(status_code=400, detail=f'Invalid X-USER-ID header, {e}') from e


async def get_header_actor_id(
    x_actor_id: str = Header(None), x_user_id: str = Header(None)
) -> UUID | None:
    """Кто реально действует: X-ACTOR-ID, иначе X-USER-ID (или None).

    X-USER-ID — владелец хранилища (права проверяет API), X-ACTOR-ID — пользователь,
    от имени которого API делает запрос (автор тегов, личные описания/скрытия).
    """
    raw = x_actor_id or x_user_id
    if not raw:
        return None
    try:
        return UUID(raw)
    except ValueError as e:
        header = 'X-ACTOR-ID' if x_actor_id else 'X-USER-ID'
        raise HTTPException(status_code=400, detail=f'Invalid {header} header, {e}') from e


async def verify_api_key(x_api_key: str | None = Header(default=None, alias='X-API-Key')):
    """
    Проверка ключа сервиса для всех роутов (зависимость уровня приложения).
    Пустой API_KEY в настройках отключает проверку (нужно на время выкладки).
    """
    if not settings.API_KEY:
        return None
    if x_api_key is None or not hmac.compare_digest(x_api_key, settings.API_KEY):
        raise Forbidden(error_code='invalid_key', error_message='Неверный ключ сервиса')
    return None


def get_client_ip(request: Request) -> str:
    return request.client.host
