import uuid
from datetime import datetime
from enum import Enum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from db.models import StringSize


class StorageUpdate(BaseModel):
    user_id: UUID
    name: str
    path: str
    key: str
    can_add: bool | None = None


class CreateStorage(StorageUpdate):
    name: str = Field(..., min_length=1, max_length=StringSize.LENGTH_255)
    created_by: UUID


class Pagination(BaseModel):
    page: int = 1
    per_page: int
    items: int


class CreateStorageResponse(BaseModel):
    new_storage_id: UUID


class StorageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    user_id: uuid.UUID
    name: str
    path: str
    can_add: bool | None = None
    created_at: datetime
    created_by: uuid.UUID


class StorageListResponse(BaseModel):
    count: int
    results: list[StorageResponse]


class FileGroup(Enum):
    VIDEO = (
        'video',
        [
            'mp4', 'm4v', 'mov', 'avi', 'mkv', 'webm', 'ogv',
            '3gp', 'wmv', 'mpg', 'mpeg', 'mts', 'm2ts', 'vob', 'ts',
        ],
    )
    IMAGE = ('image', ['tiff', 'tif', 'jpg', 'jpeg', 'png', 'bmp', 'gif', 'webp'])
    DOC = ('doc', ['doc', 'docx', 'txt'])

    def __init__(self, value, extensions):
        self._value_ = value
        self.extensions = extensions

    def match_extension(self, extension):
        return extension in self.extensions

    @classmethod
    def get_group(cls, extension):
        extension = extension.lower()
        for group in cls:
            if group.match_extension(extension):
                return group
        return None

    def __str__(self):
        return self.value


class MediaFilter(Enum):
    """Фильтр листинга: всё медиа / только фото / только видео."""

    ALL = 'all'
    PHOTO = 'photo'
    VIDEO = 'video'


def media_extensions() -> tuple[str, ...]:
    """Белый список расширений медиафайлов для листинга хранилища.

    Пустой MEDIA_EXTENSIONS в настройках — фото + видео из FileGroup.
    """
    from common.settings import settings

    raw = settings.MEDIA_EXTENSIONS.strip()
    if raw:
        return tuple(
            ext.strip().lstrip('.').lower() for ext in raw.split(',') if ext.strip()
        )
    return tuple(FileGroup.IMAGE.extensions + FileGroup.VIDEO.extensions)


class Emoji(Enum):
    HEART = 'heart'
    OK = 'ok'
    FIRE = 'fire'


class EmojiCount(BaseModel):
    name: Emoji
    quantity: int


class StorageFile(BaseModel):
    """
    Схема для информации о файле
    """

    name: str
    type: str  # extension
    full_path: str
    size: int
    created: datetime
    updated: datetime
    group: FileGroup | None = None
    duration: float | None = None  # Длительность видео в секундах (ffprobe)
    # Data from DB
    rotation: int = 0  # Ручной поворот фото: 0/90/180/270 (по часовой)
    note: str | None = None
    note_is_personal: bool = False
    is_public: bool = False
    tags: list[str] = []
    emoji: list[EmojiCount] = []


class Count(BaseModel):
    direct: int
    total: int


class Folder(BaseModel):
    """
    Схема для папки с файлами
    """

    name: str
    time: datetime | None = None
    size: int
    folders_count: Count = Field(...)
    files_count: Count = Field(...)
    folders: list['Folder'] = []
    files: list[StorageFile] = []


class StorageFolder(Folder):
    """
    Схема для папки с файлами с привязкой к хранилищу
    """
    storage_id: uuid.UUID
    storage_name: str
    created_by: uuid.UUID
    path: str  # Путь внутри хранилища


Folder.model_rebuild()
StorageFolder.model_rebuild()


class StorageSummaryResponse(BaseModel):
    results: list[StorageFolder]


class FolderContentResponse(BaseModel):
    results: StorageFolder
    pagination: Pagination
