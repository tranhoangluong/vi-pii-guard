import hashlib
import unicodedata

import pytest

from vi_pii_guard.domain import EntityType
from vi_pii_guard.normalize import fold
from vi_pii_guard.synth.generator import SyntheticGenerator
from vi_pii_guard.synth.lexicon import TRAIN
from vi_pii_guard.synth.lexicon_heldout import HELDOUT
from vi_pii_guard.synth.scenarios import (
    DOMAIN_ENTITIES,
    DOMAIN_LABELS_VI,
    STYLES,
    ScenarioCard,
    make_cards,
    render_markdown,
)
from vi_pii_guard.validators import (
    is_plausible_birth_date,
    is_valid_mobile,
    is_valid_national_id,
    is_valid_tax_code,
    luhn_ok,
)


def _fold_entry(entry: str | tuple[str, ...]) -> str:
    return fold(entry if isinstance(entry, str) else " ".join(entry))


def _normalized_city(city: str) -> str:
    normalized = fold(city)
    if normalized.startswith("tp."):
        normalized = normalized[3:].strip()
    elif normalized.startswith("tp "):
        normalized = normalized[3:]
    if normalized == "hcm":
        return "ho chi minh"
    return normalized


def test_heldout_lexicon_is_disjoint_large_enough_and_nfc() -> None:
    assert HELDOUT.surnames is TRAIN.surnames
    assert HELDOUT.middle_male is TRAIN.middle_male
    assert HELDOUT.middle_female is TRAIN.middle_female

    train_names = {
        fold(name)
        for field in (
            TRAIN.surnames,
            TRAIN.middle_male,
            TRAIN.middle_female,
            TRAIN.given_male,
            TRAIN.given_female,
        )
        for name in field
    }
    heldout_given = {fold(name) for name in (*HELDOUT.given_male, *HELDOUT.given_female)}
    assert train_names.isdisjoint(heldout_given)

    all_middles = {
        fold(name)
        for lexicon in (TRAIN, HELDOUT)
        for field in (lexicon.middle_male, lexicon.middle_female)
        for name in field
    }
    assert all_middles.isdisjoint(heldout_given)

    train_streets = {fold(street) for street in TRAIN.streets}
    assert train_streets.isdisjoint(fold(street) for street in HELDOUT.streets)

    train_wards = {
        fold(ward) for field in (TRAIN.wards_post_2025, TRAIN.wards_pre_2025) for ward, *_ in field
    }
    heldout_wards = {
        fold(ward)
        for field in (HELDOUT.wards_post_2025, HELDOUT.wards_pre_2025)
        for ward, *_ in field
    }
    assert train_wards.isdisjoint(heldout_wards)

    minimum_sizes = {
        "given_male": 40,
        "given_female": 40,
        "streets": 30,
        "wards_post_2025": 15,
        "wards_pre_2025": 10,
    }
    for field, minimum in minimum_sizes.items():
        assert len(getattr(HELDOUT, field)) >= minimum
    for field in (
        "surnames",
        "middle_male",
        "middle_female",
        "given_male",
        "given_female",
        "streets",
        "wards_post_2025",
        "wards_pre_2025",
    ):
        values = getattr(HELDOUT, field)
        assert len({_fold_entry(value) for value in values}) == len(values)

    for field in (
        "surnames",
        "middle_male",
        "middle_female",
        "given_male",
        "given_female",
        "streets",
        "wards_post_2025",
        "wards_pre_2025",
    ):
        for entry in getattr(HELDOUT, field):
            parts = entry if isinstance(entry, tuple) else (entry,)
            for part in parts:
                assert unicodedata.normalize("NFC", part) == part


def test_heldout_wards_cover_multiple_cities_in_both_formats() -> None:
    post_cities = {_normalized_city(city) for _, city in HELDOUT.wards_post_2025}
    pre_cities = {_normalized_city(city) for _, _, city in HELDOUT.wards_pre_2025}
    assert len(post_cities) >= 4
    assert len(pre_cities) >= 4
    assert {"ho chi minh", "ha noi", "da nang"}.issubset(post_cities & pre_cities)


def test_cards_use_heldout_given_names_and_no_training_address_names() -> None:
    cards = make_cards(["w01", "w02", "w03"], 300, seed=2026)
    assert len(cards) > 600
    heldout_given = {fold(name) for name in (*HELDOUT.given_male, *HELDOUT.given_female)}
    train_streets = {fold(street) for street in TRAIN.streets}
    train_wards = {
        fold(ward) for field in (TRAIN.wards_post_2025, TRAIN.wards_pre_2025) for ward, *_ in field
    }
    person_count = 0
    address_count = 0

    for card in cards:
        for entity_type, value in card.values:
            folded_value = fold(value)
            if entity_type == EntityType.PERSON.value:
                person_count += 1
                assert folded_value.split()[-1] in heldout_given
            if entity_type == EntityType.ADDRESS.value:
                address_count += 1
                assert not any(name in folded_value for name in train_streets | train_wards)

    assert person_count > 0
    assert address_count > 0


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


def test_domain_labels_match_domains_and_render_in_worksheet() -> None:
    assert DOMAIN_LABELS_VI == {
        "customer_support": "Chăm sóc khách hàng, mua hàng online",
        "banking": "Ngân hàng",
        "logistics": "Giao hàng, vận chuyển",
        "healthcare": "Y tế, khám bệnh",
        "hr": "Tuyển dụng, nhân sự",
        "travel": "Du lịch, đặt vé",
        "tax": "Thuế, hóa đơn",
    }
    assert DOMAIN_LABELS_VI.keys() == DOMAIN_ENTITIES.keys()
    card = ScenarioCard("c0001", "w01", "customer_support", "chat", ())
    worksheet = render_markdown("w01", [card])
    assert "Chăm sóc khách hàng, mua hàng online (customer_support)" in worksheet


def test_generator_output_hash_unchanged() -> None:
    serialized = "\n".join(
        example.to_json() for example in SyntheticGenerator(seed=13).generate(200)
    )
    digest = hashlib.sha256(serialized.encode("utf-8")).hexdigest()
    assert digest == "48d93c35cca72fce9cae51a53517585463281b34540be002f1d1787f45d4afec"
