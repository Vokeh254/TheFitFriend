"""Companion Stylist HTTP API."""

from __future__ import annotations

import base64
import io
import json
import tempfile
import os
import time
from collections import defaultdict
from typing import Annotated

from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .config import Settings, get_settings
from .engine import StylistEngine, StylistEngineError
from .schemas import ErrorResponse, StyleRequest, StyleResponse, WeatherResponse

app = FastAPI(
    title="TheFitFriend",
    version="1.0.0",
    description=(
        "The AI best friend who checks your fit and sends you out the door "
        "feeling invincible. Upload an outfit photo plus a destination context "
        "and receive an encouraging, schema-enforced styling verdict."
    ),
)


# ---------------------------------------------------------------------------
# Rate limiting — simple in-memory sliding window
# ---------------------------------------------------------------------------

_RATE_WINDOW_SECONDS = 60
_RATE_MAX_REQUESTS   = 10   # per IP per window

_rate_store: dict[str, list[float]] = defaultdict(list)


def _check_rate_limit(request: Request) -> None:
    ip = request.client.host if request.client else "unknown"
    now = time.time()
    window_start = now - _RATE_WINDOW_SECONDS

    # Remove timestamps outside the window
    _rate_store[ip] = [t for t in _rate_store[ip] if t > window_start]

    if len(_rate_store[ip]) >= _RATE_MAX_REQUESTS:
        raise HTTPException(
            status_code=429,
            detail=f"Too many requests. Please wait a moment before trying again.",
        )
    _rate_store[ip].append(now)


def get_engine(settings: Annotated[Settings, Depends(get_settings)]) -> StylistEngine:
    return StylistEngine(settings=settings)


_STATIC_DIR = Path(__file__).parent / "static"


@app.get("/", include_in_schema=False, tags=["ui"])
def root() -> FileResponse:
    return FileResponse(_STATIC_DIR / "landing.html")


@app.get("/analyse", include_in_schema=False, tags=["ui"])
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


# ---------------------------------------------------------------------------
# Weather context
# ---------------------------------------------------------------------------

@app.get("/v1/weather", response_model=WeatherResponse, tags=["context"])
async def weather(city: str) -> WeatherResponse:
    """Fetch current and forecast weather for a city to auto-fill the outfit context."""
    import urllib.request as _urllib
    import urllib.parse as _urlparse

    city = city.strip()
    if not city:
        raise HTTPException(status_code=400, detail="city must not be blank")

    def _fetch(url: str) -> dict:
        req = _urllib.Request(url, headers={"User-Agent": "TheFitFriend/1.0"})
        with _urllib.urlopen(req, timeout=10) as r:
            return json.loads(r.read())

    try:
        # Geocoding
        geo_url = (
            "https://geocoding-api.open-meteo.com/v1/search?"
            + _urlparse.urlencode({"name": city, "count": 1, "language": "en", "format": "json"})
        )
        geo_data = _fetch(geo_url)
        results = geo_data.get("results") or []
        if not results:
            raise HTTPException(status_code=404, detail=f"City not found: {city}")

        loc = results[0]
        lat, lon = loc["latitude"], loc["longitude"]
        city_name = loc.get("name", city)

        # Current + 12h hourly forecast
        wx_url = (
            "https://api.open-meteo.com/v1/forecast?"
            + _urlparse.urlencode({
                "latitude": lat,
                "longitude": lon,
                "current": "temperature_2m,weather_code",
                "hourly": "temperature_2m,weather_code",
                "forecast_hours": 12,
                "temperature_unit": "celsius",
                "timezone": "auto",
            })
        )
        wx_data = _fetch(wx_url)

    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Weather fetch failed: {exc}")

    current = wx_data.get("current", {})
    temp_c  = round(float(current.get("temperature_2m", 0)), 1)
    code    = int(current.get("weather_code") or current.get("weathercode") or 0)
    desc    = _weather_code_to_description(code)

    # Build hourly forecast
    hourly  = wx_data.get("hourly", {})
    times   = hourly.get("time", [])
    temps   = hourly.get("temperature_2m", [])
    codes   = hourly.get("weather_code", [])

    forecast = []
    for i, (t, ht, hc) in enumerate(zip(times, temps, codes)):
        if i >= 12:
            break
        hour_label = t[11:16] if len(t) >= 16 else t
        forecast.append({
            "time": hour_label,
            "temp_c": round(float(ht), 1),
            "description": _weather_code_to_description(int(hc or 0)),
        })

    summary = f"{city_name}: {desc}, {temp_c}\u00b0C"
    return WeatherResponse(
        city=city_name,
        description=desc,
        temp_c=temp_c,
        summary=summary,
        forecast=forecast,
    )


