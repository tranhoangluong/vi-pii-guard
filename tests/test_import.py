import json
import runpy
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from vi_pii_guard.annotation import Block, assign_split, parse_blocks, render_blocks
from vi_pii_guard.synth.scenarios import ScenarioCard, render_markdown


def cards_for_workflow() -> list[ScenarioCard]:
    return [
        ScenarioCard(
            "c0001",
            "w01",
            "customer_support",
            "chat",
            (("PERSON", "Lâm Phương Duyên"), ("PHONE", "0526 905 929")),
        ),
        ScenarioCard("c0002", "w01", "banking", "formal", ()),
        ScenarioCard("c0003", "w01", "travel", "chat", (("PERSON", "Lâm Phương Duyên"),)),
    ]


def write_cards(path: Path, cards: list[ScenarioCard]) -> None:
    path.write_text("".join(card.to_json() + "\n" for card in cards), encoding="utf-8")


def fill_worksheet(cards: list[ScenarioCard]) -> str:
    worksheet = render_markdown("w01", cards)
    for text in (
        "Em là Lâm Phương Duyên ạ, số 0526 905 929.",
        "Mã đơn 123 giao chưa ạ.",
        "",
    ):
        replacement = f"Câu của bạn:\n{text}\n\n" if text else "Câu của bạn:\n\n"
        worksheet = worksheet.replace("Câu của bạn:\n\n", replacement, 1)
    return worksheet


def run_script(script: str, argv: list[str], monkeypatch: pytest.MonkeyPatch) -> int:
    main = runpy.run_path(script)["main"]
    monkeypatch.setattr(sys, "argv", [script, *argv])
    return main()


def read_split_ids(out: Path) -> dict[str, str]:
    locations: dict[str, str] = {}
    for split_name in ("dev", "test"):
        path = out / f"{split_name}.jsonl"
        for line in path.read_text(encoding="utf-8").splitlines():
            if line:
                locations[json.loads(line)["id"]] = split_name
    return locations


def test_split_assignment_is_deterministic_and_about_thirty_percent_dev() -> None:
    cards = {
        writer: [f"{writer}-c{index:04d}" for index in range(100)]
        for writer in ("w01", "w02", "w03")
    }
    first = assign_split(cards, dev_ratio=0.3, seed=2026)
    assert first == assign_split(cards, dev_ratio=0.3, seed=2026)
    for card_ids in cards.values():
        assert sum(first[card_id] == "dev" for card_id in card_ids) == 30


