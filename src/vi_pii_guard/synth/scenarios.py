"""Fictional scenario cards for writers creating hand-labeled gold text."""

from __future__ import annotations

import json
import random
import re
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass

from vi_pii_guard.domain import EntityType
from vi_pii_guard.synth.generator import SyntheticGenerator
from vi_pii_guard.synth.lexicon_heldout import HELDOUT

DOMAIN_ENTITIES: dict[str, tuple[EntityType, ...]] = {
    "customer_support": (
        EntityType.PERSON,
        EntityType.PHONE,
        EntityType.ADDRESS,
        EntityType.EMAIL,
    ),
    "banking": (
        EntityType.PERSON,
        EntityType.NATIONAL_ID,
        EntityType.BANK_ACCOUNT,
        EntityType.CARD_NUMBER,
        EntityType.DATE_OF_BIRTH,
        EntityType.PHONE,
    ),
    "logistics": (
        EntityType.PERSON,
        EntityType.PHONE,
        EntityType.ADDRESS,
        EntityType.LICENSE_PLATE,
    ),
    "healthcare": (
        EntityType.PERSON,
        EntityType.DATE_OF_BIRTH,
        EntityType.ADDRESS,
        EntityType.PHONE,
        EntityType.NATIONAL_ID,
    ),
    "hr": (
        EntityType.PERSON,
        EntityType.EMAIL,
        EntityType.PHONE,
        EntityType.DATE_OF_BIRTH,
        EntityType.ADDRESS,
    ),
    "travel": (
        EntityType.PERSON,
        EntityType.PASSPORT,
        EntityType.DATE_OF_BIRTH,
        EntityType.PHONE,
        EntityType.EMAIL,
    ),
    "tax": (
        EntityType.PERSON,
        EntityType.TAX_CODE,
        EntityType.NATIONAL_ID,
        EntityType.EMAIL,
        EntityType.ADDRESS,
    ),
}

STYLES = ("formal", "chat", "chat_no_diacritics")
DOMAIN_LABELS_VI: dict[str, str] = {
    "customer_support": "Chăm sóc khách hàng, mua hàng online",
    "banking": "Ngân hàng",
    "logistics": "Giao hàng, vận chuyển",
    "healthcare": "Y tế, khám bệnh",
    "hr": "Tuyển dụng, nhân sự",
    "travel": "Du lịch, đặt vé",
    "tax": "Thuế, hóa đơn",
}
_WRITER_ID = re.compile(r"^w\d{2}$")


@dataclass(frozen=True)
class ScenarioCard:
    card_id: str
    writer: str
    domain: str
    style: str
    values: tuple[tuple[str, str], ...]

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False)


def make_cards(
    writers: Sequence[str],
    cards_per_writer: int,
    *,
    seed: int,
    negative_ratio: float = 0.2,
) -> list[ScenarioCard]:
    """Build deterministic scenario cards using only synthetic identifier values."""
    if not writers:
        raise ValueError("at least one writer is required")
    if any(_WRITER_ID.fullmatch(writer) is None for writer in writers):
        raise ValueError("writer ids must match w followed by two digits")
    if cards_per_writer < 1:
        raise ValueError("cards_per_writer must be at least 1")
    if not 0.0 <= negative_ratio <= 1.0:
        raise ValueError("negative_ratio must be between 0 and 1")

    rng = random.Random(seed)
    generator = SyntheticGenerator(seed=seed, address_format="mixed", lexicon=HELDOUT)
    value_generators: dict[EntityType, Callable[[], str]] = {
        EntityType.PERSON: generator.person,
        EntityType.PHONE: generator.phone,
        EntityType.ADDRESS: generator.address,
        EntityType.EMAIL: generator.email,
        EntityType.NATIONAL_ID: generator.national_id,
        EntityType.BANK_ACCOUNT: generator.bank_account,
        EntityType.CARD_NUMBER: generator.card_number,
        EntityType.DATE_OF_BIRTH: generator.date_of_birth,
        EntityType.LICENSE_PLATE: generator.license_plate,
        EntityType.PASSPORT: generator.passport,
        EntityType.TAX_CODE: generator.tax_code,
    }

    domains = tuple(DOMAIN_ENTITIES)
    cards: list[ScenarioCard] = []
    for index in range(len(writers) * cards_per_writer):
        writer = writers[index % len(writers)]
        domain = rng.choice(domains)
        style = rng.choice(STYLES)
        if rng.random() < negative_ratio:
            values: tuple[tuple[str, str], ...] = ()
        else:
            allowed = DOMAIN_ENTITIES[domain]
            value_count = rng.randint(1, min(3, len(allowed)))
            chosen_types = rng.sample(allowed, value_count)
            values = tuple((entity.value, value_generators[entity]()) for entity in chosen_types)
        cards.append(
            ScenarioCard(
                card_id=f"c{index + 1:04d}",
                writer=writer,
                domain=domain,
                style=style,
                values=values,
            )
        )
    return cards


def render_markdown(writer: str, cards: Sequence[ScenarioCard]) -> str:
    """Render the cards assigned to one writer as a Vietnamese worksheet."""
    lines = [
        f"# Phiếu tình huống dành cho {writer}",
        "",
        "## Quy tắc",
        "",
        "1. Mỗi thẻ: viết 1 đến 3 câu giống tin nhắn, email hoặc ghi chú thật trong tình huống đó.",
        "2. Chỉ dùng đúng các giá trị giả trong thẻ. Bạn được đổi cách viết (thêm dấu cách hoặc "
        "dấu chấm vào số, viết thường, bỏ dấu, viết tắt tên), nhưng không dùng thông tin thật "
        "của bất kỳ ai, kể cả của chính bạn.",
        '3. Không bắt buộc dùng các cụm như "tên là", "địa chỉ"; hãy viết như bạn vẫn '
        "nhắn hằng ngày.",
        '4. Thẻ "không có thông tin cá nhân": viết câu không chứa dữ liệu cá nhân; có thể '
        "nhắc mã đơn hàng, giá tiền, hotline, ngày hẹn.",
        '5. Phong cách: "formal" = có dấu, lịch sự; "chat" = có dấu, kiểu nhắn tin; '
        '"chat_no_diacritics" = gõ không dấu kiểu nhắn tin.',
    ]

    for card in cards:
        if card.writer != writer:
            continue
        lines.extend(
            (
                "",
                f"## {card.card_id}",
                f"- Tình huống: {DOMAIN_LABELS_VI[card.domain]} ({card.domain})",
                f"- Phong cách: {card.style}",
            )
        )
        if card.values:
            lines.append("- Giá trị giả trong thẻ:")
            lines.extend(f"  - `{entity_type}`: `{value}`" for entity_type, value in card.values)
        else:
            lines.append("- Thẻ không có thông tin cá nhân.")
        lines.extend(("", "Câu của bạn:", ""))

    return "\n".join(lines).rstrip() + "\n"
