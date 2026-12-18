"""SQLAlchemy ORM tables mirroring ``claimsintel.domain.schemas``.

Two Postgres schemas:

* ``core``  - everything the production pipeline may read and write.
* ``truth`` - generator ground truth. The scoring pipeline has no grant on it,
  so labels cannot leak into features by accident.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    Date,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    Numeric,
    String,
    Table,
    Text,
    Uuid,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from claimsintel.domain.enums import (
    ClaimStatus,
    DecidedBy,
    DecisionOutcome,
    DocumentType,
    LineOfBusiness,
    LossType,
    PolicyStatus,
    ProviderType,
)

CORE = "core"
TRUTH = "truth"

NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


def _enum(e: type[Any]) -> Enum:
    return Enum(e, values_callable=lambda x: [m.value for m in x], native_enum=False, length=32)


MONEY = Numeric(12, 2)


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class _AddressMixin:
    address_line1: Mapped[str] = mapped_column(String(200))
    address_city: Mapped[str] = mapped_column(String(100))
    address_state: Mapped[str] = mapped_column(String(2))
    address_postal_code: Mapped[str] = mapped_column(String(10))
    # Normalized key for entity resolution / graph links (see Address.normalized).
    address_key: Mapped[str] = mapped_column(String(330), index=True)


class Party(_AddressMixin, Base):
    __tablename__ = "parties"
    __table_args__ = {"schema": CORE}

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    first_name: Mapped[str] = mapped_column(String(100))
    last_name: Mapped[str] = mapped_column(String(100))
    date_of_birth: Mapped[date] = mapped_column(Date)
    phone: Mapped[str] = mapped_column(String(32), index=True)
    email: Mapped[str] = mapped_column(String(254), index=True)
    bank_account: Mapped[str | None] = mapped_column(String(64), index=True)


class Provider(_AddressMixin, Base):
    __tablename__ = "providers"
    __table_args__ = {"schema": CORE}

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(200))
    provider_type: Mapped[ProviderType] = mapped_column(_enum(ProviderType))
    tax_id: Mapped[str] = mapped_column(String(32), unique=True)
    phone: Mapped[str] = mapped_column(String(32), index=True)
    bank_account: Mapped[str] = mapped_column(String(64), index=True)


class Policy(Base):
    __tablename__ = "policies"
    __table_args__ = {"schema": CORE}

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    policy_number: Mapped[str] = mapped_column(String(32), unique=True)
    holder_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{CORE}.parties.id"), index=True)
    line: Mapped[LineOfBusiness] = mapped_column(_enum(LineOfBusiness))
    status: Mapped[PolicyStatus] = mapped_column(_enum(PolicyStatus))
    effective_date: Mapped[date] = mapped_column(Date)
    expiry_date: Mapped[date] = mapped_column(Date)
    coverage_limit: Mapped[Decimal] = mapped_column(MONEY)
    deductible: Mapped[Decimal] = mapped_column(MONEY)
    exclusions: Mapped[list[str]] = mapped_column(JSON, default=list)

    holder: Mapped[Party] = relationship()


claim_providers = Table(
    "claim_providers",
    Base.metadata,
    Column("claim_id", ForeignKey(f"{CORE}.claims.id", ondelete="CASCADE"), primary_key=True),
    Column("provider_id", ForeignKey(f"{CORE}.providers.id"), primary_key=True),
    schema=CORE,
)


class Claim(Base):
    __tablename__ = "claims"
    __table_args__ = (
        Index("ix_claims_loss_date_type", "loss_date", "loss_type"),
        {"schema": CORE},
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    claim_number: Mapped[str] = mapped_column(String(32), unique=True)
    policy_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{CORE}.policies.id"), index=True)
    claimant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{CORE}.parties.id"), index=True)
    loss_type: Mapped[LossType] = mapped_column(_enum(LossType))
    loss_date: Mapped[date] = mapped_column(Date)
    reported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    loss_line1: Mapped[str] = mapped_column(String(200))
    loss_city: Mapped[str] = mapped_column(String(100))
    loss_state: Mapped[str] = mapped_column(String(2))
    loss_postal_code: Mapped[str] = mapped_column(String(10))
    description: Mapped[str] = mapped_column(Text)
    claimed_amount: Mapped[Decimal] = mapped_column(MONEY)
    status: Mapped[ClaimStatus] = mapped_column(_enum(ClaimStatus), default=ClaimStatus.RECEIVED)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    policy: Mapped[Policy] = relationship()
    claimant: Mapped[Party] = relationship()
    providers: Mapped[list[Provider]] = relationship(secondary=claim_providers)
    documents: Mapped[list[ClaimDocument]] = relationship(
        back_populates="claim", cascade="all, delete-orphan"
    )


class ClaimDocument(Base):
    __tablename__ = "claim_documents"
    __table_args__ = {"schema": CORE}

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    claim_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(f"{CORE}.claims.id", ondelete="CASCADE"), index=True
    )
    doc_type: Mapped[DocumentType] = mapped_column(_enum(DocumentType))
    storage_uri: Mapped[str] = mapped_column(String(500))
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    page_count: Mapped[int] = mapped_column(Integer)

    claim: Mapped[Claim] = relationship(back_populates="documents")
    fields: Mapped[list[ExtractedField]] = relationship(cascade="all, delete-orphan")


class ExtractedField(Base):
    __tablename__ = "extracted_fields"
    __table_args__ = {"schema": CORE}

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(f"{CORE}.claim_documents.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(100))
    value: Mapped[str] = mapped_column(Text)
    confidence: Mapped[float] = mapped_column(Float)
    extractor: Mapped[str] = mapped_column(String(64))
    source_text: Mapped[str | None] = mapped_column(Text)
    bbox: Mapped[dict[str, Any] | None] = mapped_column(JSON)


class FraudScore(Base):
    __tablename__ = "fraud_scores"
    __table_args__ = {"schema": CORE}

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    claim_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(f"{CORE}.claims.id", ondelete="CASCADE"), index=True
    )
    anomaly_score: Mapped[float] = mapped_column(Float)
    network_score: Mapped[float] = mapped_column(Float)
    combined_score: Mapped[float] = mapped_column(Float)
    ring_id: Mapped[str | None] = mapped_column(String(64), index=True)
    reasons: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    model_version: Mapped[str] = mapped_column(String(64))
    scored_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Decision(Base):
    """Append-only decision log: a claim can have many, the latest one stands."""

    __tablename__ = "decisions"
    __table_args__ = {"schema": CORE}

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    claim_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(f"{CORE}.claims.id", ondelete="CASCADE"), index=True
    )
    outcome: Mapped[DecisionOutcome] = mapped_column(_enum(DecisionOutcome))
    decided_by: Mapped[DecidedBy] = mapped_column(_enum(DecidedBy))
    reviewer_id: Mapped[str | None] = mapped_column(String(64))
    approved_amount: Mapped[Decimal | None] = mapped_column(MONEY)
    reasons: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    rule_trace: Mapped[list[str]] = mapped_column(JSON, default=list)
    model_versions: Mapped[dict[str, str]] = mapped_column(JSON, default=dict)
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class GroundTruth(Base):
    __tablename__ = "ground_truth"
    __table_args__ = {"schema": TRUTH}

    claim_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    is_fraud: Mapped[bool] = mapped_column(Boolean)
    scenario: Mapped[str] = mapped_column(String(64), index=True)
    ring_id: Mapped[str | None] = mapped_column(String(64), index=True)
    revealed: Mapped[bool] = mapped_column(Boolean, default=False)
