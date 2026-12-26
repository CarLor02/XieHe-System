"""FastAPI adapter for report-text generation."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status

from app.contexts.access_control.application import AccessPrincipal
from app.contexts.access_control.interface.http.v1.dependencies import (
    get_current_active_user,
)
from app.contexts.reports.application import ReportGenerationApplicationService
from app.contexts.reports.domain import ReportMeasurement, UnsupportedExamType
from app.core.system.response import ApiResponse, success_response
from app.shared.logging import LogLevel, logger

from ..dependencies import get_report_generation_service
from ..schemas import GenerateReportRequest
from ..schemas.generation import GeneratedReportResult

router = APIRouter()


@router.post(
    "/generate",
    summary="生成分析报告",
    response_model=ApiResponse[GeneratedReportResult],
    operation_id="generate_report",
)
async def generate_report(
    request: GenerateReportRequest,
    _: AccessPrincipal = Depends(get_current_active_user),
    service: ReportGenerationApplicationService = Depends(
        get_report_generation_service
    ),
) -> dict[str, object]:
    """Generate an AP or lateral report from supplied measurements."""

    try:
        generated = service.generate(
            exam_type=request.examType,
            measurements=[
                ReportMeasurement(
                    type=measurement.type,
                    value=measurement.value,
                    description=measurement.description,
                )
                for measurement in request.measurements
            ],
        )
        logger.emit_event(
            LogLevel.INFO,
            message="成功生成报告",
            metadata={"image_id": request.imageId},
        )
        return success_response(
            data={
                "report": generated.report,
                "generatedAt": generated.generated_at,
            },
            message="报告生成成功",
        )
    except UnsupportedExamType as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except HTTPException:
        raise
    except Exception as exc:
        logger.emit_event(LogLevel.ERROR, message="生成报告失败", error=exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"生成报告失败: {exc}",
        ) from exc
