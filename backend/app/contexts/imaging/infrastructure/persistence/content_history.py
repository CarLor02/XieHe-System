"""原图切换时保留的旧版本。"""

from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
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


class ImageFileContentHistory(Base):
    __tablename__ = "image_file_content_history"
    __table_args__ = (
        UniqueConstraint(
            "image_file_id", "annotation_version", name="uq_content_history_revision"
        ),
        Index("ix_content_history_retention", "purged_at", "purge_after"),
    )

    id: Mapped[int] = Column(BigInteger, primary_key=True)
    image_file_id: Mapped[int] = Column(
        Integer, ForeignKey("image_files.id"), nullable=False
    )
    storage_bucket: Mapped[str] = Column(String(128), nullable=False)
    object_key: Mapped[str] = Column(String(500), nullable=False)
    storage_etag: Mapped[str | None] = Column(String(128))
    file_size: Mapped[int] = Column(BigInteger, nullable=False)
    file_hash: Mapped[str | None] = Column(String(64))
    original_filename: Mapped[str] = Column(String(255), nullable=False)
    file_type: Mapped[str] = Column(String(32), nullable=False)
    mime_type: Mapped[str | None] = Column(String(100))
    annotation_version: Mapped[int] = Column(BigInteger, nullable=False)
    legacy_annotation: Mapped[dict[str, Any] | None] = Column(JSON(none_as_null=True))
    uploaded_at: Mapped[datetime | None] = Column(DateTime)
    replaced_at: Mapped[datetime] = Column(DateTime, nullable=False)
    replaced_by: Mapped[int | None] = Column(Integer, ForeignKey("users.id"))
    purge_after: Mapped[datetime] = Column(DateTime, nullable=False)
    purged_at: Mapped[datetime | None] = Column(DateTime)
