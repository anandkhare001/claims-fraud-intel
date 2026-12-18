"""Build the JSON that powers the GitHub Pages showcase site.

GitHub Pages only serves static files, so everything the site shows is computed here,
at build time, from a seeded synthetic world:

    uv run python scripts/build_site_data.py --out site/data/site-data.json

The fraud rings shown are the generator's *planted* rings (ground truth), i.e. what the
M4 detector has to recover. They are not detections.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

from claimsintel.domain.enums import LineOfBusiness
from claimsintel.synth.config import GeneratorConfig
from claimsintel.synth.generate import GenerationResult, generate

HARD_NEGATIVES = {"legit_catastrophe", "legit_large_loss"}
MAX_BYSTANDERS = 12
AMOUNT_BIN = 250
AMOUNT_MAX = 10_000


def claim_group(scenario: str, is_fraud: bool) -> str:
    if is_fraud:
        return "fraud"
    return "hard_negative" if scenario in HARD_NEGATIVES else "routine"


def weekly_volume(result: GenerationResult) -> list[dict[str, Any]]:
    """Claims per week by loss date, split into routine / hard negative / fraud."""
    w = result.world
    start = w.config.start - timedelta(days=w.config.start.weekday())
    weeks: dict[date, Counter[str]] = defaultdict(Counter)
    for c in w.claims.values():
        t = w.truth[c.id]
        wk = c.loss_date - timedelta(days=c.loss_date.weekday())
        if wk >= start:
            weeks[wk][claim_group(t.scenario, t.is_fraud)] += 1
    out = []
    wk = start
    while wk <= w.config.end:
        n = weeks.get(wk, Counter())
        out.append(
            {
                "week": wk.isoformat(),
                "routine": n["routine"],
                "hard_negative": n["hard_negative"],
                "fraud": n["fraud"],
            }
        )
        wk += timedelta(days=7)
    return out


def health_amounts(result: GenerationResult) -> dict[str, Any]:
    """Histogram of health-claim amounts: billing-mill claims vs all other health claims."""
    w = result.world
    n_bins = AMOUNT_MAX // AMOUNT_BIN
    mill = [0] * n_bins
    other = [0] * n_bins
    for c in w.claims.values():
        if w.policies[c.policy_id].line != LineOfBusiness.HEALTH:
            continue
        amt = float(c.claimed_amount)
        if amt >= AMOUNT_MAX:
            continue
        b = int(amt // AMOUNT_BIN)
        if w.truth[c.id].scenario == "provider_billing_mill":
            mill[b] += 1
        else:
            other[b] += 1
    return {"bin_width": AMOUNT_BIN, "max": AMOUNT_MAX, "billing_mill": mill, "other": other}


def ring_graphs(result: GenerationResult) -> list[dict[str, Any]]:
    """For each planted ring: its people, providers, and the identifiers they share,
    plus outside people who happen to share those identifiers (the hard part)."""
    w = result.world
    by_attr: dict[tuple[str, str], set[UUID]] = defaultdict(set)
    for p in w.parties.values():
        by_attr[("phone", p.phone)].add(p.id)
        by_attr[("address", p.address.normalized())].add(p.id)
        if p.bank_account:
            by_attr[("bank", p.bank_account)].add(p.id)

    def attrs(pid: UUID) -> list[tuple[str, str]]:
        p = w.parties[pid]
        out = [("phone", p.phone), ("address", p.address.normalized())]
        if p.bank_account:
            out.append(("bank", p.bank_account))
        return out

    graphs = []
    for ring in result.rings:
        claims = [w.claims[cid] for cid in ring.claim_ids]
        people = list(dict.fromkeys([*ring.member_ids, *(c.claimant_id for c in claims)]))
        people_set = set(people)
        providers = list(
            dict.fromkeys([*ring.provider_ids, *(p for c in claims for p in c.provider_ids)])
        )

        # Identifiers shared by >= 2 people overall, touching at least one ring person.
        shared: dict[tuple[str, str], set[UUID]] = {}
        for pid in people:
            for key in attrs(pid):
                if len(by_attr[key]) >= 2:
                    shared[key] = by_attr[key]
        bystanders: list[UUID] = []
        for holders in shared.values():
            for h in sorted(holders):
                if h not in people_set and h not in bystanders:
                    bystanders.append(h)
        bystanders = bystanders[:MAX_BYSTANDERS]
        visible = people_set | set(bystanders)

        nodes: list[dict[str, Any]] = []
        links: list[dict[str, str]] = []
        for i, pid in enumerate(people):
            nodes.append({"id": str(pid), "kind": "member", "label": f"Ring person {i + 1}"})
        for i, pid in enumerate(bystanders):
            nodes.append({"id": str(pid), "kind": "bystander", "label": f"Other person {i + 1}"})
        claims_per_provider = Counter(p for c in claims for p in c.provider_ids)
        for prid in providers:
            pr = w.providers[prid]
            nodes.append(
                {
                    "id": str(prid),
                    "kind": "provider",
                    "label": f"{pr.name} ({pr.provider_type.value.replace('_', ' ')})",
                    "claims": claims_per_provider[prid],
                }
            )
        for c in claims:
            for prid in c.provider_ids:
                links.append({"source": str(c.claimant_id), "target": str(prid), "kind": "claim"})
        names = {
            "phone": "Shared phone",
            "address": "Shared address",
            "bank": "Shared bank account",
        }
        counters: Counter[str] = Counter()
        for (kind, value), holders in shared.items():
            members = [h for h in holders if h in visible]
            if len(members) < 2:
                continue
            counters[kind] += 1
            nid = f"{kind}:{value}"
            nodes.append(
                {
                    "id": nid,
                    "kind": kind,
                    "label": f"{names[kind]} {counters[kind]}",
                    "holders": len(holders),
                }
            )
            links.extend({"source": str(h), "target": nid, "kind": kind} for h in members)

        # Drop duplicate person->provider edges (repeat claims), keep a count.
        dedup: Counter[tuple[str, str, str]] = Counter(
            (lk["source"], lk["target"], lk["kind"]) for lk in links
        )
        amounts = [float(c.claimed_amount) for c in claims]
        graphs.append(
            {
                "ring_id": ring.ring_id,
                "scenario": ring.scenario,
                "claims": len(claims),
                "people": len(people),
                "providers": len(providers),
                "bystanders": len(bystanders),
                "total_claimed": round(sum(amounts), 2),
                "first_loss": min(c.loss_date for c in claims).isoformat(),
                "last_loss": max(c.loss_date for c in claims).isoformat(),
                "revealed": sum(w.truth[c.id].revealed for c in claims),
                "nodes": nodes,
                "links": [
                    {"source": s, "target": t, "kind": k, "count": n}
                    for (s, t, k), n in dedup.items()
                ],
            }
        )
    return graphs


def readme_status(readme: Path) -> list[dict[str, str]]:
    """The milestone table from the README, so the site never drifts from it."""
    rows = []
    in_table = False
    for line in readme.read_text().splitlines():
        if line.startswith("| Milestone"):
            in_table = True
            continue
        if in_table:
            if not line.startswith("|"):
                break
            cells = [c.strip() for c in line.strip("|").split("|")]
            if set(cells[0]) <= {"-", ":"}:
                continue
            status = {"✅": "done", "⏳": "in_progress"}.get(cells[2], "planned")
            rows.append({"milestone": cells[0], "scope": cells[1], "status": status})
    return rows


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=Path("site/data/site-data.json"))
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--readme", type=Path, default=Path("README.md"))
    args = parser.parse_args(argv)

    result = generate(GeneratorConfig(seed=args.seed))
    data = {
        "stats": result.stats,
        "weekly": weekly_volume(result),
        "health_amounts": health_amounts(result),
        "rings": ring_graphs(result),
        "milestones": readme_status(args.readme),
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(data, separators=(",", ":")))
    print(
        f"{len(data['rings'])} rings, {len(data['weekly'])} weeks -> {args.out} "
        f"({args.out.stat().st_size / 1024:.0f} KB)"
    )


if __name__ == "__main__":
    main()