def test_prelabel_refuses_to_overwrite_without_force(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    cards = cards_for_workflow()
    cards_path = tmp_path / "cards.jsonl"
    write_cards(cards_path, cards)
    worksheet_path = tmp_path / "w01.md"
    worksheet_path.write_text(fill_worksheet(cards), encoding="utf-8")
    out = tmp_path / "annotation"
    out.mkdir()
    existing = out / "w01.txt"
    existing.write_text("review copy", encoding="utf-8")
    args = ["--cards", str(cards_path), str(worksheet_path), "--out", str(out)]

    assert run_script("scripts/prelabel.py", args, monkeypatch) == 1
    assert existing.read_text(encoding="utf-8") == "review copy"
    capsys.readouterr()

    assert run_script("scripts/prelabel.py", [*args, "--force"], monkeypatch) == 0
    assert existing.read_text(encoding="utf-8") != "review copy"


def test_worksheet_prelabel_edit_import_validate_and_stable_partial_split(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    cards = cards_for_workflow()
    cards_path = tmp_path / "cards.jsonl"
    write_cards(cards_path, cards)
    worksheet_path = tmp_path / "w01.md"
    worksheet_path.write_text(fill_worksheet(cards), encoding="utf-8")
    annotation_dir = tmp_path / "annotation"
    gold_dir = tmp_path / "gold"

    assert (
        run_script(
            "scripts/prelabel.py",
            ["--cards", str(cards_path), str(worksheet_path), "--out", str(annotation_dir)],
            monkeypatch,
        )
        == 0
    )
    prelabel_output = capsys.readouterr().out
    assert "blocks=2" in prelabel_output
    assert "Em là Lâm Phương Duyên" not in prelabel_output
    annotation_path = annotation_dir / "w01.txt"
    blocks = parse_blocks(annotation_path.read_text(encoding="utf-8"))
    assert [block.card_id for block in blocks] == ["c0001", "c0002"]

    edited_markup = blocks[0].markup.replace(
        "[[Lâm Phương Duyên|PERSON]]", "Lâm Phương [[Duyên|PERSON]]"
    )
    assert edited_markup != blocks[0].markup
    edited_first = replace(blocks[0], markup=edited_markup)
    annotation_path.write_text(render_blocks([edited_first]), encoding="utf-8")

    common_args = ["--cards", str(cards_path), "--out", str(gold_dir)]
    assert (
        run_script(
            "scripts/import_annotations.py",
            [*common_args, str(annotation_path)],
            monkeypatch,
        )
        == 0
    )
    first_import_output = capsys.readouterr().out
    first_location = read_split_ids(gold_dir)["g-c0001"]
    assert "Em là Lâm Phương Duyên" not in first_import_output

    annotation_path.write_text(render_blocks([edited_first, blocks[1]]), encoding="utf-8")
    assert (
        run_script(
            "scripts/import_annotations.py",
            [*common_args, str(annotation_path)],
            monkeypatch,
        )
        == 0
    )
    second_import_output = capsys.readouterr().out
    assert read_split_ids(gold_dir)["g-c0001"] == first_location
    assert "Mã đơn 123 giao chưa ạ" not in second_import_output

    assert (
        run_script(
            "scripts/validate_gold.py",
            [str(gold_dir / "dev.jsonl"), str(gold_dir / "test.jsonl")],
            monkeypatch,
        )
        == 0
    )
    validation_output = capsys.readouterr().out
    assert "examples=" in validation_output
    assert "Em là Lâm Phương Duyên" not in validation_output
    imported = [
        json.loads(line)
        for split_name in ("dev", "test")
        for line in (gold_dir / f"{split_name}.jsonl").read_text(encoding="utf-8").splitlines()
        if line
    ]
    person = next(example for example in imported if example["id"] == "g-c0001")
    assert person["text"] == "Em là Lâm Phương Duyên ạ, số 0526 905 929."
    assert [span["label"] for span in person["spans"]] == ["PERSON", "PHONE"]


def test_unreviewed_notes_fail_without_writing_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    cards = [ScenarioCard("c0001", "w01", "customer_support", "chat", (("PHONE", "0526 905 929"),))]
    cards_path = tmp_path / "cards.jsonl"
    write_cards(cards_path, cards)
    annotation = tmp_path / "w01.txt"
    annotation.write_text(
        render_blocks(
            [Block("c0001", "customer_support", "chat", "w01", ("missing: PHONE",), "Không có số.")]
        ),
        encoding="utf-8",
    )
    out = tmp_path / "gold"

    result = run_script(
        "scripts/import_annotations.py",
        ["--cards", str(cards_path), str(annotation), "--out", str(out)],
        monkeypatch,
    )
    output = capsys.readouterr().out
    assert result == 1
    assert f"{annotation}:c0001:" in output
    assert "Không có số." not in output
    assert not (out / "dev.jsonl").exists()
    assert not (out / "test.jsonl").exists()


def test_allow_unreviewed_is_a_dry_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    cards = [ScenarioCard("c0001", "w01", "customer_support", "chat", (("PHONE", "0526 905 929"),))]
    cards_path = tmp_path / "cards.jsonl"
    write_cards(cards_path, cards)
    annotation = tmp_path / "w01.txt"
    annotation.write_text(
        render_blocks(
            [Block("c0001", "customer_support", "chat", "w01", ("missing: PHONE",), "Không có số.")]
        ),
        encoding="utf-8",
    )
    out = tmp_path / "gold"

    assert (
        run_script(
            "scripts/import_annotations.py",
            ["--cards", str(cards_path), str(annotation), "--out", str(out), "--allow-unreviewed"],
            monkeypatch,
        )
        == 0
    )
    output = capsys.readouterr().out
    assert "unreviewed=1" in output
    assert not out.exists()


def test_drop_blocks_are_skipped_and_counted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    cards = [ScenarioCard("c0001", "w01", "customer_support", "chat", ())]
    cards_path = tmp_path / "cards.jsonl"
    write_cards(cards_path, cards)
    annotation = tmp_path / "w01.txt"
    annotation.write_text(
        render_blocks(
            [Block("c0001", "customer_support", "chat", "w01", ("drop",), "removed text")]
        ),
        encoding="utf-8",
    )
    out = tmp_path / "gold"

    assert (
        run_script(
            "scripts/import_annotations.py",
            ["--cards", str(cards_path), str(annotation), "--out", str(out)],
            monkeypatch,
        )
        == 0
    )
    assert "dropped=1" in capsys.readouterr().out
    assert (out / "dev.jsonl").read_text(encoding="utf-8") == ""
    assert (out / "test.jsonl").read_text(encoding="utf-8") == ""


def test_header_mismatch_fails_without_writing_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    cards = [ScenarioCard("c0001", "w01", "customer_support", "chat", ())]
    cards_path = tmp_path / "cards.jsonl"
    write_cards(cards_path, cards)
    annotation = tmp_path / "w01.txt"
    annotation.write_text(
        render_blocks([Block("c0001", "banking", "chat", "w01", (), "Không có thông tin.")]),
        encoding="utf-8",
    )
    out = tmp_path / "gold"

    result = run_script(
        "scripts/import_annotations.py",
        ["--cards", str(cards_path), str(annotation), "--out", str(out)],
        monkeypatch,
    )
    output = capsys.readouterr().out
    assert result == 1
    assert "header metadata disagrees" in output
    assert not out.exists()


def test_duplicate_text_across_splits_fails_without_writing_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    cards = [
        ScenarioCard(f"c{index:04d}", "w01", "customer_support", "chat", ())
        for index in range(1, 5)
    ]
    cards_path = tmp_path / "cards.jsonl"
    write_cards(cards_path, cards)
    assignments = assign_split({"w01": [card.card_id for card in cards]}, dev_ratio=0.5, seed=2026)
    dev_card = next(card for card in cards if assignments[card.card_id] == "dev")
    test_card = next(card for card in cards if assignments[card.card_id] == "test")
    annotation = tmp_path / "w01.txt"
    annotation.write_text(
        render_blocks(
            [
                Block(card.card_id, card.domain, card.style, card.writer, (), "Câu giả trùng.")
                for card in (dev_card, test_card)
            ]
        ),
        encoding="utf-8",
    )
    out = tmp_path / "gold"

    result = run_script(
        "scripts/import_annotations.py",
        ["--cards", str(cards_path), str(annotation), "--out", str(out), "--dev-ratio", "0.5"],
        monkeypatch,
    )
    output = capsys.readouterr().out
    assert result == 1
    assert "identical text appears in splits" in output
    assert "Câu giả trùng." not in output
    assert not out.exists()
