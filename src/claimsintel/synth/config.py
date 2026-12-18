"""Generator configuration. Every knob that shapes the synthetic world lives here so a
dataset is fully reproducible from (config, seed)."""

from datetime import date

from pydantic import BaseModel, Field


class FraudConfig(BaseModel):
    staged_collision_rings: int = Field(6, ge=0)
    ring_size_min: int = Field(4, ge=2)
    ring_size_max: int = Field(9, ge=2)
    billing_mills: int = Field(3, ge=0)
    billing_mill_victims: int = Field(25, ge=1)
    identity_reuse_groups: int = Field(8, ge=0)
    opportunistic_rate: float = Field(0.008, ge=0, le=1)
    """Share of legitimate claims that the claimant inflates or fabricates."""


class HardNegativeConfig(BaseModel):
    catastrophes: int = Field(2, ge=0)
    catastrophe_claim_rate: float = Field(0.35, ge=0, le=1)
    """Share of property policies in the hit city that file a claim."""
    large_loss_rate: float = Field(0.01, ge=0, le=1)


class GeneratorConfig(BaseModel):
    seed: int = 7
    start: date = date(2025, 1, 1)
    end: date = date(2026, 6, 30)
    n_cities: int = Field(20, ge=2)
    n_households: int = Field(8000, ge=10)
    providers_per_city: int = Field(12, ge=4)
    annual_claim_rate: dict[str, float] = Field(
        default_factory=lambda: {"auto": 0.10, "health": 1.2, "property": 0.06}
    )
    """Mean legitimate claims per policy per year, by line of business."""
    fraud_reveal_rate: float = Field(0.15, ge=0, le=1)
    """Share of fraud labels revealed for training (confirmed by investigation), biased
    toward older claims because confirmation takes months."""
    legit_reveal_rate: float = Field(0.03, ge=0, le=1)
    """Share of legitimate labels revealed (investigated and cleared)."""
    fraud: FraudConfig = FraudConfig()
    hard_negatives: HardNegativeConfig = HardNegativeConfig()

    @property
    def days(self) -> int:
        return (self.end - self.start).days
