import asyncio
import logging
import os
import uuid
from io import BytesIO
from os.path import splitext
from pathlib import Path

from PIL import Image, ExifTags
from starlette.responses import FileResponse, StreamingResponse

from common.paths import safe_storage_path
from db.connector import AsyncSession
from repositories.catalog import get_file_by_name
from schemas.storage import FileGroup
from services.CacheManager import CacheManager
from services.range_requests import range_requests_response
from services.storages import get_storage_by_id_service
from services.video import (
    ensure_playable,
    extract_poster_sync,
    video_content_type,
)

logger = logging.getLogger(__name__)

# Поворот по часовой стрелке → транспонирование PIL (ROTATE_90 — против часовой).
_ROTATION_TRANSPOSE = {
    90: Image.Transpose.ROTATE_270,
    180: Image.Transpose.ROTATE_180,
    270: Image.Transpose.ROTATE_90,
}


def _apply_exif_orientation(img: Image.Image) -> Image.Image:
    try:
        orientation_tag = next(
            tag for tag, name in ExifTags.TAGS.items() if name == 'Orientation'
        )
        exif = img._getexif()
        if exif is None:
            return img
        orientation = exif.get(orientation_tag)
        if orientation == 3:
            return img.rotate(180, expand=True)
        if orientation == 6:
            return img.rotate(270, expand=True)
        if orientation == 8:
            return img.rotate(90, expand=True)
    except Exception as e:
        logger.warning('Error processing EXIF orientation: %s', e)
    return img


class ResponseFile:
    def __init__(
        self,
        filename: str,
        cache_manager: CacheManager | None = None,
        width: int | None = None,
        rotation: int = 0,
    ):
        self.filename = filename
        if cache_manager is None:
            cache_manager = CacheManager(self.filename)
        self.extension = splitext(filename)[1].lstrip('.').lower()
        self.group = FileGroup.get_group(self.extension)
        self.width = width
        self.rotation = rotation
        self.cache_manager = cache_manager

    async def get_preview(self) -> FileResponse | StreamingResponse:
        if self.group == FileGroup.IMAGE:
            return await self.get_resized_image()
        if self.group == FileGroup.VIDEO:
            return await self.generate_video_preview()
        return FileResponse(self.filename, media_type=f"{str(self.group)}/{self.get_media_type()}")

    async def get_file(
        self, range_header: str | None = None
    ) -> FileResponse | StreamingResponse:
        if self.group == FileGroup.IMAGE:
            return await self.get_resized_image()
        if self.group == FileGroup.VIDEO:
            return await self.get_video_file(range_header=range_header)
        return FileResponse(self.filename, media_type=f"{str(self.group)}/{self.get_media_type()}")

    async def get_original(
        self, range_header: str | None = None
    ) -> FileResponse | StreamingResponse:
        if self.group == FileGroup.IMAGE:
            if self.rotation:
                return await self.get_rotated_original()
            return FileResponse(self.filename, media_type=f'image/{self.get_media_type()}')
        if self.group == FileGroup.VIDEO:
            return await self.get_video_file(range_header=range_header)
        return FileResponse(self.filename, media_type=f"{str(self.group)}/{self.get_media_type()}")

    def get_media_type(self) -> str:
        if self.extension == 'jpg':
            return 'jpeg'
        if self.extension == 'tif':
            return 'tiff'
        return self.extension.lower()

    def _apply_rotation(self, img: Image.Image) -> Image.Image:
        transpose = _ROTATION_TRANSPOSE.get(self.rotation)
        if transpose is not None:
            return img.transpose(transpose)
        return img

    async def get_resized_image(self) -> FileResponse | StreamingResponse:
        if self.width and self.cache_manager.is_file_cached(width=self.width):
            cached_file = self.cache_manager.get_cached_file(width=self.width)
            return FileResponse(cached_file, media_type=f'image/{self.get_media_type()}')

        with Image.open(self.filename) as img:
            img = _apply_exif_orientation(img)
            img = self._apply_rotation(img)

            # Определение, нужно ли изменять размер изображения
            if self.width and img.width > self.width:
                ratio = self.width / img.width
                new_height = int(img.height * ratio)
                img = img.resize((self.width, new_height), Image.HAMMING)

            self.cache_manager.save_to_cache(img, self.width)

            byte_io = BytesIO()
            img.save(byte_io, format=self.get_media_type())
            byte_io.seek(0)  # перемещаем курсор в начало файла перед чтением

        return StreamingResponse(byte_io, media_type=f"image/{self.get_media_type()}")

    async def get_rotated_original(self) -> StreamingResponse:
        """Оригинал в полном размере с применённым ручным поворотом (без ресайза)."""
        with Image.open(self.filename) as img:
            img = _apply_exif_orientation(img)
            img = self._apply_rotation(img)
            if img.mode in ('RGBA', 'LA') or (img.mode == 'P' and 'transparency' in img.info):
                if self.get_media_type() in ('jpeg', 'jpg'):
                    img = img.convert('RGB')
            byte_io = BytesIO()
            img.save(byte_io, format=self.get_media_type())
            byte_io.seek(0)
        return StreamingResponse(byte_io, media_type=f'image/{self.get_media_type()}')

    async def generate_video_preview(self) -> FileResponse | StreamingResponse:
        if self.width and self.cache_manager.is_file_cached(width=self.width):
            cached_file = self.cache_manager.get_cached_file(width=self.width)
            return FileResponse(cached_file, media_type='image/jpeg')

        poster_path = os.path.join(
            self.cache_manager.cache_dir, f'{Path(self.filename).stem}.poster.jpg'
        )
        await asyncio.to_thread(extract_poster_sync, self.filename, poster_path)
        if not self.width:
            return FileResponse(poster_path, media_type='image/jpeg')

        with Image.open(poster_path) as img:
            if img.width > self.width:
                ratio = self.width / img.width
                img = img.resize((self.width, int(img.height * ratio)), Image.HAMMING)
            self.cache_manager.save_to_cache(img, self.width)
        return FileResponse(
            self.cache_manager.get_cached_file(width=self.width), media_type='image/jpeg'
        )

    async def get_video_file(self, range_header: str | None = None) -> StreamingResponse:
        playable_path = await ensure_playable(self.filename)
        content_type = (
            video_content_type(self.extension)
            if playable_path == self.filename
            else 'video/mp4'
        )
        return range_requests_response(
            playable_path, content_type=content_type, range_header=range_header
        )


async def get_storage_file_service(
    storage_id: uuid.UUID,
    folder: str,
    filename: str,
    width: int | None = None,
    preview: bool = True,
    range_header: str | None = None,
) -> StreamingResponse:
    storage = await get_storage_by_id_service(storage_id=storage_id)
    full_path = safe_storage_path(storage.path, folder, filename)
    cache_manager = CacheManager(full_path)
    rotation = 0
    if FileGroup.get_group(splitext(filename)[1].lstrip('.').lower()) == FileGroup.IMAGE:
        async with AsyncSession() as session:
            catalog_file = await get_file_by_name(session, full_path)
        if catalog_file is not None:
            rotation = catalog_file.rotation
    result = ResponseFile(
        filename=full_path,
        cache_manager=cache_manager,
        width=width,
        rotation=rotation,
    )
    if preview:
        return await result.get_preview()
    return await result.get_file(range_header=range_header)
