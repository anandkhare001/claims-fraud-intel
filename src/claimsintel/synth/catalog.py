"""Loss profiles: which losses each line produces, how large they are, which providers
bill on them and how claimants describe them."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from claimsintel.domain.enums import LineOfBusiness, LossType, ProviderType
from claimsintel.synth.world import Rand


@dataclass(frozen=True)
class LossProfile:
    loss_type: LossType
    weight: float
    median_amount: float
    sigma: float
    mean_report_lag_days: float
    providers: tuple[tuple[ProviderType, float], ...]
    """(provider type, probability it bills on the claim)."""
    descriptions: tuple[str, ...]


PROFILES: dict[LineOfBusiness, tuple[LossProfile, ...]] = {
    LineOfBusiness.AUTO: (
        LossProfile(
            LossType.COLLISION,
            0.70,
            3_200,
            0.7,
            2.0,
            ((ProviderType.REPAIR_SHOP, 0.95), (ProviderType.TOWING, 0.3)),
            (
                "Rear-ended while stopped at a red light on {street}.",
                "Side-swiped by another vehicle changing lanes near {street}.",
                "Backed into a pole in a parking lot off {street}.",
                "Hit a deer on the road near {street}, front bumper and grille damaged.",
                "Minor collision at the intersection of {street}; other driver ran a stop sign.",
            ),
        ),
        LossProfile(
            LossType.THEFT,
            0.12,
            1_800,
            0.9,
            3.0,
            ((ProviderType.REPAIR_SHOP, 0.4),),
            (
                "Window smashed and stereo stolen while parked on {street}.",
                "Catalytic converter stolen overnight from driveway on {street}.",
            ),
        ),
        LossProfile(
            LossType.BODILY_INJURY,
            0.18,
            6_500,
            0.8,
            6.0,
            ((ProviderType.CLINIC, 0.95), (ProviderType.ATTORNEY, 0.12)),
            (
                "Neck pain after a collision on {street}; treated at urgent care.",
                "Passenger bruised shoulder in a low-speed crash on {street}.",
            ),
        ),
    ),
    LineOfBusiness.HEALTH: (
        LossProfile(
            LossType.MEDICAL_VISIT,
            1.0,
            850,
            1.0,
            10.0,
            ((ProviderType.CLINIC, 1.0), (ProviderType.PHARMACY, 0.4)),
            (
                "Outpatient visit for persistent cough, prescribed antibiotics.",
                "Follow-up visit and lab work for blood pressure monitoring.",
                "Sprained ankle while running, X-ray and brace.",
                "Annual physical with additional diagnostic tests.",
                "Physical therapy sessions for lower back pain.",
            ),
        ),
    ),
    LineOfBusiness.PROPERTY: (
        LossProfile(
            LossType.WATER_DAMAGE,
            0.50,
            7_500,
            0.8,
            3.0,
            ((ProviderType.CONTRACTOR, 0.9),),
            (
                "Burst pipe under the kitchen sink flooded the floor.",
                "Water heater leaked into the basement, drywall and carpet damaged.",
                "Washing machine hose failed, water damage to laundry room.",
            ),
        ),
        LossProfile(
            LossType.FIRE,
            0.15,
            22_000,
            1.0,
            1.5,
            ((ProviderType.CONTRACTOR, 0.95),),
            ("Kitchen grease fire damaged cabinets and ceiling.",),
        ),
        LossProfile(
            LossType.STORM,
            0.35,
            9_000,
            0.9,
            4.0,
            ((ProviderType.CONTRACTOR, 0.9),),
            (
                "Hail damaged roof shingles and gutters.",
                "Tree limb fell on the roof during high winds.",
            ),
        ),
    ),
}


def pick_profile(rnd: Rand, line: LineOfBusiness) -> LossProfile:
    profiles = PROFILES[line]
    total = sum(p.weight for p in profiles)
    return rnd.choice(profiles, p=[p.weight / total for p in profiles])


def profile_for(loss_type: LossType) -> LossProfile:
    for profiles in PROFILES.values():
        for p in profiles:
            if p.loss_type == loss_type:
                return p
    raise KeyError(loss_type)


def draw_amount(rnd: Rand, profile: LossProfile, scale: float = 1.0) -> Decimal:
    value = float(rnd.np.lognormal(mean=0.0, sigma=profile.sigma)) * profile.median_amount * scale
    return Decimal(f"{max(value, 50.0):.2f}")


def describe(rnd: Rand, profile: LossProfile) -> str:
    street = rnd.fake.street_name()
    return rnd.choice(profile.descriptions).format(street=street)
