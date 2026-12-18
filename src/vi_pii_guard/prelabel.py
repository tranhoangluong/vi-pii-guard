"""Pre-label writer text using only the values on its scenario card."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass

from vi_pii_guard.domain import EntityType
from vi_pii_guard.normalize import fold, normalize
from vi_pii_guard.synth.generator import GoldSpan
from vi_pii_guard.synth.scenarios import ScenarioCard

_CARD_HEADER = re.compile(r"^## (c\d{4})$")
_NUMERIC_DATE = re.compile(r"(?<!\d)(\d{1,2})[./-](\d{1,2})[./-](\d{4})(?!\d)")
_VERBAL_DATE = re.compile(r"(?<!\w)ngay\s+0?(\d{1,2})\s+thang\s+0?(\d{1,2})\s+nam\s+(\d{4})(?!\w)")
_UNLABELED_DIGITS = re.compile(r"(?<!\d)\d(?:[ ./-]?\d){5,}(?!\d)")
_UNLABELED_EMAIL = re.compile(
    r"(?<![\w.+-])[\w.!#$%&'*+/=?^`{|}~-]+@[\w.-]+\.[A-Za-z]{2,}(?![\w.-])",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class _Candidate:
    start: int
    end: int
    label: str
    note: str | None = None


def parse_worksheet(content: str) -> dict[str, str]:
    """Return non-empty writer text keyed by scenario card id."""
    cards: dict[str, str] = {}
    current_card: str | None = None
    in_writer_text = False
    text_lines: list[str] = []

    def finish_card() -> None:
        if current_card is None or not in_writer_text:
            return
        text = normalize("\n".join(text_lines).strip())
        if text:
            cards[current_card] = text

    for line in content.splitlines():
        header = _CARD_HEADER.fullmatch(line)
        if header is not None:
            finish_card()
            current_card = header.group(1)
            in_writer_text = False
            text_lines = []
            continue
        if current_card is None:
            continue
        if not in_writer_text:
            if line == "Câu của bạn:":
                in_writer_text = True
            continue
        text_lines.append(line)

    finish_card()
    return cards


def prelabel(text: str, card: ScenarioCard) -> tuple[tuple[GoldSpan, ...], tuple[str, ...]]:
    """Find card values in text, returning spans and content-free review notes."""
    normalized = normalize(text)
    folded = fold(normalized)
    candidates: list[_Candidate] = []
    notes: list[str] = []

    for entity_name, value in card.values:
        entity_type = EntityType(entity_name)
        matches = _matches_for(entity_type, value, normalized, folded, card.style)
        if not matches:
            notes.append(f"missing: {entity_name}")
        candidates.extend(matches)

    kept = _resolve_overlaps(candidates)
    notes.extend(candidate.note for candidate in kept if candidate.note is not None)
    selected = [GoldSpan(item.start, item.end, item.label) for item in kept]

    if _has_uncovered_match(_UNLABELED_DIGITS, normalized, selected):
        notes.append("check: unlabeled digits")
    if _has_uncovered_match(_UNLABELED_EMAIL, normalized, selected):
        notes.append("check: unlabeled email")

    return tuple(selected), tuple(dict.fromkeys(notes))


def _matches_for(
    entity_type: EntityType,
    value: str,
    text: str,
    folded_text: str,
    style: str,
) -> list[_Candidate]:
    if entity_type in {
        EntityType.PHONE,
        EntityType.NATIONAL_ID,
        EntityType.BANK_ACCOUNT,
        EntityType.CARD_NUMBER,
        EntityType.TAX_CODE,
    }:
        return _numeric_matches(entity_type, value, folded_text)
    if entity_type in {EntityType.PASSPORT, EntityType.LICENSE_PLATE}:
        return _alphanumeric_matches(entity_type, value, folded_text)
    if entity_type is EntityType.EMAIL:
        return _email_matches(value, folded_text)
    if entity_type is EntityType.DATE_OF_BIRTH:
        return _date_matches(value, folded_text)
    if entity_type is EntityType.PERSON:
        return _person_matches(value, text, folded_text, style)
    if entity_type is EntityType.ADDRESS:
        span = _address_match(value, folded_text)
        return (
            []
            if span is None
            else [_Candidate(*span, entity_type.value, "check: ADDRESS boundaries")]
        )
    return []


def _digit_pattern(digits: str) -> str:
    return r"[ .-]*".join(re.escape(digit) for digit in digits)


def _find_numeric(text: str, digits: str) -> list[tuple[int, int]]:
    if not digits:
        return []
    pattern = re.compile(rf"(?<!\d){_digit_pattern(digits)}(?!\d)")
    return [(match.start(), match.end()) for match in pattern.finditer(text)]


def _numeric_matches(entity_type: EntityType, value: str, text: str) -> list[_Candidate]:
    digits = "".join(
        character for character in value if character.isascii() and character.isdigit()
    )
    matches = _find_numeric(text, digits)
    if entity_type is EntityType.PHONE and digits.startswith("0") and len(digits) > 1:
        international = re.compile(rf"(?<!\d)\+?84 ?{_digit_pattern(digits[1:])}(?!\d)")
        matches.extend((match.start(), match.end()) for match in international.finditer(text))
    if entity_type is EntityType.TAX_CODE and not matches and len(digits) > 10:
        matches = _find_numeric(text, digits[:10])
    return [_Candidate(start, end, entity_type.value) for start, end in sorted(set(matches))]


def _alphanumeric_matches(entity_type: EntityType, value: str, text: str) -> list[_Candidate]:
    token = "".join(character for character in value if character.isascii() and character.isalnum())
    if not token:
        return []
    pattern = re.compile(
        rf"(?<!\w){_digit_pattern(token)}(?!\w)",
        re.IGNORECASE,
    )
    return [
        _Candidate(match.start(), match.end(), entity_type.value)
        for match in pattern.finditer(text)
    ]


def _email_matches(value: str, text: str) -> list[_Candidate]:
    folded_value = fold(value)
    pattern = re.compile(re.escape(folded_value), re.IGNORECASE)
    matches: list[_Candidate] = []
    email_characters = "._%+-!#$&'*+/=?^`{|}~"
    for match in pattern.finditer(text):
        before = text[match.start() - 1] if match.start() else ""
        after = text[match.end()] if match.end() < len(text) else ""
        if before and (before.isalnum() or before in email_characters):
            continue
        if after and (after.isalnum() or after in "_-"):
            continue
        if after == "." and match.end() + 1 < len(text) and text[match.end() + 1].isalnum():
            continue
        matches.append(_Candidate(match.start(), match.end(), EntityType.EMAIL.value))
    return matches


def _date_parts(value: str) -> tuple[int, int, int] | None:
    folded_value = fold(value)
    for pattern in (_NUMERIC_DATE, _VERBAL_DATE):
        match = pattern.search(folded_value)
        if match is not None:
            return tuple(int(part) for part in match.groups())  # type: ignore[return-value]
    return None


def _date_matches(value: str, text: str) -> list[_Candidate]:
    expected = _date_parts(value)
    if expected is None:
        return []
    candidates: list[_Candidate] = []
    for pattern in (_NUMERIC_DATE, _VERBAL_DATE):
        for match in pattern.finditer(text):
            actual = tuple(int(part) for part in match.groups())
            if actual == expected:
                candidates.append(
                    _Candidate(match.start(), match.end(), EntityType.DATE_OF_BIRTH.value)
                )
    return candidates


def _person_matches(value: str, text: str, folded_text: str, style: str) -> list[_Candidate]:
    tokens = value.split()
    if not tokens:
        return []

    variants: dict[str, bool] = {" ".join(tokens): len(tokens) == 1}
    if len(tokens) > 1:
        variants[" ".join(tokens[1:])] = len(tokens) == 2
        variants[tokens[-1]] = True

    matches: list[_Candidate] = []
    ordered_variants = sorted(variants, key=lambda item: (-len(item), item))
    for variant in ordered_variants:
        single_token = variants[variant]
        folded_tokens = [fold(token) for token in variant.split()]
        body = r"\s+".join(re.escape(token) for token in folded_tokens)
        pattern = re.compile(rf"(?<!\w){body}(?!\w)")
        for match in pattern.finditer(folded_text):
            if single_token and style != "chat_no_diacritics" and not text[match.start()].isupper():
                continue
            note = "check: PERSON single token" if single_token else None
            matches.append(_Candidate(match.start(), match.end(), EntityType.PERSON.value, note))
    return matches


def _strip_admin_prefix(part: str) -> tuple[str, str]:
    folded_part = fold(part).strip()
    prefixes = (
        ("ward", re.compile(r"^(?:phuong|xa)\s+")),
        ("district", re.compile(r"^(?:quan|huyen)\s+")),
        ("province", re.compile(r"^(?:tp\.?|thanh pho|tinh)\s*")),
    )
    for kind, pattern in prefixes:
        match = pattern.match(folded_part)
        if match is not None:
            return kind, folded_part[match.end() :].strip()
    return "province", folded_part


def _address_groups(value: str) -> list[tuple[bool, tuple[str, ...]]]:
    parts = value.split(", ")
    if not parts:
        return []

    groups: list[tuple[bool, tuple[str, ...]]] = []
    street = fold(parts[0]).strip()
    house = re.match(r"^(?:so\s+)?([\w/]+)\s+(.+)$", street)
    if house is None or not any(character.isdigit() for character in house.group(1)):
        groups.append((False, ()))
    else:
        house_number = house.group(1)
        street_name = re.sub(r"^(?:so|duong|d\.)\s*", "", house.group(2), count=1)
        street_pattern = (
            rf"(?<!\w)(?:so\s+)?{re.escape(house_number)}\s+"
            rf"(?:(?:so|duong|d\.)\s*)?{re.escape(street_name)}(?!\w)"
        )
        groups.append((True, (street_pattern,)))

    for part in parts[1:]:
        kind, core = _strip_admin_prefix(part)
        if not core:
            groups.append((kind == "ward", ()))
            continue
        aliases = [core]
        if core in {"ho chi minh", "hcm", "sai gon"}:
            aliases.extend(("tp.hcm", "hcm", "sai gon"))
        elif core == "ha noi":
            aliases.append("hn")
        start_anchor = kind == "ward"
        groups.append((start_anchor, tuple(aliases)))
    return groups


def _anchor_matches(group: tuple[bool, tuple[str, ...]], text: str) -> list[tuple[int, int]]:
    matches: set[tuple[int, int]] = set()
    for anchor in group[1]:
        pattern = (
            re.compile(anchor)
            if anchor.startswith("(?<!")
            else re.compile(rf"(?<!\w){re.escape(anchor)}(?!\w)")
        )
        matches.update((match.start(), match.end()) for match in pattern.finditer(text))
    return sorted(matches)


def _extend_address_start(text: str, start: int) -> int:
    prefixes = re.compile(r"(?<!\w)(?:so|duong|phuong|p\.?|xa|quan|q\.?)\s+$")
    house_number = re.compile(r"(?<!\w)\d+(?:/\d+)*(?:[a-z])?\s+$")
    while start > 0:
        prefix = prefixes.search(text[:start])
        if prefix is not None:
            start = prefix.start()
            continue
        number = house_number.search(text[:start])
        if number is not None:
            start = number.start()
            continue
        break
    return start


def _address_match(value: str, text: str) -> tuple[int, int] | None:
    groups = _address_groups(value)
    matches_by_group = [_anchor_matches(group, text) for group in groups]
    starts = sorted(
        (start, index, end)
        for index, group in enumerate(groups)
        if group[0]
        for start, end in matches_by_group[index]
    )
    if not starts:
        return None

    for first_start, start_index, first_end in starts:
        chain = [(first_start, first_end)]
        current_end = first_end
        for index in range(start_index + 1, len(groups)):
            next_match = next(
                (
                    (candidate_start, candidate_end)
                    for candidate_start, candidate_end in matches_by_group[index]
                    if candidate_start >= current_end and candidate_start - current_end <= 25
                ),
                None,
            )
            if next_match is not None:
                chain.append(next_match)
                current_end = next_match[1]

        start = _extend_address_start(text, chain[0][0])
        end = chain[-1][1]
        while end > start and (
            text[end - 1].isspace() or unicodedata.category(text[end - 1]).startswith("P")
        ):
            end -= 1
        if end > start:
            return start, end
    return None


def _resolve_overlaps(candidates: Sequence[_Candidate]) -> list[_Candidate]:
    prioritized = sorted(candidates, key=lambda item: (-(item.end - item.start), item.start))
    selected: list[_Candidate] = []
    for candidate in prioritized:
        if all(candidate.end <= item.start or item.end <= candidate.start for item in selected):
            selected.append(candidate)
    return sorted(selected, key=lambda item: (item.start, item.end))


def _has_uncovered_match(pattern: re.Pattern[str], text: str, spans: Sequence[GoldSpan]) -> bool:
    for match in pattern.finditer(text):
        if not any(span.start <= match.start() and span.end >= match.end() for span in spans):
            return True
    return False
