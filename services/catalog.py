"""
Каталог - это инфо о файлах в БД.
Без привязки к storage.
    (Storage может быть найден по полному пути файла для проверки прав на изменение полей:
    note, is_public, или тегов)
Для связки с Front используется id (uuid) или storage_id + folder + filename
Ключ - полное имя файла с путём (для бэка)
Теоретически один файл может быть в нескольких storage (если они вложены), но за "правильный"
    берётся storage с самым длинным путём
"""
import asyncio
import datetime
import uuid
from collections import defaultdict
from typing import List, Tuple

from starlette.responses import FileResponse, StreamingResponse

from common.exceptions import BadRequest, Forbidden, NotFound
from common.paths import safe_storage_path
from common.settings import settings
from db import models
from db.connector import AsyncSession
from db.models import File
from repositories.catalog import (
    create_file,
    create_tag,
    delete_tag_by_file_id_and_tag_name,
    get_emoji_counts_by_file_id,
    get_emoji_counts_by_file_ids,
    get_file_by_id,
    get_file_by_name,
    get_file_tags,
    get_files_by_filter,
    get_files_by_ids,
    get_files_by_names,
    get_items_for_main_page,
    get_tags_by_file_id,
    get_tags_by_file_ids,
    get_tag_rows_in_storages,
    get_tags_in_storages,
    get_user_tags,
    patch_file,
    toggle_emoji, get_total_count_by_filter,
)
from repositories.personal import (
    delete_personal_note,
    get_hidden_tags,
    get_personal_notes,
    delete_tag_hides,
    hide_tag,
    rename_tag_hides,
    unhide_tag,
    upsert_personal_note,
)
from repositories.storages import find_storage_by_path, find_storages_by_path, get_storage_by_id
from schemas.catalog import (
    CatalogContentRequest,
    CatalogFileRequest,
    CatalogFileResponseResult,
    CreateTagParams,
    ListCatalogFilesResponse, ListCatalogFilesResponseWithPagination,
    TagRenameRequest,
)
from schemas.storage import EmojiCount, FileGroup, StorageFile, Pagination
from services.CacheManager import CacheManager
from services.storage_file import ResponseFile
from services.video import probe_duration_sync


class CatalogFileBase:
    def __init__(self):
        self.data: CatalogFileRequest | None = None
        self.file: models.File | None = None
        self.storage: models.Storage | None = None
        self.filename: str | None = None
        self.result: CatalogFileResponseResult | None = None

    @classmethod
    async def create(cls, data: CatalogFileRequest):
        """
        Метод создания объекта
        """
        self = cls()
        self.data = data
        await self.get_file()
        return self

    async def get_file(self):
        """
        Подгружает объект File в self.file или None
        """
        async with AsyncSession() as session:
            if self.data.id:
                self.file = await get_file_by_id(session, self.data.id)
                if self.file is None:
                    raise NotFound(
                        error_code='not_found',
                        error_message=f'File {self.data.id} not found',
                    )
                self.filename = self.file.name
            elif (
                self.data.filename
                and self.data.storage_id
                and isinstance(self.data.folder_path, str)
            ):
                # folder_path может быть '' если file в корне хранилища
                await self._get_storage()
                full_path = safe_storage_path(
                    self.storage.path, self.data.folder_path, self.data.filename
                )
                self.filename = full_path
                self.file = await get_file_by_name(session, full_path)
            else:
                raise BadRequest(error_message='file_add_data_service exception: no file id')
            if self.file:
                self.result = CatalogFileResponseResult(id=self.file.id)

    async def _get_storage(self):
        """
        Подгружает объект Storage в self.storage
        Нужен для проверки, может ли пользователь вносить изменения
        """
        if isinstance(self.data.storage_id, uuid.UUID):
            async with AsyncSession() as session:
                self.storage = await get_storage_by_id(session, self.data.storage_id)
                if self.storage is None:
                    raise NotFound(
                        error_code='not_found',
                        error_message=f'CatalogFileBase: storage {self.data.storage_id} not found',
                    )
                return self.storage
        async with AsyncSession() as session:
            self.storage = await find_storage_by_path(session, self.file.name)

        if not isinstance(self.storage, models.Storage):
            raise NotFound(
                error_message=f'CatalogFileBase: storage {self.data.storage_id} not found'
            )

        return self.storage

    async def _user_has_permission(self):
        """
        Менять note, is_public, tags, add_tags, remove_tag и status может только
        хозяин хранилища. emoji на существующий файл доступны всем.
        """
        if self.file is None:
            # Файла нет в БД: создавать запись может только владелец хранилища.
            async with AsyncSession() as session:
                storage = await get_storage_by_id(session, self.data.storage_id)
            return storage is not None and storage.user_id == self.data.user_id

        has_sensitive_fields = (
            self.data.note is not None
            or self.data.tags is not None
            or self.data.add_tags is not None
            or self.data.remove_tag is not None
            or self.data.is_public is not None
            or self.data.status is not None
            or self.data.rotation is not None
        )
        if not has_sensitive_fields:
            return True

        # Файл уже есть: владелец определяется по file.name, storage_id не участвует.
        async with AsyncSession() as session:
            storages = await find_storages_by_path(session, self.file.name)
        return any(storage.user_id == self.data.user_id for storage in storages)


