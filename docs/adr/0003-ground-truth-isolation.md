# ADR 0003: Keep ground truth isolated and mostly hidden

**Status:** accepted

## Context
Synthetic data gives perfect labels, which makes it tempting to train fully supervised models.
Real insurers confirm only a small fraction of fraud, often months later, and fraudsters change
tactics once they are caught.

## Decision
Generator labels live in a separate `truth` schema with no foreign keys from `core`. The
scoring pipeline's database role will have no grant on `truth`. Each label has a `revealed`
flag, and only revealed labels (a few percent, biased toward older and more obvious cases) may
be used for training. Evaluation uses all labels.

## Consequences
- Models must be unsupervised or semi-supervised (anomaly scores, graph structure, PU learning).
- Reported metrics reflect the realistic scarce-label setting, which makes the results credible.
- M6 adds an adaptive fraudster that changes tactics between generations, to measure drift.
