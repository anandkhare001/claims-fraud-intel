"""Pydantic models for the shared data model.

These are the contracts between stages. The ORM tables in ``claimsintel.db.models``
mirror them, and every stage reads and writes these shapes.

Identity attributes (phone, email, address, bank account) are kept as normalized
strings on parties and providers. The fraud graph links entities that share them,
which is how rings that reuse contact details surface.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator

from claimsintel.domain.enums import (
    AUTOMATED_OUTCOMES,
    ClaimStatus,
    DecidedBy,
    DecisionOutcome,
    DocumentType,
    LineOfBusiness,
    LossType,
    PolicyStatus,
    ProviderType,
)

Money = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)]
Confidence = Annotated[float, Field(ge=0.0, le=1.0)]


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, from_attributes=True, extra="forbid")


class Address(_Model):
    line1: str
    city: str
    state: str = Field(min_length=2, max_length=2)
    postal_code: str

    def normalized(self) -> str:
        """Canonical key used for entity resolution and graph links."""
        parts = (self.line1, self.city, self.state, self.postal_code)
        return "|".join(" ".join(p.upper().split()) for p in parts)


class Party(_Model):
    """A person: policyholder, claimant, witness or other involved party."""

    id: UUID = Field(default_factory=uuid4)
    first_name: str
    last_name: str
    date_of_birth: date
    phone: str
    email: str
    address: Address
    bank_account: str | None = None


class Provider(_Model):
    """A business that bills on a claim: repair shop, clinic, towing, attorney..."""

    id: UUID = Field(default_factory=uuid4)
    name: str
    provider_type: ProviderType
    tax_id: str
    phone: str
    address: Address
    bank_account: str


class Policy(_Model):
    id: UUID = Field(default_factory=uuid4)
    policy_number: str
    holder_id: UUID
    line: LineOfBusiness
    status: PolicyStatus = PolicyStatus.ACTIVE
    effective_date: date
    expiry_date: date
    coverage_limit: Money
    deductible: Money
    exclusions: tuple[LossType, ...] = ()

    @model_validator(mode="after")
    def _dates_in_order(self) -> Policy:
        if self.expiry_date <= self.effective_date:
            raise ValueError("expiry_date must be after effective_date")
        if self.deductible > self.coverage_limit:
            raise ValueError("deductible cannot exceed coverage_limit")
        return self

    def covers(self, on: date) -> bool:
        return self.status == PolicyStatus.ACTIVE and self.effective_date <= on <= self.expiry_date


class Claim(_Model):
    id: UUID = Field(default_factory=uuid4)
    claim_number: str
    policy_id: UUID
    claimant_id: UUID
    provider_ids: tuple[UUID, ...] = ()
    loss_type: LossType
    loss_date: date
    reported_at: datetime
    loss_location: Address
    description: str
    claimed_amount: Money
    status: ClaimStatus = ClaimStatus.RECEIVED

    @model_validator(mode="after")
    def _reported_after_loss(self) -> Claim:
        if self.reported_at.date() < self.loss_date:
            raise ValueError("a claim cannot be reported before the loss happened")
        return self


class ClaimDocument(_Model):
    id: UUID = Field(default_factory=uuid4)
    claim_id: UUID
    doc_type: DocumentType
    storage_uri: str
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    page_count: int = Field(ge=1)


class BoundingBox(_Model):
    page: int = Field(ge=1)
    x0: float
    y0: float
    x1: float
    y1: float


class ExtractedField(_Model):
    """One field pulled from a document, with provenance for explainability."""

    document_id: UUID
    name: str
    value: str
    confidence: Confidence
    extractor: str  # e.g. "llm:claude", "rules:v1"
    source_text: str | None = None
    bbox: BoundingBox | None = None


class ReasonCode(_Model):
    """A human-readable reason attached to a score or decision."""

    code: str  # stable identifier, e.g. "POLICY_INACTIVE", "SHARED_BANK_ACCOUNT"
    message: str
    weight: float | None = None  # contribution, e.g. a SHAP value


class FraudScore(_Model):
    claim_id: UUID
    anomaly_score: Confidence
    network_score: Confidence
    combined_score: Confidence
    ring_id: str | None = None  # community id from graph analysis, if any
    reasons: tuple[ReasonCode, ...] = ()
    model_version: str
    scored_at: datetime


class Decision(_Model):
    claim_id: UUID
    outcome: DecisionOutcome
    decided_by: DecidedBy
    reviewer_id: str | None = None
    approved_amount: Money | None = None
    reasons: tuple[ReasonCode, ...] = ()
    rule_trace: tuple[str, ...] = ()
    model_versions: dict[str, str] = Field(default_factory=dict)
    decided_at: datetime

    @model_validator(mode="after")
    def _guardrails(self) -> Decision:
        if self.decided_by == DecidedBy.SYSTEM and self.outcome not in AUTOMATED_OUTCOMES:
            raise ValueError(f"the system may not issue '{self.outcome}'; route to a human")
        if self.decided_by == DecidedBy.HUMAN and not self.reviewer_id:
            raise ValueError("human decisions must record reviewer_id")
        if self.outcome == DecisionOutcome.APPROVE and self.approved_amount is None:
            raise ValueError("approvals must carry approved_amount")
        if self.outcome != DecisionOutcome.APPROVE and self.approved_amount is not None:
            raise ValueError("only approvals carry approved_amount")
        if self.outcome != DecisionOutcome.APPROVE and not self.reasons:
            raise ValueError("non-approval decisions must explain themselves with reasons")
        return self


class GroundTruth(_Model):
    """Generator-only labels. Lives in a separate schema and is never read by
    the scoring pipeline. ``revealed`` marks the small slice of labels models may
    train on, which simulates how scarce confirmed fraud labels are."""

    claim_id: UUID
    is_fraud: bool
    scenario: str  # e.g. "legit_routine", "legit_catastrophe", "ring_staged_collision"
    ring_id: str | None = None
    revealed: bool = False
