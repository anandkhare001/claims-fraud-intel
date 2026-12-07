"""The synthetic world: a container of domain objects plus generator-only ground truth,
and the shared random state used to build it."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from uuid import UUID

import numpy as np
from faker import Faker

from claimsintel.domain.schemas import Address, Claim, GroundTruth, Party, Policy, Provider
from claimsintel.synth.config import GeneratorConfig


@dataclass(frozen=True)
class City:
    name: str
    state: str
    zips: tuple[str, ...]


@dataclass
class Household:
    address: Address
    city: City
    member_ids: list[UUID]
    policy_ids: list[UUID] = field(default_factory=list)


@dataclass
class World:
    config: GeneratorConfig
    cities: list[City] = field(default_factory=list)
    households: list[Household] = field(default_factory=list)
    parties: dict[UUID, Party] = field(default_factory=dict)
    providers: dict[UUID, Provider] = field(default_factory=dict)
    policies: dict[UUID, Policy] = field(default_factory=dict)
    claims: dict[UUID, Claim] = field(default_factory=dict)
    truth: dict[UUID, GroundTruth] = field(default_factory=dict)
    # provider id -> city name, for local provider choice
    provider_city: dict[UUID, str] = field(default_factory=dict)
    party_city: dict[UUID, City] = field(default_factory=dict)
    # Generator-only facts about a claim that documents must reflect, e.g. the true
    # invoice amount behind an inflated claim. Never exported to ``core``.
    notes: dict[UUID, dict[str, object]] = field(default_factory=dict)
    _index: dict[str, list[UUID]] = field(default_factory=dict, repr=False)
    _index_size: int = field(default=-1, repr=False)

    def add_claim(self, claim: Claim, truth: GroundTruth) -> None:
        self.claims[claim.id] = claim
        self.truth[claim.id] = truth

    def providers_in(self, city: str, kinds: set[str] | None = None) -> list[Provider]:
        return [
            p
            for pid in self._city_index().get(city, [])
            if (p := self.providers[pid]) and (kinds is None or p.provider_type in kinds)
        ]

    def _city_index(self) -> dict[str, list[UUID]]:
        # Rebuilt only when providers are added.
        if self._index_size != len(self.providers):
            self._index = {}
            for pid in self.providers:
                self._index.setdefault(self.provider_city[pid], []).append(pid)
            self._index_size = len(self.providers)
        return self._index


class Rand:
    """Seeded numpy + Faker, plus sequential human-readable identifiers."""

    def __init__(self, seed: int) -> None:
        self.np = np.random.default_rng(seed)
        self.fake = Faker("en_US")
        self.fake.seed_instance(seed)
        self._counters: dict[str, int] = {}

    def next_id(self, prefix: str, width: int = 7) -> str:
        n = self._counters.get(prefix, 0) + 1
        self._counters[prefix] = n
        return f"{prefix}-{n:0{width}d}"

    def choice[T](self, items: list[T] | tuple[T, ...], p: list[float] | None = None) -> T:
        return items[int(self.np.choice(len(items), p=p))]

    def sample[T](self, items: list[T], k: int) -> list[T]:
        idx = self.np.choice(len(items), size=min(k, len(items)), replace=False)
        return [items[int(i)] for i in idx]

    def chance(self, p: float) -> bool:
        return bool(self.np.random() < p)

    def phone(self) -> str:
        # 555-01xx is reserved for fiction in the NANP; use the 555 exchange throughout.
        return f"+1{self.np.integers(200, 999)}555{self.np.integers(0, 10_000):04d}"

    def bank_account(self) -> str:
        return f"ACCT-{self.np.integers(10**9, 10**10)}"

    def date_between(self, start: date, end: date) -> date:
        span = max((end - start).days, 0)
        return start + timedelta(days=int(self.np.integers(0, span + 1)))

    def report_time(self, loss: date, mean_lag_days: float) -> datetime:
        lag = timedelta(days=float(self.np.exponential(mean_lag_days)))
        hour = int(self.np.integers(7, 22))
        minute = int(self.np.integers(0, 60))
        return datetime.combine(loss, time(hour, minute), tzinfo=UTC) + lag
