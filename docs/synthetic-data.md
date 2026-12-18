# Synthetic data

Real claims data is private and fraud labels are rare, so this project generates its own
world. Everything is reproducible from a seed:

```bash
uv run python -m claimsintel.synth --out data/v1 --seed 7 --documents 1500 --load
```

## What gets generated

| Entity | Default volume | Notes |
|---|---|---|
| Cities | 20 | Zipf-sized, so a few cities and their providers are much busier |
| Households / people | 8,000 / ~19,000 | Families share addresses, often phones, sometimes bank accounts |
| Providers | ~255 | Repair shops, clinics, contractors, towing, pharmacies, attorneys |
| Policies | ~12,600 | Auto, health, property; 3% lapsed; some property storm/water exclusions |
| Claims | ~8,100 over 18 months | About 3.5% fraudulent |
| Documents | ~3 per rendered claim | Claim form, invoices, police or medical report; ~40% as noisy scans |

## Scenarios

**Legitimate**

- `legit_routine`: ordinary claims, amounts lognormal by loss type, local providers chosen with
  popularity bias (legitimate provider concentration).
- `legit_catastrophe` (hard negative): a storm hits a city and a third of its property
  policyholders claim within days through the same few contractors. Dense, correlated and
  genuine.
- `legit_large_loss` (hard negative): genuine claims 4 to 10 times the usual size.
- Claims on lapsed policies or excluded perils are legitimate claims that coverage rules
  should catch. They are not fraud.

**Fraud**

| Scenario | Signals it leaves | What should catch it |
|---|---|---|
| `ring_staged_collision` | Recruited members share a few phones, payout accounts and addresses (written differently each time); crashes happen between members; one repair shop, a new clinic and a new attorney; near-consecutive invoice numbers; identical soft-tissue diagnosis; new low-deductible policies | Entity resolution plus graph communities |
| `provider_billing_mill` | A new clinic bills real health customers just under the $5,000 review threshold, with one invoice template | Provider-level anomaly and amount distribution |
| `identity_reuse` | Different names paying out to one bank account; claims soon after policy start | Shared-attribute links |
| `opportunistic_inflation` | Claimed amount higher than the invoices behind it; no network signal | Document consistency and claim-level anomaly |

## Label scarcity

Ground truth is kept apart (`truth/` folder, `truth` schema). Only about 15% of fraud labels
are `revealed`, weighted toward older claims because investigations take months, plus about
3% of legitimate claims (investigated and cleared). Models may train only on revealed labels.
Evaluation uses everything.

## Document ground truth

`truth/document_fields.jsonl` holds, for every rendered document, the canonical value of each
field (ISO dates, plain decimals) and the invoice line items. Dates on the page use several
formats and optional fields are sometimes missing, so extraction has to normalize, not copy.
