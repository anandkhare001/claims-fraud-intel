"""CLI: ``python -m claimsintel.synth --out data/v1 [--seed 7] [--households 8000] [--load]``."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from claimsintel.db.session import make_engine
from claimsintel.settings import get_settings
from claimsintel.synth.config import GeneratorConfig
from claimsintel.synth.documents import render_documents
from claimsintel.synth.generate import generate
from claimsintel.synth.io import load_database, load_documents, write_parquet


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Generate a synthetic claims world.")
    parser.add_argument("--out", type=Path, default=Path(get_settings().data_dir) / "synth")
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--households", type=int, default=None)
    parser.add_argument("--config", type=Path, help="JSON file with GeneratorConfig fields")
    parser.add_argument(
        "--documents",
        type=int,
        default=0,
        metavar="N",
        help="render documents for about N claims (all fraud and hard negatives included)",
    )
    parser.add_argument("--scan-rate", type=float, default=0.4)
    parser.add_argument("--load", action="store_true", help="also load into the database")
    args = parser.parse_args(argv)

    raw = json.loads(args.config.read_text()) if args.config else {}
    raw["seed"] = args.seed
    if args.households:
        raw["n_households"] = args.households
    result = generate(GeneratorConfig.model_validate(raw))

    write_parquet(result, args.out)
    docs = []
    if args.documents:
        docs = render_documents(
            result.world, args.out, n_claims=args.documents, scan_rate=args.scan_rate
        )
    if args.load:
        engine = make_engine(get_settings().database_url)
        load_database(result, engine)
        load_documents(docs, engine)
    s = result.stats
    print(
        f"{s['claims']} claims ({s['fraud_claims']} fraud, {s['fraud_rate']:.1%}), "
        f"{len(s['rings'])} rings, {s['revealed_fraud']} fraud labels revealed, "
        f"{len(docs)} documents -> {args.out}"
    )


if __name__ == "__main__":
    main()
