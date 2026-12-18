from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import pandas as pd
import pytest
from sqlalchemy import Engine, func, select

from claimsintel.db import models
from claimsintel.synth.config import FraudConfig, GeneratorConfig
from claimsintel.synth.fraud import REVIEW_THRESHOLD, address_variant
from claimsintel.synth.generate import GenerationResult, generate
from claimsintel.synth.io import load_database, write_parquet
from claimsintel.synth.world import Rand


@pytest.fixture(scope="module")
def small() -> GenerationResult:
    # Fraud counts are absolute, so shrink them with the population.
    fraud = FraudConfig(staged_collision_rings=2, billing_mills=1, identity_reuse_groups=2)
    return generate(GeneratorConfig(seed=11, n_households=1500, n_cities=8, fraud=fraud))


def test_same_seed_same_world() -> None:
    cfg = GeneratorConfig(seed=3, n_households=200, n_cities=4)
    a, b = generate(cfg), generate(cfg)
    assert a.stats == b.stats
    assert [c.claim_number for c in a.world.claims.values()] == [
        c.claim_number for c in b.world.claims.values()
    ]


def test_every_claim_has_truth_and_valid_refs(small: GenerationResult) -> None:
    w = small.world
    assert set(w.claims) == set(w.truth)
    for c in w.claims.values():
        assert c.policy_id in w.policies
        assert c.claimant_id in w.parties
        assert all(p in w.providers for p in c.provider_ids)


def test_fraud_is_a_small_minority_and_labels_are_scarce(small: GenerationResult) -> None:
    s = small.stats
    assert 0.01 < s["fraud_rate"] < 0.12
    assert 0 < s["revealed_fraud"] < s["fraud_claims"] * 0.5


def test_ring_members_share_identity_attributes(small: GenerationResult) -> None:
    w = small.world
    for ring in small.rings:
        if ring.scenario != "ring_staged_collision":
            continue
        members = [w.parties[m] for m in ring.member_ids]
        phones = Counter(m.phone for m in members)
        banks = Counter(m.bank_account for m in members if m.bank_account)
        assert max(phones.values()) >= 2 or max(banks.values()) >= 2


def test_identity_reuse_shares_one_payout_account(small: GenerationResult) -> None:
    w = small.world
    for ring in small.rings:
        if ring.scenario == "identity_reuse":
            names = {(w.parties[m].first_name, w.parties[m].last_name) for m in ring.member_ids}
            accounts = {w.parties[m].bank_account for m in ring.member_ids}
            assert len(accounts) == 1 and len(names) == len(ring.member_ids)


def test_billing_mill_stays_under_review_threshold(small: GenerationResult) -> None:
    w = small.world
    mill = [c for cid, c in w.claims.items() if w.truth[cid].scenario == "provider_billing_mill"]
    assert mill
    assert all(Decimal(4500) < c.claimed_amount < REVIEW_THRESHOLD for c in mill)


def test_hard_negatives_exist(small: GenerationResult) -> None:
    """Legit data must contain the patterns that fool naive detectors."""
    w = small.world
    scenarios = Counter(t.scenario for t in w.truth.values())
    assert scenarios["legit_catastrophe"] > 0
    # Legitimate households share bank accounts across members.
    by_bank: dict[str, set[str]] = defaultdict(set)
    for p in w.parties.values():
        if p.bank_account:
            by_bank[p.bank_account].add(p.address.normalized())
    assert any(len(v) == 1 for k, v in by_bank.items())
    assert sum(1 for p in w.parties.values() if p.bank_account) > len(by_bank)


def test_address_variant_defeats_exact_match() -> None:
    rnd = Rand(1)
    from claimsintel.domain.schemas import Address

    a = Address(line1="12 Oak Street Apt. 4", city="X", state="IL", postal_code="60601")
    variants = {address_variant(rnd, a).normalized() for _ in range(30)}
    assert len(variants) > 1


def test_write_parquet_separates_truth(small: GenerationResult, tmp_path: Path) -> None:
    write_parquet(small, tmp_path)
    assert (tmp_path / "claims.parquet").exists()
    assert not (tmp_path / "ground_truth.parquet").exists()
    truth = pd.read_parquet(tmp_path / "truth" / "ground_truth.parquet")
    assert len(truth) == small.stats["claims"]
    claims = pd.read_parquet(tmp_path / "claims.parquet")
    assert "is_fraud" not in claims.columns


def test_load_database(engine: Engine) -> None:
    result = generate(GeneratorConfig(seed=5, n_households=150, n_cities=3))
    load_database(result, engine)
    load_database(result, engine)  # idempotent replace
    with engine.connect() as conn:
        n = conn.execute(select(func.count()).select_from(models.Claim)).scalar_one()
        t = conn.execute(select(func.count()).select_from(models.GroundTruth)).scalar_one()
    assert n == t == result.stats["claims"]


def test_render_documents_with_field_truth(tmp_path: Path) -> None:
    import json

    from claimsintel.synth.documents import render_documents

    tiny = generate(
        GeneratorConfig(
            seed=2,
            n_households=200,
            n_cities=3,
            fraud=FraudConfig(staged_collision_rings=1, billing_mills=0, identity_reuse_groups=1),
        )
    )
    records = render_documents(tiny.world, tmp_path, n_claims=40, scan_rate=0.2)
    truth = [
        json.loads(line)
        for line in (tmp_path / "truth" / "document_fields.jsonl").read_text().splitlines()
    ]
    assert len(truth) == len(records) > 40
    for r in records:
        f = tmp_path / r.storage_uri
        assert f.exists() and f.suffix in {".pdf", ".png"}
    by_doc = {t["document_id"]: t for t in truth}
    forms = [t for t in truth if t["doc_type"] == "claim_form"]
    assert all(
        tiny.world.claims[UUID(t["claim_id"])].claim_number == t["fields"]["claim_number"]
        for t in forms
    )
    assert {str(r.id) for r in records} == set(by_doc)


def test_inflated_claims_have_lower_invoice_totals(small: GenerationResult) -> None:
    from claimsintel.synth.documents import InvoiceNumbers, documents_for_claim

    w = small.world
    rnd = Rand(0)
    inflated = [
        c
        for cid, c in w.claims.items()
        if w.truth[cid].scenario == "opportunistic_inflation" and c.provider_ids
    ]
    assert inflated
    for c in inflated:
        docs = documents_for_claim(w, rnd, c, InvoiceNumbers(rnd))
        billed = sum(Decimal(d.fields["total"]) for d in docs if d.doc_type.value == "invoice")
        assert billed < c.claimed_amount
