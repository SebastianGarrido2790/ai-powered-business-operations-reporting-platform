"""Core LLM gateway unit tests (SDD 001 Part A, FR-LG-01..06)."""

from __future__ import annotations

import uuid
from decimal import Decimal

import pytest
from pydantic import BaseModel, ConfigDict

from app.core.llm.errors import (
    LlmInputLimitError,
    LlmTransientError,
    LlmValidationError,
    error_for_http_status,
    timeout_error,
)
from app.core.llm.fake import FakeLlmClient
from app.core.llm.gateway import LlmGateway
from app.core.llm.store import LlmExecutionStore
from app.core.llm.types import (
    LlmExecutionRecord,
    LlmPricing,
    LlmRequest,
    LlmSettings,
    LlmUsage,
)


class _Output(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    intent: str
    count: int


class _RecordingStore(LlmExecutionStore):
    """In-memory store double capturing records (no DB)."""

    def __init__(self) -> None:
        self.records: list[LlmExecutionRecord] = []

    def record(self, record: LlmExecutionRecord) -> uuid.UUID:
        self.records.append(record)
        return uuid.uuid4()


def _request(**overrides: object) -> LlmRequest:
    values: dict[str, object] = {
        "task_name": "classify",
        "system_instruction": "Classify the message.",
        "user_data": "untrusted body text",
        "prompt_version": "comm-v1",
        "schema_version": "1.0.0",
        "module_id": "sourcing",
        "correlation_id": "corr-1",
    }
    values.update(overrides)
    return LlmRequest(**values)  # type: ignore[arg-type]


def _gateway(client: FakeLlmClient, store: _RecordingStore | None = None) -> LlmGateway:
    settings = LlmSettings(
        provider="fake",
        model_id="fake-model",
        input_price_per_million_usd=Decimal("1.00"),
        output_price_per_million_usd=Decimal("2.00"),
        pricing_version="test-pricing-v1",
    )
    return LlmGateway(client, settings, store=store)


def test_valid_response_validates_and_records_success() -> None:
    client = FakeLlmClient()
    client.respond_payload({"intent": "delivery_delay", "count": 3})
    store = _RecordingStore()
    response = _gateway(client, store).invoke(_request(), _Output)
    assert response.output.intent == "delivery_delay"
    assert response.output.count == 3
    assert response.provider == "fake"
    assert response.estimated_cost_usd == Decimal("0.000020")
    assert len(client.calls) == 1  # zero gateway retries
    assert len(store.records) == 1
    record = store.records[0]
    assert record.outcome == "SUCCEEDED"
    assert record.input_tokens == 10 and record.output_tokens == 5
    assert record.error_code is None
    assert record.pricing_version == "test-pricing-v1"


def test_malformed_json_is_permanent_validation_error_without_leaking_content() -> None:
    client = FakeLlmClient()
    client.respond_raw("{not json secret-payload")
    store = _RecordingStore()
    with pytest.raises(LlmValidationError) as excinfo:
        _gateway(client, store).invoke(_request(), _Output)
    assert excinfo.value.retryable is False
    assert excinfo.value.error_code == "malformed_json"
    assert "secret-payload" not in str(excinfo.value)
    assert store.records[0].outcome == "FAILED"
    assert store.records[0].error_code == "malformed_json"


@pytest.mark.parametrize(
    "payload",
    [
        {"intent": "x", "count": 1, "extra": "y"},  # extra key forbidden
        {"intent": "x"},  # missing required field
        {"intent": "x", "count": "not-an-int"},  # wrong type
    ],
)
def test_schema_violations_are_permanent_and_sanitized(payload: dict[str, object]) -> None:
    client = FakeLlmClient()
    client.respond_payload(payload)
    store = _RecordingStore()
    with pytest.raises(LlmValidationError) as excinfo:
        _gateway(client, store).invoke(_request(), _Output)
    assert excinfo.value.error_code == "schema_validation_failed"
    assert store.records[0].outcome == "FAILED"
    assert store.records[0].error_code == "schema_validation_failed"


def test_oversized_input_fails_closed_without_calling_provider() -> None:
    client = FakeLlmClient()
    client.respond_payload({"intent": "x", "count": 1})
    store = _RecordingStore()
    with pytest.raises(LlmInputLimitError):
        _gateway(client, store).invoke(_request(user_data="x" * 64, max_input_chars=32), _Output)
    assert client.calls == []
    assert store.records[0].outcome == "FAILED"
    assert store.records[0].error_code == "input_limit_exceeded"


@pytest.mark.parametrize(
    "status,retryable",
    [(429, True), (500, True), (503, True), (401, False), (403, False), (404, False)],
)
def test_http_status_classification(status: int, retryable: bool) -> None:
    error = error_for_http_status(status)
    assert error.retryable is retryable


def test_transient_error_propagates_with_zero_retries() -> None:
    client = FakeLlmClient()
    client.fail(timeout_error())
    client.respond_payload({"intent": "x", "count": 1})  # must remain unused
    store = _RecordingStore()
    with pytest.raises(LlmTransientError):
        _gateway(client, store).invoke(_request(), _Output)
    assert len(client.calls) == 1
    assert store.records[0].outcome == "FAILED"
    assert store.records[0].error_code == "timeout"


def test_unconfigured_pricing_yields_unknown_cost() -> None:
    pricing = LlmPricing()
    assert pricing.estimate_cost_usd(LlmUsage(input_tokens=100, output_tokens=50)) is None


def test_live_configuration_fails_closed_without_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "someone")
    monkeypatch.setenv("LLM_MODEL_ID", "some-model")
    # Empty string overrides any .env-provided key (env vars beat env file).
    monkeypatch.setenv("LLM_API_KEY", "")
    settings = LlmSettings()
    with pytest.raises(Exception, match="not configured"):
        settings.require_live_configuration()
    monkeypatch.setenv("LLM_API_KEY", "test-key-value")
    assert LlmSettings().require_live_configuration() == ("someone", "some-model")
