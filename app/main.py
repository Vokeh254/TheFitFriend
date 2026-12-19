"""Companion Stylist HTTP API."""

from __future__ import annotations

import base64
import io
import tempfile
import os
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


# ---------------------------------------------------------------------------
# Video upload helpers
# ---------------------------------------------------------------------------

_VIDEO_MIME_TYPES = {
    "video/mp4", "video/quicktime", "video/x-msvideo",
    "video/webm", "video/3gpp", "video/x-matroska",
}

_VIDEO_MAX_BYTES = 100 * 1024 * 1024  # 100 MB


def _extract_best_frame_b64(video_bytes: bytes, suffix: str = ".mp4") -> str:
    """Write video to a temp file, sample N evenly-spaced frames, return the
    sharpest one (highest Laplacian variance) as a base64 JPEG string."""
    import cv2
    import numpy as np
    from PIL import Image as PILImage

    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        tmp.write(video_bytes)
        tmp_path = tmp.name

    try:
        cap = cv2.VideoCapture(tmp_path)
        if not cap.isOpened():
            raise HTTPException(status_code=400, detail="could not read the video file")

        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if total_frames < 1:
            raise HTTPException(status_code=400, detail="video appears to have no frames")

        # Sample up to 6 evenly-spaced frames; pick the sharpest
        num_samples = min(6, total_frames)
        indices = [int(total_frames * i / num_samples) for i in range(num_samples)]

        best_frame = None
        best_score = -1.0

        for idx in indices:
            cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
            ok, frame = cap.read()
            if not ok:
                continue
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            score = float(cv2.Laplacian(gray, cv2.CV_64F).var())
            if score > best_score:
                best_score = score
                best_frame = frame

        cap.release()

        if best_frame is None:
            raise HTTPException(status_code=400, detail="could not extract a usable frame from the video")

        # Convert BGR -> RGB, encode as JPEG
        rgb = cv2.cvtColor(best_frame, cv2.COLOR_BGR2RGB)
        pil_img = PILImage.fromarray(rgb)
        buf = io.BytesIO()
        pil_img.save(buf, format="JPEG", quality=90)
        return base64.b64encode(buf.getvalue()).decode("ascii")

    finally:
        os.unlink(tmp_path)


@app.post(
    "/v1/style/upload-video",
    response_model=StyleResponse,
    responses={400: {"model": ErrorResponse}, 502: {"model": ErrorResponse}},
    tags=["styling"],
)
async def style_upload_video(
    video: Annotated[UploadFile, File(description="Outfit video (mp4/mov/avi/webm/3gp/mkv)")],
    context: Annotated[str, Form(description="Destination context, mood goal, or weather")],
    engine: Annotated[StylistEngine, Depends(get_engine)],
) -> StyleResponse:
    """Extract the sharpest frame from an outfit video and analyse it."""
    mime = (video.content_type or "").lower()
    if mime not in _VIDEO_MIME_TYPES:
        raise HTTPException(
            status_code=400,
            detail=f"unsupported video type: {mime or 'unknown'}. Use mp4, mov, avi, webm, 3gp, or mkv.",
        )

    raw = await video.read()
    if not raw:
        raise HTTPException(status_code=400, detail="uploaded video is empty")

    if len(raw) > _VIDEO_MAX_BYTES:
        raise HTTPException(status_code=400, detail="video exceeds the 100 MB limit")

    # Determine file suffix for OpenCV
    suffix_map = {
        "video/mp4": ".mp4", "video/quicktime": ".mov",
        "video/x-msvideo": ".avi", "video/webm": ".webm",
        "video/3gpp": ".3gp", "video/x-matroska": ".mkv",
    }
    suffix = suffix_map.get(mime, ".mp4")

    image_b64 = _extract_best_frame_b64(raw, suffix=suffix)
    return _run_engine(engine, image_b64, "image/jpeg", context.strip())
