import hashlib

import pytest

from vi_pii_guard.domain import EntityType
from vi_pii_guard.synth.generator import SyntheticGenerator
from vi_pii_guard.synth.scenarios import DOMAIN_ENTITIES, STYLES, make_cards, render_markdown
from vi_pii_guard.validators import (
    is_plausible_birth_date,
    is_valid_mobile,
    is_valid_national_id,
    is_valid_tax_code,
    luhn_ok,
)


def test_cards_are_deterministic_for_a_seed() -> None:
    first = make_cards(["w01", "w02"], 8, seed=2026)
    second = make_cards(["w01", "w02"], 8, seed=2026)
    different = make_cards(["w01", "w02"], 8, seed=2027)
    assert first == second
    assert first != different


def test_generated_values_pass_matching_validators() -> None:
    cards = make_cards(["w01", "w02", "w03"], 100, seed=2026)
    validators = {
        EntityType.PHONE: is_valid_mobile,
        EntityType.NATIONAL_ID: is_valid_national_id,
        EntityType.TAX_CODE: is_valid_tax_code,
        EntityType.CARD_NUMBER: luhn_ok,
        EntityType.DATE_OF_BIRTH: is_plausible_birth_date,
    }
    for card in cards:
        for entity_name, value in card.values:
            entity_type = EntityType(entity_name)
            if entity_type in validators:
                assert validators[entity_type](value)
            if entity_type is EntityType.BANK_ACCOUNT:
                assert value.isascii()
                assert value.isdigit()
                assert 9 <= len(value) <= 14


def test_large_set_covers_every_entity_and_expected_negative_share() -> None:
    cards = make_cards(["w01", "w02", "w03"], 300, seed=2026)
    present = {EntityType(entity_name) for card in cards for entity_name, _ in card.values}
    pii_free_share = sum(not card.values for card in cards) / len(cards)
    assert present == set(EntityType)
    assert 0.15 <= pii_free_share <= 0.25


def test_card_values_are_distinct_and_allowed_for_the_domain() -> None:
    cards = make_cards(["w01", "w02", "w03"], 100, seed=18)
    for card in cards:
        types = [EntityType(entity_name) for entity_name, _ in card.values]
        assert 0 <= len(card.values) <= 3
        assert len(types) == len(set(types))
        assert set(types).issubset(DOMAIN_ENTITIES[card.domain])
        assert card.style in STYLES


@pytest.mark.parametrize(
    ("writers", "cards_per_writer", "message"),
    [
        ([], 1, "at least one writer"),
        (["Nguyen"], 1, "writer ids"),
        (["w1"], 1, "writer ids"),
        (["w01"], 0, "cards_per_writer"),
    ],
)
def test_invalid_card_arguments_raise_value_error(
    writers: list[str], cards_per_writer: int, message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        make_cards(writers, cards_per_writer, seed=1)


def test_worksheet_includes_only_cards_for_its_writer() -> None:
    cards = make_cards(["w01", "w02"], 5, seed=7)
    worksheet = render_markdown("w01", cards)
    assert "1. Mỗi thẻ:" in worksheet
    for card in cards:
        card_heading = f"## {card.card_id}"
        if card.writer == "w01":
            assert card_heading in worksheet
        else:
            assert card_heading not in worksheet


def test_generator_output_hash_unchanged() -> None:
    serialized = "\n".join(
        example.to_json() for example in SyntheticGenerator(seed=13).generate(200)
    )
    digest = hashlib.sha256(serialized.encode("utf-8")).hexdigest()
    assert digest == "48d93c35cca72fce9cae51a53517585463281b34540be002f1d1787f45d4afec"
