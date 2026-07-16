import logging
import time
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .ai import explain
from .analysis import analyze
from .astronomy.fits_models import FitsInspection, FitsPipelineResult, PipelineLesson
from .astronomy.fits_pipeline import inspect_fits, pipeline_lesson, run_pipeline
from .config import get_settings
from .schemas import AIConfig, AIInsight, AIStatus, AnalysisResult, Question

settings = get_settings()
app = FastAPI(title="AstroData AI API", version="2.0.0", description="Análisis astronómico reproducible y educativo")
app.add_middleware(CORSMiddleware, allow_origins=[settings.frontend_url, "http://localhost:5173"], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])
RESULTS: dict[str, AnalysisResult] = {}


@app.middleware("http")
async def request_context(request: Request, call_next):
    request_id = request.headers.get("x-request-id", str(uuid4()))
    started = time.perf_counter()
    response = await call_next(request)
    response.headers["x-request-id"] = request_id
    response.headers["x-content-type-options"] = "nosniff"
    response.headers["x-frame-options"] = "DENY"
    logging.info("request method=%s path=%s status=%s duration_ms=%.2f id=%s", request.method, request.url.path, response.status_code, (time.perf_counter()-started)*1000, request_id)
    return response


@app.exception_handler(ValueError)
async def value_error(_: Request, exc: ValueError):
    return JSONResponse(status_code=422, content={"detail": str(exc)})


@app.get("/health")
def health():
    return {"status": "healthy", "version": app.version, "openai_configured": bool(settings.openai_api_key)}


@app.get("/ready")
def ready():
    return {"status": "ready"}


async def _read_uploads(files: list[UploadFile] | None) -> list[tuple[str, bytes]]:
    collected: list[tuple[str, bytes]] = []
    total_limit = settings.max_upload_size_mb * 1024 * 1024 * 20
    total = 0
    for upload in files or []:
        content = await upload.read(settings.max_upload_size_mb * 1024 * 1024 + 1)
        if len(content) > settings.max_upload_size_mb * 1024 * 1024:
            raise HTTPException(413, f"{upload.filename} supera {settings.max_upload_size_mb} MB")
        total += len(content)
        if total > total_limit:
            raise HTTPException(413, "El conjunto de archivos supera el límite de la sesión")
        collected.append((upload.filename or "observation.fits", content))
    return collected


@app.post("/api/v1/analyze", response_model=AnalysisResult)
async def upload_and_analyze(
    file: UploadFile = File(...),
    mode: str = Form("advanced"),
    anomaly_method: str = Form("robust_zscore"),
    threshold: float = Form(3.5),
):
    data = await file.read(settings.max_upload_size_mb * 1024 * 1024 + 1)
    if len(data) > settings.max_upload_size_mb * 1024 * 1024:
        raise HTTPException(413, f"El archivo supera {settings.max_upload_size_mb} MB")
    result = analyze(file.filename or "unknown", data, mode=mode, anomaly_method=anomaly_method, threshold=threshold)
    RESULTS[result.id] = result
    return result


@app.post("/api/v1/fits/inspect", response_model=FitsInspection)
async def inspect_fits_endpoint(file: UploadFile = File(...)):
    content = await file.read(settings.max_upload_size_mb * 1024 * 1024 + 1)
    if len(content) > settings.max_upload_size_mb * 1024 * 1024:
        raise HTTPException(413, f"El archivo supera {settings.max_upload_size_mb} MB")
    return inspect_fits(file.filename or "observation.fits", content)


@app.post("/api/v1/fits/pipeline", response_model=FitsPipelineResult)
async def fits_pipeline_endpoint(
    science_files: list[UploadFile] = File(...),
    bias_files: list[UploadFile] | None = File(None),
    dark_files: list[UploadFile] | None = File(None),
    flat_files: list[UploadFile] | None = File(None),
    hdu_index: int = Form(0), detection_sigma: float = Form(5.0), fwhm: float = Form(3.0),
    aperture_radius: float = Form(4.0), gain: float = Form(1.0), read_noise: float = Form(5.0),
    target_ra: float | None = Form(None), target_dec: float | None = Form(None),
    observatory_longitude: float | None = Form(None), observatory_latitude: float | None = Form(None),
    observatory_height: float | None = Form(None), catalog_provider: str = Form("none"),
    catalog_radius_arcmin: float = Form(3.0),
):
    science = await _read_uploads(science_files)
    biases = await _read_uploads(bias_files)
    darks = await _read_uploads(dark_files)
    flats = await _read_uploads(flat_files)
    return run_pipeline(
        science, biases, darks, flats, hdu_index, detection_sigma, fwhm, aperture_radius,
        gain, read_noise, target_ra, target_dec, observatory_longitude, observatory_latitude,
        observatory_height, catalog_provider, catalog_radius_arcmin,
    )


