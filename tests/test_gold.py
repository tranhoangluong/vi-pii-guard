import json

import pytest

from vi_pii_guard.gold import check_example, check_lines, check_splits
from vi_pii_guard.synth.generator import Example, GoldSpan, SyntheticGenerator


def make_example(
    *,
    example_id: str = "ex001",
    text: str = "Không có dữ liệu cá nhân.",
    spans: tuple[GoldSpan, ...] = (),
    meta: dict[str, str] | None = None,
) -> Example:
    return Example(
        id=example_id,
        text=text,
        spans=spans,
        meta=meta
        or {
            "domain": "customer_support",
            "writer": "w01",
            "style": "chat",
            "card_id": "c0001",
        },
    )


def error_messages(example: Example) -> list[str]:
    return [message for severity, message in check_example(example) if severity == "error"]


def test_valid_vietnamese_example_with_adjacent_spans() -> None:
    generator = SyntheticGenerator(seed=31)
    person = f"({generator.person()})"
    phone = f"({generator.phone()})"
    prefix = "Tên: "
    text = f"{prefix}{person}{phone}"
    person_start = len(prefix)
    phone_start = person_start + len(person)
    example = make_example(
        text=text,
        spans=(
            GoldSpan(person_start, phone_start, "PERSON"),
            GoldSpan(phone_start, len(text), "PHONE"),
        ),
    )
    assert check_example(example) == []


def test_span_ending_at_text_length_and_pii_free_example_are_valid() -> None:
    prefix = "Mã giả: "
    phone = SyntheticGenerator(seed=44).phone()
    text = f"{prefix}{phone}"
    with_span = make_example(
        text=text,
        spans=(GoldSpan(len(prefix), len(text), "PHONE"),),
    )
    pii_free = make_example(text="Cuộc hẹn lúc 9 giờ.")
    assert check_example(with_span) == []
    assert check_example(pii_free) == []


def test_nfd_text_is_an_error() -> None:
    example = make_example(text="Te\u0302n giả")
    assert "text is not NFC-normalized" in error_messages(example)


def test_empty_text_is_an_error() -> None:
    assert "text is empty" in error_messages(make_example(text=""))


def test_out_of_range_offsets_are_an_error() -> None:
    example = make_example(text="abc", spans=(GoldSpan(0, 4, "PERSON"),))
    assert any("invalid offsets" in message for message in error_messages(example))


def test_unknown_label_is_an_error() -> None:
    example = make_example(text="fake-value", spans=(GoldSpan(0, 10, "UNKNOWN"),))
    assert any("unknown label" in message for message in error_messages(example))


def test_whitespace_in_span_is_an_error() -> None:
    example = make_example(text="fake ", spans=(GoldSpan(0, 5, "PERSON"),))
    assert any("whitespace" in message for message in error_messages(example))


def test_overlapping_spans_are_an_error() -> None:
    example = make_example(
        text="abcdefghij",
        spans=(GoldSpan(0, 5, "PERSON"), GoldSpan(4, 8, "ADDRESS")),
    )
    assert "spans overlap" in error_messages(example)


def test_unsorted_spans_are_an_error() -> None:
    example = make_example(
        text="abcdefghij",
        spans=(GoldSpan(5, 8, "PERSON"), GoldSpan(0, 2, "ADDRESS")),
    )
    assert "spans are not sorted by start offset" in error_messages(example)


def test_missing_meta_key_is_an_error() -> None:
    meta = {"domain": "banking", "writer": "w01", "card_id": "c0001"}
    example = make_example(meta=meta)
    assert any("style" in message for message in error_messages(example))


def test_invalid_json_line_is_an_error() -> None:
    examples, issues = check_lines(["{not json}"])
    assert examples == []
    assert len(issues) == 1
    assert issues[0].line == 1
    assert issues[0].example_id == ""
    assert issues[0].severity == "error"


def test_duplicate_id_in_file_is_an_error() -> None:
    line = make_example().to_json()
    examples, issues = check_lines([line, line])
    assert len(examples) == 2
    assert any(issue.message == "duplicate id in file" for issue in issues)


def test_same_id_in_two_splits_is_an_error() -> None:
    errors = check_splits(
        {
            "dev": [make_example(example_id="ex001", text="Dev.")],
            "test": [make_example(example_id="ex001", text="Test.")],
        }
    )
    assert len(errors) == 1
    assert "ex001" in errors[0]
    assert "dev" in errors[0]
    assert "test" in errors[0]


def test_same_text_in_two_splits_is_an_error() -> None:
    errors = check_splits(
        {
            "dev": [make_example(example_id="ex001", text="Cùng một câu giả.")],
            "test": [make_example(example_id="ex002", text="Cùng một câu giả.")],
        }
    )
    assert len(errors) == 1
    assert "ex001" in errors[0]
    assert "ex002" in errors[0]
    assert "dev" in errors[0]
    assert "test" in errors[0]
    assert "Cùng một câu giả." not in errors[0]


def test_writer_id_format() -> None:
    assert (
        check_example(
            make_example(
                meta={
                    "domain": "customer_support",
                    "writer": "w01",
                    "style": "chat",
                    "card_id": "c0001",
                }
            )
        )
        == []
    )
    for writer in ("Nguyen", "w1"):
        example = make_example(
            meta={
                "domain": "customer_support",
                "writer": writer,
                "style": "chat",
                "card_id": "c0001",
            }
        )
        assert any("writer id" in message for message in error_messages(example))


def test_span_inside_word_is_a_warning_not_an_error() -> None:
    example = make_example(text="Namdinh", spans=(GoldSpan(0, 3, "PERSON"),))
    issues = check_example(example)
    assert ("warning", "span 1 boundary is inside a word") in issues
    assert not any(severity == "error" for severity, _ in issues)


@pytest.mark.parametrize("punctuation", [",", "."])
def test_punctuation_after_span_has_no_boundary_warning(punctuation: str) -> None:
    person = SyntheticGenerator(seed=73).person()
    prefix = "Gặp "
    text = f"{prefix}{person}{punctuation}"
    example = make_example(
        text=text,
        spans=(GoldSpan(len(prefix), len(prefix) + len(person), "PERSON"),),
    )
    assert check_example(example) == []


def test_issue_messages_never_contain_example_or_span_text() -> None:
    text = "secret fabricated value"
    example = make_example(text=text, spans=(GoldSpan(0, len(text), "UNKNOWN"),))
    issues = check_example(example)
    for _, message in issues:
        assert text not in message
        assert example.text[0 : len(text)] not in message


def test_validator_script_reports_error_without_printing_text(
    tmp_path, monkeypatch, capsys
) -> None:
    from runpy import run_path

    main = run_path("scripts/validate_gold.py")["main"]

    text = "private fabricated sample"
    path = tmp_path / "bad.jsonl"
    path.write_text(
        json.dumps({"id": "ex001", "text": text, "spans": [], "meta": {}}, ensure_ascii=False)
        + "\n",
        encoding="utf-8",
    )
    monkeypatch.setattr("sys.argv", ["validate_gold.py", str(path)])
    assert main() == 1
    output = capsys.readouterr().out
    assert "error" in output
    assert text not in output
