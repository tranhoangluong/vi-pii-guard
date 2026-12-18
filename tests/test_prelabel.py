import inspect

import pytest

from vi_pii_guard import prelabel as prelabel_module
from vi_pii_guard.domain import EntityType
from vi_pii_guard.prelabel import parse_worksheet, prelabel
from vi_pii_guard.synth.generator import GoldSpan
from vi_pii_guard.synth.scenarios import ScenarioCard, render_markdown


def make_card(
    entity_type: EntityType | str,
    value: str,
    *,
    style: str = "chat",
) -> ScenarioCard:
    label = entity_type.value if isinstance(entity_type, EntityType) else entity_type
    return ScenarioCard("c0001", "w01", "customer_support", style, ((label, value),))


def matched_surfaces(text: str, spans: tuple[GoldSpan, ...]) -> list[str]:
    return [text[span.start : span.end] for span in spans]


@pytest.mark.parametrize(
    ("entity_type", "value", "text", "expected", "style", "note"),
    [
        (
            "PERSON",
            "Lâm Phương Duyên",
            "Em là Lâm Phương Duyên ạ",
            "Lâm Phương Duyên",
            "chat",
            None,
        ),
        (
            "PERSON",
            "Lâm Phương Duyên",
            "nhờ chị Duyên gọi lại",
            "Duyên",
            "chat",
            "check: PERSON single token",
        ),
        (
            "PERSON",
            "Lâm Phương Duyên",
            "toi la lam phuong duyen",
            "lam phuong duyen",
            "chat",
            None,
        ),
        ("PERSON", "Lâm Phương Duyên", "Phương Duyên đây ạ", "Phương Duyên", "chat", None),
        ("PERSON", "Lê Văn Tài", "Em muốn mở tài khoản", None, "chat", "missing: PERSON"),
        ("PHONE", "0526 905 929", "sdt 0526905929 nha", "0526905929", "chat", None),
        ("PHONE", "0526 905 929", "gọi 0526.905.929", "0526.905.929", "chat", None),
        ("PHONE", "0526 905 929", "+84 526 905 929", "+84 526 905 929", "chat", None),
        (
            "PHONE",
            "0526 905 929",
            "đơn 20260526905929",
            None,
            "chat",
            "missing: PHONE",
        ),
        (
            "CARD_NUMBER",
            "5587 2251 4446 2895",
            "thẻ 5587225144462895",
            "5587225144462895",
            "chat",
            None,
        ),
        (
            "CARD_NUMBER",
            "5587 2251 4446 2895",
            "thẻ đuôi 2895",
            None,
            "chat",
            "missing: CARD_NUMBER",
        ),
        ("TAX_CODE", "5498624767-288", "MST 5498624767-288", "5498624767-288", "chat", None),
        ("TAX_CODE", "5498624767-288", "MST 5498624767", "5498624767", "chat", None),
        ("LICENSE_PLATE", "32LD-171.51", "xe 32ld 171.51", "32ld 171.51", "chat", None),
        (
            "EMAIL",
            "quynhho703@example.vn",
            "mail Quynhho703@Example.vn",
            "Quynhho703@Example.vn",
            "chat",
            None,
        ),
        ("DATE_OF_BIRTH", "03/08/1963", "sinh 3/8/1963", "3/8/1963", "chat", None),
        (
            "DATE_OF_BIRTH",
            "03/08/1963",
            "sinh ngày 3 tháng 8 năm 1963",
            "ngày 3 tháng 8 năm 1963",
            "chat",
            None,
        ),
        (
            "DATE_OF_BIRTH",
            "ngày 3 tháng 8 năm 1963",
            "sn 03-08-1963",
            "03-08-1963",
            "chat",
            None,
        ),
        (
            "DATE_OF_BIRTH",
            "03/08/1963",
            "hẹn ngày 03/08/2026",
            None,
            "chat",
            "missing: DATE_OF_BIRTH",
        ),
        (
            "ADDRESS",
            "18/31 đường Âu Cơ, phường Hàng Bạc, quận Hoàn Kiếm, Hà Nội",
            "địa chỉ: 18/31 đường Âu Cơ, phường Hàng Bạc, quận Hoàn Kiếm, Hà Nội.",
            "18/31 đường Âu Cơ, phường Hàng Bạc, quận Hoàn Kiếm, Hà Nội",
            "chat",
            "check: ADDRESS boundaries",
        ),
        (
            "ADDRESS",
            "18/31 đường Âu Cơ, phường Hàng Bạc, quận Hoàn Kiếm, Hà Nội",
            "giao tới 18/31 Âu Cơ, p. Hàng Bạc, Hoàn Kiếm, HN nha",
            "18/31 Âu Cơ, p. Hàng Bạc, Hoàn Kiếm, HN",
            "chat",
            "check: ADDRESS boundaries",
        ),
        (
            "ADDRESS",
            "18/31 đường Âu Cơ, phường Hàng Bạc, quận Hoàn Kiếm, Hà Nội",
            "nha em o 18/31 au co, hang bac, ha noi",
            "18/31 au co, hang bac, ha noi",
            "chat_no_diacritics",
            "check: ADDRESS boundaries",
        ),
        (
            "ADDRESS",
            "62 đường Bà Triệu, phường Cầu Giấy, TP. Hà Nội",
            "nhà em ở phường Cầu Giấy, Hà Nội",
            "phường Cầu Giấy, Hà Nội",
            "chat",
            "check: ADDRESS boundaries",
        ),
        (
            "ADDRESS",
            "62 đường Bà Triệu, phường Cầu Giấy, TP. Hà Nội",
            "shop có ship ra Hà Nội không",
            None,
            "chat",
            "missing: ADDRESS",
        ),
    ],
)
def test_prelabel_card_values(
    entity_type: str,
    value: str,
    text: str,
    expected: str | None,
    style: str,
    note: str | None,
) -> None:
    spans, notes = prelabel(text, make_card(entity_type, value, style=style))
    assert matched_surfaces(text, spans) == ([] if expected is None else [expected])
    if note is not None:
        assert note in notes


