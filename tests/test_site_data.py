"""The showcase site's build script: it must keep running as the generator evolves."""

import importlib.util
import json
from pathlib import Path
from types import ModuleType

import pytest

from claimsintel.synth.config import FraudConfig, GeneratorConfig
from claimsintel.synth.generate import GenerationResult, generate

ROOT = Path(__file__).resolve().parents[1]


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "build_site_data", ROOT / "scripts" / "build_site_data.py"
    )
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


site = _load()


@pytest.fixture(scope="module")
def small() -> GenerationResult:
    fraud = FraudConfig(staged_collision_rings=2, billing_mills=1, identity_reuse_groups=2)
    return generate(GeneratorConfig(seed=11, n_households=1500, n_cities=8, fraud=fraud))


def test_weekly_volume_counts_every_claim(small: GenerationResult) -> None:
    weeks = site.weekly_volume(small)
    total = sum(w["routine"] + w["hard_negative"] + w["fraud"] for w in weeks)
    assert total == len(small.world.claims)


def test_billing_mill_amounts_sit_under_threshold(small: GenerationResult) -> None:
    h = site.health_amounts(small)
    mill = h["billing_mill"]
    assert sum(mill) > 0
    assert all(c == 0 for c in mill[5000 // h["bin_width"] :])


def test_ring_graphs_are_well_formed(small: GenerationResult) -> None:
    graphs = site.ring_graphs(small)
    assert len(graphs) == len(small.rings)
    for g in graphs:
        ids = {n["id"] for n in g["nodes"]}
        assert len(ids) == len(g["nodes"])
        assert all(lk["source"] in ids and lk["target"] in ids for lk in g["links"])
        assert sum(n["kind"] == "member" for n in g["nodes"]) == g["people"]
    json.dumps(graphs)  # must serialize


def test_readme_milestones_parse() -> None:
    rows = site.readme_status(ROOT / "README.md")
    assert rows[0]["milestone"] == "M0"
    assert {r["status"] for r in rows} <= {"done", "in_progress", "planned"}
