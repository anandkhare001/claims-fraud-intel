"""Orchestrates world generation: population -> legitimate claims -> hard negatives ->
planted fraud -> label reveal."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from claimsintel.synth.config import GeneratorConfig
from claimsintel.synth.fraud import FraudSummary, plant_fraud
from claimsintel.synth.legit import generate_catastrophes, generate_routine
from claimsintel.synth.population import build_cities, build_households, build_providers
from claimsintel.synth.world import Rand, World


@dataclass
class GenerationResult:
    world: World
    rings: list[FraudSummary]
    catastrophes: list[tuple[str, date]]
    stats: dict[str, Any] = field(default_factory=dict)


def reveal_labels(world: World, rnd: Rand) -> None:
    """Reveal a small, biased slice of labels, as an investigations unit would.

    Fraud: older claims are far more likely to be confirmed by now. Legit: a few
    investigated-and-cleared claims, uniformly.
    """
    cfg = world.config
    fraud = sorted(
        (cid for cid, t in world.truth.items() if t.is_fraud),
        key=lambda cid: world.claims[cid].reported_at,
    )
    n = len(fraud)
    for rank, cid in enumerate(fraud):
        p = min(1.0, cfg.fraud_reveal_rate * 2 * (1 - rank / max(n, 1)))
        if rnd.chance(p):
            world.truth[cid] = world.truth[cid].model_copy(update={"revealed": True})
    for cid, t in world.truth.items():
        if not t.is_fraud and rnd.chance(cfg.legit_reveal_rate):
            world.truth[cid] = t.model_copy(update={"revealed": True})


def summarize(result: GenerationResult) -> dict[str, Any]:
    w = result.world
    truths = list(w.truth.values())
    n_fraud = sum(t.is_fraud for t in truths)
    return {
        "seed": w.config.seed,
        "window": [w.config.start.isoformat(), w.config.end.isoformat()],
        "cities": len(w.cities),
        "households": len(w.households),
        "parties": len(w.parties),
        "providers": len(w.providers),
        "policies": len(w.policies),
        "claims": len(w.claims),
        "fraud_claims": n_fraud,
        "fraud_rate": round(n_fraud / max(len(truths), 1), 4),
        "revealed_fraud": sum(t.is_fraud and t.revealed for t in truths),
        "revealed_legit": sum((not t.is_fraud) and t.revealed for t in truths),
        "scenarios": dict(sorted(Counter(t.scenario for t in truths).items())),
        "rings": [
            {
                "ring_id": r.ring_id,
                "scenario": r.scenario,
                "members": len(r.member_ids),
                "providers": len(r.provider_ids),
                "claims": len(r.claim_ids),
            }
            for r in result.rings
        ],
        "catastrophes": [{"city": c, "date": d.isoformat()} for c, d in result.catastrophes],
    }


def generate(config: GeneratorConfig | None = None) -> GenerationResult:
    cfg = config or GeneratorConfig()
    rnd = Rand(cfg.seed)
    world = World(config=cfg)
    build_cities(world, rnd)
    build_providers(world, rnd)
    build_households(world, rnd)
    generate_routine(world, rnd)
    catastrophes = generate_catastrophes(world, rnd)
    rings = plant_fraud(world, rnd)
    reveal_labels(world, rnd)
    result = GenerationResult(world=world, rings=rings, catastrophes=catastrophes)
    result.stats = summarize(result)
    return result