def test_unlabeled_digits_are_flagged_without_a_span() -> None:
    text = "mã đơn 123456789 giao chưa ạ"
    spans, notes = prelabel(text, make_card("PERSON", "Lâm Phương Duyên"))
    assert spans == ()
    assert "check: unlabeled digits" in notes


def test_repeated_value_yields_multiple_spans() -> None:
    text = "gọi 0526905929 hoặc 0526.905.929"
    spans, _ = prelabel(text, make_card("PHONE", "0526 905 929"))
    assert matched_surfaces(text, spans) == ["0526905929", "0526.905.929"]


@pytest.mark.parametrize(
    ("entity_type", "value", "text", "expected"),
    [
        ("NATIONAL_ID", "068190898090", "CCCD 068190898090", "068190898090"),
        ("BANK_ACCOUNT", "3921947968600", "STK 3921947968600", "3921947968600"),
        ("PASSPORT", "C5226754", "hộ chiếu c5226754", "c5226754"),
    ],
)
def test_remaining_identifier_types(entity_type: str, value: str, text: str, expected: str) -> None:
    spans, _ = prelabel(text, make_card(entity_type, value))
    assert matched_surfaces(text, spans) == [expected]


def test_person_single_token_case_gate_and_no_diacritics_style() -> None:
    text = "em nhờ duyen gọi lại"
    card = make_card("PERSON", "Lâm Phương Duyên")
    spans, notes = prelabel(text, card)
    assert spans == ()
    assert "missing: PERSON" in notes

    no_diacritics_card = make_card("PERSON", "Lâm Phương Duyên", style="chat_no_diacritics")
    spans, notes = prelabel(text, no_diacritics_card)
    assert matched_surfaces(text, spans) == ["duyen"]
    assert "check: PERSON single token" in notes


@pytest.mark.parametrize("alias", ["TP.HCM", "HCM", "Sài Gòn"])
def test_address_province_aliases(alias: str) -> None:
    value = "18/31 đường Âu Cơ, phường Hàng Bạc, quận Hoàn Kiếm, TP. Hồ Chí Minh"
    text = f"18/31 au co, hang bac, {alias}"
    spans, notes = prelabel(text, make_card("ADDRESS", value))
    assert matched_surfaces(text, spans) == [text]
    assert "check: ADDRESS boundaries" in notes


def test_longer_overlapping_email_span_wins_and_discards_person_note() -> None:
    email = "quynhho703@example.vn"
    text = email
    card = ScenarioCard(
        "c0001",
        "w01",
        "travel",
        "chat_no_diacritics",
        (("PERSON", "quynhho703"), ("EMAIL", email)),
    )
    spans, notes = prelabel(text, card)
    assert matched_surfaces(text, spans) == [email]
    assert spans[0].label == EntityType.EMAIL.value
    assert "check: PERSON single token" not in notes


def test_equal_length_overlaps_keep_first_card_value() -> None:
    value = "5498624767"
    card = ScenarioCard(
        "c0001",
        "w01",
        "tax",
        "chat",
        (("PHONE", value), ("TAX_CODE", value)),
    )
    spans, _ = prelabel(value, card)
    assert spans == (GoldSpan(0, len(value), "PHONE"),)


def test_unlabeled_email_is_flagged() -> None:
    text = "liên hệ quynhho703@example.vn nhé"
    spans, notes = prelabel(text, make_card("PERSON", "Lâm Phương Duyên"))
    assert spans == ()
    assert "check: unlabeled email" in notes


def test_email_exact_match_allows_sentence_punctuation() -> None:
    text = "mail Quynhho703@Example.vn."
    spans, notes = prelabel(text, make_card("EMAIL", "quynhho703@example.vn"))
    assert matched_surfaces(text, spans) == ["Quynhho703@Example.vn"]
    assert "check: unlabeled email" not in notes


def test_notes_never_include_text_or_card_value() -> None:
    text = "Liên hệ 123456789 nhé"
    value = "Lâm Phương Duyên"
    _, notes = prelabel(text, make_card("PERSON", value))
    assert all(text not in note and value not in note for note in notes)


def test_prelabel_module_does_not_import_detectors() -> None:
    source = inspect.getsource(prelabel_module)
    assert "vi_pii_guard.guard" not in source
    assert "vi_pii_guard.recognizers" not in source


def test_parse_worksheet_reads_filled_cards_and_skips_empty_card() -> None:
    cards = [
        ScenarioCard("c0001", "w01", "customer_support", "chat", ()),
        ScenarioCard("c0002", "w01", "banking", "formal", ()),
        ScenarioCard("c0003", "w01", "travel", "chat", ()),
    ]
    worksheet = render_markdown("w01", cards)
    worksheet = worksheet.replace(
        "Câu của bạn:\n\n", "Câu của bạn:\nEm là Lâm Phương Duyên.\n\n", 1
    )
    worksheet = worksheet.replace("Câu của bạn:\n\n", "Câu của bạn:\nMã giả 123456789.\n\n", 1)
    assert parse_worksheet(worksheet) == {
        "c0001": "Em là Lâm Phương Duyên.",
        "c0002": "Mã giả 123456789.",
    }
