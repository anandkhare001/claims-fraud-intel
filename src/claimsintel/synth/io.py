"""Persist a generated world: Parquet files for analysis, and Postgres for the pipeline.

Ground truth is written to a separate ``truth/`` folder and ``truth`` schema, so a
consumer has to reach for it deliberately.
"""

from __future__ import annotations

import json
from decimal import Decimal
from enum import Enum
from pathlib import Path
from typing import Any
from uuid import UUID

import pandas as pd
from sqlalchemy import Engine, delete, insert

from claimsintel.db import models
from claimsintel.domain.schemas import (
    Address,
    Claim,
    ClaimDocument,
    Party,
    Policy,
    Provider,
)
from claimsintel.synth.generate import GenerationResult


def _addr(a: Address, prefix: str = "address_") -> dict[str, str]:
    return {
        f"{prefix}line1": a.line1,
        f"{prefix}city": a.city,
        f"{prefix}state": a.state,
        f"{prefix}postal_code": a.postal_code,
    }


def party_row(p: Party) -> dict[str, Any]:
    return {
        "id": p.id,
        "first_name": p.first_name,
        "last_name": p.last_name,
        "date_of_birth": p.date_of_birth,
        "phone": p.phone,
        "email": p.email,
        "bank_account": p.bank_account,
        **_addr(p.address),
        "address_key": p.address.normalized(),
    }


def provider_row(p: Provider) -> dict[str, Any]:
    return {
        "id": p.id,
        "name": p.name,
        "provider_type": p.provider_type,
        "tax_id": p.tax_id,
        "phone": p.phone,
        "bank_account": p.bank_account,
        **_addr(p.address),
        "address_key": p.address.normalized(),
    }


def policy_row(p: Policy) -> dict[str, Any]:
    return {
        "id": p.id,
        "policy_number": p.policy_number,
        "holder_id": p.holder_id,
        "line": p.line,
        "status": p.status,
        "effective_date": p.effective_date,
        "expiry_date": p.expiry_date,
        "coverage_limit": p.coverage_limit,
        "deductible": p.deductible,
        "exclusions": [x.value for x in p.exclusions],
    }


def claim_row(c: Claim) -> dict[str, Any]:
    return {
        "id": c.id,
        "claim_number": c.claim_number,
        "policy_id": c.policy_id,
        "claimant_id": c.claimant_id,
        "loss_type": c.loss_type,
        "loss_date": c.loss_date,
        "reported_at": c.reported_at,
        **_addr(c.loss_location, "loss_"),
        "description": c.description,
        "claimed_amount": c.claimed_amount,
        "status": c.status,
    }


def tables(result: GenerationResult) -> dict[str, list[dict[str, Any]]]:
    w = result.world
    return {
        "parties": [party_row(p) for p in w.parties.values()],
        "providers": [provider_row(p) for p in w.providers.values()],
        "policies": [policy_row(p) for p in w.policies.values()],
        "claims": [claim_row(c) for c in w.claims.values()],
        "claim_providers": [
            {"claim_id": c.id, "provider_id": pid}
            for c in w.claims.values()
            for pid in c.provider_ids
        ],
    }


def truth_rows(result: GenerationResult) -> list[dict[str, Any]]:
    return [t.model_dump() for t in result.world.truth.values()]


def _frame(rows: list[dict[str, Any]]) -> pd.DataFrame:
    df = pd.DataFrame(rows)
    for col in df.columns:
        sample = df[col].dropna().head(1)
        if sample.empty:
            continue
        v = sample.iloc[0]
        if isinstance(v, UUID | Enum):
            df[col] = df[col].map(lambda x: None if x is None else str(x))
        elif isinstance(v, Decimal):
            df[col] = df[col].map(lambda x: None if x is None else float(x))
        elif isinstance(v, tuple | list):
            df[col] = df[col].map(lambda x: [str(i) for i in x])
    return df


def write_parquet(result: GenerationResult, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "truth").mkdir(exist_ok=True)
    for name, rows in tables(result).items():
        _frame(rows).to_parquet(out_dir / f"{name}.parquet", index=False)
    _frame(truth_rows(result)).to_parquet(out_dir / "truth" / "ground_truth.parquet", index=False)
    (out_dir / "truth" / "manifest.json").write_text(json.dumps(result.stats, indent=2))


LOAD_ORDER: tuple[tuple[str, Any], ...] = (
    ("parties", models.Party),
    ("providers", models.Provider),
    ("policies", models.Policy),
    ("claims", models.Claim),
    ("claim_providers", models.claim_providers),
)


def load_documents(records: list[ClaimDocument], engine: Engine) -> None:
    rows = [r.model_dump() for r in records]
    with engine.begin() as conn:
        for i in range(0, len(rows), 5000):
            conn.execute(insert(models.ClaimDocument), rows[i : i + 5000])


def load_database(result: GenerationResult, engine: Engine, *, replace: bool = True) -> None:
    data = tables(result)
    with engine.begin() as conn:
        if replace:
            derived = (
                models.Decision,
                models.FraudScore,
                models.ExtractedField,
                models.ClaimDocument,
                models.GroundTruth,
            )
            for target in derived:
                conn.execute(delete(target))
            for _, target in reversed(LOAD_ORDER):
                conn.execute(delete(target))
        for name, target in LOAD_ORDER:
            table = target.__table__ if hasattr(target, "__table__") else target
            rows = data[name]
            for i in range(0, len(rows), 5000):
                conn.execute(insert(table), rows[i : i + 5000])
        conn.execute(insert(models.GroundTruth), truth_rows(result))
