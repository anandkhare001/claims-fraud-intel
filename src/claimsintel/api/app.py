"""HTTP API. M0 exposes health and read endpoints over the shared data model;
ingestion, scoring and review endpoints arrive in later milestones."""

from typing import Annotated
from uuid import UUID

from fastapi import Depends, FastAPI, HTTPException
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from claimsintel import __version__
from claimsintel.db import models
from claimsintel.db.session import get_session
from claimsintel.domain import schemas

app = FastAPI(title="Claims Intelligence", version=__version__)

SessionDep = Annotated[Session, Depends(get_session)]


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "version": __version__}


@app.get("/health/db")
def health_db(session: SessionDep) -> dict[str, str]:
    session.execute(text("SELECT 1"))
    return {"status": "ok"}


def _to_schema(row: models.Claim) -> schemas.Claim:
    return schemas.Claim(
        id=row.id,
        claim_number=row.claim_number,
        policy_id=row.policy_id,
        claimant_id=row.claimant_id,
        provider_ids=tuple(p.id for p in row.providers),
        loss_type=row.loss_type,
        loss_date=row.loss_date,
        reported_at=row.reported_at,
        loss_location=schemas.Address(
            line1=row.loss_line1,
            city=row.loss_city,
            state=row.loss_state,
            postal_code=row.loss_postal_code,
        ),
        description=row.description,
        claimed_amount=row.claimed_amount,
        status=row.status,
    )


@app.get("/claims/{claim_id}", response_model=schemas.Claim)
def get_claim(claim_id: UUID, session: SessionDep) -> schemas.Claim:
    row = session.get(models.Claim, claim_id)
    if row is None:
        raise HTTPException(status_code=404, detail="claim not found")
    return _to_schema(row)


@app.get("/claims", response_model=list[schemas.Claim])
def list_claims(session: SessionDep, limit: int = 50, offset: int = 0) -> list[schemas.Claim]:
    limit = max(1, min(limit, 500))
    rows = session.scalars(
        select(models.Claim).order_by(models.Claim.reported_at.desc()).limit(limit).offset(offset)
    ).all()
    return [_to_schema(r) for r in rows]
