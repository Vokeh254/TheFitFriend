"""Pydantic models enforcing the Companion Stylist JSON contract."""

from typing import List, Optional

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
    action_verb: str = Field(..., description="One plain action verb, e.g., 'Tuck', 'Roll', 'Put on'.")
    tweak: str = Field(..., description="Exactly what to do with the clothes right now.")
    rationale: str = Field(..., description="One simple reason the change looks good.")


class VibeMeter(BaseModel):
    silhouette: str = Field(..., description="Two or three plain words summing up the look.")
    confidence_rating: str = Field(..., description="One short plain sentence about how they should feel.")


class Combination(BaseModel):
    piece: str = Field(..., description="The specific garment already visible in the photo, e.g. 'your black trousers'.")
    suggestion: str = Field(..., description="What else it pairs well with, in one plain sentence.")


class StyleResponse(BaseModel):
    hype_check: str = Field(..., description="Short warm paragraph naming two real things that look good.")
    micro_adjustments: List[MicroAdjustment] = Field(
        ...,
        min_length=2,
        max_length=3,
        description="Exactly 2 to 3 distinct micro-adjustments or finishing flourishes.",
    )
    vibe_meter: VibeMeter
    occasion_score: Optional[int] = Field(
        default=None,
        ge=1,
        le=10,
        description="How well the outfit fits the occasion, 1 (poor match) to 10 (perfect).",
    )
    combinations: Optional[List[Combination]] = Field(
        default=None,
        description="2 to 3 pairing suggestions using garments already visible in the photo.",
    )


class ErrorResponse(BaseModel):
    detail: str


class WeatherResponse(BaseModel):
    city: str
    description: str
    temp_c: float
    summary: str
    forecast: list = Field(default_factory=list, description="Next 12 hours of forecast")
