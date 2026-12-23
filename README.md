# TheFitFriend

**Live:** https://thefitfriend.onrender.com

An AI outfit analyser. Upload a photo or video of what you are wearing, describe where you are headed, and get a plain-English read on your look, two or three quick fixes, and an occasion match score — all in under 5 seconds.

## Screenshots

**Landing page — What works for every occasion**
![What works section](docs/screenshots/landing.png)

**Why TheFitFriend — feature overview**
![Why us section](docs/screenshots/whyus.png)

**Outfit analyser — live model with weather context**
![Analyser page](docs/screenshots/analyser.png)

## Getting started

```bash
git clone https://github.com/Vokeh254/TheFitFriend.git
cd TheFitFriend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload
```

Open in your browser:

- Landing page: http://127.0.0.1:8000/landing
- Analyser: http://127.0.0.1:8000
- API docs: http://127.0.0.1:8000/docs

## Configuration

All settings live in `.env`. Copy `.env.example` to get started.

| Variable | Required | Description |
|---|---|---|
| `ENGINE_MODE` | No | `auto` (default), `live`, or `mock` |
| `OPENAI_API_KEY` | For live mode | API key from your provider |
| `OPENAI_BASE_URL` | No | Override for non-OpenAI providers (e.g. Gemini, OpenRouter) |
| `VISION_MODEL` | No | Model name, default `gpt-4o-mini` |
| `TEMPERATURE` | No | Sampling temperature, default `0.7` |
| `MAX_OUTPUT_TOKENS` | No | Token cap per response, default `1024` |

Without a key the app runs in demo mode — all routes work but the analysis is a fixed mock response.

**Using Google Gemini (free)**
```env
ENGINE_MODE=live
OPENAI_API_KEY=your-gemini-key
OPENAI_BASE_URL=https://generativelanguage.googleapis.com/v1beta
VISION_MODEL=gemini-flash-lite-latest
MAX_OUTPUT_TOKENS=1024
```
The app detects the `googleapis.com` base URL and routes to the native Gemini `generateContent` API automatically.

**Using OpenAI**
```env
ENGINE_MODE=live
OPENAI_API_KEY=sk-...
VISION_MODEL=gpt-4o-mini
```

## Features

- Photo and video upload — videos are frame-extracted automatically (sharpest frame picked via Laplacian variance)
- Occasion match score (1 to 10) — how well the outfit fits where you are going
- Weather auto-fill — fetches live weather for a city via Open-Meteo (no key needed) and appends it to the context
- Result history — last 5 reads saved in localStorage, clickable to restore
- Copy result — formats the full read as plain text to clipboard
- Rate limiting — 10 requests per IP per minute
- Three themes — Bright (default), Light, Dark with localStorage persistence
- Scroll animations — content slides in from below, slides out upward as you scroll past

## API

**GET /health**
Returns engine mode and whether a live provider is active.

**GET /v1/weather?city={city}**
Fetches current weather for a city. Returns a pre-filled context summary string.

**POST /v1/style/upload**
Multipart form. Fields: `image` (jpeg/png/webp/gif, max 20 MB) and `context` (text).

**POST /v1/style/upload-video**
Multipart form. Fields: `video` (mp4/mov/avi/webm/3gp/mkv, max 100 MB) and `context` (text).

Response shape:

```json
{
  "hype_check": "Short warm paragraph on what is working.",
  "micro_adjustments": [
    { "action_verb": "Tuck", "tweak": "What to do.", "rationale": "Why it looks good." }
  ],
  "vibe_meter": {
    "silhouette": "Smart and relaxed",
    "confidence_rating": "You look great, go enjoy it."
  },
  "occasion_score": 8
}
```

## Running tests

```bash
pytest -q
```

## Stack

- FastAPI, Uvicorn
- Gemini native API or any OpenAI-compatible vision provider
- OpenCV and Pillow for video frame extraction and image resizing
- Pydantic for schema validation
- Open-Meteo for weather context (no API key)
