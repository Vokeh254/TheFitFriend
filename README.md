# TheFitFriend

**The AI best friend who checks your fit and sends you out the door feeling
invincible.** Snap your outfit, say where you're headed, and get a
hype-forward styling verdict plus 2–3 zero-cost, under-60-second tweaks —
as clean JSON or a ready-made web UI at `/`.

## Quick start

```bash
git clone https://github.com/Vokeh254/TheFitFriend.git
cd TheFitFriend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env      # optional; fill in OPENAI_API_KEY for live photo analysis
uvicorn app.main:app --reload
```

Then open:

- Web UI: http://127.0.0.1:8000/
- Interactive API docs: http://127.0.0.1:8000/docs

## Designstart

```bash
git clone https://github.com/Vokeh254/TheFitFriend.git
cd TheFitFriend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env      # optional; fill in OPENAI_API_KEY for live photo analysis
uvicorn app.main:app --reload
```

Then open:

- Web UI: http://127.0.0.1:8000/
- Interactive API docs: http://127.0.0.1:8000/docs

## Design

```
app/
  prompts.py   Behavioral contract + JSON output contract as a system prompt,
               plus canonical "finishing flourishes" used to pad short lists.
- **Positivity framing lives in the prompt layer** (`app/prompts.py`): the
  model is told to point out real things that look good, never use negative
  words like "bad" or "mismatched", and only suggest changes that take under
  a minute and cost nothing.
- **Plain-language contract**: the prompt layer bans fashion jargon and
  marketing speak ("silhouette", "micro-win", "reads as", "intentional
  accent", "anchors the layers", "curated", ...) in everything the user
  sees. Tweaks describe a physical action with everyday verbs; rationales
  give one simple reason the change looks good. Tests enforce this on the
  canned demo response and the built-in finishing touches.
- **The schema is enforced twice**: once by the system prompt, once by
  Pydantic (`StyleResponse`), so a misbehaving model cannot leak malformed
  or off-contract JSON to clients.
- **No invented problems**: when the model returns fewer than two
  adjustments, the engine pads the list with simple finishing touches
  (spray your fragrance, put on your watch, stand up straight) instead of
  fabricating flaws, exactly as the spec requires.c-settings, .env aware).
  main.py      FastAPI surface.
tests/         Contract tests for prompts, extraction, engine repair paths,
               and both HTTP endpoints.
```

Key behavioral decisions:

- **Positivity framing lives in the prompt layer** (`app/prompts.py`): the
  model is instructed to treat the outfit as a stunning blueprint, avoid all
  negative adjectives, and only suggest sub-60-second zero-cost adjustments.
- **The schema is enforced twice**: once by the system prompt, once by
  Pydantic (`StyleResponse`), so a misbehaving model cannot leak malformed
  or off-contract JSON to clients.
- **No fabricated critiques**: when the model returns fewer than two
  adjustments, the engine pads with genuine finishing flourishes rather than
  inventing problems, exactly as the spec requires.
- **Runs offline**: with no `OPENAI_API_KEY` the engine resolves to a mock
  provider that satisfies the full contract, so demos and CI need no network.

## API

### `GET /health`

Returns engine mode and whether a live provider is wired up.
```json
{
  "hype_check": "...",
  "micro_adjustments": [
    {"action_verb": "Tuck", "tweak": "...", "rationale": "..."}
  ],
  "vibe_meter": {"silhouette": "Smart and relaxed", "confidence_rating": "You look great — go enjoy it."}
}
```
```

Response (always exactly this shape):

```json
{
  "hype_check": "...",
  "micro_adjustments": [
    {"action_verb": "Tuck", "tweak": "...", "rationale": "..."}
  ],
  "vibe_meter": {"silhouette": "Sharp & Corporate", "confidence_rating": "100% Ready to Crush It"}
}
```

### `POST /v1/style/upload`

Multipart variant for direct uploads from a camera/web form:
`image` (file, jpeg/png/webp/gif) + `context` (form field).

## Tests

```bash
pytest -q
```
