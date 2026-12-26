from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.concurrency import run_in_threadpool

from lat.application.measurement_service import health_status, load_measurement_models, measure_image
from lat.interfaces.http.schemas import AnnotationsResponse, MeasurementRequest
from shared.infrastructure.image_io import decode_image_bytes
from shared.infrastructure.object_storage import ImageDownloadError, fetch_image_bytes


@asynccontextmanager
async def lifespan(_: FastAPI):
    load_measurement_models()
    yield


app = FastAPI(
    title="LAT Spine Analysis API",
    description="Lateral X-ray AI measurement service",
    version="1.0.0",
    lifespan=lifespan,
)

@app.get("/health")
async def health_check():
    health = health_status()
    if health["status"] == "unavailable":
        raise HTTPException(status_code=503, detail=health)
    return health


@app.post("/api/measurement", response_model=AnnotationsResponse, response_model_exclude_none=True)
async def measure_object(request: MeasurementRequest):
    try:
        image_bytes = await run_in_threadpool(fetch_image_bytes, request.image_url)
        image = decode_image_bytes(image_bytes)
        return measure_image(image, request.image_id or "lateral_spine")
    except ImageDownloadError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
