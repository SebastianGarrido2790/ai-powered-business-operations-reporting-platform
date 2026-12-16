"""Configuration coverage tests for the M4 synthetic source (SDD 001, FLAG-3).

Governed by:
- SDD 001 §9 FLAG-3: a dedicated CSV source exposed for all five curated
  entities, added as configuration only (no new connector or migration).
- SDD 004 §5: every configured source/entity pair must carry a valid schema.
- INV-016: configuration is non-secret and lives outside application logic.
"""

from __future__ import annotations

from pathlib import Path
from typing import Final

import pytest

from app.core.connectors import ConnectorType
from app.modules.sourcing.config.sources import SourceRegistry, load_sources_config
from app.modules.sourcing.validation.config import ValidationConfig, load_validation_config

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SOURCES_FILE = PROJECT_ROOT / "config" / "sourcing" / "sources.yaml"
VALIDATION_FILE = PROJECT_ROOT / "config" / "sourcing" / "validation.yaml"

SOURCE_ID: Final[str] = "synthetic_sourcing"
EXPECTED_ENTITIES: Final[tuple[str, ...]] = (
    "supplier",
    "requisition",
    "quote",
    "purchase_order",
    "delivery",
)
REQUIRED_TARGETS: Final[dict[str, set[str]]] = {
    "supplier": {"external_record_id", "name", "country", "category"},
    "requisition": {
        "external_record_id",
        "requisition_number",
        "supplier_code",
        "requested_on",
        "needed_by",
        "status",
    },
    "quote": {
        "external_record_id",
        "quote_number",
        "requisition_number",
        "supplier_code",
        "amount",
        "currency",
        "quoted_on",
        "valid_until",
    },
    "purchase_order": {
        "external_record_id",
        "purchase_order_number",
        "supplier_code",
        "requisition_number",
        "total_amount",
        "currency",
        "ordered_on",
        "committed_delivery_date",
        "status",
    },
    "delivery": {
        "external_record_id",
        "delivery_number",
        "purchase_order_number",
        "delivered_on",
        "quantity",
        "unit",
    },
}


@pytest.fixture(scope="module")
def registry() -> SourceRegistry:
    return load_sources_config(SOURCES_FILE)


@pytest.fixture(scope="module")
def config(registry: SourceRegistry) -> ValidationConfig:
    return load_validation_config(VALIDATION_FILE, registry)


def test_synthetic_source_declares_all_entities(registry: SourceRegistry) -> None:
    definition = registry.get(SOURCE_ID)
    assert definition.connector_type == ConnectorType.CSV
    assert list(definition.authoritative_entities) == list(EXPECTED_ENTITIES)
    assert definition.external_id_field == "record_id"
    assert definition.source_timestamp_field == "source_timestamp"


def test_validation_covers_every_entity(config: ValidationConfig) -> None:
    sections = config.sources[SOURCE_ID]
    assert set(sections) == set(EXPECTED_ENTITIES)


@pytest.mark.parametrize("entity", EXPECTED_ENTITIES)
def test_entity_schema_covers_required_targets(config: ValidationConfig, entity: str) -> None:
    schema = config.sources[SOURCE_ID][entity]
    targets = {declaration.target for declaration in schema.fields.values()}
    assert REQUIRED_TARGETS[entity] <= targets, sorted(REQUIRED_TARGETS[entity] - targets)
    # Every record source carries an external id and a source timestamp.
    assert "external_record_id" in targets
    assert "source_timestamp" in targets


def test_money_and_quantity_fields_have_companions(config: ValidationConfig) -> None:
    quote = config.sources[SOURCE_ID]["quote"]
    amount = quote.fields["amount"]
    assert amount.currency_field == "currency"
    delivery = config.sources[SOURCE_ID]["delivery"]
    quantity = delivery.fields["quantity"]
    assert quantity.unit_field == "unit"
