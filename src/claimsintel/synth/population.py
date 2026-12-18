"""Cities, households, people, providers and policies.

Legitimate identity sharing is built in on purpose: family members share an address,
often a phone and sometimes a bank account. A good ring detector must not flag them.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from claimsintel.domain.enums import LineOfBusiness, LossType, PolicyStatus, ProviderType
from claimsintel.domain.schemas import Address, Party, Policy, Provider
from claimsintel.synth.world import City, Household, Rand, World

STATES = ("IL", "OH", "TX", "GA", "AZ", "NC", "PA", "MI", "FL", "WA")

PROVIDER_MIX: dict[ProviderType, float] = {
    ProviderType.REPAIR_SHOP: 0.30,
    ProviderType.CLINIC: 0.25,
    ProviderType.CONTRACTOR: 0.20,
    ProviderType.TOWING: 0.10,
    ProviderType.PHARMACY: 0.08,
    ProviderType.ATTORNEY: 0.07,
}

PROVIDER_SUFFIX: dict[ProviderType, tuple[str, ...]] = {
    ProviderType.REPAIR_SHOP: ("Auto Body", "Collision Center", "Motors Repair"),
    ProviderType.CLINIC: ("Family Clinic", "Medical Group", "Physical Therapy"),
    ProviderType.CONTRACTOR: ("Restoration", "Roofing & Siding", "Home Repair"),
    ProviderType.TOWING: ("Towing", "Roadside Services"),
    ProviderType.PHARMACY: ("Pharmacy", "Drug Store"),
    ProviderType.ATTORNEY: ("Law Group", "Injury Attorneys"),
}

LINE_MIX: dict[LineOfBusiness, float] = {
    LineOfBusiness.AUTO: 0.55,
    LineOfBusiness.HEALTH: 0.25,
    LineOfBusiness.PROPERTY: 0.20,
}

LIMITS: dict[LineOfBusiness, tuple[int, ...]] = {
    LineOfBusiness.AUTO: (25_000, 50_000, 100_000),
    LineOfBusiness.HEALTH: (50_000, 100_000, 250_000),
    LineOfBusiness.PROPERTY: (150_000, 300_000, 500_000),
}
DEDUCTIBLES: tuple[int, ...] = (250, 500, 1000, 2500)

EXCLUSION_OPTIONS: dict[LineOfBusiness, tuple[LossType, ...]] = {
    LineOfBusiness.AUTO: (),
    LineOfBusiness.HEALTH: (),
    LineOfBusiness.PROPERTY: (LossType.WATER_DAMAGE, LossType.STORM),
}


def build_cities(world: World, rnd: Rand) -> None:
    seen: set[str] = set()
    while len(world.cities) < world.config.n_cities:
        name = rnd.fake.city()
        if name in seen:
            continue
        seen.add(name)
        zip3 = int(rnd.np.integers(100, 999))
        zips = tuple(f"{zip3}{i:02d}" for i in rnd.sample(list(range(1, 99)), 6))
        world.cities.append(City(name=name, state=rnd.choice(STATES), zips=zips))


def random_address(rnd: Rand, city: City) -> Address:
    line1 = rnd.fake.street_address()
    return Address(line1=line1, city=city.name, state=city.state, postal_code=rnd.choice(city.zips))


def new_person(
    rnd: Rand,
    address: Address,
    *,
    last_name: str | None = None,
    phone: str | None = None,
    bank_account: str | None = None,
    min_age: int = 18,
    max_age: int = 85,
    as_of: date,
) -> Party:
    first = rnd.fake.first_name()
    last = last_name or rnd.fake.last_name()
    age_days = int(rnd.np.integers(min_age * 365, max_age * 365))
    domain = rnd.choice(("example.com", "example.net", "example.org"))
    handle = f"{first}.{last}{int(rnd.np.integers(1, 999))}".lower().replace("'", "")
    return Party(
        first_name=first,
        last_name=last,
        date_of_birth=as_of - timedelta(days=age_days),
        phone=phone or rnd.phone(),
        email=f"{handle}@{domain}",
        address=address,
        bank_account=bank_account if bank_account is not None else rnd.bank_account(),
    )


def build_providers(world: World, rnd: Rand) -> None:
    kinds = list(PROVIDER_MIX)
    weights = list(PROVIDER_MIX.values())
    for city in world.cities:
        # Guarantee at least one of each type per city, then fill by mix.
        types = kinds + [
            rnd.choice(kinds, p=weights)
            for _ in range(max(0, world.config.providers_per_city - len(kinds)))
        ]
        for kind in types:
            name = f"{rnd.fake.last_name()} {rnd.choice(PROVIDER_SUFFIX[kind])}"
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


def _policy(rnd: Rand, world: World, holder: Party, line: LineOfBusiness) -> Policy:
    cfg = world.config
    # Policies start up to a year before the window or during it; annual terms, renewed.
    effective = rnd.date_between(cfg.start - timedelta(days=365), cfg.start + timedelta(days=90))
    years = (cfg.end - effective).days // 365 + 1
    expiry = effective + timedelta(days=365 * years)
    limit = rnd.choice(LIMITS[line])
    deductible = min(rnd.choice(DEDUCTIBLES), limit)
    options = EXCLUSION_OPTIONS[line]
    exclusions = tuple(x for x in options if rnd.chance(0.25))
    status = PolicyStatus.ACTIVE if rnd.chance(0.97) else PolicyStatus.LAPSED
    return Policy(
        policy_number=rnd.next_id(line.value[:4].upper()),
        holder_id=holder.id,
        line=line,
        status=status,
        effective_date=effective,
        expiry_date=expiry,
        coverage_limit=Decimal(limit),
        deductible=Decimal(deductible),
        exclusions=exclusions,
    )


def build_households(world: World, rnd: Rand) -> None:
    cfg = world.config
    lines = list(LINE_MIX)
    line_p = list(LINE_MIX.values())
    # Bigger cities get more households (Zipf-like), which also creates
    # legitimately busy local providers.
    city_w = [1 / (i + 1) ** 0.8 for i in range(len(world.cities))]
    total = sum(city_w)
    city_p = [w / total for w in city_w]
    for _ in range(cfg.n_households):
        city = rnd.choice(world.cities, p=city_p)
        address = random_address(rnd, city)
        size = int(rnd.choice([1, 2, 3, 4, 5], p=[0.30, 0.32, 0.17, 0.15, 0.06]))
        family_name = rnd.fake.last_name()
        shared_phone = rnd.phone() if rnd.chance(0.35) else None
        shared_bank = rnd.bank_account() if rnd.chance(0.5) else None
        hh = Household(address=address, city=city, member_ids=[])
        for i in range(size):
            adult = i < 2
            person = new_person(
                rnd,
                address,
                last_name=family_name if rnd.chance(0.85) else None,
                phone=shared_phone if shared_phone and rnd.chance(0.7) else None,
                bank_account=shared_bank if adult and shared_bank else None,
                min_age=18 if adult else 1,
                max_age=85 if adult else 17,
                as_of=cfg.start,
            )
            if not adult:
                person = person.model_copy(update={"bank_account": None})
            world.parties[person.id] = person
            world.party_city[person.id] = city
            hh.member_ids.append(person.id)
        holder = world.parties[hh.member_ids[0]]
        n_lines = int(rnd.choice([1, 2, 3], p=[0.55, 0.35, 0.10]))
        chosen: set[LineOfBusiness] = set()
        while len(chosen) < n_lines:
            chosen.add(rnd.choice(lines, p=line_p))
        for line in sorted(chosen):
            policy = _policy(rnd, world, holder, line)
            world.policies[policy.id] = policy
            hh.policy_ids.append(policy.id)
        world.households.append(hh)