class CatalogFileChange(CatalogFileBase):
    """
    Запись метаданных файла (shared-users, contracts/shared-users.md §4.3).

    `data.user_id` (X-USER-ID) — владелец хранилища (проверено в `_user_has_permission`),
    `data.actor_id` (X-ACTOR-ID) — кто реально действует. Если actor не владелец:
    - is_public и status='inactive' запрещены (403);
    - описание пишется в общий слой, если он пуст или actor его автор, иначе — в личный;
    - тег добавляется в общий слой (или снимается личное скрытие);
    - тег убирается из общего слоя, если actor его автор, иначе скрывается «для себя».
    """

    @property
    def actor_id(self) -> uuid.UUID | None:
        return self.data.actor_id or self.data.user_id

    @property
    def is_owner(self) -> bool:
        return self.actor_id == self.data.user_id

    async def change_data(self) -> CatalogFileResponseResult:
        if not await self._user_has_permission():
            raise Forbidden(
                error_code='not_allowed',
                error_message='File is not allowed for this user',
            )
        if not self.is_owner:
            self._check_guest_fields()
        await self._change_file()
        await self._change_tags()
        await self._change_emoji()
        return self.result

    def _check_guest_fields(self):
        """Поля, которые меняет только владелец хранилища."""
        if self.data.is_public is not None:
            raise Forbidden(
                error_code='not_allowed', error_message='Only storage owner can change is_public'
            )
        if self.data.status is not None and self.data.status != models.FileStatus.ACTIVE:
            raise Forbidden(
                error_code='not_allowed',
                error_message='Only storage owner can remove file from catalog',
            )

    def _note_goes_to_base(self) -> bool:
        if self.is_owner or self.file is None:
            return True
        return not self.file.note or self.file.note_created_by == self.actor_id

    async def _change_file(self):
        """
        Создаёт или меняет запись File (таблица files) и личное описание actor'а.
        Все проверки на добавление/изменение должны быть пройдены.
        """
        note = self.data.note
        base_note = note is not None and self._note_goes_to_base()
        note_author = None if self.is_owner or not note else self.actor_id
        rotation_changed = (
            self.data.rotation is not None
            and (self.file is None or self.file.rotation != self.data.rotation)
        )
        async with AsyncSession() as session:
            if self.file is None:
                self.file = await create_file(
                    session,
                    self.filename,
                    note if base_note else None,
                    self.data.is_public,
                    status=self.data.status.value if self.data.status is not None else None,
                    rotation=self.data.rotation,
                )
                if base_note:
                    self.file.note_created_by = note_author
            else:
                self.file = await patch_file(
                    session,
                    file_id=self.file.id,
                    note=note if base_note else None,
                    is_public=self.data.is_public if self.data.is_public is not None else None,
                    status=self.data.status.value if self.data.status is not None else None,
                    rotation=self.data.rotation,
                )
                if base_note:
                    self.file.note_created_by = note_author
            if rotation_changed:
                # Кэш превью не учитывает поворот — сбрасываем, иначе отдастся старый.
                CacheManager(self.file.name).invalidate_previews()
            if note is not None and self.actor_id is not None:
                if base_note or note == '':
                    await delete_personal_note(session, self.file.id, self.actor_id)
                else:
                    await upsert_personal_note(session, self.file.id, self.actor_id, note)
            personal = await get_personal_notes(session, [self.file.id], self.actor_id)
            await session.commit()
        personal_note = personal.get(self.file.id)
        self.result = CatalogFileResponseResult(
            id=self.file.id,
            note=personal_note if personal_note is not None else self.file.note,
            note_is_personal=personal_note is not None,
            note_created_by=self.file.note_created_by,
            type=self.file.type,
            is_public=self.file.is_public,
            status=self.file.status,
            rotation=self.file.rotation,
        )

    async def _change_tags(self):
        """
        Применяет операции с тегами и кладёт в self.result.tags итоговый список,
        видимый actor'у (общие теги минус его скрытые).

        - tags is not None — полный список (сравнивается с видимым набором).
        - add_tags — только добавление.
        - remove_tag — удаление одного тега, применяется после tags/add_tags.
        """
        async with AsyncSession() as session:
            self._base_tags = {
                tag.name: tag for tag in await get_file_tags(session, self.file.id, as_obj=True)
            }
            hidden = (await get_hidden_tags(session, [self.file.id], self.actor_id)).get(
                self.file.id, set()
            )
            self._visible = [name for name in self._base_tags if name not in hidden]

            if self.data.tags is not None:
                for name in self.data.tags:
                    await self._add_tag(session, name)
                for name in list(self._visible):
                    if name not in self.data.tags:
                        await self._remove_tag(session, name)

            for name in self.data.add_tags or []:
                await self._add_tag(session, name)

            if self.data.remove_tag is not None:
                await self._remove_tag(session, self.data.remove_tag)

            await session.commit()

        self.result.tags = self._visible

    async def _add_tag(self, session, name: str):
        """Есть в общем слое — снять личное скрытие, нет — создать (автор = actor)."""
        if name in self._visible:
            return
        if name in self._base_tags:
            await unhide_tag(session, self.file.id, self.actor_id, name)
        else:
            self._base_tags[name] = await create_tag(
                session,
                CreateTagParams(
                    file_id=self.file.id, tag_name=name, user_id=self.actor_id, ip=self.data.ip
                ),
            )
        self._visible.append(name)

    async def _remove_tag(self, session, name: str):
        """Владелец или автор — удалить из общего слоя, иначе скрыть «для себя»."""
        if name not in self._visible:
            return
        if self.is_owner or self._base_tags[name].created_by == self.actor_id:
            await delete_tag_by_file_id_and_tag_name(session, file_id=self.file.id, tag_name=name)
            await delete_tag_hides(session, self.file.id, name)
            del self._base_tags[name]
        else:
            await hide_tag(session, self.file.id, self.actor_id, name)
        self._visible.remove(name)

    async def _change_emoji(self):
        if self.data.emoji:
            async with AsyncSession() as session:
                await toggle_emoji(
                    session, self.file.id, self.data.emoji, self.data.ip, self.actor_id
                )
                await session.commit()
            async with AsyncSession() as session:
                self.result.emoji = await get_emoji_counts_by_file_id(session, self.file.id)
                await session.commit()


