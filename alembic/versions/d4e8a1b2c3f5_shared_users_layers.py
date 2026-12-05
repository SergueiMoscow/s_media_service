"""shared-users: note author and personal layers (file_notes, file_tag_hides)

Revision ID: d4e8a1b2c3f5
Revises: c9d3f5a7b1e2
Create Date: 2026-12-05 12:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'd4e8a1b2c3f5'
down_revision: Union[str, None] = 'c9d3f5a7b1e2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('files', sa.Column('note_created_by', sa.Uuid(), nullable=True))

    op.create_table(
        'file_notes',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('file_id', sa.Uuid(), nullable=False),
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('note', sa.String(length=255), nullable=False),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('NOW()'), nullable=True),
        sa.Column('updated_at', sa.DateTime(), server_default=sa.text('NOW()'), nullable=True),
        sa.ForeignKeyConstraint(['file_id'], ['files.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('id'),
        sa.UniqueConstraint('file_id', 'user_id', name='uq_file_notes_file_user'),
    )

    op.create_table(
        'file_tag_hides',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('file_id', sa.Uuid(), nullable=False),
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('name', sa.String(length=30), nullable=False),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('NOW()'), nullable=True),
        sa.ForeignKeyConstraint(['file_id'], ['files.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('id'),
        sa.UniqueConstraint(
            'file_id', 'user_id', 'name', name='uq_file_tag_hides_file_user_name'
        ),
    )


def downgrade() -> None:
    op.drop_table('file_tag_hides')
    op.drop_table('file_notes')
    op.drop_column('files', 'note_created_by')
