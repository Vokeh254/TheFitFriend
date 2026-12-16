"""Runtime configuration for the Companion Stylist engine.

All values are overridable via environment variables or a local `.env` file.
`ENGINE_MODE` controls provider resolution:

- "live"  -> always call the configured vision model.
- "mock"  -> always use the deterministic offline generator (tests, demos).
- "auto"  -> live when an API key is present, mock otherwise.
"""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    engine_mode: str = "auto"

    # Vision provider (OpenAI-compatible chat-completions API).
    openai_api_key: str | None = None
    openai_base_url: str | None = None
    vision_model: str = "gpt-4o-mini"

    # Sampling knobs for the stylist voice.
    temperature: float = 0.7
    max_output_tokens: int = 1200

    # Safety net: how many times to re-ask the model when its output fails
    # schema validation (non-JSON, fenced JSON, wrong adjustment count, ...).
    max_generation_attempts: int = 2


@lru_cache
def get_settings() -> Settings:
    return Settings()
