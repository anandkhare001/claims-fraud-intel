from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import uuid4

import pytest
from pydantic import ValidationError

from claimsintel.domain.enums import DecidedBy, DecisionOutcome, LineOfBusiness, LossType
from claimsintel.domain.schemas import Address, Claim, Decision, Policy, ReasonCode

NOW = datetime(2026, 6, 2, tzinfo=UTC)
REASON = ReasonCode(code="HIGH_NETWORK_RISK", message="Shares a bank account with 4 claimants")


def test_address_normalization_is_case_and_whitespace_insensitive() -> None:
    a = Address(line1="12  Elm St", city="springfield", state="IL", postal_code="62701")
    b = Address(line1="12 ELM ST", city="Springfield ", state="IL", postal_code="62701")
    assert a.normalized() == b.normalized()


def _policy(**kw: object) -> Policy:
    base: dict[str, object] = dict(
        policy_number="P-1",
        holder_id=uuid4(),
        line=LineOfBusiness.AUTO,
        effective_date=date(2026, 1, 1),
        expiry_date=date(2026, 12, 31),
        coverage_limit=Decimal("10000"),
        deductible=Decimal("500"),
    )
    base.update(kw)
    return Policy(**base)  # type: ignore[arg-type]


def test_policy_coverage_window() -> None:
    p = _policy()
    assert p.covers(date(2026, 6, 1))
    assert not p.covers(date(2027, 1, 1))


@pytest.mark.parametrize(
    "kw",
    [
        {"expiry_date": date(2025, 1, 1)},
        {"deductible": Decimal("20000")},
        {"coverage_limit": Decimal("-1")},
    ],
)
def test_policy_rejects_invalid(kw: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        _policy(**kw)


def test_claim_cannot_be_reported_before_loss() -> None:
    with pytest.raises(ValidationError, match="reported before"):
        Claim(
            claim_number="C-1",
            policy_id=uuid4(),
            claimant_id=uuid4(),
            loss_type=LossType.COLLISION,
            loss_date=date(2026, 6, 5),
            reported_at=NOW,
            loss_location=Address(line1="x", city="y", state="IL", postal_code="1"),
            description="d",
            claimed_amount=Decimal("1"),
        )


def test_system_can_never_deny() -> None:
    with pytest.raises(ValidationError, match="may not issue"):
        Decision(
            claim_id=uuid4(),
            outcome=DecisionOutcome.DENY,
            decided_by=DecidedBy.SYSTEM,
            reasons=(REASON,),
            decided_at=NOW,
        )


def test_human_can_deny_with_reviewer_and_reasons() -> None:
    d = Decision(
        claim_id=uuid4(),
        outcome=DecisionOutcome.DENY,
        decided_by=DecidedBy.HUMAN,
        reviewer_id="adjuster-7",
        reasons=(REASON,),
        decided_at=NOW,
    )
    assert d.outcome == DecisionOutcome.DENY


def test_routing_requires_reasons() -> None:
    with pytest.raises(ValidationError, match="explain"):
        Decision(
            claim_id=uuid4(),
            outcome=DecisionOutcome.ROUTE_TO_REVIEW,
            decided_by=DecidedBy.SYSTEM,
            decided_at=NOW,
        )


def test_approval_requires_amount() -> None:
    with pytest.raises(ValidationError, match="approved_amount"):
        Decision(
            claim_id=uuid4(),
            outcome=DecisionOutcome.APPROVE,
            decided_by=DecidedBy.SYSTEM,
            decided_at=NOW,
        )
    ok = Decision(
        claim_id=uuid4(),
        outcome=DecisionOutcome.APPROVE,
        decided_by=DecidedBy.SYSTEM,
        approved_amount=Decimal("2700.00"),
        decided_at=NOW,
    )
    assert ok.approved_amount == Decimal("2700.00")
