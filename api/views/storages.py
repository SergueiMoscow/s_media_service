import uuid

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from common.exceptions import BadRequest, Forbidden, NotFound
from common.utils import get_header_user_id
from schemas.storage import (
    CreateStorage,
    CreateStorageResponse,
    StorageListResponse,
    StorageResponse,
    StorageUpdate,
)
from services.storages import (
    create_storage_service,
    delete_storage_service,
    get_list_storages_service,
    get_storage_by_id_service,
    update_storage_service,
)

router = APIRouter(prefix='/storages')


@router.post('/')
async def create_storage(
    new_storage: CreateStorage,
    x_user_id: uuid.UUID | None = Depends(get_header_user_id),
) -> CreateStorageResponse:
    if x_user_id is not None and new_storage.user_id != x_user_id:
        raise Forbidden(
            error_code='not_allowed',
            error_message=(
                f'Storage user_id {new_storage.user_id} '
                f'is not allowed for user {x_user_id}'
            ),
        )
    storage = await create_storage_service(new_storage)
    return CreateStorageResponse(new_storage_id=storage.id)


@router.get('/{storage_id}')
async def get_storage_by_id(storage_id: uuid.UUID) -> StorageResponse:
    storage = await get_storage_by_id_service(storage_id)
    return StorageResponse.model_validate(storage)


@router.patch('/{storage_id}', response_model=StorageResponse)
async def patch_storage(
    storage_id: uuid.UUID,
    update_data: StorageUpdate,
    x_user_id: uuid.UUID | None = Depends(get_header_user_id),
) -> StorageResponse:
    if x_user_id is not None and update_data.user_id != x_user_id:
        raise Forbidden(
            error_code='not_allowed',
            error_message=(
                f'Storage user_id {update_data.user_id} '
                f'is not allowed for user {x_user_id}'
            ),
        )
    storage = await update_storage_service(storage_id, update_data)
    if not storage:
        raise NotFound(error_message='Storage not found')
    return storage


@router.delete('/{storage_id}')
async def delete_storage(
    storage_id: uuid.UUID,
    x_user_id: uuid.UUID | None = Depends(get_header_user_id),
):
    result = await delete_storage_service(storage_id, user_id=x_user_id)
    return JSONResponse(content={'deleted': result})


@router.get('/')
async def get_list_storages(x_user_id: uuid.UUID | None = Depends(get_header_user_id)):
    if x_user_id is None:
        raise BadRequest(error_code='missing_user_id', error_message='Missing X-USER-ID header')
    results = await get_list_storages_service(user_id=x_user_id)
    return StorageListResponse(count=len(results), results=results)
