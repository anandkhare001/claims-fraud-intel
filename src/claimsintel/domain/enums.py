"""Enumerations shared across the whole system."""

from enum import StrEnum


class LineOfBusiness(StrEnum):
    AUTO = "auto"
    HEALTH = "health"
    PROPERTY = "property"


class PolicyStatus(StrEnum):
    ACTIVE = "active"
    LAPSED = "lapsed"
    CANCELLED = "cancelled"


class ProviderType(StrEnum):
    REPAIR_SHOP = "repair_shop"
    TOWING = "towing"
    CLINIC = "clinic"
    PHARMACY = "pharmacy"
    ATTORNEY = "attorney"
    CONTRACTOR = "contractor"


class LossType(StrEnum):
    COLLISION = "collision"
    THEFT = "theft"
    BODILY_INJURY = "bodily_injury"
    MEDICAL_VISIT = "medical_visit"
    WATER_DAMAGE = "water_damage"
    FIRE = "fire"
    STORM = "storm"


class DocumentType(StrEnum):
    CLAIM_FORM = "claim_form"
    INVOICE = "invoice"
    POLICE_REPORT = "police_report"
    MEDICAL_REPORT = "medical_report"
    PHOTO = "photo"


class ClaimStatus(StrEnum):
    RECEIVED = "received"
    EXTRACTED = "extracted"
    SCORED = "scored"
    DECIDED = "decided"
    CLOSED = "closed"


class DecisionOutcome(StrEnum):
    """Outcome of adjudication.

    ``DENY`` exists only for human reviewers. The automated pipeline may approve
    straight-through, ask for more information, or route to a human; it can never
    deny on its own, because wrongful denials do real harm.
    """

    APPROVE = "approve"
    PEND_INFO = "pend_info"
    ROUTE_TO_REVIEW = "route_to_review"
    DENY = "deny"


class DecidedBy(StrEnum):
    SYSTEM = "system"
    HUMAN = "human"


AUTOMATED_OUTCOMES: frozenset[DecisionOutcome] = frozenset(
    {DecisionOutcome.APPROVE, DecisionOutcome.PEND_INFO, DecisionOutcome.ROUTE_TO_REVIEW}
)
