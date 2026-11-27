"""enlarge column sizes: ip, files.size, files.name, storage_statistic.size

Revision ID: c9d3f5a7b1e2
Revises: 3c7b9a2e1f4d
Create Date: 2026-11-27 00:00:00.000000

Расширяем типы колонок:
- ip (emoji, tags): 15 -> 45, чтобы влезал IPv6;
- files.size и storage_statistic.size: Integer -> BigInteger (файлы > 2 ГБ);
- files.name: 255 -> 1024 (абсолютный путь).

ВНИМАНИЕ (downgrade): обратное сужение может упасть на реальных данных,
если в колонках уже есть значения, не помещающиеся в старый тип
(IPv6 в ip, пути длиннее 255 символов в files.name, размеры > 2^31-1).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c9d3f5a7b1e2'
down_revision: Union[str, None] = '3c7b9a2e1f4d'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ip: 15 -> 45 (IPv6)
    op.alter_column(
        'emoji', 'ip',
        type_=sa.String(length=45),
        existing_type=sa.String(length=15),
    )
    op.alter_column(
        'tags', 'ip',
        type_=sa.String(length=45),
        existing_type=sa.String(length=15),
    )

    # размеры: Integer -> BigInteger (файлы > 2 ГБ)
    op.alter_column(
        'files', 'size',
        type_=sa.BigInteger(),
        existing_type=sa.Integer(),
    )
    op.alter_column(
        'storage_statistic', 'size',
        type_=sa.BigInteger(),
        existing_type=sa.Integer(),
    )

    # files.name: 255 -> 1024 (абсолютный путь)
    op.alter_column(
        'files', 'name',
        type_=sa.String(length=1024),
        existing_type=sa.String(length=255),
    )


def downgrade() -> None:
    op.alter_column(
        'files', 'name',
        type_=sa.String(length=255),
        existing_type=sa.String(length=1024),
    )
    op.alter_column(
        'storage_statistic', 'size',
        type_=sa.Integer(),
        existing_type=sa.BigInteger(),
    )
    op.alter_column(
        'files', 'size',
        type_=sa.Integer(),
        existing_type=sa.BigInteger(),
    )
    op.alter_column(
        'tags', 'ip',
        type_=sa.String(length=15),
        existing_type=sa.String(length=45),
    )
    op.alter_column(
        'emoji', 'ip',
        type_=sa.String(length=15),
        existing_type=sa.String(length=45),
    )
