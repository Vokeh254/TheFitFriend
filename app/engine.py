"""Orchestration layer of the Companion Stylist engine.

Responsibilities:
- resolve the provider (live vs mock) from settings,
- extract a JSON object from raw model output (tolerating code fences and
  leading/trailing chatter),
- validate against the strict response schema, repairing when possible,
- enforce the contractual 2-to-3 micro_adjustments rule by trimming excess
  items and padding short lists with genuine finishing flourishes rather than
  manufactured corrections,
- re-ask the model once on validation failure before giving up.
"""

from __future__ import annotations

import json
import re
from json import JSONDecodeError
from typing import Any, Dict

from pydantic import ValidationError

from .config import Settings, get_settings
from .llm import GeminiNativeProvider, GenerationError, MockVisionProvider, OpenAIVisionProvider, VisionProvider
from .prompts import FINISHING_FLOURISHES
from .schemas import StyleResponse

_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL)
_OBJ_RE = re.compile(r"\{.*\}", re.DOTALL)


class StylistEngineError(RuntimeError):
    """Raised when no schema-valid response could be produced."""


def extract_json_object(raw: str) -> Dict[str, Any]:
    """Pull the first JSON object out of raw model text."""
    text = raw.strip()

    fenced = _FENCE_RE.search(text)
    if fenced:
        text = fenced.group(1).strip()

    try:
        parsed = json.loads(text)
    except JSONDecodeError:
        match = _OBJ_RE.search(text)
        if not match:
            raise
        parsed = json.loads(match.group(0))

    if not isinstance(parsed, dict):
        raise ValueError("model output is not a JSON object")
    return parsed


class StylistEngine:
    def __init__(self, settings: Settings | None = None, provider: VisionProvider | None = None) -> None:
        self._settings = settings or get_settings()
        self._provider = provider or self._resolve_provider(self._settings)

    @staticmethod
    def _resolve_provider(settings: Settings) -> VisionProvider:
        mode = settings.engine_mode.lower()
        if mode == "mock":
            return MockVisionProvider()
        if mode == "live":
            if not settings.openai_api_key:
                raise StylistEngineError("ENGINE_MODE=live requires OPENAI_API_KEY")
            # Route to native Gemini API when base URL points to googleapis.com
            if settings.openai_base_url and "googleapis.com" in settings.openai_base_url:
                return GeminiNativeProvider(settings)
            return OpenAIVisionProvider(settings)
        # auto
        if settings.openai_api_key:
            if settings.openai_base_url and "googleapis.com" in settings.openai_base_url:
                return GeminiNativeProvider(settings)
            return OpenAIVisionProvider(settings)
        return MockVisionProvider()

    def analyze(self, image_b64: str, image_mime: str, context: str) -> StyleResponse:
        attempts = max(1, self._settings.max_generation_attempts)
        last_error: Exception | None = None

        for attempt in range(attempts):
            try:
                raw = self._provider.generate_style_payload(image_b64, image_mime, context)
                payload = extract_json_object(raw)
                return self._coerce_response(payload)
            except (GenerationError, JSONDecodeError, ValueError, ValidationError) as exc:
                last_error = exc

        raise StylistEngineError(
            f"could not produce a schema-valid stylist response after {attempts} attempt(s): {last_error}"
        )

    def _coerce_response(self, payload: Dict[str, Any]) -> StyleResponse:
        """Validate, then repair adjustment-count violations contractually."""
        adjustments = payload.get("micro_adjustments")

        if isinstance(adjustments, list):
            clean = [item for item in adjustments if isinstance(item, dict)]
            # Too many adjustments: keep the strongest first three.
            payload["micro_adjustments"] = clean[:3]
            # Too few: pad with genuine finishing flourishes, never fake critiques.
            while len(payload["micro_adjustments"]) < 2:
                payload["micro_adjustments"].append(FINISHING_FLOURISHES[len(payload["micro_adjustments"]) % len(FINISHING_FLOURISHES)])

        return StyleResponse.model_validate(payload)