def _weather_code_to_description(code: int) -> str:
    table = {
        0: "clear sky", 1: "mainly clear", 2: "partly cloudy", 3: "overcast",
        45: "foggy", 48: "icy fog",
        51: "light drizzle", 53: "moderate drizzle", 55: "dense drizzle",
        61: "light rain", 63: "moderate rain", 65: "heavy rain",
        71: "light snow", 73: "moderate snow", 75: "heavy snow",
        80: "light showers", 81: "moderate showers", 82: "heavy showers",
        95: "thunderstorm",
    }
    for threshold in sorted(table.keys(), reverse=True):
        if code >= threshold:
            return table[threshold]
    return "clear sky"


# ---------------------------------------------------------------------------
# Styling endpoints
# ---------------------------------------------------------------------------

@app.post(
    "/v1/style",
    response_model=StyleResponse,
    responses={400: {"model": ErrorResponse}, 429: {"model": ErrorResponse}, 502: {"model": ErrorResponse}},
    tags=["styling"],
)
def style(
    payload: StyleRequest,
    request: Request,
    engine: Annotated[StylistEngine, Depends(get_engine)],
) -> StyleResponse:
    """Analyze a base64-encoded outfit photo against a text context."""
    _check_rate_limit(request)
    return _run_engine(engine, payload.image_base64, payload.image_mime, payload.context)


@app.post(
    "/v1/style/upload",
    response_model=StyleResponse,
    responses={400: {"model": ErrorResponse}, 429: {"model": ErrorResponse}, 502: {"model": ErrorResponse}},
    tags=["styling"],
)
async def style_upload(
    request: Request,
    image: Annotated[UploadFile, File(description="Outfit photo (jpeg/png/webp/gif)")],
    context: Annotated[str, Form(description="Destination context, mood goal, or weather")],
    engine: Annotated[StylistEngine, Depends(get_engine)],
) -> StyleResponse:
    """Analyze a multipart-uploaded outfit photo against a text context."""
    _check_rate_limit(request)

    mime = image.content_type or "image/jpeg"
    if mime not in {"image/jpeg", "image/png", "image/webp", "image/gif"}:
        raise HTTPException(status_code=400, detail=f"unsupported image MIME type: {mime}")

    raw = await image.read()
    if not raw:
        raise HTTPException(status_code=400, detail="uploaded image is empty")

    if len(raw) > 20 * 1024 * 1024:  # 20 MB cap on photos
        raise HTTPException(status_code=400, detail="image exceeds the 20 MB limit")

    # Resize large images to max 800px — reduces payload and speeds up analysis
    raw, mime = _resize_image(raw, mime)

    encoded = base64.b64encode(raw).decode("ascii")
    return _run_engine(engine, encoded, mime, context.strip())


def _resize_image(raw: bytes, mime: str, max_px: int = 800) -> tuple[bytes, str]:
    """Resize image so longest edge is at most max_px. Returns JPEG bytes."""
    from PIL import Image as PILImage
    import io as _io
    try:
        img = PILImage.open(_io.BytesIO(raw))
        img = img.convert("RGB")
        w, h = img.size
        if max(w, h) > max_px:
            scale = max_px / max(w, h)
            img = img.resize((int(w * scale), int(h * scale)), PILImage.LANCZOS)
        buf = _io.BytesIO()
        img.save(buf, format="JPEG", quality=85, optimize=True)
        return buf.getvalue(), "image/jpeg"
    except Exception:
        # If resize fails just return original
        return raw, mime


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

        rgb = cv2.cvtColor(best_frame, cv2.COLOR_BGR2RGB)
        pil_img = PILImage.fromarray(rgb)
        # Resize to max 800px for speed
        w, h = pil_img.size
        if max(w, h) > 800:
            scale = 800 / max(w, h)
            pil_img = pil_img.resize((int(w * scale), int(h * scale)), PILImage.LANCZOS)
        buf = io.BytesIO()
        pil_img.save(buf, format="JPEG", quality=85, optimize=True)
        return base64.b64encode(buf.getvalue()).decode("ascii")

    finally:
        os.unlink(tmp_path)


@app.post(
    "/v1/style/upload-video",
    response_model=StyleResponse,
    responses={400: {"model": ErrorResponse}, 429: {"model": ErrorResponse}, 502: {"model": ErrorResponse}},
    tags=["styling"],
)
async def style_upload_video(
    request: Request,
    video: Annotated[UploadFile, File(description="Outfit video (mp4/mov/avi/webm/3gp/mkv)")],
    context: Annotated[str, Form(description="Destination context, mood goal, or weather")],
    engine: Annotated[StylistEngine, Depends(get_engine)],
) -> StyleResponse:
    """Extract the sharpest frame from an outfit video and analyse it."""
    _check_rate_limit(request)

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

    suffix_map = {
        "video/mp4": ".mp4", "video/quicktime": ".mov",
        "video/x-msvideo": ".avi", "video/webm": ".webm",
        "video/3gpp": ".3gp", "video/x-matroska": ".mkv",
    }
    suffix = suffix_map.get(mime, ".mp4")

    image_b64 = _extract_best_frame_b64(raw, suffix=suffix)
    return _run_engine(engine, image_b64, "image/jpeg", context.strip())
