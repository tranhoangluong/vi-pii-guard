#!/usr/bin/env python3
"""Pre-label writer worksheets using only synthetic scenario-card values."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from typing import Any

from vi_pii_guard.annotation import Block, render_blocks, to_markup
from vi_pii_guard.domain import EntityType
from vi_pii_guard.prelabel import parse_worksheet, prelabel
from vi_pii_guard.synth.scenarios import ScenarioCard


def _read_cards(path: Path) -> list[ScenarioCard] | None:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        print(f"{path}: unable to read scenario cards")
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
            print(f"{path}:{line_number}: invalid scenario card")
            return None
        if card.card_id in seen_ids:
            print(f"{path}:{line_number}: duplicate scenario card id")
            return None
        seen_ids.add(card.card_id)
        cards.append(card)
    return cards


def _counts(blocks: list[Block]) -> str:
    spans: Counter[str] = Counter()
    notes: Counter[str] = Counter()
    for block in blocks:
        _, block_spans = _markup_spans(block.markup)
        spans.update(span.label for span in block_spans)
        notes.update(note.partition(":")[0] for note in block.notes)
    labels = ", ".join(f"{entity.value}={spans[entity.value]}" for entity in EntityType)
    note_kinds = ", ".join(f"{kind}={notes[kind]}" for kind in ("missing", "check"))
    return f"blocks={len(blocks)}; spans per label: {labels}; notes per kind: {note_kinds}"


def _markup_spans(markup: str):
    from vi_pii_guard.annotation import from_markup

    return from_markup(markup)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cards", type=Path, default=Path("data/scenarios/cards.jsonl"))
    parser.add_argument("worksheets", nargs="+", type=Path)
    parser.add_argument("--out", type=Path, default=Path("data/annotation"))
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    cards = _read_cards(args.cards)
    if cards is None:
        return 1

    outputs: dict[Path, list[Block]] = {}
    all_blocks: list[Block] = []
    failed = False
    for worksheet_path in args.worksheets:
        writer = worksheet_path.stem
        try:
            worksheet = worksheet_path.read_text(encoding="utf-8")
        except OSError:
            print(f"{worksheet_path}: unable to read worksheet")
            failed = True
            continue

        texts = parse_worksheet(worksheet)
        writer_cards = [card for card in cards if card.writer == writer]
        if not writer_cards:
            print(f"{worksheet_path}: no cards assigned to worksheet writer")
            failed = True
            continue

        known_ids = {card.card_id for card in writer_cards}
        for card_id in texts.keys() - known_ids:
            print(f"{worksheet_path}:{card_id}: card is not assigned to this writer")
            failed = True
        blocks: list[Block] = []
        for card in writer_cards:
            text = texts.get(card.card_id)
            if text is None:
                continue
            spans, notes = prelabel(text, card)
            blocks.append(
                Block(
                    card_id=card.card_id,
                    domain=card.domain,
                    style=card.style,
                    writer=card.writer,
                    notes=notes,
                    markup=to_markup(text, spans),
                )
            )

        output_path = args.out / f"{writer}.txt"
        if output_path in outputs:
            print(f"{worksheet_path}: duplicate worksheet writer")
            failed = True
            continue
        if output_path.exists() and not args.force:
            print(f"{output_path}: refusing to overwrite existing annotation file")
            failed = True
        outputs[output_path] = blocks
        all_blocks.extend(blocks)

    if failed:
        return 1

    args.out.mkdir(parents=True, exist_ok=True)
    for path, blocks in outputs.items():
        path.write_text(render_blocks(blocks), encoding="utf-8")
    print(_counts(all_blocks))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