class CatalogFileRead(CatalogFileBase):
    def get_note(self) -> str | None:
        return None

    def get_tags(self) -> list[str]:
        return []

    def get_emoji(self) -> list[EmojiCount]:
        return []


async def file_add_data_service(data: CatalogFileRequest) -> CatalogFileResponseResult:
    if data.tags is not None and data.add_tags is not None:
        raise BadRequest(
            error_code='tags_conflict',
            error_message='tags and add_tags cannot be used together',
        )
    catalog_file_change = await CatalogFileChange.create(data)
    return await catalog_file_change.change_data()


async def get_file_data_from_catalog_by_fullname(filename: str) -> dict | None:
    async with AsyncSession() as session:
        file = await get_file_by_name(session, filename)
        if file is None:
            return None
        tags_tuples = await get_tags_by_file_id(session, file.id)
        emoji = await get_emoji_counts_by_file_id(session, file.id)
        tags = [tag_tuple[0] for tag_tuple in tags_tuples]
    return {
        'note': file.note,
        'is_public': file.is_public,
        'tags': tags,
        'emoji': emoji,
    }


async def get_files_data_from_catalog_by_names_list(
    storage_files: List[StorageFile], actor_id: uuid.UUID | None = None
):
    # Получаем все объекты списка
    model_files = await get_files_by_names_service([file.full_path for file in storage_files])
    # Создаем словарь {file.name: file}
    file_catalog_dict = {file.name: file for file in model_files}
    model_file_ids = [file.id for file in model_files]

    async with AsyncSession() as session:
        # Берем все перечисленные теги для файлов из file_catalog_data
        tags = await get_tags_by_file_ids(session, model_file_ids)
        # Берем все перечисленные эмодзи для файлов из file_catalog_data
        emoji_dict = await get_emoji_counts_by_file_ids(session, model_file_ids)
        personal_notes = await get_personal_notes(session, model_file_ids, actor_id)
        hidden_tags = await get_hidden_tags(session, model_file_ids, actor_id)

    tags_dict = defaultdict(list)

    for tag in tags:
        if tag.name not in hidden_tags.get(tag.file_id, ()):
            tags_dict[tag.file_id].append(tag.name)

    # Перебираем список nested_files и дополняем его свойствами
    for nf in storage_files:
        file_db = file_catalog_dict.get(nf.full_path)
        if file_db is not None:
            personal_note = personal_notes.get(file_db.id)
            nf.note = personal_note if personal_note is not None else file_db.note
            nf.note_is_personal = personal_note is not None
            nf.is_public = file_db.is_public
            nf.rotation = file_db.rotation
            nf.tags = tags_dict.get(file_db.id, [])
            nf.emoji = emoji_dict.get(file_db.id, [])

    return storage_files


