import unicodedata

import pytest

from vi_pii_guard.annotation import (
    Block,
    assign_split,
    from_markup,
    parse_blocks,
    render_blocks,
    to_markup,
)
from vi_pii_guard.synth.generator import GoldSpan


@pytest.mark.parametrize(
    ("text", "spans"),
    [
        (
            "Em là Lâm Phương Duyên ạ",
            (GoldSpan(6, 22, "PERSON"),),
        ),
        (
            "5587 2251 4446 2895",
            (GoldSpan(0, 19, "CARD_NUMBER"),),
        ),
        (
            "mail: quynhho703@example.vn",
            (GoldSpan(6, 27, "EMAIL"),),
        ),
        ("Không có thông tin cá nhân.", ()),
        (
            "Tên: Lâm\nĐiện thoại: 0526905929",
            (GoldSpan(5, 8, "PERSON"), GoldSpan(21, 31, "PHONE")),
        ),
    ],
)
def test_markup_round_trip(text: str, spans: tuple[GoldSpan, ...]) -> None:
    assert from_markup(to_markup(text, spans)) == (text, spans)


def test_normal_text_allows_single_brackets_and_pipe() -> None:
    text = "ký hiệu [x] và a | b"
    assert from_markup(text) == (text, ())


def test_nfd_markup_returns_nfc_offsets() -> None:
    markup = unicodedata.normalize("NFD", "[[Lâm Phương Duyên|PERSON]]")
    plain, spans = from_markup(markup)
    assert plain == "Lâm Phương Duyên"
    assert spans == (GoldSpan(0, len(plain), "PERSON"),)


def test_two_adjacent_spans_round_trip() -> None:
    text = "LamDuyen"
    spans = (GoldSpan(0, 3, "PERSON"), GoldSpan(3, 8, "PERSON"))
    assert from_markup(to_markup(text, spans)) == (text, spans)


@pytest.mark.parametrize(
    "markup",
    [
        "[[x|UNKNOWN]]",
        "[[[[x|PERSON]]|PERSON]]",
        "[[x|PERSON",
        "[[|PERSON]]",
        "[[ x|PERSON]]",
        "[[x |PERSON]]",
        "unmatched ]]",
    ],
)
def test_invalid_markup_raises_value_error_without_text(markup: str) -> None:
    with pytest.raises(ValueError, match=r"markup|entity|span"):
        from_markup(markup)


@pytest.mark.parametrize("text", ["literal [[ open", "literal ]] close"])
def test_plain_markup_delimiters_are_rejected(text: str) -> None:
    with pytest.raises(ValueError, match="delimiter"):
        to_markup(text, ())


def test_to_markup_rejects_unknown_label_and_whitespace_boundaries() -> None:
    with pytest.raises(ValueError, match="unknown entity label"):
        to_markup("x", (GoldSpan(0, 1, "UNKNOWN"),))
    for text, span in (
        (" x", GoldSpan(0, 2, "PERSON")),
        ("x ", GoldSpan(0, 2, "PERSON")),
    ):
        with pytest.raises(ValueError, match="leading or trailing whitespace"):
            to_markup(text, (span,))


def test_blocks_round_trip_comments_and_internal_newlines() -> None:
    blocks = [
        Block(
            "c0001",
            "customer_support",
            "chat",
            "w01",
            ("missing: PHONE", "check: PERSON single token"),
            "Em là [[Lâm Phương Duyên|PERSON]] ạ\nGọi lại nhé",
        ),
        Block("c0002", "banking", "formal", "w02", (), "Không có thông tin."),
    ]
    assert parse_blocks(render_blocks(blocks)) == blocks


@pytest.mark.parametrize(
    ("content", "line"),
    [
        ("### malformed header\ntext", 1),
        (
            "### c0001 | customer_support | chat | w01\ntext\n"
            "### c0001 | customer_support | chat | w01\ntext",
            3,
        ),
        ("### c0001 | customer_support | chat | w01\n#not a note", 2),
    ],
)
def test_malformed_block_errors_include_one_based_line(content: str, line: int) -> None:
    with pytest.raises(ValueError, match=f"line {line}:"):
        parse_blocks(content)


def test_assign_split_is_deterministic_and_per_writer() -> None:
    cards = {"w01": [f"c{i:04d}" for i in range(1, 101)], "w02": ["c0101", "c0102"]}
    first = assign_split(cards, dev_ratio=0.3, seed=2026)
    assert first == assign_split(cards, dev_ratio=0.3, seed=2026)
    assert sum(split == "dev" for card, split in first.items() if card <= "c0100") == 30


def test_assign_split_is_stable_when_only_some_cards_are_annotated() -> None:
    all_cards = {"w01": ["c0001", "c0002", "c0003", "c0004"]}
    full_split = assign_split(all_cards, dev_ratio=0.3, seed=17)
    annotated_ids = ("c0001", "c0003")
    partial_result = {card: full_split[card] for card in annotated_ids}
    assert partial_result == {
        card: assign_split(all_cards, dev_ratio=0.3, seed=17)[card] for card in annotated_ids
    }
