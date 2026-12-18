from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from claimsintel.api.app import app
from claimsintel.db import models
from claimsintel.db.session import get_session


@pytest.fixture
def client(engine: Engine) -> Iterator[TestClient]:
    def _session() -> Iterator[Session]:
        with sessionmaker(bind=engine, expire_on_commit=False)() as s:
            yield s

    app.dependency_overrides[get_session] = _session
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_orm_roundtrip(session: Session, seeded_claim: models.Claim) -> None:
    loaded = session.get(models.Claim, seeded_claim.id)
    assert loaded is not None
    assert loaded.policy.holder.last_name == "Lovelace"
    assert [p.name for p in loaded.providers] == ["Quick Fix Auto"]


def test_health(client: TestClient) -> None:
    assert client.get("/health").json()["status"] == "ok"
    assert client.get("/health/db").json() == {"status": "ok"}


def test_get_claim(client: TestClient, seeded_claim: models.Claim) -> None:
    body = client.get(f"/claims/{seeded_claim.id}").json()
    assert body["claim_number"] == "CLM-000001"
    assert body["claimed_amount"] == "3200.00"
    assert len(body["provider_ids"]) == 1


def test_get_missing_claim_404(client: TestClient) -> None:
    r = client.get("/claims/00000000-0000-0000-0000-000000000000")
    assert r.status_code == 404


def test_list_claims(client: TestClient, seeded_claim: models.Claim) -> None:
    body = client.get("/claims?limit=10").json()
    assert [c["claim_number"] for c in body] == ["CLM-000001"]
