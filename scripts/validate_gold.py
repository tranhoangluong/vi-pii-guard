#!/usr/bin/env python3
"""Validate gold-set JSONL files without printing text or span values."""

from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path

from vi_pii_guard.domain import EntityType
from vi_pii_guard.gold import check_lines, check_splits
from vi_pii_guard.synth.generator import Example


def _span_counts(examples: list[Example]) -> str:
    counts: Counter[str] = Counter()
    known_labels = {entity.value for entity in EntityType}
    for example in examples:
        for span in example.spans:
            counts[span.label if span.label in known_labels else "UNKNOWN"] += 1
    labels = [entity.value for entity in EntityType]
    if counts["UNKNOWN"]:
        labels.append("UNKNOWN")
    return ", ".join(f"{label}={counts[label]}" for label in labels)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="+", type=Path, help="gold-set JSONL files")
    args = parser.parse_args()

    failed = False
    splits: dict[str, list[Example]] = {}
    for path in args.paths:
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError:
            print(f"{path}: error: unable to read file")
            failed = True
            splits[str(path)] = []
            continue

        examples, issues = check_lines(lines)
        for issue in issues:
            print(f"{path}:{issue.line}: {issue.example_id}: {issue.severity}: {issue.message}")
            failed |= issue.severity == "error"

        pii_free = sum(not example.spans for example in examples)
        print(
            f"{path}: examples={len(examples)}, PII-free={pii_free}, "
            f"spans per label: {_span_counts(examples)}"
        )
        splits[str(path)] = examples

    for message in check_splits(splits):
        print(f"cross-split: error: {message}")
        failed = True

    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