@app.get("/api/v1/fits/demo-professional", response_model=FitsPipelineResult)
def fits_professional_demo():
    directory = Path(__file__).parents[2] / "sample-data" / "fits-professional"
    load = lambda pattern: [(path.name, path.read_bytes()) for path in sorted(directory.glob(pattern))]
    return run_pipeline(
        load("science-*.fits"), load("bias-*.fits"), load("dark-*.fits"), load("flat-*.fits"),
        hdu_index=0, detection_sigma=5, fwhm=3.5, aperture_radius=5, gain=1.7, read_noise=4.2,
        target_ra=120, target_dec=-30, observatory_longitude=-70.403,
        observatory_latitude=-24.625, observatory_height=2635, catalog_provider="none",
    )


@app.get("/api/v1/education/fits-pipeline", response_model=PipelineLesson)
def fits_pipeline_education(language: str = Query("es", pattern="^(es|en)$")):
    return pipeline_lesson(language)


@app.get("/api/v1/analyses/{analysis_id}", response_model=AnalysisResult)
def get_analysis(analysis_id: str):
    if analysis_id not in RESULTS:
        raise HTTPException(404, "Análisis no encontrado")
    return RESULTS[analysis_id]


@app.post("/api/v1/analyses/{analysis_id}/insight", response_model=AIInsight)
def insight(analysis_id: str, payload: Question):
    if analysis_id not in RESULTS:
        raise HTTPException(404, "Análisis no encontrado")
    try:
        return explain(RESULTS[analysis_id], payload.question, payload.level)
    except Exception as exc:
        logging.exception("AI insight failed")
        raise HTTPException(503, "La explicación con IA no está disponible; el análisis científico permanece accesible") from exc


@app.get("/api/v1/ai/status", response_model=AIStatus)
def ai_status():
    configured = bool(settings.openai_api_key)
    return AIStatus(
        configured=configured, model=settings.openai_model, reasoning_effort=settings.openai_reasoning_effort,
        key_origin="sesión segura del backend" if configured else "sin configurar",
        message="Copiloto OpenAI listo" if configured else "El motor local funciona; añade una clave para activar explicaciones generativas.",
    )


@app.post("/api/v1/ai/config", response_model=AIStatus)
def configure_ai(payload: AIConfig):
    if settings.app_env not in {"development", "test"}:
        raise HTTPException(403, "La configuración desde la interfaz solo está disponible en desarrollo")
    settings.openai_api_key = payload.api_key
    settings.openai_model = payload.model
    return AIStatus(
        configured=True, model=settings.openai_model, reasoning_effort=settings.openai_reasoning_effort,
        key_origin="memoria de esta sesión", message="Clave guardada solo en memoria; se eliminará al reiniciar el backend.",
    )


@app.delete("/api/v1/ai/config", response_model=AIStatus)
def clear_ai_config():
    settings.openai_api_key = ""
    return AIStatus(
        configured=False, model=settings.openai_model, reasoning_effort=settings.openai_reasoning_effort,
        key_origin="sin configurar", message="Clave eliminada. El motor educativo local continúa disponible.",
    )


@app.post("/api/v1/ai/test")
def test_ai_connection():
    if not settings.openai_api_key:
        raise HTTPException(409, "Configura una clave antes de probar la conexión")
    try:
        from openai import OpenAI
        client = OpenAI(api_key=settings.openai_api_key, timeout=settings.openai_timeout_seconds, max_retries=0)
        response = client.responses.create(model=settings.openai_model, input="Responde únicamente: conexión lista", max_output_tokens=40)
        return {"ok": True, "model": settings.openai_model, "message": response.output_text or "Conexión aceptada"}
    except Exception as exc:
        logging.warning("OpenAI connection test failed: %s", type(exc).__name__)
        raise HTTPException(503, "OpenAI rechazó la conexión. Verifica la clave, el modelo y el saldo del proyecto.") from exc


@app.get("/api/v1/demo", response_model=AnalysisResult)
def demo():
    path = Path(__file__).parents[2] / "sample-data" / "light_curve.csv"
    result = analyze(path.name, path.read_bytes(), mode="advanced")
    RESULTS[result.id] = result
    return result
