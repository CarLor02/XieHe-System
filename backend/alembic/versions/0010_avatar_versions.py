"""持久化头像上传绑定与被替换的旧头像。"""

import sqlalchemy as sa

from alembic import op

revision = "0010_avatar_versions"
down_revision = "0009_image_content_history"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "avatar_upload_sessions",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("upload_id", sa.String(512, collation="utf8mb4_bin"), nullable=False),
        sa.Column("storage_bucket", sa.String(128), nullable=False),
        sa.Column("object_key", sa.String(500), nullable=False),
        sa.Column("expected_size", sa.BigInteger(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("completed_at", sa.DateTime()),
        sa.Column("cancelled_at", sa.DateTime()),
        sa.UniqueConstraint("user_id", "upload_id", name="uq_avatar_user_upload"),
    )
    op.create_table(
        "avatar_content_history",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("storage_bucket", sa.String(128), nullable=False),
        sa.Column("object_key", sa.String(500), nullable=False),
        sa.Column("storage_etag", sa.String(128)),
        sa.Column("replaced_at", sa.DateTime(), nullable=False),
        sa.Column("purge_after", sa.DateTime(), nullable=False),
        sa.Column("purged_at", sa.DateTime()),
    )
    op.create_index(
        "ix_avatar_history_retention",
        "avatar_content_history",
        ["purged_at", "purge_after"],
    )


def downgrade() -> None:
    op.drop_table("avatar_content_history")
    op.drop_table("avatar_upload_sessions")
