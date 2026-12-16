#!/usr/bin/env python3
"""Generate scenario cards and private writer worksheets."""

from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path

from vi_pii_guard.domain import EntityType
from vi_pii_guard.synth.scenarios import DOMAIN_ENTITIES, STYLES, make_cards, render_markdown


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--writers", default="w01,w02,w03", help="comma-separated writer ids")
    parser.add_argument("--cards-per-writer", type=int, default=70)
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--negative-ratio", type=float, default=0.2)
    parser.add_argument("--out", type=Path, default=Path("data/scenarios"))
    args = parser.parse_args()

    writers = [writer.strip() for writer in args.writers.split(",")]
    cards = make_cards(
        writers,
        args.cards_per_writer,
        seed=args.seed,
        negative_ratio=args.negative_ratio,
    )
    args.out.mkdir(parents=True, exist_ok=True)
    cards_path = args.out / "cards.jsonl"
    cards_path.write_text("".join(card.to_json() + "\n" for card in cards), encoding="utf-8")
    for writer in writers:
        worksheet = render_markdown(writer, cards)
        (args.out / f"{writer}.md").write_text(worksheet, encoding="utf-8")

    domains = Counter(card.domain for card in cards)
    styles = Counter(card.style for card in cards)
    entities = Counter(entity_type for card in cards for entity_type, _ in card.values)
    print(f"cards: {len(cards)}")
    print("per domain: " + ", ".join(f"{name}={domains[name]}" for name in DOMAIN_ENTITIES))
    print("per style: " + ", ".join(f"{name}={styles[name]}" for name in STYLES))
    print(
        "per entity type: "
        + ", ".join(f"{entity.value}={entities[entity.value]}" for entity in EntityType)
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
