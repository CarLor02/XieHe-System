"""SQLAlchemy persistence adapter for asynchronous AI task execution."""

from collections.abc import Callable
from datetime import datetime
from typing import Any, cast

from sqlalchemy.orm import Session

from app.contexts.imaging.application import (
    AnnotationApplicationService,
    ImageVisibilityApplicationService,
)
from app.contexts.imaging.application.ai_annotation_mapper import (
    build_annotation_from_ai_response,
)
from app.contexts.imaging.application.dto import AiImageReference, AiTaskEvent
from app.contexts.imaging.application.ports import ImageImportBatchRecord
from app.contexts.imaging.domain import (
    AITaskStatusEnum,
    AnnotationMutationReason,
    AnnotationSource,
    ImageFileStatusEnum,
    ImageImportAiStatus,
)
from app.shared.database import SessionLocal

from .access_scope import SqlAlchemyImageVisibilityRepository
from .ai_task_models import AITask
from .annotation_repository import SqlAlchemyAnnotationRepository
from .image_file_models import ImageFile
from .image_import_models import ImageImportBatch, ImageImportItem
from .image_import_repository import SqlAlchemyImageImportRepository


class SqlAlchemyAiTaskExecutionRepository:
    def __init__(self, session_factory: Callable[[], Session] = SessionLocal) -> None:
        self._session_factory = session_factory

    def claim(self, event: AiTaskEvent) -> AiImageReference | None:
        db = self._session_factory()
        try:
            records = self._lock_current(db, event, claiming=True)
            if records is None:
                return None
            task, item, image = records
            task.status = AITaskStatusEnum.RUNNING
            task.started_at = task.started_at or datetime.now()
            task.attempt_count = (task.attempt_count or 0) + 1
            task.progress = 10
            item.ai_status = ImageImportAiStatus.RUNNING.value
            item.error_message = None
            image.status = ImageFileStatusEnum.PROCESSING
            self._refresh_batch(db, item)
            source = AiImageReference(
                id=image.id,
                storage_bucket=image.storage_bucket,
                object_key=image.object_key,
                description=image.description,
            )
            db.commit()
            return source
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def mark_success(self, event: AiTaskEvent, response: dict[str, Any]) -> None:
        db = self._session_factory()
        try:
            records = self._lock_current(db, event)
            if records is None:
                return
            task, item, image = records
            self._write_annotation(
                db,
                image,
                response=response,
                actor_id=event.requested_by,
            )
            task.status = AITaskStatusEnum.COMPLETED
            task.progress = 100
            task.result = response
            task.completed_at = datetime.now()
            task.error_message = None
            item.ai_status = ImageImportAiStatus.SUCCEEDED.value
            item.error_message = None
            item.updated_at = datetime.now()
            self._refresh_batch(db, item)
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def mark_retry(self, event: AiTaskEvent, error: str) -> None:
        self._record_error(event, error, retry=True)

    def mark_failed(self, event: AiTaskEvent, error: str) -> None:
        self._record_error(event, error, retry=False)

    def _record_error(self, event: AiTaskEvent, error: str, *, retry: bool) -> None:
        with self._session_factory() as db:
            records = self._lock_current(db, event)
            if records is None:
                return
            task, item, image = records
            task.status = AITaskStatusEnum.PENDING if retry else AITaskStatusEnum.FAILED
            task.error_message = error
            if not retry:
                task.completed_at = datetime.now()
            item.ai_status = (
                ImageImportAiStatus.QUEUED.value
                if retry
                else ImageImportAiStatus.FAILED.value
            )
            item.error_message = error
            image.status = (
                ImageFileStatusEnum.UPLOADED if retry else ImageFileStatusEnum.FAILED
            )
            self._refresh_batch(db, item)
            db.commit()

    def _lock_current(
        self, db: Session, event: AiTaskEvent, *, claiming: bool = False
    ) -> tuple[AITask, ImageImportItem, ImageFile] | None:
        # 领取、成功、失败与重试共用同一版本检查。旧消息和重复回调都不能修改新图。
        task = (
            db.query(AITask)
            .filter_by(
                task_id=event.task_id,
                image_file_id=event.image_file_id,
                batch_item_id=event.batch_item_id,
                is_deleted=False,
            )
            .with_for_update()
            .first()
        )
        if task is None or not (
            task.status == AITaskStatusEnum.RUNNING
            or (claiming and task.status == AITaskStatusEnum.PENDING)
        ):
            return None
        item = (
            db.query(ImageImportItem)
            .filter_by(
                id=event.batch_item_id,
                image_file_id=event.image_file_id,
            )
            .with_for_update()
            .first()
        )
        image = (
            db.query(ImageFile)
            .filter_by(id=event.image_file_id)
            .with_for_update()
            .first()
        )
        if item is None or image is None:
            return None
        source = task.input_parameters or {}
        if (
            image.is_deleted
            or source.get("source_object_key") != image.object_key
            or source.get("source_annotation_version") != image.annotation_version
            or source.get("source_description") != image.description
        ):
            # 单独更改检查类型不会重设 PROCESSING。只释放本任务仍占用的原版本。
            if (
                task.status == AITaskStatusEnum.RUNNING
                and not image.is_deleted
                and image.status == ImageFileStatusEnum.PROCESSING
                and source.get("source_object_key") == image.object_key
                and source.get("source_annotation_version") == image.annotation_version
            ):
                image.status = ImageFileStatusEnum.UPLOADED
            task.status = AITaskStatusEnum.CANCELLED
            task.completed_at = datetime.now()
            task.error_message = "原图或标注已变化，已取消旧测量任务"
            item.error_message = task.error_message
            item.ai_status = ImageImportAiStatus.FAILED.value
            self._refresh_batch(db, item)
            db.commit()
            return None
        return task, item, image

    @staticmethod
    def _refresh_batch(db: Session, item: ImageImportItem) -> None:
        batch = (
            db.query(ImageImportBatch)
            .filter(ImageImportBatch.id == item.batch_id)
            .first()
        )
        if batch is not None:
            SqlAlchemyImageImportRepository(db).refresh_batch_status(
                cast(ImageImportBatchRecord, batch)
            )

    @staticmethod
    def _write_annotation(
        db: Session,
        image: ImageFile,
        *,
        response: dict[str, Any],
        actor_id: int,
    ) -> None:
        repository = SqlAlchemyAnnotationRepository(db)
        locked_image = repository.get_for_update(image.id)
        if locked_image is None:
            raise ValueError(f"影像文件不存在: {image.id}")
        annotation = build_annotation_from_ai_response(
            image_file_id=locked_image.id,
            patient_id=locked_image.patient_id,
            exam_type=locked_image.description,
            ai_response=response,
        )
        AnnotationApplicationService(
            repository,
            ImageVisibilityApplicationService(SqlAlchemyImageVisibilityRepository(db)),
        ).save_locked_image(
            image=locked_image,
            actor_id=actor_id,
            annotation=annotation,
            source=AnnotationSource.AI,
            reason=AnnotationMutationReason.AI_IMPORT,
        )
