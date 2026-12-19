# TheFitFriend

An AI outfit analyser. Upload a photo or video of what you are wearing, describe where you are headed, and get a plain-English read on your look plus two or three quick fixes you can make before walking out the door.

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

Add your `OPENAI_API_KEY` to `.env` for live analysis. Without it the app runs in demo mode using a mock response.

## API

**GET /health**
Returns engine mode and whether a live provider is active.

**POST /v1/style/upload**
Multipart form upload. Fields: `image` (jpeg/png/webp/gif) and `context` (text).

**POST /v1/style/upload-video**
Multipart form upload. Fields: `video` (mp4/mov/avi/webm/3gp/mkv, max 100 MB) and `context` (text). The server extracts the sharpest frame from the video and analyses it.

Response shape for both style endpoints:

```json
{
  "hype_check": "Short warm paragraph on what is working.",
  "micro_adjustments": [
    { "action_verb": "Tuck", "tweak": "What to do.", "rationale": "Why it looks good." }
  ],
  "vibe_meter": {
    "silhouette": "Smart and relaxed",
    "confidence_rating": "You look great, go enjoy it."
  }
}
```

## Running tests

```bash
pytest -q
```

## Stack

- FastAPI, Uvicorn
- OpenAI vision API (gpt-4o-mini by default)
- OpenCV and Pillow for video frame extraction
- Pydantic for schema validation
