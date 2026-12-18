# ADR 0001: One shared data model for STP and fraud

**Status:** accepted

## Context
Straight-through processing and fraud detection are often built as separate systems. Fraud
features then get recomputed from raw data, and the two views of a claim drift apart.

## Decision
Both tracks read and write one data model (`claimsintel.domain.schemas`, persisted by
`claimsintel.db.models`). Extraction writes `ExtractedField`s, fraud scoring writes
`FraudScore`s, and the router writes an append-only `Decision` log.

PostgreSQL is the system of record. Neo4j holds a derived graph (parties, providers, phones,
addresses, bank accounts, claims) rebuilt from Postgres for ring detection, so it can be
dropped and rebuilt at any time.

Identity attributes are stored normalized (`address_key`, phone, email, bank account) and
indexed, because they are the join keys for both entity resolution and the fraud graph.

## Consequences
- A reviewer sees extraction confidence, rule results and fraud reasons for a claim in one place.
- Schema changes go through Alembic migrations, checked in CI with `alembic check`.
- The graph is eventually consistent with Postgres, which is fine for batch ring detection.
