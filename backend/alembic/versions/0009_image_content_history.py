"""保存每次替换前的影像引用，不改写已有对象。"""

import sqlalchemy as sa

from alembic import op

revision = "0009_image_content_history"
down_revision = "0008_image_upload_sessions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "image_file_content_history",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column(
            "image_file_id",
            sa.Integer(),
            sa.ForeignKey("image_files.id"),
            nullable=False,
        ),
        sa.Column("storage_bucket", sa.String(128), nullable=False),
        sa.Column("object_key", sa.String(500), nullable=False),
        sa.Column("storage_etag", sa.String(128)),
        sa.Column("file_size", sa.BigInteger(), nullable=False),
        sa.Column("file_hash", sa.String(64)),
        sa.Column("original_filename", sa.String(255), nullable=False),
        sa.Column("file_type", sa.String(32), nullable=False),
        sa.Column("mime_type", sa.String(100)),
        sa.Column("annotation_version", sa.BigInteger(), nullable=False),
        sa.Column("legacy_annotation", sa.JSON()),
        sa.Column("uploaded_at", sa.DateTime()),
        sa.Column("replaced_at", sa.DateTime(), nullable=False),
        sa.Column("replaced_by", sa.Integer(), sa.ForeignKey("users.id")),
        sa.Column("purge_after", sa.DateTime(), nullable=False),
        sa.Column("purged_at", sa.DateTime()),
        sa.UniqueConstraint(
            "image_file_id", "annotation_version", name="uq_content_history_revision"
        ),
    )
    op.create_index(
        "ix_content_history_retention",
        "image_file_content_history",
        ["purged_at", "purge_after"],
    )


def downgrade() -> None:
    op.drop_table("image_file_content_history")
