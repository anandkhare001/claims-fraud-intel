"""Legitimate claims, including the hard negatives: catastrophe surges and large losses
that look unusual but are genuine."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID

from claimsintel.domain.enums import LineOfBusiness, LossType, ProviderType
from claimsintel.domain.schemas import Claim, GroundTruth, Policy, Provider
from claimsintel.synth.catalog import (
    LossProfile,
    describe,
    draw_amount,
    pick_profile,
    profile_for,
)
from claimsintel.synth.population import random_address
from claimsintel.synth.world import City, Household, Rand, World


def choose_provider(
    rnd: Rand, world: World, city: City, kind: ProviderType, exclude: set[UUID] | None = None
) -> Provider | None:
    """Pick a local provider, favouring popular ones (a few shops get most of the work,
    which is legitimate concentration a ring detector must tolerate)."""
    options = [p for p in world.providers_in(city.name, {kind}) if p.id not in (exclude or set())]
    if not options:
        return None
    options.sort(key=lambda p: p.tax_id)
    weights = [1 / (i + 1) for i in range(len(options))]
    total = sum(weights)
    return rnd.choice(options, p=[w / total for w in weights])


def providers_for(rnd: Rand, world: World, city: City, profile: LossProfile) -> tuple[UUID, ...]:
    ids: list[UUID] = []
    for kind, prob in profile.providers:
        if rnd.chance(prob):
            provider = choose_provider(rnd, world, city, kind)
            if provider:
                ids.append(provider.id)
    return tuple(ids)


def claimant_for(rnd: Rand, world: World, hh: Household, line: LineOfBusiness) -> UUID:
    if line == LineOfBusiness.HEALTH:
        return rnd.choice(hh.member_ids)
    adults = [
        m
        for m in hh.member_ids
        if (world.config.start - world.parties[m].date_of_birth).days > 18 * 365
    ]
    return rnd.choice(adults or hh.member_ids)


def make_claim(
    rnd: Rand,
    world: World,
    policy: Policy,
    claimant_id: UUID,
    city: City,
    profile: LossProfile,
    loss_date: date,
    *,
    amount: Decimal | None = None,
    provider_ids: tuple[UUID, ...] | None = None,
    description: str | None = None,
    report_lag_days: float | None = None,
) -> Claim:
    return Claim(
        claim_number=rnd.next_id("CLM", 8),
        policy_id=policy.id,
        claimant_id=claimant_id,
        provider_ids=provider_ids
        if provider_ids is not None
        else providers_for(rnd, world, city, profile),
        loss_type=profile.loss_type,
        loss_date=loss_date,
        reported_at=rnd.report_time(
            loss_date,
            report_lag_days if report_lag_days is not None else profile.mean_report_lag_days,
        ),
        loss_location=(
            world.parties[claimant_id].address
            if profile.loss_type in {LossType.WATER_DAMAGE, LossType.FIRE, LossType.STORM}
            else random_address(rnd, city)
        ),
        description=description or describe(rnd, profile),
        claimed_amount=amount if amount is not None else draw_amount(rnd, profile),
    )


def generate_routine(world: World, rnd: Rand) -> None:
    cfg = world.config
    years = cfg.days / 365
    large = cfg.hard_negatives.large_loss_rate
    for hh in world.households:
        for policy_id in hh.policy_ids:
            policy = world.policies[policy_id]
            n = int(rnd.np.poisson(cfg.annual_claim_rate[policy.line.value] * years))
            for _ in range(n):
                profile = pick_profile(rnd, policy.line)
                # Most losses fall inside cover; a few happen after a lapse (honest mistakes
                # the coverage rules must catch without calling them fraud).
                loss_date = rnd.date_between(cfg.start, cfg.end)
                claimant = claimant_for(rnd, world, hh, policy.line)
                scenario = "legit_routine"
                amount = None
                if rnd.chance(large):
                    scenario = "legit_large_loss"
                    amount = draw_amount(rnd, profile, scale=float(rnd.np.uniform(4, 10)))
                claim = make_claim(
                    rnd, world, policy, claimant, hh.city, profile, loss_date, amount=amount
                )
                world.add_claim(
                    claim, GroundTruth(claim_id=claim.id, is_fraud=False, scenario=scenario)
                )


def generate_catastrophes(world: World, rnd: Rand) -> list[tuple[str, date]]:
    """A storm hits one city: a burst of property claims within days, all through the
    same few local contractors. Dense, correlated and legitimate."""
    cfg = world.config
    events: list[tuple[str, date]] = []
    storm = profile_for(LossType.STORM)
    for _ in range(cfg.hard_negatives.catastrophes):
        city = rnd.choice(world.cities[: max(3, len(world.cities) // 3)])
        day = rnd.date_between(cfg.start + timedelta(days=30), cfg.end - timedelta(days=30))
        events.append((city.name, day))
        for hh in world.households:
            if hh.city.name != city.name:
                continue
            for policy_id in hh.policy_ids:
                policy = world.policies[policy_id]
                if policy.line != LineOfBusiness.PROPERTY:
                    continue
                if not rnd.chance(cfg.hard_negatives.catastrophe_claim_rate):
                    continue
                claim = make_claim(
                    rnd,
                    world,
                    policy,
                    policy.holder_id,
                    city,
                    storm,
                    day,
                    amount=draw_amount(rnd, storm, scale=1.3),
                    report_lag_days=5.0,
                )
                world.add_claim(
                    claim,
                    GroundTruth(claim_id=claim.id, is_fraud=False, scenario="legit_catastrophe"),
                )
    return events
