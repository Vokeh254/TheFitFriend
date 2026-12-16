"""Pydantic models enforcing the Companion Stylist JSON contract."""

from typing import List

from pydantic import BaseModel, Field, field_validator


class StyleRequest(BaseModel):
    """Inbound payload: one outfit photo plus the destination context."""

    image_base64: str = Field(
        ...,
        description="Base64-encoded image bytes of the outfit photo.",
        min_length=1,
    )
    image_mime: str = Field(
        default="image/jpeg",
        description="MIME type of the encoded image.",
    )
    context: str = Field(
        ...,
        description=(
            "Where the user is heading, their mood goal, or the local weather. "
            "Free text, e.g. 'High-stakes corporate presentation'."
        ),
        min_length=1,
    )

    @field_validator("context", "image_base64")
    @classmethod
    def strip_whitespace(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("must not be blank")
        return value

    @field_validator("image_mime")
    @classmethod
    def validate_mime(cls, value: str) -> str:
        allowed = {"image/jpeg", "image/png", "image/webp", "image/gif"}
        normalized = value.strip().lower()
        if normalized not in allowed:
            raise ValueError(f"unsupported image MIME type; expected one of {sorted(allowed)}")
        return normalized


class MicroAdjustment(BaseModel):
    action_verb: str = Field(..., description="A singular commanding action verb.")
    tweak: str = Field(..., description="The precise physical adjustment to make right now.")
    rationale: str = Field(..., description="The psychological or structural 'why'.")


class VibeMeter(BaseModel):
    silhouette: str = Field(..., description="A 1-to-2 word aesthetic descriptor.")
    confidence_rating: str = Field(..., description="A punchy energy-status phrase.")


class StyleResponse(BaseModel):
    hype_check: str = Field(..., description="Warm validating paragraph with two micro-wins.")
    micro_adjustments: List[MicroAdjustment] = Field(
        ...,
        min_length=2,
        max_length=3,
        description="Exactly 2 to 3 distinct micro-adjustments or finishing flourishes.",
    )
    vibe_meter: VibeMeter


class ErrorResponse(BaseModel):
    detail: str
