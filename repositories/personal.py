"""
Личные проекции метаданных (shared-users):
- file_notes — личное описание файла;
- file_tag_hides — теги файла, скрытые пользователем «для себя».
"""
import uuid
from collections import defaultdict
from typing import Iterable

from sqlalchemy import delete, select

from db.connector import AsyncSession
from db.models import FileNote, FileTagHide


async def get_personal_notes(
    session: AsyncSession, file_ids: Iterable[uuid.UUID], user_id: uuid.UUID | None
) -> dict[uuid.UUID, str]:
    file_ids = list(file_ids)
    if user_id is None or not file_ids:
        return {}
    result = await session.execute(
        select(FileNote.file_id, FileNote.note).where(
            FileNote.file_id.in_(file_ids), FileNote.user_id == user_id
        )
    )
    return {file_id: note for file_id, note in result.all()}


async def get_hidden_tags(
    session: AsyncSession, file_ids: Iterable[uuid.UUID], user_id: uuid.UUID | None
) -> dict[uuid.UUID, set[str]]:
    file_ids = list(file_ids)
    if user_id is None or not file_ids:
        return {}
    result = await session.execute(
        select(FileTagHide.file_id, FileTagHide.name).where(
            FileTagHide.file_id.in_(file_ids), FileTagHide.user_id == user_id
        )
    )
    hidden = defaultdict(set)
    for file_id, name in result.all():
        hidden[file_id].add(name)
    return dict(hidden)


async def upsert_personal_note(
    session: AsyncSession, file_id: uuid.UUID, user_id: uuid.UUID, note: str
) -> None:
    existing = await session.scalar(
        select(FileNote).where(FileNote.file_id == file_id, FileNote.user_id == user_id)
    )
    if existing is None:
        session.add(FileNote(file_id=file_id, user_id=user_id, note=note))
    else:
        existing.note = note
    await session.flush()


async def delete_personal_note(
    session: AsyncSession, file_id: uuid.UUID, user_id: uuid.UUID
) -> None:
    await session.execute(
        delete(FileNote).where(FileNote.file_id == file_id, FileNote.user_id == user_id)
    )


async def hide_tag(
    session: AsyncSession, file_id: uuid.UUID, user_id: uuid.UUID, name: str
) -> None:
    existing = await session.scalar(
        select(FileTagHide).where(
            FileTagHide.file_id == file_id,
            FileTagHide.user_id == user_id,
            FileTagHide.name == name,
        )
    )
    if existing is None:
        session.add(FileTagHide(file_id=file_id, user_id=user_id, name=name))
        await session.flush()


async def unhide_tag(
    session: AsyncSession, file_id: uuid.UUID, user_id: uuid.UUID, name: str
) -> None:
    await session.execute(
        delete(FileTagHide).where(
            FileTagHide.file_id == file_id,
            FileTagHide.user_id == user_id,
            FileTagHide.name == name,
        )
    )


async def delete_tag_hides(session: AsyncSession, file_id: uuid.UUID, name: str) -> None:
    """Тег удалён из общего слоя — скрытия этого тега у всех пользователей не нужны."""
    await session.execute(
        delete(FileTagHide).where(FileTagHide.file_id == file_id, FileTagHide.name == name)
    )


async def rename_tag_hides(
    session: AsyncSession, file_id: uuid.UUID, old: str, new: str
) -> None:
    """Переносит скрытия тега `old` на `new` (без дублей)."""
    hides = (
        await session.scalars(
            select(FileTagHide).where(
                FileTagHide.file_id == file_id, FileTagHide.name.in_([old, new])
            )
        )
    ).all()
    users_with_new = {hide.user_id for hide in hides if hide.name == new}
    for hide in hides:
        if hide.name != old:
            continue
        if hide.user_id in users_with_new:
            await session.delete(hide)
        else:
            hide.name = new
    await session.flush()
