"""头像分片会话与历史对象。"""

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped

from app.shared.database.sqlalchemy import Base


class AvatarUpload(Base):
    __tablename__ = "avatar_upload_sessions"
    __table_args__ = (
        UniqueConstraint("user_id", "upload_id", name="uq_avatar_user_upload"),
    )

    id: Mapped[int] = Column(BigInteger, primary_key=True)
    user_id: Mapped[int] = Column(Integer, ForeignKey("users.id"), nullable=False)
    upload_id: Mapped[str] = Column(
        String(512, collation="utf8mb4_bin"), nullable=False
    )
    storage_bucket: Mapped[str] = Column(String(128), nullable=False)
    object_key: Mapped[str] = Column(String(500), nullable=False)
    expected_size: Mapped[int] = Column(BigInteger, nullable=False)
    expires_at: Mapped[datetime] = Column(DateTime, nullable=False)
    completed_at: Mapped[datetime | None] = Column(DateTime)
    cancelled_at: Mapped[datetime | None] = Column(DateTime)


class AvatarContentHistory(Base):
    __tablename__ = "avatar_content_history"
    __table_args__ = (Index("ix_avatar_history_retention", "purged_at", "purge_after"),)

    id: Mapped[int] = Column(BigInteger, primary_key=True)
    user_id: Mapped[int] = Column(Integer, ForeignKey("users.id"), nullable=False)
    storage_bucket: Mapped[str] = Column(String(128), nullable=False)
    object_key: Mapped[str] = Column(String(500), nullable=False)
    storage_etag: Mapped[str | None] = Column(String(128))
    replaced_at: Mapped[datetime] = Column(DateTime, nullable=False)
    purge_after: Mapped[datetime] = Column(DateTime, nullable=False)
    purged_at: Mapped[datetime | None] = Column(DateTime)
