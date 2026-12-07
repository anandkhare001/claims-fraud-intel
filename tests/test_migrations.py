"""Runs only when CLAIMS_DATABASE_URL points at Postgres (CI does this)."""

import os
import subprocess

import pytest

PG = os.environ.get("CLAIMS_DATABASE_URL", "")
pytestmark = pytest.mark.skipif(not PG.startswith("postgresql"), reason="needs Postgres")


def _alembic(*args: str) -> str:
    out = subprocess.run(
        ["alembic", *args], check=True, capture_output=True, text=True, env=os.environ.copy()
    )
    return out.stdout + out.stderr


def test_migrations_roundtrip_and_match_models() -> None:
    _alembic("upgrade", "head")
    _alembic("downgrade", "base")
    _alembic("upgrade", "head")
    assert "No new upgrade operations detected" in _alembic("check")