async def apply_actor_projection(
    session: AsyncSession,
    results: List[CatalogFileResponseResult],
    actor_id: uuid.UUID | None,
) -> List[CatalogFileResponseResult]:
    """Личная проекция actor'а: личное описание поверх общего, минус скрытые теги."""
    if actor_id is None or not results:
        return results
    file_ids = [item.id for item in results]
    personal_notes = await get_personal_notes(session, file_ids, actor_id)
    hidden_tags = await get_hidden_tags(session, file_ids, actor_id)
    for item in results:
        personal_note = personal_notes.get(item.id)
        if personal_note is not None:
            item.note = personal_note
            item.note_is_personal = True
        hidden = hidden_tags.get(item.id)
        if hidden:
            item.tags = [name for name in item.tags if name not in hidden]
    return results


async def get_files_info_service(
    file_ids: List[uuid.UUID], actor_id: uuid.UUID | None = None
) -> List[CatalogFileResponseResult]:
    """
    Возвращает метаданные (note/tags/emoji/...) файлов каталога по списку files.id.
    Read-only: без проверки владельца и без фильтра по status.
    Проекция actor'а (личные описания/скрытые теги) и storage_id файла (shared-users).
    """
    async with AsyncSession() as session:
        files = await get_files_by_ids(session, file_ids)
        tags = await get_tags_by_file_ids(session, file_ids)

        tags_dict = defaultdict(list)
        for tag in tags:
            tags_dict[tag.file_id].append(tag.name)

        result = []
        for file in files:
            emoji = await get_emoji_counts_by_file_id(session, file.id)
            storage = await find_storage_by_path(session, file.name)
            duration = None
            if FileGroup.get_group(file.type or '') == FileGroup.VIDEO:
                duration = await asyncio.to_thread(probe_duration_sync, file.name)
            result.append(
                CatalogFileResponseResult(
                    id=file.id,
                    type=file.type,
                    note=file.note,
                    note_created_by=file.note_created_by,
                    tags=tags_dict.get(file.id, []),
                    is_public=file.is_public,
                    status=file.status,
                    rotation=file.rotation,
                    duration=duration,
                    size=file.size,
                    emoji=emoji,
                    created_at=file.created_at,
                    storage_id=storage.id if storage is not None else None,
                )
            )
        await apply_actor_projection(session, result, actor_id)
    return result


async def get_user_tags_service(user_id: uuid.UUID) -> List[str]:
    async with AsyncSession() as session:
        return await get_user_tags(session, user_id)


async def get_storages_tags_service(storage_ids: List[uuid.UUID]) -> List[str]:
    """Различные имена тегов на файлах хранилищ (shared-users §4.5)."""
    async with AsyncSession() as session:
        storages = [await get_storage_by_id(session, storage_id) for storage_id in storage_ids]
        return await get_tags_in_storages(session, [s for s in storages if s is not None])


async def rename_tag_service(
    data: TagRenameRequest, actor_id: uuid.UUID | None
) -> int:
    """
    Переименовывает тег на файлах хранилищ `data.storage_ids` (shared-users §4.5).

    Владелец хранилищ (все хранилища принадлежат actor'у) — без ограничений. Иначе actor
    должен быть автором всех строк тега в этих хранилищах (403 not_author). Если на файле
    уже есть новый тег — старая строка удаляется (без дублей).
    """
    async with AsyncSession() as session:
        storages = []
        for storage_id in data.storage_ids:
            storage = await get_storage_by_id(session, storage_id)
            if storage is None:
                raise NotFound(
                    error_code='not_found', error_message=f'Storage {storage_id} not found'
                )
            storages.append(storage)
        if data.old == data.new or not storages:
            return 0
        is_owner = actor_id is not None and all(s.user_id == actor_id for s in storages)
        tags = await get_tag_rows_in_storages(session, storages, data.old)
        if not is_owner and any(tag.created_by != actor_id for tag in tags):
            raise Forbidden(
                error_code='not_author',
                error_message='Tag can be renamed only by storage owner or its sole author',
            )
        renamed = 0
        for tag in tags:
            duplicate = await get_file_tags(session, tag.file_id)
            if data.new in duplicate:
                await session.delete(tag)
            else:
                tag.name = data.new
            await rename_tag_hides(session, tag.file_id, data.old, data.new)
            renamed += 1
        await session.commit()
    return renamed


