"""Vision-model provider layer.

`generate_style_payload(image_b64, image_mime, context)` returns the raw text
produced by the stylist model. Two implementations exist:

- `OpenAIVisionProvider`: calls an OpenAI-compatible multimodal chat endpoint
  (works with OpenAI directly, or any `OPENAI_BASE_URL`-compatible gateway).
- `MockVisionProvider`: deterministic offline generator used when no API key
  is configured, so the service runs and tests pass without network access.
"""

from __future__ import annotations

import json
from typing import Protocol

from .config import Settings
from .prompts import SYSTEM_PROMPT, USER_CONTENT_TEMPLATE


class GenerationError(RuntimeError):
    """Raised when the provider call itself fails (transport, auth, quota)."""


class VisionProvider(Protocol):
    def generate_style_payload(self, image_b64: str, image_mime: str, context: str) -> str:
        ...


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
        except Exception as exc:  # noqa: BLE001 - normalize provider errors
            raise GenerationError(f"vision provider call failed: {exc}") from exc

        content = completion.choices[0].message.content
        if not content:
            raise GenerationError("vision provider returned an empty message")
        return content


class MockVisionProvider:
    """Deterministic stand-in that honors the output contract.

    Produces a schema-shaped payload referencing the user's context, so the
    full HTTP + validation path is exercised offline.
    """

    def generate_style_payload(self, image_b64: str, image_mime: str, context: str) -> str:
        payload = {
            "hype_check": (
                "The lighting in that shot is beautifully cozy, but even through it "
                "the intention in this outfit reads loud and clear. The texture pairing "
                "between your layers is a genuine micro-win, and the way your hem falls "
                "right now gives the whole silhouette an easy, deliberate finish. For "
                f"{context}, this is exactly the energy you want walking through the "
                "door — go own the room."
            ),
            "micro_adjustments": [
                {
                    "action_verb": "Tuck",
                    "tweak": "Do a half-tuck on your front-left layer, letting the right side hang free.",
                    "rationale": "The asymmetry draws the eye vertically and instantly makes the outfit read as styled rather than thrown on.",
                },
                {
                    "action_verb": "Roll",
                    "tweak": "Give your sleeves one deliberate two-finger cuff.",
                    "rationale": "A crisp cuff exposes the wrist line and signals that every detail here was a choice.",
                },
                {
                    "action_verb": "Add",
                    "tweak": "Slide on the watch or bracelet already sitting on your dresser.",
                    "rationale": "One intentional accent at the wrist anchors the layers above and below it.",
                },
            ],
            "vibe_meter": {
                "silhouette": "Effortlessly Put-Together",
                "confidence_rating": "100% Ready to Crush It",
            },
        }
        return json.dumps(payload)
