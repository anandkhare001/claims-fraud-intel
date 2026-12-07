from collections.abc import Iterator
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from claimsintel.db import models
from claimsintel.db.session import make_engine
from claimsintel.domain.enums import LineOfBusiness, LossType, PolicyStatus, ProviderType


@pytest.fixture
def engine() -> Iterator[Engine]:
    eng = make_engine("sqlite+pysqlite://")
    models.Base.metadata.create_all(eng)
    yield eng
    eng.dispose()


@pytest.fixture
def session(engine: Engine) -> Iterator[Session]:
    with sessionmaker(bind=engine, expire_on_commit=False)() as s:
        yield s


def _addr(**kw: str) -> dict[str, str]:
    base = {
        "address_line1": "12 Elm St",
        "address_city": "Springfield",
        "address_state": "IL",
        "address_postal_code": "62701",
        "address_key": "12 ELM ST|SPRINGFIELD|IL|62701",
    }
    base.update(kw)
    return base


@pytest.fixture
def seeded_claim(session: Session) -> models.Claim:
    holder = models.Party(
        first_name="Ada",
        last_name="Lovelace",
        date_of_birth=date(1985, 12, 10),
        phone="+15555550100",
        email="ada@example.com",
        bank_account="ACCT-0001",
        **_addr(),
    )
    shop = models.Provider(
        name="Quick Fix Auto",
        provider_type=ProviderType.REPAIR_SHOP,
        tax_id="12-3456789",
        phone="+15555550199",
        bank_account="ACCT-9000",
        **_addr(
            address_line1="400 Industrial Rd", address_key="400 INDUSTRIAL RD|SPRINGFIELD|IL|62701"
        ),
    )
    policy = models.Policy(
        policy_number="AUTO-000001",
        holder=holder,
        line=LineOfBusiness.AUTO,
        status=PolicyStatus.ACTIVE,
        effective_date=date(2026, 1, 1),
        expiry_date=date(2026, 12, 31),
        coverage_limit=Decimal("25000.00"),
        deductible=Decimal("500.00"),
        exclusions=[],
    )
    claim = models.Claim(
        claim_number="CLM-000001",
        policy=policy,
        claimant=holder,
        providers=[shop],
        loss_type=LossType.COLLISION,
        loss_date=date(2026, 6, 1),
        reported_at=datetime(2026, 6, 2, 9, 30, tzinfo=UTC),
        loss_line1="Main St & 5th Ave",
        loss_city="Springfield",
        loss_state="IL",
        loss_postal_code="62701",
        description="Rear-ended at a stop light.",
        claimed_amount=Decimal("3200.00"),
    )
    session.add(claim)
    session.commit()
    return claim
