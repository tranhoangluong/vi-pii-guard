"""Validation helpers for the hand-labeled gold set."""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from itertools import pairwise
from typing import Literal

from vi_pii_guard.domain import EntityType
from vi_pii_guard.normalize import normalize
from vi_pii_guard.synth.generator import Example

Severity = Literal["error", "warning"]


@dataclass(frozen=True, slots=True)
class Issue:
    line: int
    example_id: str
    severity: Severity
    message: str


REQUIRED_META: tuple[str, ...] = ("domain", "writer", "style", "card_id")
_WRITER_ID = re.compile(r"^w\d{2}$")
_ENTITY_LABELS = frozenset(entity.value for entity in EntityType)


def check_example(example: Example) -> list[tuple[Severity, str]]:
    """Return validation issues without including example or span values."""
    issues: list[tuple[Severity, str]] = []

    if not example.text:
        issues.append(("error", "text is empty"))
    elif normalize(example.text) != example.text:
        issues.append(("error", "text is not NFC-normalized"))

    valid_spans = []
    previous_start: int | None = None
    unsorted = False
    for index, span in enumerate(example.spans, start=1):
        if previous_start is not None and span.start < previous_start:
            unsorted = True
        previous_start = span.start

        if not 0 <= span.start < span.end <= len(example.text):
            issues.append(("error", f"span {index} has invalid offsets"))
            continue

        valid_spans.append(span)
        value = example.text[span.start : span.end]
        if span.label not in _ENTITY_LABELS:
            issues.append(("error", f"span {index} has an unknown label"))
        if value != value.strip():
            issues.append(("error", f"span {index} has leading or trailing whitespace"))

        before = example.text[span.start - 1] if span.start > 0 else ""
        after = example.text[span.end] if span.end < len(example.text) else ""
        if before.isalnum() or after.isalnum():
            issues.append(("warning", f"span {index} boundary is inside a word"))

    if unsorted:
        issues.append(("error", "spans are not sorted by start offset"))

    ordered_spans = sorted(valid_spans, key=lambda span: (span.start, span.end))
    if any(left.end > right.start for left, right in pairwise(ordered_spans)):
        issues.append(("error", "spans overlap"))

    for key in REQUIRED_META:
        if not example.meta.get(key, "").strip():
            issues.append(("error", f"required metadata key is missing or empty: {key}"))

    writer = example.meta.get("writer", "")
    if writer and _WRITER_ID.fullmatch(writer) is None:
        issues.append(("error", "writer id must match w followed by two digits"))

    return issues


def check_lines(lines: Iterable[str]) -> tuple[list[Example], list[Issue]]:
    """Parse and validate JSONL lines, skipping blank lines."""
    examples: list[Example] = []
    issues: list[Issue] = []
    seen_ids: set[str] = set()

    for line_number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            example = Example.from_json(line)
        except (json.JSONDecodeError, KeyError, TypeError, ValueError, AttributeError):
            issues.append(Issue(line_number, "", "error", "line is not a valid example"))
            continue

        examples.append(example)
        issues.extend(
            Issue(line_number, example.id, severity, message)
            for severity, message in check_example(example)
        )
        if example.id in seen_ids:
            issues.append(Issue(line_number, example.id, "error", "duplicate id in file"))
        seen_ids.add(example.id)

    return examples, issues


def check_splits(splits: Mapping[str, Sequence[Example]]) -> list[str]:
    """Find ids and identical texts that occur in multiple splits."""
    ids_by_split: dict[str, set[str]] = {}
    texts_by_split: dict[str, dict[str, set[str]]] = {}

    for split_name, examples in splits.items():
        ids_by_split[split_name] = set()
        texts_by_split[split_name] = {}
        for example in examples:
            ids_by_split[split_name].add(example.id)
            texts_by_split[split_name].setdefault(example.text, set()).add(example.id)

    split_names = sorted(splits)
    id_splits: dict[str, list[str]] = {}
    for split_name in split_names:
        for example_id in ids_by_split[split_name]:
            id_splits.setdefault(example_id, []).append(split_name)

    errors = [
        f"id {example_id} appears in splits {', '.join(names)}"
        for example_id, names in sorted(id_splits.items())
        if len(names) > 1
    ]

    text_splits: dict[str, dict[str, set[str]]] = {}
    for split_name in split_names:
        for text, example_ids in texts_by_split[split_name].items():
            by_split = text_splits.setdefault(text, {})
            by_split.setdefault(split_name, set()).update(example_ids)

    for by_split in text_splits.values():
        if len(by_split) <= 1:
            continue
        locations = [
            f"{split_name} ({', '.join(sorted(example_ids))})"
            for split_name, example_ids in sorted(by_split.items())
        ]
        errors.append(f"identical text appears in splits {', '.join(locations)}")

    return errors
