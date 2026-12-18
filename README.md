# claims-fraud-intel

End-to-end insurance claims intelligence on synthetic data:

1. **Straight-through processing (STP):** read claim documents, extract structured fields with
   confidence scores, check coverage rules, and pay simple claims automatically.
2. **Fraud ring detection:** score every claim with anomaly detection plus graph analysis over
   shared identities (phones, addresses, bank accounts, providers) to surface organized rings,
   while leaving legitimate but unusual claims alone.

**Showcase site:** [anandkhare001.github.io/claims-fraud-intel](https://anandkhare001.github.io/claims-fraud-intel/)
(charts and planted fraud-ring graphs from the synthetic world; built by `make site`, deployed on every push to `main`).

Both tracks share one data model, so a claim flows through a single pipeline:

```mermaid
flowchart LR
    G[Synthetic generator] -->|PDFs + records| I[Ingest]
    I --> X[Document extraction<br/>OCR + LLM, per-field confidence]
    X --> R[Coverage rules]
    X --> F[Fraud scoring<br/>anomaly + graph]
    R --> D{Router}
    F --> D
    D -->|clean, confident, low risk| A[Auto-approve]
    D -->|anything else| H[Human review queue<br/>with reason codes]
    H --> HD[Approve / deny<br/>by a person]
    G -.->|ground truth, separate schema| E[Evaluation]
```

## Design principles

- **The system never denies a claim on its own.** Automation can approve, ask for more
  information, or route to a person. Only a human reviewer can deny, and every non-approval must
  carry reasons. This is enforced in the domain model (`Decision` validation), not just by
  convention. See [ADR 0002](docs/adr/0002-no-automated-denials.md).
- **Labels are scarce.** The generator knows the truth for every claim, but it sits in a separate
  `truth` schema and only a small "revealed" slice can be used for training. See
  [ADR 0003](docs/adr/0003-ground-truth-isolation.md).
- **Every decision is explainable.** Extracted fields keep provenance (source text, bounding
  box, extractor), and scores and decisions keep reason codes, the rule trace and model versions.
- **Fairness is measured.** False-flag and review-routing rates are compared across groups.

## Status

| Milestone | Scope | Status |
|---|---|---|
| M0 | Shared data model, migrations, API skeleton, CI, Docker Compose | ✅ |
| M1 | Synthetic generator: claims, rendered documents, planted fraud rings, hard negatives | ✅ |
| M2 | Document extraction pipeline + field-level evaluation | ⏳ |
| M3 | Coverage rules + STP router | |
| M4 | Fraud scoring: anomaly + graph ring detection, PU learning | |
| M5 | SHAP reason codes, Fairlearn audit, reviewer UI | |
| M6 | Adaptive-fraudster simulation, drift monitoring, write-up | |

## Stack

Python 3.12 · uv · Pydantic v2 · SQLAlchemy 2 + Alembic · PostgreSQL 16 · Neo4j 5 (GDS) ·
FastAPI · pytest · ruff · mypy (strict) · Docker Compose · GitHub Actions.
Later milestones add docTR, the Claude API, scikit-learn/PyOD/LightGBM, SHAP, Fairlearn, MLflow,
Evidently and Streamlit.

## Quick start

```bash
make install            # uv sync
make check              # lint, type check, tests (SQLite, no services needed)

make up                 # Postgres + Neo4j + API on :8000 (runs migrations on start)
curl localhost:8000/health/db
```

Generate a synthetic world (see [docs/synthetic-data.md](docs/synthetic-data.md)):

```bash
uv run python -m claimsintel.synth --out data/v1 --documents 1500 --load
# 8101 claims (284 fraud, 3.5%), 17 rings, 45 fraud labels revealed, ~4600 documents
```

Run the migration tests against your local Postgres:

```bash
CLAIMS_DATABASE_URL=postgresql+psycopg://claims:claims@localhost:5432/claims uv run pytest
```

## Layout

```
src/claimsintel/
  domain/     Pydantic contracts shared by every stage (+ guardrails)
  db/         ORM tables (core + truth schemas), session factory
  api/        FastAPI service
  synth/      Synthetic world, fraud scenarios, document rendering
migrations/   Alembic
docs/         Architecture notes and ADRs
```

All data in this repository is synthetic. No real people, policies or claims are used.
