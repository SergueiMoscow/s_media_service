import enum
import uuid

from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import backref, relationship

from db.db import Base

LAZY_TYPE = 'selectin'
GUID = Uuid


class StringSize(Enum):
    LENGTH_FILE_NAME: int = 1024
    LENGTH_FILE_TYPE: int = 4
    LENGTH_FILE_DESCRIPTION: int = 255
    LENGTH_TAG: int = 30
    LENGTH_255: int = 255
    LENGTH_IP: int = 45
    LENGTH_STATUS: int = 16


class FileStatus(enum.Enum):
    ACTIVE = 'active'
    INACTIVE = 'inactive'


class Storage(Base):
    __tablename__ = 'storages'

    id = Column(GUID, nullable=False, default=uuid.uuid4, unique=True, primary_key=True)
    user_id = Column(GUID, nullable=False)  # Привязка к таблице из API service
    is_public = Column(Boolean, default=False)
    name = Column(String(255), nullable=False)
    path = Column(String(255), nullable=False)
    can_add = Column(Boolean, nullable=True, default=False)
    created_at = Column(DateTime, server_default=text('NOW()'))
    created_by = Column(GUID, nullable=False)
    # files = relationship('File', backref=backref('storage'), lazy=LAZY_TYPE)
    statistic = relationship('StorageStatistic', backref=backref('storage'), lazy=LAZY_TYPE)


class StorageStatistic(Base):
    __tablename__ = 'storage_statistic'

    id = Column(BigInteger, primary_key=True)
    storage_id = Column(GUID, ForeignKey('storages.id'), nullable=False)
    path = Column(String(StringSize.LENGTH_255), nullable=False)
    files_count = Column(Integer(), nullable=False)
    folders_count = Column(Integer(), nullable=False)
    size = Column(BigInteger(), nullable=False)
    created_at = Column(DateTime, server_default=text('NOW()'), comment='Record creation time')

    Index('idx_storage_statistic_path_created_at', path, created_at.desc())


class File(Base):
    __tablename__ = 'files'

    id = Column(GUID, nullable=False, default=uuid.uuid4, unique=True, primary_key=True)
    size = Column(BigInteger)
    name = Column(String(StringSize.LENGTH_FILE_NAME))
    type = Column(String(StringSize.LENGTH_FILE_TYPE))
    note = Column(String(StringSize.LENGTH_FILE_DESCRIPTION), nullable=True, default=None)
    # Ручной поворот фото по часовой стрелке: 0/90/180/270.
    rotation = Column(Integer, nullable=False, default=0, server_default=text('0'))
    is_public = Column(Boolean, nullable=False, default=False)
    status = Column(
        String(StringSize.LENGTH_STATUS),
        nullable=False,
        default=FileStatus.ACTIVE.value,
        server_default=text("'active'"),
    )
    # Автор текущего общего описания; NULL — владелец хранилища.
    note_created_by = Column(GUID, nullable=True)
    created = Column(DateTime, nullable=False, comment='File creation time')
    created_at = Column(DateTime, server_default=text('NOW()'), comment='Record creation time')
    tags = relationship('Tag', backref=backref('file', lazy=LAZY_TYPE), lazy=LAZY_TYPE)
    emoji = relationship('Emoji', backref='file', lazy=LAZY_TYPE)
    links = relationship('Link', backref='file', lazy=LAZY_TYPE)


class Tag(Base):
    __tablename__ = 'tags'

    id = Column(GUID, nullable=False, default=uuid.uuid4, unique=True, primary_key=True)
    file_id = Column(GUID, ForeignKey('files.id'), nullable=False)
    name = Column(String(StringSize.LENGTH_TAG))
    ip = Column(String(StringSize.LENGTH_IP))
    created_by = Column(GUID)  # Нет связи, т.к. пользователь из другой базы.
    created_at = Column(DateTime, server_default=text('NOW()'), comment='Record creation time')


class FileNote(Base):
    """Личное описание файла (проекция пользователя поверх files.note)."""

    __tablename__ = 'file_notes'
    __table_args__ = (UniqueConstraint('file_id', 'user_id', name='uq_file_notes_file_user'),)

    id = Column(GUID, nullable=False, default=uuid.uuid4, unique=True, primary_key=True)
    file_id = Column(GUID, ForeignKey('files.id', ondelete='CASCADE'), nullable=False)
    user_id = Column(GUID, nullable=False)  # Пользователь из БД API.
    note = Column(String(StringSize.LENGTH_FILE_DESCRIPTION), nullable=False)
    created_at = Column(DateTime, server_default=text('NOW()'))
    updated_at = Column(DateTime, server_default=text('NOW()'), onupdate=text('NOW()'))


class FileTagHide(Base):
    """Тег файла, скрытый пользователем «для себя»."""

    __tablename__ = 'file_tag_hides'
    __table_args__ = (
        UniqueConstraint('file_id', 'user_id', 'name', name='uq_file_tag_hides_file_user_name'),
    )

    id = Column(GUID, nullable=False, default=uuid.uuid4, unique=True, primary_key=True)
    file_id = Column(GUID, ForeignKey('files.id', ondelete='CASCADE'), nullable=False)
    user_id = Column(GUID, nullable=False)  # Пользователь из БД API.
    name = Column(String(StringSize.LENGTH_TAG), nullable=False)
    created_at = Column(DateTime, server_default=text('NOW()'))


class Emoji(Base):
    __tablename__ = 'emoji'

    id = Column(GUID, nullable=False, default=uuid.uuid4, unique=True, primary_key=True)
    file_id = Column(GUID, ForeignKey('files.id'), nullable=False)
    name = Column(String(StringSize.LENGTH_TAG))
    created_by = Column(GUID)  # Нет связи, т.к. пользователь из другой базы.
    ip = Column(String(StringSize.LENGTH_IP))
    created_at = Column(DateTime, server_default=text('NOW()'), comment='Record creation time')


class Link(Base):
    __tablename__ = 'links'
    id = Column(GUID, nullable=False, default=uuid.uuid4, unique=True, primary_key=True)
    file_id = Column(GUID, ForeignKey('files.id'), nullable=False)
    created_by = Column(GUID)  # Нет связи, т.к. пользователь из другой базы.
    created_at = Column(DateTime, server_default=text('NOW()'))
    expire_at = Column(DateTime, server_default=text('NOW()'))
