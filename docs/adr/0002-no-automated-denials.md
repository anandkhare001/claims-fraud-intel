# ADR 0002: The system never denies a claim on its own

**Status:** accepted

## Context
Fraud models produce false positives, and a wrongful denial does real harm to a legitimate
claimant. Unusual but legitimate claims (catastrophe spikes, large valid losses) look anomalous
by construction.

## Decision
Automated outcomes are limited to `approve`, `pend_info` and `route_to_review`. `deny` can only
be recorded with `decided_by=human` and a `reviewer_id`. Every non-approval must carry at least
one `ReasonCode`. These rules are validators on `Decision`, so no code path can bypass them.

## Consequences
- Fraud scores act as triage, not verdicts. The model is judged on review-queue precision and on
  how few legitimate claims it delays, not on how many it "catches".
- The fairness audit (M5) measures routing rates across groups, since routing is the action the
  model actually takes.
