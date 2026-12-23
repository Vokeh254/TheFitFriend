"""Vision-model provider layer.

`generate_style_payload(image_b64, image_mime, context)` returns the raw text
produced by the stylist model. Three implementations exist:

- `OpenAIVisionProvider`: calls an OpenAI-compatible multimodal chat endpoint.
- `GeminiNativeProvider`: calls Google's generateContent API directly.
  Used automatically when OPENAI_BASE_URL contains 'googleapis.com'.
- `MockVisionProvider`: deterministic offline generator used when no API key
  is configured, so the service runs and tests pass without network access.
"""

from __future__ import annotations

import json
import urllib.request
from typing import Protocol

from .config import Settings
from .prompts import SYSTEM_PROMPT, USER_CONTENT_TEMPLATE


class GenerationError(RuntimeError):
    """Raised when the provider call itself fails (transport, auth, quota)."""


class VisionProvider(Protocol):
    def generate_style_payload(self, image_b64: str, image_mime: str, context: str) -> str:
        ...


class GeminiNativeProvider:
    """Calls Google's generateContent REST API directly with inline base64 images."""

    def __init__(self, settings: Settings) -> None:
        self._key        = settings.openai_api_key
        self._model      = settings.vision_model
        self._max_tokens = settings.max_output_tokens

    def generate_style_payload(self, image_b64: str, image_mime: str, context: str) -> str:
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models"
            f"/{self._model}:generateContent?key={self._key}"
        )
        body = json.dumps({
            # System instruction kept separate so it doesn't eat user-turn budget
            "system_instruction": {
                "parts": [{"text": SYSTEM_PROMPT}]
            },
            "contents": [{"role": "user", "parts": [
                {"text": USER_CONTENT_TEMPLATE.format(context=context)},
                {"inline_data": {"mime_type": image_mime, "data": image_b64}},
            ]}],
            "generationConfig": {
                "maxOutputTokens": self._max_tokens,
                "temperature": 0.7,
                # Ask Gemini to respond in JSON — reduces preamble chatter
                "responseMimeType": "application/json",
            },
        }).encode()

        req = urllib.request.Request(
            url, data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=45) as r:
                data = json.loads(r.read())
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode()[:200]
            raise GenerationError(f"Gemini API error {exc.code}: {detail}") from exc
        except Exception as exc:
            raise GenerationError(f"Gemini request failed: {exc}") from exc

        # Check for safety blocks or empty candidates
        candidates = data.get("candidates", [])
        if not candidates:
            feedback = data.get("promptFeedback", {})
            raise GenerationError(f"Gemini returned no candidates: {feedback}")

        finish = candidates[0].get("finishReason", "")
        if finish == "MAX_TOKENS":
            raise GenerationError(
                "Gemini response was cut off (MAX_TOKENS). "
                "Try a clearer photo or shorter context."
            )

        try:
            content = candidates[0]["content"]["parts"][0]["text"]
        except (KeyError, IndexError) as exc:
            raise GenerationError(f"Unexpected Gemini response shape: {data}") from exc

        if not content:
            raise GenerationError("Gemini returned empty content")
        return content


class OpenAIVisionProvider:
    def __init__(self, settings: Settings) -> None:
        from openai import OpenAI  # imported lazily so mock mode needs no SDK

        client_kwargs: dict = {"api_key": settings.openai_api_key}
        if settings.openai_base_url:
            client_kwargs["base_url"] = settings.openai_base_url
        self._client = OpenAI(**client_kwargs)
        self._model = settings.vision_model
        self._temperature = settings.temperature
        self._max_tokens = settings.max_output_tokens

    def generate_style_payload(self, image_b64: str, image_mime: str, context: str) -> str:
        data_url = f"data:{image_mime};base64,{image_b64}"
        try:
            completion = self._client.chat.completions.create(
                model=self._model,
                temperature=self._temperature,
                max_tokens=self._max_tokens,
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": USER_CONTENT_TEMPLATE.format(context=context)},
                            {"type": "image_url", "image_url": {"url": data_url}},
                        ],
                    },
                ],
            )
        except Exception as exc:  # noqa: BLE001
            raise GenerationError(f"vision provider call failed: {exc}") from exc

        content = completion.choices[0].message.content
        if not content:
            raise GenerationError("vision provider returned an empty message")
        return content


class MockVisionProvider:
    """Deterministic stand-in that honors the output contract."""

    def generate_style_payload(self, image_b64: str, image_mime: str, context: str) -> str:
        payload = {
            "hype_check": (
                "The photo is a bit dark, but I can see plenty. Your top and "
                "jacket sit nicely together, and your shoes look clean. For "
                f"{context}, this outfit fits the moment well. Go have a good "
                "time."
            ),
            "micro_adjustments": [
                {
                    "action_verb": "Tuck",
                    "tweak": "Tuck the front of your shirt into your waistband and leave the back out.",
                    "rationale": "It makes the shirt sit closer to your body, so the outfit looks tidy.",
                },
                {
                    "action_verb": "Roll",
                    "tweak": "Fold each sleeve up twice so it stops just below your elbow.",
                    "rationale": "Showing your wrists makes the sleeves look neat and lets your watch show.",
                },
                {
                    "action_verb": "Put on",
                    "tweak": "Wear the watch or bracelet that is on your dresser.",
                    "rationale": "One small item on the wrist gives the outfit a clear detail to notice.",
                },
            ],
            "vibe_meter": {
                "silhouette": "Smart and relaxed",
                "confidence_rating": "You look great, go enjoy it.",
            },
            "occasion_score": 8,
            "combinations": [
                {
                    "piece": "your jacket",
                    "suggestion": "It also works really well over a plain white tee and dark jeans for a smart casual evening out.",
                },
                {
                    "piece": "your trousers",
                    "suggestion": "Try them with a light blue or cream shirt tucked in — that combination reads polished without being formal.",
                },
            ],
        }
        return json.dumps(payload)
