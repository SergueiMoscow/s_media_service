import uuid
from datetime import datetime, date
from typing import List, Optional

from pydantic import BaseModel, field_validator, model_validator
from starlette import status

from common.settings import settings
from db.models import FileStatus
from schemas.storage import EmojiCount, Pagination


class CatalogFileRequest(BaseModel):
    """
    user_id: uuid.UUID
    ip: str
    id: uuid.UUID | None = None
    filename: str | None = None
    storage_id: uuid.UUID | None = None
    folder_path: str | None = None
    # Параметры элемента
    note: str | None = None
    is_public: bool = False
    tags: List[str] | None = None
    emoji: str | None = None
    """

    user_id: uuid.UUID | None = None  # Подставляется позже из header, поэтому None
    ip: str
    # Параметры идентификации
    # Либо id
    id: uuid.UUID | None = None
    # либо storage + folder + filename
    filename: str | None = None
    storage_id: uuid.UUID | None = None
    folder_path: str | None = None
    # Параметры элемента
    note: str | None = None
    is_public: bool | None = None  # None - не меняется.
    tags: List[str] | None = None
    add_tags: List[str] | None = None  # Только добавление: существующие теги не удаляются.
    emoji: str | None = None
    remove_tag: str | None = None
    status: FileStatus | None = None  # None - не меняется. active/inactive.

    @field_validator('folder_path')
    @classmethod
    def strip_folder_path(cls, value: str) -> str:
        if value is None:
            return value
        return value.lstrip('/')


class CatalogFileResponseResult(BaseModel):
    """
    То, что возвращаем на FrontEnd
    id: uuid.UUID
    is_public: bool | None = None
    note: str | None = None
    size: int | None = None  # При создании записи добавляется позже, в repository, поэтому None
    tags: list[str] = []
    emoji: list[EmojiCount] = []
    created_at: datetime = None
    """
    id: uuid.UUID
    type: str | None = None
    is_public: bool | None = None
    status: str | None = None
    note: str | None = None
    size: int | None = None  # При создании записи добавляется позже, в repository, поэтому None
    tags: list[str] = []
    emoji: list[EmojiCount] = []
    created_at: datetime = None


class CatalogFileResponse(BaseModel):
    status_code: int = status.HTTP_200_OK
    result: CatalogFileResponseResult


class ListCatalogFilesResponse(BaseModel):
    files: List[CatalogFileResponseResult]
    status_code: int = status.HTTP_200_OK


class ListCatalogFilesResponseWithPagination(BaseModel):
    files: List[CatalogFileResponseResult]
    status_code: int = status.HTTP_200_OK
    pagination: Pagination


class CreateTagParams(BaseModel):
    """
    Параметры для repositories/create_tag
    """

    file_id: uuid.UUID
    tag_name: str
    user_id: uuid.UUID
    ip: str


class CatalogContentRequest(BaseModel):
    page: int = 1
    per_page: int = settings.PER_PAGE
    date_from: date | None = None
    date_to: date | None = None
    search: str = ''
    tags: List[str] = []
    public: Optional[bool | str] = None
    sort: str = 'created_at'
    sort_direction: str = 'desc'
    readonly: bool = True  # По ссылке может быть readonly

    @field_validator('public', mode='before')
    @classmethod
    def parse_public(cls, v):
        if v == '':
            return None
        if isinstance(v, str):
            return v.lower() == 'true'
        return v


class FileUploadMetadata(BaseModel):
    note: Optional[str] = None
    tags: Optional[List[str]] = None  # уже список, а не строка
    is_public: bool = False
