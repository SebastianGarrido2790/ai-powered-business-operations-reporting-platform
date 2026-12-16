"""Deterministic synthetic sourcing history generator for M4.

Governed by:
- SDD 001 (M4-D01): 18-month programmatic synthetic dataset with injected,
  labelled anomalies, explicit limitations, and a committed manifest.
- PRD NFR-DAT-05: every record is visibly synthetic at every layer.
- INV-006/INV-009: the manifest is evaluation ground truth, never operational
  state; generated business keys are stable and replay-safe.
- INV-017: standard library only; no DVC, MLflow, network, database, or
  wall-clock dependency.

The generator emits one CSV per curated sourcing entity plus a canonical
manifest. It never classifies, computes baselines, or writes operational state.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import os
import random
import statistics
import sys
import tempfile
from collections import defaultdict
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, Final

DEFAULT_SEED: Final[int] = 20261214
DEFAULT_CUTOFF: Final[str] = "2026-11-30T23:59:00Z"
DEFAULT_OUTPUT_DIR: Final[Path] = Path("data/synthetic/generated")
DEFAULT_MANIFEST: Final[Path] = Path("data/synthetic/manifest.json")

DATASET_ID: Final[str] = "synthetic-m4-reference"
SCHEMA_VERSION: Final[str] = "1.0.0"
SOURCE_ID: Final[str] = "synthetic_sourcing"
SYNTHETIC_PREFIX: Final[str] = "SYN-"
DATA_ORIGIN: Final[str] = "synthetic"
HORIZON_MONTHS: Final[int] = 18
SUPPLIER_COUNT: Final[int] = 12
CATEGORY_DISTRIBUTION: Final[Mapping[str, int]] = {
    "COMPONENTS": 5,
    "SERVICES": 4,
    "LOGISTICS": 3,
}
ANOMALY_RATE: Final[float] = 0.08
SEVERITY_MIX: Final[Mapping[str, float]] = {"HIGH": 0.20, "MEDIUM": 0.50, "LOW": 0.30}
CURRENCY_MIX: Final[Mapping[str, float]] = {"USD": 0.85, "EUR": 0.15}
THIN_SUPPLIERS: Final[tuple[str, ...]] = ("SYN-SUP-09", "SYN-SUP-12")
INACTIVE_SUPPLIER: Final[str] = "SYN-SUP-05"
NO_QUOTE_SUPPLIER: Final[str] = "SYN-SUP-08"
UNLINKED_REQUISITION_INDICES: Final[frozenset[int]] = frozenset({13, 137, 271})
CANCELLED_PO_INDEX: Final[int] = 7
OUTLIER_EUR_SUPPLIERS: Final[frozenset[str]] = frozenset({"SYN-SUP-03", "SYN-SUP-07", "SYN-SUP-11"})

COUNT_BANDS: Final[Mapping[str, tuple[int, int]]] = {
    "supplier": (SUPPLIER_COUNT, SUPPLIER_COUNT),
    "requisition": (400, 500),
    "quote": (520, 660),
    "purchase_order": (390, 480),
    "delivery": (400, 500),
}

CATEGORY_BASE_PRICE: Final[Mapping[str, Decimal]] = {
    "COMPONENTS": Decimal("250.00"),
    "SERVICES": Decimal("180.00"),
    "LOGISTICS": Decimal("140.00"),
}
CATEGORY_RESPONSE_DAYS: Final[Mapping[str, int]] = {
    "COMPONENTS": 3,
    "SERVICES": 5,
    "LOGISTICS": 7,
}
CATEGORY_LEAD_DAYS: Final[Mapping[str, int]] = {
    "COMPONENTS": 21,
    "SERVICES": 14,
    "LOGISTICS": 10,
}

CSV_COLUMNS: Final[Mapping[str, tuple[str, ...]]] = {
    "suppliers.csv": (
        "record_id",
        "source_timestamp",
        "data_origin",
        "name",
        "country",
        "category",
    ),
    "requisitions.csv": (
        "record_id",
        "source_timestamp",
        "data_origin",
        "requisition_no",
        "supplier_code",
        "requested_on",
        "needed_by",
        "status",
    ),
    "quotes.csv": (
        "record_id",
        "source_timestamp",
        "data_origin",
        "quote_no",
        "requisition_no",
        "supplier_code",
        "quoted_on",
        "amount",
        "currency",
        "valid_until",
    ),
    "purchase_orders.csv": (
        "record_id",
        "source_timestamp",
        "data_origin",
        "po_number",
        "requisition_no",
        "supplier_code",
        "ordered_on",
        "committed_delivery_date",
        "amount",
        "currency",
        "status",
    ),
    "deliveries.csv": (
        "record_id",
        "source_timestamp",
        "data_origin",
        "delivery_no",
        "po_number",
        "delivered_on",
        "quantity",
        "unit",
    ),
}

ENTITY_FOR_FILE: Final[Mapping[str, str]] = {
    "suppliers.csv": "supplier",
    "requisitions.csv": "requisition",
    "quotes.csv": "quote",
    "purchase_orders.csv": "purchase_order",
    "deliveries.csv": "delivery",
}


class DatasetParameterError(ValueError):
    """Raised when declared generator parameters are invalid or inconsistent."""


def _parse_cutoff(cutoff: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(cutoff.replace("Z", "+00:00"))
    except ValueError as exc:
        raise DatasetParameterError(f"invalid cutoff '{cutoff}'") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _month_starts(cutoff: datetime, horizon_months: int) -> list[tuple[int, int]]:
    months: list[tuple[int, int]] = []
    for offset in range(horizon_months - 1, -1, -1):
        total = cutoff.year * 12 + (cutoff.month - 1) - offset
        months.append((total // 12, total % 12 + 1))
    return months


def _validate_parameters(seed: int, cutoff: datetime) -> None:
    if seed < 0:
        raise DatasetParameterError("seed must be a non-negative integer")
    if sum(CATEGORY_DISTRIBUTION.values()) != SUPPLIER_COUNT:
        raise DatasetParameterError("category distribution must sum to the supplier count")
    if len(CATEGORY_DISTRIBUTION) != 3:
        raise DatasetParameterError("exactly three categories are required")
    if not 0.05 <= ANOMALY_RATE <= 0.10:
        raise DatasetParameterError("anomaly rate must be within the approved 5-10% range")
    if any(value <= 0 for value in SEVERITY_MIX.values()):
        raise DatasetParameterError("severity mix entries must be positive")
    if not math.isclose(sum(SEVERITY_MIX.values()), 1.0, abs_tol=1e-9):
        raise DatasetParameterError("severity mix must sum to 1.0")
    if not math.isclose(sum(CURRENCY_MIX.values()), 1.0, abs_tol=1e-9):
        raise DatasetParameterError("currency mix must sum to 1.0")
    if cutoff.month < 1 or cutoff.month > 12:
        raise DatasetParameterError("cutoff must contain a valid calendar month")


def _canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _parameters(seed: int, cutoff: str, months: Sequence[tuple[int, int]]) -> dict[str, Any]:
    return {
        "seed": seed,
        "cutoff": cutoff,
        "horizon_months": HORIZON_MONTHS,
        "period_start": f"{months[0][0]:04d}-{months[0][1]:02d}",
        "period_end": f"{months[-1][0]:04d}-{months[-1][1]:02d}",
        "supplier_count": SUPPLIER_COUNT,
        "category_distribution": dict(CATEGORY_DISTRIBUTION),
        "anomaly_rate": ANOMALY_RATE,
        "severity_mix": dict(SEVERITY_MIX),
        "currencies": dict(CURRENCY_MIX),
        "volume_bands": {key: list(band) for key, band in COUNT_BANDS.items()},
        "thin_suppliers": list(THIN_SUPPLIERS),
        "inactive_supplier": INACTIVE_SUPPLIER,
        "no_quote_supplier": NO_QUOTE_SUPPLIER,
    }


def _iso(value: date | None) -> str:
    return "" if value is None else value.isoformat()


def _decimal(value: Decimal | None) -> str:
    return "" if value is None else f"{value:.4f}"


def _build_suppliers(rng: random.Random) -> list[dict[str, Any]]:
    categories: list[str] = []
    for category, count in CATEGORY_DISTRIBUTION.items():
        categories.extend([category] * count)

    countries = ("USA", "DEU", "GBR", "FRA", "NLD", "ESP")
    suppliers: list[dict[str, Any]] = []
    for index, category in enumerate(categories, start=1):
        code = f"{SYNTHETIC_PREFIX}SUP-{index:02d}"
        suppliers.append(
            {
                "record_id": code,
                "name": f"Synthetic {category.title()} Supplier {index:02d}",
                "country": countries[(index - 1) % len(countries)],
                "category": category,
                "price_factor": rng.uniform(0.85, 1.15),
                "lead_days": CATEGORY_LEAD_DAYS[category] + rng.randint(-2, 2),
                "response_days": CATEGORY_RESPONSE_DAYS[category] + rng.randint(-1, 1),
                "primary_currency": "USD",
            }
        )
    return suppliers


def _currency_for(supplier: Mapping[str, Any], rng: random.Random) -> str:
    if supplier["record_id"] in OUTLIER_EUR_SUPPLIERS and rng.random() < 0.35:
        return "EUR"
    return "USD"


def _severity_assignment(count: int, rng: random.Random) -> list[str]:
    high = round(count * SEVERITY_MIX["HIGH"])
    low = round(count * SEVERITY_MIX["LOW"])
    medium = max(0, count - high - low)
    severities = ["HIGH"] * high + ["MEDIUM"] * medium + ["LOW"] * low
    while len(severities) < count:
        severities.append("MEDIUM")
    rng.shuffle(severities)
    return severities[:count]


def _magnitude_assignment(count: int) -> list[str]:
    return ["strong" if index % 2 == 0 else "subtle" for index in range(count)]


def _percentile_metrics(values: Sequence[float]) -> tuple[float, float]:
    if not values:
        return 0.0, 0.0
    mean = statistics.fmean(values)
    deviation = statistics.stdev(values) if len(values) > 1 else 0.0
    return mean, deviation


def _use_case_metrics(
    metric: Mapping[str, float],
    labels: Sequence[Mapping[str, Any]],
    *,
    suppliers_by_code: Mapping[str, Mapping[str, Any]],
    record_supplier: Mapping[str, str],
    record_month: Mapping[str, str],
    window_start: str,
    candidates: int,
    missing: int,
) -> dict[str, Any]:
    anomaly_keys = {str(label["key"]) for label in labels}
    normal_values = [value for key, value in metric.items() if key not in anomaly_keys]
    anomaly_values = [value for key, value in metric.items() if key in anomaly_keys]
    normal_mean, normal_sd = _percentile_metrics(normal_values)
    anomaly_mean = statistics.fmean(anomaly_values) if anomaly_values else 0.0
    separability = (
        (anomaly_mean - normal_mean) / normal_sd if normal_sd > 0 and anomaly_values else None
    )

    eligible_by_supplier: dict[str, int] = defaultdict(int)
    window_by_supplier: dict[str, int] = defaultdict(int)
    anomaly_by_supplier: dict[str, int] = defaultdict(int)
    eligible_by_category: dict[str, int] = defaultdict(int)
    window_by_category: dict[str, int] = defaultdict(int)
    for key in metric:
        supplier = record_supplier[key]
        category = str(suppliers_by_code[supplier]["category"])
        eligible_by_supplier[supplier] += 1
        eligible_by_category[category] += 1
        if record_month[key] >= window_start:
            window_by_supplier[supplier] += 1
            window_by_category[category] += 1
    for label in labels:
        anomaly_by_supplier[str(label["supplier_code"])] += 1

    severity_counts = dict.fromkeys(SEVERITY_MIX, 0)
    magnitude_counts = {"strong": 0, "subtle": 0}
    for label in labels:
        severity_counts[str(label["severity"])] += 1
        magnitude_counts[str(label["magnitude"])] += 1

    return {
        "eligible": len(metric),
        "anomalies": len(labels),
        "rate": round(len(labels) / len(metric), 6) if metric else 0.0,
        "severity": severity_counts,
        "magnitude": magnitude_counts,
        "candidates": candidates,
        "missing": missing,
        "missing_rate": round(missing / candidates, 6) if candidates else 0.0,
        "variability": round(normal_sd / normal_mean, 6) if normal_mean else 0.0,
        "normal_mean": round(normal_mean, 6),
        "normal_sd": round(normal_sd, 6),
        "anomaly_mean": round(anomaly_mean, 6) if anomaly_values else None,
        "separability_ratio": round(separability, 6) if separability is not None else None,
        "per_supplier": {
            code: {
                "eligible": eligible_by_supplier[code],
                "eligible_last_12_months": window_by_supplier[code],
                "anomalies": anomaly_by_supplier[code],
            }
            for code in sorted(eligible_by_supplier)
        },
        "per_category": {
            category: {
                "eligible": eligible_by_category[category],
                "eligible_last_12_months": window_by_category[category],
            }
            for category in sorted(eligible_by_category)
        },
    }


def build_dataset(seed: int, cutoff: str) -> dict[str, Any]:
    """Build the complete in-memory dataset and manifest (no file writes)."""
    cutoff_dt = _parse_cutoff(cutoff)
    _validate_parameters(seed, cutoff_dt)
    months = _month_starts(cutoff_dt, HORIZON_MONTHS)
    rng = random.Random(seed)

    suppliers = _build_suppliers(rng)
    suppliers_by_code = {str(supplier["record_id"]): supplier for supplier in suppliers}
    timestamp = f"{cutoff_dt:%Y-%m-%dT%H:%M:%S}+00:00"

    requisitions: list[dict[str, Any]] = []
    quotes: list[dict[str, Any]] = []
    purchase_orders: list[dict[str, Any]] = []
    deliveries: list[dict[str, Any]] = []

    missing_committed: list[dict[str, str]] = []
    missing_actual: list[dict[str, str]] = []
    partial_deliveries: list[dict[str, Any]] = []
    cancelled_pos: list[str] = []
    unlinked: list[dict[str, str]] = []

    req_seq = quote_seq = po_seq = delivery_seq = 0
    last_month_index = len(months) - 1

    for month_index, (year, month) in enumerate(months):
        for supplier_index, supplier in enumerate(suppliers, start=1):
            code = str(supplier["record_id"])
            if code in THIN_SUPPLIERS and month_index % 3 != 0:
                continue
            if code == INACTIVE_SUPPLIER and month_index == last_month_index:
                continue

            per_month = (
                1
                if code in THIN_SUPPLIERS
                else 2 + (1 if (month_index + supplier_index) % 3 == 0 else 0)
            )
            for _ in range(per_month):
                req_seq += 1
                requisition_no = f"{SYNTHETIC_PREFIX}REQ-{req_seq:04d}"
                requested_on = date(year, month, 1 + rng.randrange(24))
                needed_by = requested_on + timedelta(days=rng.randint(35, 70))
                statuses = ("CLOSED", "CLOSED", "CLOSED", "OPEN", "APPROVED", "CONVERTED")
                requisitions.append(
                    {
                        "record_id": f"{SYNTHETIC_PREFIX}REC-{req_seq:04d}",
                        "requisition_no": requisition_no,
                        "supplier_code": code,
                        "requested_on": requested_on,
                        "needed_by": needed_by,
                        "status": statuses[(req_seq + month_index) % len(statuses)],
                        "_requested_on": requested_on,
                    }
                )

                linked_quotes: list[dict[str, Any]] = []
                if code != NO_QUOTE_SUPPLIER and req_seq not in UNLINKED_REQUISITION_INDICES:
                    quote_count = 1 + (1 if req_seq % 2 == 0 else 0)
                    for quote_index in range(quote_count):
                        quote_seq += 1
                        response_days = max(1, int(supplier["response_days"]) + rng.randint(-1, 1))
                        quoted_on = requested_on + timedelta(days=response_days)
                        valid_until = quoted_on + timedelta(days=rng.randint(30, 60))
                        quantity = rng.randint(10, 200)
                        price = CATEGORY_BASE_PRICE[str(supplier["category"])] * Decimal(
                            str(supplier["price_factor"])
                        )
                        amount = (
                            price * quantity * Decimal(str(rng.uniform(0.96, 1.04)))
                        ).quantize(Decimal("0.0001"))
                        quote: dict[str, Any] = {
                            "record_id": f"{SYNTHETIC_PREFIX}QUO-{quote_seq:04d}",
                            "quote_no": f"{SYNTHETIC_PREFIX}QTN-{quote_seq:04d}",
                            "requisition_no": requisition_no,
                            "supplier_code": code,
                            "quoted_on": quoted_on,
                            "amount": amount,
                            "currency": _currency_for(supplier, rng),
                            "valid_until": valid_until,
                            # Kept for internal provenance but never emitted: CSV
                            # cells are strings and the validator intentionally
                            # rejects string integers for the lead_time_days target.
                            # The three M4 use cases derive lead time from delivery
                            # committed vs delivered dates, not this quoted value.
                            "lead_time_days": int(supplier["lead_days"]) + rng.randint(-3, 3),
                            "_requested_on": requested_on,
                            "_quote_index": quote_index,
                        }
                        quotes.append(quote)
                        linked_quotes.append(quote)
                else:
                    unlinked.append(
                        {
                            "entity": "requisition",
                            "key": requisition_no,
                            "reason": "no linked quote",
                        }
                    )

                po_seq += 1
                po_number = f"{SYNTHETIC_PREFIX}PO-{po_seq:04d}"
                if linked_quotes:
                    anchor = linked_quotes[0]
                    ordered_on = anchor["quoted_on"] + timedelta(days=rng.randint(1, 3))
                    ratio = Decimal(str(rng.uniform(0.985, 1.015)))
                    amount = (anchor["amount"] * ratio).quantize(Decimal("0.0001"))
                    currency = anchor["currency"]
                    quote_key = anchor["quote_no"]
                else:
                    ordered_on = requested_on + timedelta(days=rng.randint(4, 8))
                    amount = (
                        CATEGORY_BASE_PRICE[str(supplier["category"])]
                        * Decimal(str(supplier["price_factor"]))
                        * rng.randint(10, 200)
                    ).quantize(Decimal("0.0001"))
                    currency = "USD"
                    quote_key = None

                lead_days = max(5, int(supplier["lead_days"]) + rng.randint(-3, 3))
                committed = ordered_on + timedelta(days=lead_days)
                cancelled = po_seq == CANCELLED_PO_INDEX
                status = (
                    "CANCELLED"
                    if cancelled
                    else rng.choice(
                        ("DELIVERED", "DELIVERED", "CLOSED", "OPEN", "PARTIALLY_DELIVERED")
                    )
                )
                po = {
                    "record_id": f"{SYNTHETIC_PREFIX}POC-{po_seq:04d}",
                    "po_number": po_number,
                    "requisition_no": requisition_no,
                    "supplier_code": code,
                    "ordered_on": ordered_on,
                    "committed_delivery_date": committed,
                    "amount": amount,
                    "currency": currency,
                    "status": status,
                    "_quote_key": quote_key,
                    "_cancelled": cancelled,
                }
                purchase_orders.append(po)
                if cancelled:
                    cancelled_pos.append(po_number)
                    continue

                if po_seq % 32 == 0:
                    po["committed_delivery_date"] = None
                    missing_committed.append(
                        {
                            "entity": "purchase_order",
                            "key": po_number,
                            "field": "committed_delivery_date",
                        }
                    )

                delay = rng.choice((0, 0, 0, 1, 1, 2, 2, 3, 4, 5))
                delivered_on = ordered_on + timedelta(days=lead_days + delay)
                delivery_seq += 1
                delivery_numbers = [f"{SYNTHETIC_PREFIX}DLV-{delivery_seq:04d}"]
                delivery = {
                    "record_id": f"{SYNTHETIC_PREFIX}DLC-{delivery_seq:04d}",
                    "delivery_no": delivery_numbers[0],
                    "po_number": po_number,
                    "delivered_on": delivered_on,
                    "quantity": Decimal(str(rng.randint(20, 100))).quantize(Decimal("0.0001")),
                    "unit": "EA",
                    "_po_key": po_number,
                }
                deliveries.append(delivery)

                if po_seq % 20 == 0 and po["committed_delivery_date"] is not None:
                    delivery_seq += 1
                    second = {
                        "record_id": f"{SYNTHETIC_PREFIX}DLC-{delivery_seq:04d}",
                        "delivery_no": f"{SYNTHETIC_PREFIX}DLV-{delivery_seq:04d}",
                        "po_number": po_number,
                        "delivered_on": delivered_on + timedelta(days=rng.randint(1, 4)),
                        "quantity": Decimal(str(rng.randint(10, 60))).quantize(Decimal("0.0001")),
                        "unit": "EA",
                        "_po_key": po_number,
                    }
                    deliveries.append(second)
                    partial_deliveries.append(
                        {
                            "purchase_order": po_number,
                            "deliveries": [delivery["delivery_no"], second["delivery_no"]],
                        }
                    )

                last_delivery = deliveries[-1]
                if delivery_seq % 41 == 0:
                    last_delivery["delivered_on"] = None
                    po["status"] = "OPEN"
                    missing_actual.append(
                        {
                            "entity": "delivery",
                            "key": str(last_delivery["delivery_no"]),
                            "field": "delivered_on",
                        }
                    )

    # ------------------------------------------------------------------
    # Anomaly injection, per use case, independent and disjoint.
    # ------------------------------------------------------------------
    quote_by_no: dict[str, dict[str, Any]] = {str(quote["quote_no"]): quote for quote in quotes}
    po_by_no: dict[str, dict[str, Any]] = {str(po["po_number"]): po for po in purchase_orders}
    delivery_by_no: dict[str, dict[str, Any]] = {
        str(delivery["delivery_no"]): delivery for delivery in deliveries
    }
    requisition_by_no: dict[str, dict[str, Any]] = {
        str(requisition["requisition_no"]): requisition for requisition in requisitions
    }

    response_metric: dict[str, float] = {}
    for quote in quotes:
        request = requisition_by_no[str(quote["requisition_no"])]
        if quote["quoted_on"] is not None and request["_requested_on"] is not None:
            response_metric[str(quote["quote_no"])] = float(
                (quote["quoted_on"] - request["_requested_on"]).days
            )

    response_labels: list[dict[str, Any]] = []
    response_anomaly_quotes: set[str] = set()
    response_count = round(len(response_metric) * ANOMALY_RATE)
    if response_count > 0:
        response_keys = rng.sample(sorted(response_metric), response_count)
        severities = _severity_assignment(response_count, rng)
        magnitudes = _magnitude_assignment(response_count)
        for key, severity, magnitude in zip(response_keys, severities, magnitudes, strict=True):
            quote = quote_by_no[key]
            request = requisition_by_no[str(quote["requisition_no"])]
            extra = rng.randint(6, 8) if magnitude == "subtle" else rng.randint(15, 22)
            quote["quoted_on"] = request["_requested_on"] + timedelta(
                days=int(response_metric[key]) + extra
            )
            response_metric[key] = float(int(response_metric[key]) + extra)
            if quote["valid_until"] is not None and quote["valid_until"] < quote["quoted_on"]:
                quote["valid_until"] = quote["quoted_on"] + timedelta(days=30)
            response_anomaly_quotes.add(key)
            response_labels.append(
                {
                    "use_case": "response_time",
                    "entity": "quote",
                    "key": key,
                    "supplier_code": quote["supplier_code"],
                    "severity": severity,
                    "magnitude": magnitude,
                    "metric": "response_days",
                }
            )

    price_metric: dict[str, float] = {}
    for po in purchase_orders:
        if po["_cancelled"]:
            continue
        linked_quote = quote_by_no.get(str(po["_quote_key"])) if po["_quote_key"] else None
        if linked_quote is None or linked_quote["amount"] is None or po["amount"] is None:
            continue
        if linked_quote["currency"] != po["currency"]:
            continue
        price_metric[str(po["po_number"])] = float(po["amount"] / linked_quote["amount"])

    price_candidates = {
        key: value
        for key, value in price_metric.items()
        if str(po_by_no[key]["_quote_key"]) not in response_anomaly_quotes
    }
    price_labels: list[dict[str, Any]] = []
    price_count = round(len(price_candidates) * ANOMALY_RATE)
    if price_count > 0:
        price_keys = rng.sample(sorted(price_candidates), price_count)
        severities = _severity_assignment(price_count, rng)
        magnitudes = _magnitude_assignment(price_count)
        for key, severity, magnitude in zip(price_keys, severities, magnitudes, strict=True):
            po = po_by_no[key]
            quote = quote_by_no[str(po["_quote_key"])]
            multiplier = (
                rng.uniform(1.04, 1.07) if magnitude == "subtle" else rng.uniform(1.15, 1.22)
            )
            po["amount"] = (quote["amount"] * Decimal(str(round(multiplier, 4)))).quantize(
                Decimal("0.0001")
            )
            price_metric[key] = float(po["amount"] / quote["amount"])
            price_labels.append(
                {
                    "use_case": "price_deviation",
                    "entity": "purchase_order",
                    "key": key,
                    "supplier_code": po["supplier_code"],
                    "severity": severity,
                    "magnitude": magnitude,
                    "metric": "price_ratio",
                }
            )

    lead_metric: dict[str, float] = {}
    for delivery in deliveries:
        po = po_by_no[str(delivery["po_number"])]
        if po["committed_delivery_date"] is None or delivery["delivered_on"] is None:
            continue
        lead_metric[str(delivery["delivery_no"])] = float(
            (delivery["delivered_on"] - po["committed_delivery_date"]).days
        )

    lead_labels: list[dict[str, Any]] = []
    lead_count = round(len(lead_metric) * ANOMALY_RATE)
    if lead_count > 0:
        lead_keys = rng.sample(sorted(lead_metric), lead_count)
        severities = _severity_assignment(lead_count, rng)
        magnitudes = _magnitude_assignment(lead_count)
        for key, severity, magnitude in zip(lead_keys, severities, magnitudes, strict=True):
            delivery = delivery_by_no[key]
            po = po_by_no[str(delivery["po_number"])]
            extra = rng.randint(7, 9) if magnitude == "subtle" else rng.randint(18, 26)
            delivery["delivered_on"] = po["committed_delivery_date"] + timedelta(
                days=int(lead_metric[key]) + extra
            )
            lead_metric[key] = float(
                (delivery["delivered_on"] - po["committed_delivery_date"]).days
            )
            lead_labels.append(
                {
                    "use_case": "lead_time",
                    "entity": "delivery",
                    "key": key,
                    "supplier_code": po["supplier_code"],
                    "severity": severity,
                    "magnitude": magnitude,
                    "metric": "delay_days",
                }
            )

    # ------------------------------------------------------------------
    # Metrics, edge cases, manifest.
    # ------------------------------------------------------------------
    labels = sorted(
        price_labels + lead_labels + response_labels,
        key=lambda item: (str(item["use_case"]), str(item["key"])),
    )

    def month_key(value: date | None) -> str:
        return f"{value.year:04d}-{value.month:02d}" if value is not None else ""

    window_start = f"{months[-12][0]:04d}-{months[-12][1]:02d}"

    price_supplier_map = {key: str(po_by_no[key]["supplier_code"]) for key in price_metric}
    price_month_map = {key: month_key(po_by_no[key]["ordered_on"]) for key in price_metric}
    lead_supplier_map = {
        key: str(po_by_no[str(delivery_by_no[key]["po_number"])]["supplier_code"])
        for key in lead_metric
    }
    lead_month_map = {key: month_key(delivery_by_no[key]["delivered_on"]) for key in lead_metric}
    response_supplier_map = {key: str(quote_by_no[key]["supplier_code"]) for key in response_metric}
    response_month_map = {key: month_key(quote_by_no[key]["quoted_on"]) for key in response_metric}

    price_candidates_total = sum(1 for po in purchase_orders if not po["_cancelled"])
    price_missing = sum(
        1
        for po in purchase_orders
        if not po["_cancelled"]
        and (po["_quote_key"] is None or quote_by_no[str(po["_quote_key"])]["amount"] is None)
    )
    lead_missing = sum(
        1
        for delivery in deliveries
        if po_by_no[str(delivery["po_number"])]["committed_delivery_date"] is None
        or delivery["delivered_on"] is None
    )
    response_missing = sum(
        1
        for quote in quotes
        if quote["quoted_on"] is None
        or requisition_by_no[str(quote["requisition_no"])]["_requested_on"] is None
    )

    use_cases = {
        "price_deviation": _use_case_metrics(
            price_metric,
            price_labels,
            suppliers_by_code=suppliers_by_code,
            record_supplier=price_supplier_map,
            record_month=price_month_map,
            window_start=window_start,
            candidates=price_candidates_total,
            missing=price_missing,
        ),
        "lead_time": _use_case_metrics(
            lead_metric,
            lead_labels,
            suppliers_by_code=suppliers_by_code,
            record_supplier=lead_supplier_map,
            record_month=lead_month_map,
            window_start=window_start,
            candidates=len(deliveries),
            missing=lead_missing,
        ),
        "response_time": _use_case_metrics(
            response_metric,
            response_labels,
            suppliers_by_code=suppliers_by_code,
            record_supplier=response_supplier_map,
            record_month=response_month_map,
            window_start=window_start,
            candidates=len(quotes),
            missing=response_missing,
        ),
    }

    insufficient_data: list[dict[str, str]] = []
    for use_case, metrics in use_cases.items():
        per_supplier = metrics["per_supplier"]
        for supplier_code in sorted(suppliers_by_code):
            if per_supplier.get(supplier_code, {}).get("eligible", 0) == 0:
                insufficient_data.append(
                    {
                        "supplier_code": supplier_code,
                        "use_case": use_case,
                        "reason": "no eligible records in the dataset",
                    }
                )

    parameters = _parameters(seed, cutoff, months)
    parameters_hash = hashlib.sha256(_canonical_json(parameters).encode("utf-8")).hexdigest()
    counts = {
        "supplier": len(suppliers),
        "requisition": len(requisitions),
        "quote": len(quotes),
        "purchase_order": len(purchase_orders),
        "delivery": len(deliveries),
    }
    for entity, (low, high) in COUNT_BANDS.items():
        if not low <= counts[entity] <= high:
            raise DatasetParameterError(
                f"{entity} count {counts[entity]} outside declared band {low}-{high}"
            )

    manifest = {
        "schema_version": SCHEMA_VERSION,
        "dataset_id": DATASET_ID,
        "source_id": SOURCE_ID,
        "synthetic_prefix": SYNTHETIC_PREFIX,
        "parameters": parameters,
        "parameters_hash": f"sha256:{parameters_hash}",
        "counts": counts,
        "use_cases": use_cases,
        "anomalies": labels,
        "edge_cases": {
            "thin_suppliers": list(THIN_SUPPLIERS),
            "inactive_suppliers": [INACTIVE_SUPPLIER],
            "insufficient_data": insufficient_data,
            "missing_dates": sorted(
                missing_committed + missing_actual,
                key=lambda item: (str(item["entity"]), str(item["key"])),
            ),
            "partial_deliveries": sorted(
                partial_deliveries, key=lambda item: str(item["purchase_order"])
            ),
            "cancelled_pos": sorted(cancelled_pos),
            "unlinked": sorted(unlinked, key=lambda item: str(item["key"])),
        },
    }

    return {
        "suppliers": suppliers,
        "requisitions": requisitions,
        "quotes": quotes,
        "purchase_orders": purchase_orders,
        "deliveries": deliveries,
        "manifest": manifest,
        "timestamp": timestamp,
    }


def _row_for(entity: str, record: Mapping[str, Any], timestamp: str) -> list[str]:
    if entity == "supplier":
        return [
            str(record["record_id"]),
            timestamp,
            DATA_ORIGIN,
            str(record["name"]),
            str(record["country"]),
            str(record["category"]),
        ]
    if entity == "requisition":
        return [
            str(record["record_id"]),
            timestamp,
            DATA_ORIGIN,
            str(record["requisition_no"]),
            str(record["supplier_code"]),
            _iso(record["requested_on"]),
            _iso(record["needed_by"]),
            str(record["status"]),
        ]
    if entity == "quote":
        return [
            str(record["record_id"]),
            timestamp,
            DATA_ORIGIN,
            str(record["quote_no"]),
            str(record["requisition_no"]),
            str(record["supplier_code"]),
            _iso(record["quoted_on"]),
            _decimal(record["amount"]),
            str(record["currency"]),
            _iso(record["valid_until"]),
        ]
    if entity == "purchase_order":
        return [
            str(record["record_id"]),
            timestamp,
            DATA_ORIGIN,
            str(record["po_number"]),
            str(record["requisition_no"]),
            str(record["supplier_code"]),
            _iso(record["ordered_on"]),
            _iso(record["committed_delivery_date"]),
            _decimal(record["amount"]),
            str(record["currency"]),
            str(record["status"]),
        ]
    if entity == "delivery":
        return [
            str(record["record_id"]),
            timestamp,
            DATA_ORIGIN,
            str(record["delivery_no"]),
            str(record["po_number"]),
            _iso(record["delivered_on"]),
            _decimal(record["quantity"]),
            str(record["unit"]),
        ]
    raise DatasetParameterError(f"unknown entity '{entity}'")


def _render_csv(entity: str, records: Sequence[Mapping[str, Any]], timestamp: str) -> str:
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    filename = next(name for name, value in ENTITY_FOR_FILE.items() if value == entity)
    writer.writerow(CSV_COLUMNS[filename])
    for record in sorted(records, key=lambda item: str(item["record_id"])):
        writer.writerow(_row_for(entity, record, timestamp))
    return buffer.getvalue()


def _write_atomic(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix=path.name, suffix=".tmp")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def write_dataset(dataset: Mapping[str, Any], output_dir: Path, manifest_path: Path) -> None:
    """Write CSVs and the manifest atomically; the manifest is published last."""
    timestamp = str(dataset["timestamp"])
    contents = {
        "suppliers.csv": _render_csv("supplier", dataset["suppliers"], timestamp),
        "requisitions.csv": _render_csv("requisition", dataset["requisitions"], timestamp),
        "quotes.csv": _render_csv("quote", dataset["quotes"], timestamp),
        "purchase_orders.csv": _render_csv("purchase_order", dataset["purchase_orders"], timestamp),
        "deliveries.csv": _render_csv("delivery", dataset["deliveries"], timestamp),
    }
    for filename, content in contents.items():
        _write_atomic(output_dir / filename, content)
    manifest_text = json.dumps(dataset["manifest"], sort_keys=True, indent=2, ensure_ascii=False)
    _write_atomic(manifest_path, manifest_text + "\n")


def _read_files(directory: Path) -> dict[str, bytes]:
    return {path.name: path.read_bytes() for path in sorted(directory.iterdir()) if path.is_file()}


def verify_determinism(seed: int, cutoff: str) -> str:
    """Prove byte-identical regeneration and parameter-hash sensitivity."""
    with tempfile.TemporaryDirectory(prefix="bopf-m4-determinism-") as temporary:
        root = Path(temporary)
        first = root / "first"
        second = root / "second"
        changed = root / "changed"
        for directory in (first, second):
            dataset = build_dataset(seed, cutoff)
            write_dataset(dataset, directory / "generated", directory / "manifest.json")
        changed_dataset = build_dataset(seed + 1, cutoff)
        write_dataset(changed_dataset, changed / "generated", changed / "manifest.json")
        first_files = _read_files(first / "generated") | {
            "manifest.json": (first / "manifest.json").read_bytes()
        }
        second_files = _read_files(second / "generated") | {
            "manifest.json": (second / "manifest.json").read_bytes()
        }
        if first_files != second_files:
            raise DatasetParameterError("identical parameters produced different bytes")
        changed_manifest = json.loads((changed / "manifest.json").read_text(encoding="utf-8"))
        original_manifest = json.loads((first / "manifest.json").read_text(encoding="utf-8"))
        if changed_manifest["parameters_hash"] == original_manifest["parameters_hash"]:
            raise DatasetParameterError("changed parameters did not change the parameters hash")
        return str(original_manifest["parameters_hash"])


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--cutoff", default=DEFAULT_CUTOFF)
    parser.add_argument("--verify-determinism", action="store_true")
    args = parser.parse_args(argv)

    try:
        if args.verify_determinism:
            digest = verify_determinism(args.seed, args.cutoff)
            print(f"determinism verified; parameters_hash={digest}")
            return 0
        dataset = build_dataset(args.seed, args.cutoff)
        write_dataset(dataset, args.output_dir, args.manifest)
    except DatasetParameterError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"error: could not write dataset: {exc.strerror}", file=sys.stderr)
        return 1

    manifest = dataset["manifest"]
    print(
        "generated dataset: "
        + ", ".join(f"{name}={count}" for name, count in manifest["counts"].items())
    )
    print(f"parameters_hash={manifest['parameters_hash']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