class ListCatalogFileResponse:
    def __init__(self):
        self.storage_id: uuid.UUID | None = None
        self.params: CatalogContentRequest | None = None
        self.response_result = None
        self.response_pagination = None
        self.actor_id: uuid.UUID | None = None

    async def get_files(
            self,
            storage_id: uuid.UUID,
            params: CatalogContentRequest,
            actor_id: uuid.UUID | None = None,
    ) -> Tuple[List[CatalogFileResponseResult], Pagination]:
        self.storage_id = storage_id
        self.params = params
        self.actor_id = actor_id
        async with AsyncSession() as session:
            files_list = await get_files_by_filter(session, storage_id, params, actor_id)
            result = await self._convert_files_to_catalog_file_response_result(session, files_list)
            await apply_actor_projection(session, result, actor_id)
        pagination = await self._create_pagination()
        return result, pagination

    async def _convert_files_to_catalog_file_response_result(
        self,
        session: AsyncSession,
        files: List[File]
    ) -> List[CatalogFileResponseResult]:
        result = []
        for file in files:
            emoji_count = await get_emoji_counts_by_file_id(session, file.id)
            duration = None
            if FileGroup.get_group(file.type or '') == FileGroup.VIDEO:
                duration = await asyncio.to_thread(probe_duration_sync, file.name)
            result.append(CatalogFileResponseResult(
                id=file.id,
                is_public=file.is_public,
                status=file.status,
                type=file.type,
                note=file.note,
                note_created_by=file.note_created_by,
                rotation=file.rotation,
                duration=duration,
                size=file.size,
                tags=[tag.name for tag in file.tags],
                emoji=emoji_count,
                created_at=file.created_at
            ))
        self.response_result = result
        return result

    async def _create_pagination(self) -> Pagination:
        async with AsyncSession() as session:
            total_items = await get_total_count_by_filter(
                session, self.storage_id, self.params, self.actor_id
            )
        self.response_pagination = Pagination(
            page=self.params.page,
            per_page=self.params.per_page,
            items=total_items
        )
        return self.response_pagination


async def get_items_for_main_page_service(
    created_before: datetime.datetime = None, **kwargs
) -> ListCatalogFilesResponse:
    async with AsyncSession() as session:
        files = await get_items_for_main_page(session, created_before=created_before, **kwargs)
        result = []
        for file in files:
            emoji_count = await get_emoji_counts_by_file_id(session, file.id)
            tags = await get_tags_by_file_id(session, file.id)
            result_file = CatalogFileResponseResult(
                id=file.id,
                is_public=file.is_public,
                status=file.status,
                note=file.note,
                type=file.type,
                rotation=file.rotation,
                size=file.size,
                tags=[tag.name for tag in tags],
                emoji=emoji_count,
                created_at=file.created_at,
            )
            result.append(result_file)
        return ListCatalogFilesResponse(files=result)


async def get_catalog_file_service(file_id: uuid.UUID, width: int = settings.PREVIEW_WIDTH):
    async with AsyncSession() as session:
        file = await get_file_by_id(session, file_id=file_id)
    result = ResponseFile(
        filename=file.name,
        cache_manager=CacheManager(file.name),
        width=width,
        rotation=file.rotation,
    )
    return await result.get_preview()


async def get_catalog_original_file_service(
    file_id: uuid.UUID, range_header: str | None = None
) -> FileResponse | StreamingResponse:
    async with AsyncSession() as session:
        file = await get_file_by_id(session, file_id=file_id)
    if file is None:
        raise NotFound(error_message=f'File {file_id} not found')
    result = ResponseFile(
        filename=file.name,
        cache_manager=CacheManager(file.name),
        rotation=file.rotation,
    )
    return await result.get_original(range_header=range_header)


async def get_files_by_names_service(file_names: list):
    async with AsyncSession() as session:
        return await get_files_by_names(session=session, file_names=file_names)
