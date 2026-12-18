"""Markup and block formats for the hand-labeled gold set."""

from __future__ import annotations

import random
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from vi_pii_guard.domain import EntityType
from vi_pii_guard.normalize import normalize
from vi_pii_guard.synth.generator import GoldSpan

_LABELS = frozenset(entity.value for entity in EntityType)


def to_markup(text: str, spans: Sequence[GoldSpan]) -> str:
    """Insert inline labels for ordered, non-overlapping spans."""
    if "[[" in text or "]]" in text:
        raise ValueError("plain text contains reserved markup delimiters")

    pieces: list[str] = []
    cursor = 0
    for span in spans:
        if not 0 <= span.start < span.end <= len(text) or span.start < cursor:
            raise ValueError("spans must be valid, sorted, and non-overlapping")
        if span.label not in _LABELS:
            raise ValueError("unknown entity label")
        surface = text[span.start : span.end]
        if not surface:
            raise ValueError("span surface is empty")
        if surface != surface.strip():
            raise ValueError("span surface has leading or trailing whitespace")
        pieces.extend((text[cursor : span.start], f"[[{surface}|{span.label}]]"))
        cursor = span.end
    pieces.append(text[cursor:])
    return "".join(pieces)


def from_markup(markup: str) -> tuple[str, tuple[GoldSpan, ...]]:
    """Parse inline labels and return offsets into NFC-normalized plain text."""
    normalized = normalize(markup)
    pieces: list[str] = []
    spans: list[GoldSpan] = []
    cursor = 0
    plain_length = 0

    while True:
        opening = normalized.find("[[", cursor)
        closing = normalized.find("]]", cursor)
        if closing >= 0 and (opening < 0 or closing < opening):
            raise ValueError("unmatched closing markup delimiter")
        if opening < 0:
            pieces.append(normalized[cursor:])
            break

        prefix = normalized[cursor:opening]
        pieces.append(prefix)
        plain_length += len(prefix)

        end = normalized.find("]]", opening + 2)
        nested = normalized.find("[[", opening + 2)
        if nested >= 0 and (end < 0 or nested < end):
            raise ValueError("nested markup span")
        if end < 0:
            raise ValueError("unclosed markup span")

        body = normalized[opening + 2 : end]
        if "|" not in body:
            raise ValueError("markup span is missing its label separator")
        surface, label = body.rsplit("|", 1)
        if not surface:
            raise ValueError("span surface is empty")
        if surface != surface.strip():
            raise ValueError("span surface has leading or trailing whitespace")
        if label not in _LABELS:
            raise ValueError("unknown entity label")

        start = plain_length
        pieces.append(surface)
        plain_length += len(surface)
        spans.append(GoldSpan(start, plain_length, label))
        cursor = end + 2

    return "".join(pieces), tuple(spans)


@dataclass(frozen=True)
class Block:
    card_id: str
    domain: str
    style: str
    writer: str
    notes: tuple[str, ...]
    markup: str


def render_blocks(blocks: Sequence[Block]) -> str:
    """Render annotation blocks using the editable text format."""
    rendered: list[str] = []
    for block in blocks:
        lines = [f"### {block.card_id} | {block.domain} | {block.style} | {block.writer}"]
        lines.extend(f"# {note}" for note in block.notes)
        if block.markup:
            lines.extend(block.markup.splitlines())
        rendered.append("\n".join(lines))
    return "\n\n".join(rendered) + ("\n" if rendered else "")


def parse_blocks(content: str) -> list[Block]:
    """Parse annotation blocks, reporting malformed structure by line number."""
    blocks: list[Block] = []
    seen_card_ids: set[str] = set()
    current_header: tuple[str, str, str, str] | None = None
    notes: list[str] = []
    markup_lines: list[str] = []

    def finish_block() -> None:
        if current_header is None:
            return
        trimmed = list(markup_lines)
        while trimmed and not trimmed[0].strip():
            trimmed.pop(0)
        while trimmed and not trimmed[-1].strip():
            trimmed.pop()
        blocks.append(Block(*current_header, tuple(notes), "\n".join(trimmed)))

    for line_number, line in enumerate(content.splitlines(), start=1):
        if line.startswith("### "):
            finish_block()
            fields = [field.strip() for field in line[4:].split("|")]
            if len(fields) != 4 or any(not field for field in fields):
                raise ValueError(f"line {line_number}: malformed block header")
            card_id, domain, style, writer = fields
            if card_id in seen_card_ids:
                raise ValueError(f"line {line_number}: duplicate card id")
            seen_card_ids.add(card_id)
            current_header = (card_id, domain, style, writer)
            notes = []
            markup_lines = []
            continue

        if current_header is None:
            if line.strip():
                raise ValueError(f"line {line_number}: content before first block header")
            continue
        if line.startswith("# "):
            notes.append(line[2:])
        elif line.startswith("#"):
            raise ValueError(f"line {line_number}: markup line starts with '#'")
        else:
            markup_lines.append(line)

    finish_block()
    return blocks


def assign_split(
    card_ids_by_writer: Mapping[str, Sequence[str]], *, dev_ratio: float, seed: int
) -> dict[str, str]:
    """Assign cards to stable per-writer dev and test splits."""
    if not 0.0 <= dev_ratio <= 1.0:
        raise ValueError("dev_ratio must be between 0 and 1")

    assigned: dict[str, str] = {}
    for writer, card_ids in card_ids_by_writer.items():
        ordered = sorted(card_ids)
        if len(ordered) != len(set(ordered)) or any(card_id in assigned for card_id in ordered):
            raise ValueError("card ids must be unique")
        shuffled = list(ordered)
        random.Random(f"{seed}:{writer}").shuffle(shuffled)  # noqa: S311
        dev_count = round(len(shuffled) * dev_ratio)
        dev_ids = set(shuffled[:dev_count])
        for card_id in ordered:
            assigned[card_id] = "dev" if card_id in dev_ids else "test"
    return assigned
