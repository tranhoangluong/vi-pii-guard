#!/usr/bin/env python3
"""Import reviewed annotation blocks into reproducible gold-set splits."""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

from vi_pii_guard.annotation import assign_split, from_markup, parse_blocks
from vi_pii_guard.domain import EntityType
from vi_pii_guard.gold import check_example, check_splits
from vi_pii_guard.synth.generator import Example
from vi_pii_guard.synth.scenarios import ScenarioCard


def _read_cards(path: Path) -> list[ScenarioCard] | None:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        print(f"{path}:<unknown>: unable to read scenario cards")
        return None

    cards: list[ScenarioCard] = []
    seen_ids: set[str] = set()
    for line_number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            payload: Any = json.loads(line)
            values = tuple((str(item[0]), str(item[1])) for item in payload["values"])
            card = ScenarioCard(
                card_id=str(payload["card_id"]),
                writer=str(payload["writer"]),
                domain=str(payload["domain"]),
                style=str(payload["style"]),
                values=values,
            )
        except (json.JSONDecodeError, KeyError, TypeError, ValueError, IndexError):
            print(f"{path}:line {line_number}: invalid scenario card")
            return None
        if card.card_id in seen_ids:
            print(f"{path}:{card.card_id}: duplicate scenario card id")
            return None
        seen_ids.add(card.card_id)
        cards.append(card)
    return cards


def _summary(splits: dict[str, list[Example]], dropped: int, unreviewed: int, warnings: int) -> str:
    examples = {name: len(items) for name, items in splits.items()}
    pii_free = {name: sum(not example.spans for example in items) for name, items in splits.items()}
    span_counts: Counter[str] = Counter(
        span.label for items in splits.values() for example in items for span in example.spans
    )
    labels = ", ".join(f"{entity.value}={span_counts[entity.value]}" for entity in EntityType)
    return (
        f"examples: dev={examples['dev']} test={examples['test']}; "
        f"PII-free: dev={pii_free['dev']} test={pii_free['test']}; "
        f"spans per label: {labels}; dropped={dropped}; "
        f"unreviewed={unreviewed}; boundary warnings={warnings}"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cards", type=Path, default=Path("data/scenarios/cards.jsonl"))
    parser.add_argument("annotations", nargs="+", type=Path)
    parser.add_argument("--out", type=Path, default=Path("data/gold"))
    parser.add_argument("--dev-ratio", type=float, default=0.3)
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--allow-unreviewed", action="store_true")
    args = parser.parse_args()

    cards = _read_cards(args.cards)
    if cards is None:
        return 1
    cards_by_id = {card.card_id: card for card in cards}
    cards_by_writer: dict[str, list[str]] = {}
    for card in cards:
        cards_by_writer.setdefault(card.writer, []).append(card.card_id)
    try:
        assignments = assign_split(
            cards_by_writer,
            dev_ratio=args.dev_ratio,
            seed=args.seed,
        )
    except ValueError:
        print("<arguments>:<unknown>: invalid split configuration")
        return 1

    split_examples: dict[str, list[Example]] = {"dev": [], "test": []}
    source_by_card: dict[str, tuple[Path, str]] = {}
    seen_cards: set[str] = set()
    errors = 0
    dropped = 0
    unreviewed = 0
    warnings = 0

    for annotation_path in args.annotations:
        try:
            content = annotation_path.read_text(encoding="utf-8")
        except OSError:
            print(f"{annotation_path}:<unknown>: unable to read annotation file")
            errors += 1
            continue
        try:
            blocks = parse_blocks(content)
        except ValueError as exc:
            print(f"{annotation_path}:<unknown>: {exc}")
            errors += 1
            continue

        for block in blocks:
            card_id = block.card_id
            if card_id in seen_cards:
                print(f"{annotation_path}:{card_id}: duplicate annotation block")
                errors += 1
                continue
            seen_cards.add(card_id)

            card = cards_by_id.get(card_id)
            if card is None:
                print(f"{annotation_path}:{card_id}: card id is not in scenario cards")
                errors += 1
                continue
            source_by_card[card_id] = (annotation_path, card_id)
            if (block.domain, block.style, block.writer) != (card.domain, card.style, card.writer):
                print(f"{annotation_path}:{card_id}: header metadata disagrees with scenario card")
                errors += 1
                continue
            if "drop" in block.notes:
                dropped += 1
                continue

            has_unreviewed_note = any(
                note.startswith(("missing:", "check:")) for note in block.notes
            )
            if has_unreviewed_note:
                unreviewed += 1
                if not args.allow_unreviewed:
                    print(f"{annotation_path}:{card_id}: unreviewed notes remain")
                    errors += 1

            try:
                text, spans = from_markup(block.markup)
            except ValueError as exc:
                print(f"{annotation_path}:{card_id}: {exc}")
                errors += 1
                continue

            example = Example(
                id=f"g-{card_id}",
                text=text,
                spans=spans,
                meta={
                    "domain": card.domain,
                    "writer": card.writer,
                    "style": card.style,
                    "card_id": card.card_id,
                },
            )
            for severity, message in check_example(example):
                if severity == "error":
                    print(f"{annotation_path}:{card_id}: {message}")
                    errors += 1
                else:
                    warnings += 1
            split_examples[assignments[card_id]].append(example)

    for message in check_splits(split_examples):
        identifiers = re.findall(r"g-(c\d{4})", message)
        card_id = identifiers[0] if identifiers else "<unknown>"
        path = source_by_card.get(card_id, (args.cards, card_id))[0]
        print(f"{path}:{card_id}: {message}")
        errors += 1

    if errors:
        return 1

    print(_summary(split_examples, dropped, unreviewed, warnings))
    if args.allow_unreviewed:
        return 0

    for examples in split_examples.values():
        examples.sort(key=lambda example: example.id)
    args.out.mkdir(parents=True, exist_ok=True)
    for split_name, examples in split_examples.items():
        content = "".join(example.to_json() + "\n" for example in examples)
        (args.out / f"{split_name}.jsonl").write_text(content, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
