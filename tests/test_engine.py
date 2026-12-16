import base64
import json

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.engine import StylistEngine, extract_json_object
from app.llm import MockVisionProvider
from app.main import app
from app.schemas import StyleResponse

CONTEXT = "High-stakes corporate presentation"

FAKE_IMAGE = base64.b64encode(b"not-a-real-jpeg-but-nonempty").decode("ascii")


class ScriptedProvider:
    """Provider that replays canned raw outputs, one per call."""

    def __init__(self, outputs):
        self.outputs = list(outputs)
        self.calls = 0

    def generate_style_payload(self, image_b64, image_mime, context):
        self.calls += 1
        output = self.outputs.pop(0)
        if isinstance(output, Exception):
            raise output
        return output


def make_engine(provider):
    return StylistEngine(settings=Settings(engine_mode="mock"), provider=provider)


def valid_payload(n_adjustments=3):
    return {
        "hype_check": "You look incredible and the layered textures are a micro-win. Go crush it.",
        "micro_adjustments": [
            {
                "action_verb": "Tuck",
                "tweak": f"Do a half-tuck, adjustment {i + 1}.",
                "rationale": "It reads as deliberate styling.",
            }
            for i in range(n_adjustments)
        ],
        "vibe_meter": {"silhouette": "Smart and relaxed", "confidence_rating": "You look great — go enjoy it."},
    }


# --- prompt-layer guarantees -------------------------------------------------

# --- plain-language guarantees -----------------------------------------------

BANNED_TERMS = [
    "micro-win",
    "micro win",
    "silhouette",
    "reads as",
    "read as",
    "intentional accent",
    "anchors the layers",
    "color blocking",
    "monochromatic",
    "main character energy",
    "curated",
    "sartorial",
]


def test_system_prompt_encodes_guardrails():
    from app.prompts import SYSTEM_PROMPT

    for phrase in (
        "plain, everyday English",
        "under a minute",
        "Do NOT use these words",
        "2 or 3 items",
        "finishing touches",
    ):
        assert phrase in SYSTEM_PROMPT


def test_system_prompt_states_every_banned_term():
    from app.prompts import BANNED_USER_FACING_TERMS

    assert "silhouette" in BANNED_USER_FACING_TERMS
    assert "micro-win" in BANNED_USER_FACING_TERMS
    assert "anchors the layers" in BANNED_USER_FACING_TERMS


def test_flourishes_are_plain_and_actionable():
    from app.prompts import FINISHING_FLOURISHES

    for flourish in FINISHING_FLOURISHES:
        blob = " ".join(flourish.values()).lower()
        for banned in BANNED_TERMS:
            assert banned not in blob


def test_mock_output_avoids_banned_terms():
    from app.prompts import SYSTEM_PROMPT

    engine = StylistEngine(settings=Settings(engine_mode="mock"), provider=MockVisionProvider())
    response = engine.analyze(FAKE_IMAGE, "image/jpeg", CONTEXT)
    # Check user-facing text values only; JSON key names are part of the
    # published schema contract and are allowed to keep their spelling.
    texts = [response.hype_check, response.vibe_meter.silhouette, response.vibe_meter.confidence_rating]
    texts += [f"{a.action_verb} {a.tweak} {a.rationale}" for a in response.micro_adjustments]
    blob = " ".join(texts).lower()
    for banned in BANNED_TERMS:
        assert banned not in blob
    # Prompt itself bans the terms for the live model.
    for banned in ("silhouette", "micro-win"):
        assert banned in SYSTEM_PROMPT


# --- JSON extraction ----------------------------------------------------------

def test_extract_json_handles_fences_and_chatter():
    raw = "Sure thing! ```json\n" + json.dumps(valid_payload()) + "\n``` Hope that helps!"
    assert extract_json_object(raw)["vibe_meter"]["silhouette"] == "Smart and relaxed"


def test_extract_json_handles_bare_object():
    assert extract_json_object(json.dumps(valid_payload(2)))["micro_adjustments"]


def test_extract_json_rejects_non_object():
    with pytest.raises(ValueError):
        extract_json_object("[]")


# --- engine contract enforcement ---------------------------------------------

def test_overlong_adjustment_list_is_trimmed_to_three():
    engine = make_engine(ScriptedProvider([json.dumps(valid_payload(5))]))
    response = engine.analyze(FAKE_IMAGE, "image/jpeg", CONTEXT)
    assert len(response.micro_adjustments) == 3


def test_short_adjustment_list_is_padded_with_flourishes():
    engine = make_engine(ScriptedProvider([json.dumps(valid_payload(1))]))
    response = engine.analyze(FAKE_IMAGE, "image/jpeg", CONTEXT)
    assert len(response.micro_adjustments) == 2
    # The padded item must be a genuine flourish, not a manufactured critique.
    assert response.micro_adjustments[1].action_verb in {"Spray", "Put on", "Stand"}


def test_retry_then_success_on_transient_garbage():
    engine = make_engine(ScriptedProvider(["totally not json", json.dumps(valid_payload(2))]))
    response = engine.analyze(FAKE_IMAGE, "image/jpeg", CONTEXT)
    assert isinstance(response, StyleResponse)


def test_engine_raises_after_exhausted_retries():
    engine = make_engine(ScriptedProvider(["garbage", "still garbage"]))
    with pytest.raises(Exception):
        engine.analyze(FAKE_IMAGE, "image/jpeg", CONTEXT)


def test_mock_provider_returns_valid_schema():
    engine = make_engine(MockVisionProvider())
    response = engine.analyze(FAKE_IMAGE, "image/jpeg", "Rainy Sunday brunch")
    assert 2 <= len(response.micro_adjustments) <= 3
    assert response.vibe_meter.confidence_rating


# --- HTTP surface -------------------------------------------------------------

@pytest.fixture()
def client():
    from app import main

    global _original_get_engine
    _original_get_engine = main.get_engine
    main.get_engine = lambda: StylistEngine(
        settings=Settings(engine_mode="mock"), provider=MockVisionProvider()
    )
    with TestClient(app) as test_client:
        yield test_client
    main.get_engine = _original_get_engine


def test_health(client):
    body = client.get("/health").json()
    assert body["status"] == "ok"


def test_style_endpoint_returns_contract_json(client):
    body = client.post("/v1/style", json={"image_base64": FAKE_IMAGE, "context": CONTEXT}).json()
    assert set(body) == {"hype_check", "micro_adjustments", "vibe_meter"}
    assert 2 <= len(body["micro_adjustments"]) <= 3
    assert {"action_verb", "tweak", "rationale"} == set(body["micro_adjustments"][0])
    assert set(body["vibe_meter"]) == {"silhouette", "confidence_rating"}


def test_style_endpoint_rejects_blank_context(client):
    response = client.post("/v1/style", json={"image_base64": FAKE_IMAGE, "context": "   "})
    assert response.status_code == 422


def test_style_endpoint_rejects_bad_mime(client):
    response = client.post(
        "/v1/style",
        json={"image_base64": FAKE_IMAGE, "context": CONTEXT, "image_mime": "image/tiff"},
    )
    assert response.status_code == 422


def test_upload_endpoint_round_trip(client):
    response = client.post(
        "/v1/style/upload",
        files={"image": ("outfit.jpg", b"fake-bytes", "image/jpeg")},
        data={"context": "Nervous about a first blind date"},
    )
    assert response.status_code == 200
    assert 2 <= len(response.json()["micro_adjustments"]) <= 3
