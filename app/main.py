"""Companion Stylist HTTP API."""

from __future__ import annotations

import base64
from typing import Annotated

from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .config import Settings, get_settings
from .engine import StylistEngine, StylistEngineError
from .schemas import ErrorResponse, StyleRequest, StyleResponse

app = FastAPI(
    title="TheFitFriend",
    version="1.0.0",
    description=(
        "The AI best friend who checks your fit and sends you out the door "
        "feeling invincible. Upload an outfit photo plus a destination context "
        "and receive an encouraging, schema-enforced styling verdict."
    ),
)


def get_engine(settings: Annotated[Settings, Depends(get_settings)]) -> StylistEngine:
    return StylistEngine(settings=settings)


_STATIC_DIR = Path(__file__).parent / "static"


@app.get("/", include_in_schema=False, tags=["ui"])
def ui() -> FileResponse:
    return FileResponse(_STATIC_DIR / "index.html")


@app.get("/landing", include_in_schema=False, tags=["ui"])
def landing() -> FileResponse:
    return FileResponse(_STATIC_DIR / "landing.html")


app.mount("/static", StaticFiles(directory=_STATIC_DIR), name="static")


@app.get("/health", tags=["meta"])
def health() -> dict:
    settings = get_settings()
    return {
        "status": "ok",
        "engine_mode": settings.engine_mode,
        "live_provider": bool(settings.openai_api_key) and settings.engine_mode.lower() != "mock",
    }


@app.post(
    "/v1/style",
    response_model=StyleResponse,
    responses={400: {"model": ErrorResponse}, 502: {"model": ErrorResponse}},
    tags=["styling"],
)
def style(payload: StyleRequest, engine: Annotated[StylistEngine, Depends(get_engine)]) -> StyleResponse:
    """Analyze a base64-encoded outfit photo against a text context."""
    return _run_engine(engine, payload.image_base64, payload.image_mime, payload.context)


@app.post(
    "/v1/style/upload",
    response_model=StyleResponse,
    responses={400: {"model": ErrorResponse}, 502: {"model": ErrorResponse}},
    tags=["styling"],
)
async def style_upload(
    image: Annotated[UploadFile, File(description="Outfit photo (jpeg/png/webp/gif)")],
    context: Annotated[str, Form(description="Destination context, mood goal, or weather")],
    engine: Annotated[StylistEngine, Depends(get_engine)],
) -> StyleResponse:
    """Analyze a multipart-uploaded outfit photo against a text context."""
    mime = image.content_type or "image/jpeg"
    if mime not in {"image/jpeg", "image/png", "image/webp", "image/gif"}:
        raise HTTPException(status_code=400, detail=f"unsupported image MIME type: {mime}")

    raw = await image.read()
    if not raw:
        raise HTTPException(status_code=400, detail="uploaded image is empty")

    encoded = base64.b64encode(raw).decode("ascii")
    return _run_engine(engine, encoded, mime, context.strip())


def _run_engine(engine: StylistEngine, image_b64: str, mime: str, context: str) -> StyleResponse:
    if not context:
        raise HTTPException(status_code=400, detail="context must not be blank")
    try:
        return engine.analyze(image_b64=image_b64, image_mime=mime, context=context)
    except StylistEngineError as exc:
        return JSONResponse(status_code=502, content={"detail": str(exc)})  # type: ignore[return-value]
