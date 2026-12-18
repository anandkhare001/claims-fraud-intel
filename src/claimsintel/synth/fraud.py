"""Planted fraud. Each scenario leaves the kind of traces real schemes leave, and no
single feature gives it away:

* ``ring_staged_collision`` - recruited claimants stage crashes among themselves, share a
  few phones, payout accounts and addresses (written slightly differently each time), and
  route claims through a colluding repair shop, clinic and attorney.
* ``provider_billing_mill`` - a clinic bills visits for real health policyholders who never
  went, keeping each bill just under the manual review threshold.
* ``identity_reuse`` - made-up identities with different names that pay out to the same
  bank account.
* ``opportunistic_inflation`` - an ordinary claimant inflates a real claim. No network
  signal at all; only anomaly detection can help.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID

from claimsintel.domain.enums import LineOfBusiness, LossType, PolicyStatus, ProviderType
from claimsintel.domain.schemas import Address, GroundTruth, Party, Policy, Provider
from claimsintel.synth.catalog import draw_amount, profile_for
from claimsintel.synth.legit import choose_provider, make_claim
from claimsintel.synth.population import new_person, random_address
from claimsintel.synth.world import City, Rand, World

REVIEW_THRESHOLD = Decimal("5000.00")

_STREET_ABBREV = {
    " Street": " St",
    " Avenue": " Ave",
    " Road": " Rd",
    " Drive": " Dr",
    " Lane": " Ln",
    " Suite": " Ste",
    " Apt.": " #",
}


def address_variant(rnd: Rand, addr: Address) -> Address:
    """Same place, written differently, so exact matching misses it."""
    line = addr.line1
    for long, short in _STREET_ABBREV.items():
        if long in line and rnd.chance(0.6):
            line = line.replace(long, short)
        elif short in line and rnd.chance(0.3):
            line = line.replace(short, long)
    if rnd.chance(0.3):
        line = line.upper()
    if rnd.chance(0.2):
        line = line.replace(" ", "  ", 1)
    return addr.model_copy(update={"line1": line})


@dataclass
class FraudSummary:
    ring_id: str
    scenario: str
    member_ids: list[UUID]
    provider_ids: list[UUID]
    claim_ids: list[UUID]


def _recent_policy(
    rnd: Rand, world: World, holder: Party, line: LineOfBusiness, start: date
) -> Policy:
    """Fraudsters buy cover shortly before using it: low deductible, mid limit."""
    effective = start
    policy = Policy(
        policy_number=rnd.next_id(line.value[:4].upper()),
        holder_id=holder.id,
        line=line,
        status=PolicyStatus.ACTIVE,
        effective_date=effective,
        expiry_date=effective + timedelta(days=365),
        coverage_limit=Decimal(50_000),
        deductible=Decimal(rnd.choice((250, 500))),
    )
    world.policies[policy.id] = policy
    return policy


def _new_provider(rnd: Rand, world: World, city: City, kind: ProviderType, name: str) -> Provider:
    provider = Provider(
        name=name,
        provider_type=kind,
        tax_id=f"{rnd.np.integers(10, 99)}-{rnd.np.integers(10**6, 10**7)}",
        phone=rnd.phone(),
        address=random_address(rnd, city),
        bank_account=rnd.bank_account(),
    )
    world.providers[provider.id] = provider
    world.provider_city[provider.id] = city.name
    return provider


def staged_collision_ring(world: World, rnd: Rand, ring_id: str) -> FraudSummary:
    cfg = world.config
    city = rnd.choice(world.cities)
    size = int(rnd.np.integers(cfg.fraud.ring_size_min, cfg.fraud.ring_size_max + 1))

    # Colluding providers: corrupt an existing local shop/clinic where possible, plus a
    # newer attorney's office.
    shop = choose_provider(rnd, world, city, ProviderType.REPAIR_SHOP) or _new_provider(
        rnd, world, city, ProviderType.REPAIR_SHOP, f"{rnd.fake.last_name()} Auto Body"
    )
    clinic = _new_provider(
        rnd, world, city, ProviderType.CLINIC, f"{rnd.fake.last_name()} Injury & Rehab"
    )
    attorney = _new_provider(
        rnd, world, city, ProviderType.ATTORNEY, f"{rnd.fake.last_name()} Accident Law"
    )

    # Shared infrastructure the ring reuses.
    phones = [rnd.phone() for _ in range(max(1, size // 4))]
    accounts = [rnd.bank_account() for _ in range(max(1, size // 3))]
    homes = [random_address(rnd, city) for _ in range(max(2, size // 2))]

    window_start = rnd.date_between(cfg.start, cfg.end - timedelta(days=200))
    members: list[Party] = []
    policies: dict[UUID, Policy] = {}
    for _ in range(size):
        person = new_person(
            rnd,
            address_variant(rnd, rnd.choice(homes)),
            phone=rnd.choice(phones) if rnd.chance(0.6) else None,
            bank_account=rnd.choice(accounts) if rnd.chance(0.75) else None,
            min_age=19,
            max_age=55,
            as_of=cfg.start,
        )
        world.parties[person.id] = person
        world.party_city[person.id] = city
        members.append(person)
        joined = window_start + timedelta(days=int(rnd.np.integers(0, 45)))
        policies[person.id] = _recent_policy(rnd, world, person, LineOfBusiness.AUTO, joined)

    claim_ids: list[UUID] = []
    collision = profile_for(LossType.COLLISION)
    injury = profile_for(LossType.BODILY_INJURY)
    n_events = max(2, size // 2 + int(rnd.np.integers(0, 3)))
    for _ in range(n_events):
        crew = rnd.sample(members, int(rnd.np.integers(2, min(4, size) + 1)))
        driver, passengers = crew[0], crew[1:]
        earliest = max(policies[m.id].effective_date for m in crew) + timedelta(days=10)
        day = rnd.date_between(earliest, min(earliest + timedelta(days=150), cfg.end))
        spot = random_address(rnd, city)
        spot_desc = spot.line1.split(" ", 1)[-1]
        c = make_claim(
            rnd,
            world,
            policies[driver.id],
            driver.id,
            city,
            collision,
            day,
            amount=draw_amount(rnd, collision, scale=1.8),
            provider_ids=(shop.id,),
            description=f"Hit from behind at low speed near {spot_desc}; other driver fled.",
            report_lag_days=0.5,
        ).model_copy(update={"loss_location": spot})
        world.add_claim(
            c,
            GroundTruth(
                claim_id=c.id, is_fraud=True, scenario="ring_staged_collision", ring_id=ring_id
            ),
        )
        claim_ids.append(c.id)
        for p in passengers:
            c = make_claim(
                rnd,
                world,
                policies[p.id],
                p.id,
                city,
                injury,
                day,
                amount=draw_amount(rnd, injury, scale=2.2),
                provider_ids=(clinic.id, attorney.id) if rnd.chance(0.8) else (clinic.id,),
                description=f"Severe neck and back pain after collision near {spot_desc}; "
                "ongoing chiropractic treatment.",
                report_lag_days=1.0,
            ).model_copy(update={"loss_location": spot})
            world.add_claim(
                c,
                GroundTruth(
                    claim_id=c.id, is_fraud=True, scenario="ring_staged_collision", ring_id=ring_id
                ),
            )
            claim_ids.append(c.id)

    return FraudSummary(
        ring_id,
        "ring_staged_collision",
        [m.id for m in members],
        [shop.id, clinic.id, attorney.id],
        claim_ids,
    )


def billing_mill(world: World, rnd: Rand, ring_id: str) -> FraudSummary:
    cfg = world.config
    city = rnd.choice(world.cities[: max(3, len(world.cities) // 2)])
    clinic = _new_provider(
        rnd, world, city, ProviderType.CLINIC, f"{rnd.fake.last_name()} Wellness Center"
    )
    pharmacy = choose_provider(rnd, world, city, ProviderType.PHARMACY)
    candidates = [
        (hh, pid)
        for hh in world.households
        if hh.city.name == city.name
        for pid in hh.policy_ids
        if world.policies[pid].line == LineOfBusiness.HEALTH
    ]
    victims = rnd.sample(candidates, cfg.fraud.billing_mill_victims)
    visit = profile_for(LossType.MEDICAL_VISIT)
    start = rnd.date_between(cfg.start, cfg.end - timedelta(days=120))
    claim_ids: list[UUID] = []
    templates = (
        "Comprehensive evaluation and therapeutic procedures, multiple sessions.",
        "Comprehensive evaluation and therapeutic procedure sessions.",
    )
    for hh, pid in victims:
        policy = world.policies[pid]
        patient = rnd.choice(hh.member_ids)
        for _ in range(int(rnd.np.integers(1, 4))):
            day = start + timedelta(days=int(rnd.np.integers(0, 120)))
            if not policy.covers(day) or day > cfg.end:
                continue
            amount = REVIEW_THRESHOLD - Decimal(int(rnd.np.integers(10, 400)))
            providers = (clinic.id, pharmacy.id) if pharmacy and rnd.chance(0.3) else (clinic.id,)
            c = make_claim(
                rnd,
                world,
                policy,
                patient,
                city,
                visit,
                day,
                amount=amount,
                provider_ids=providers,
                description=rnd.choice(templates),
                report_lag_days=2.0,
            )
            world.add_claim(
                c,
                GroundTruth(
                    claim_id=c.id, is_fraud=True, scenario="provider_billing_mill", ring_id=ring_id
                ),
            )
            claim_ids.append(c.id)
    return FraudSummary(ring_id, "provider_billing_mill", [], [clinic.id], claim_ids)


def identity_reuse(world: World, rnd: Rand, ring_id: str) -> FraudSummary:
    cfg = world.config
    city = rnd.choice(world.cities)
    account = rnd.bank_account()
    email_domain = rnd.choice(("example.net", "example.org"))
    n = int(rnd.np.integers(3, 6))
    members: list[UUID] = []
    claim_ids: list[UUID] = []
    start = rnd.date_between(cfg.start, cfg.end - timedelta(days=150))
    for i in range(n):
        person = new_person(rnd, random_address(rnd, city), bank_account=account, as_of=cfg.start)
        person = person.model_copy(
            update={"email": f"claims.help{rnd.np.integers(100, 999)}{i}@{email_domain}"}
        )
        world.parties[person.id] = person
        world.party_city[person.id] = city
        members.append(person.id)
        line = rnd.choice((LineOfBusiness.AUTO, LineOfBusiness.PROPERTY))
        policy = _recent_policy(
            rnd, world, person, line, start + timedelta(days=int(rnd.np.integers(0, 60)))
        )
        loss = LossType.THEFT if line == LineOfBusiness.AUTO else LossType.WATER_DAMAGE
        profile = profile_for(loss)
        day = policy.effective_date + timedelta(days=int(rnd.np.integers(15, 75)))
        if day > cfg.end:
            continue
        c = make_claim(
            rnd,
            world,
            policy,
            person.id,
            city,
            profile,
            day,
            amount=draw_amount(rnd, profile, scale=3.0),
        )
        world.add_claim(
            c, GroundTruth(claim_id=c.id, is_fraud=True, scenario="identity_reuse", ring_id=ring_id)
        )
        claim_ids.append(c.id)
    return FraudSummary(ring_id, "identity_reuse", members, [], claim_ids)


def opportunistic_inflation(world: World, rnd: Rand) -> int:
    """Turn a slice of routine legit claims into inflated ones, in place."""
    rate = world.config.fraud.opportunistic_rate
    changed = 0
    for cid, truth in list(world.truth.items()):
        if truth.scenario != "legit_routine" or not rnd.chance(rate):
            continue
        claim = world.claims[cid]
        factor = Decimal(f"{rnd.np.uniform(1.8, 3.5):.2f}")
        world.notes.setdefault(cid, {})["true_amount"] = claim.claimed_amount
        world.claims[cid] = claim.model_copy(
            update={"claimed_amount": (claim.claimed_amount * factor).quantize(Decimal("0.01"))}
        )
        world.truth[cid] = truth.model_copy(
            update={"is_fraud": True, "scenario": "opportunistic_inflation"}
        )
        changed += 1
    return changed


def plant_fraud(world: World, rnd: Rand) -> list[FraudSummary]:
    cfg = world.config.fraud
    rings: list[FraudSummary] = []
    for i in range(cfg.staged_collision_rings):
        rings.append(staged_collision_ring(world, rnd, f"RING-SC-{i + 1:02d}"))
    for i in range(cfg.billing_mills):
        rings.append(billing_mill(world, rnd, f"RING-BM-{i + 1:02d}"))
    for i in range(cfg.identity_reuse_groups):
        rings.append(identity_reuse(world, rnd, f"RING-ID-{i + 1:02d}"))
    opportunistic_inflation(world, rnd)
    return rings
