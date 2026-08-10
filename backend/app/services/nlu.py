from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from decimal import Decimal
from difflib import SequenceMatcher

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Product
from app.services.lead_logic import detect_intent, extract_budget, extract_city

BRANDS = ["Снежинка", "Мастер", "Цесна", "Дамир", "Добрая", "Пионер", "100 Пудов"]
BRAND_ALIASES = {
    "снежинка": "Снежинка",
    "снежынка": "Снежинка",
    "snezhinka": "Снежинка",
    "мастер": "Мастер",
    "master": "Мастер",
    "цесна": "Цесна",
    "cesna": "Цесна",
    "tsesna": "Цесна",
    "дамир": "Дамир",
    "damir": "Дамир",
    "добрая": "Добрая",
    "dobraya": "Добрая",
    "пионер": "Пионер",
    "pioner": "Пионер",
    "pioneer": "Пионер",
    "100 пудов": "100 Пудов",
    "сто пудов": "100 Пудов",
    "100 pudov": "100 Пудов",
    "100pudov": "100 Пудов",
}
FLOUR_WORDS = ("мука", "муки", "муку", "мучн")
ASSORTMENT_WORDS = (
    "ассортимент",
    "что есть",
    "что у вас есть",
    "какие товары",
    "какие варианты",
    "что можете предложить",
    "какая мука",
    "какую муку",
    "прайс",
    "список",
    "каталог",
)
AVAILABILITY_WORDS = ("есть", "налич", "остат")
ALTERNATIVE_WORDS = (
    "другая",
    "другой",
    "другое",
    "другие",
    "другую",
    "еще",
    "ещё",
    "альтернатива",
    "не это",
    "не эта",
    "не тот",
    "не та",
    "не подходит",
    "другой вариант",
    "другой бренд",
)
PRICE_FILTER_WORDS = (
    "подешевле",
    "дешевле",
    "самый дешевый",
    "самая дешевая",
    "самое дешевое",
    "недорого",
    "недорог",
    "бюджетн",
)
PRICE_QUESTION_WORDS = (
    "сколько стоит",
    "сколько цена",
    "цена",
    "цены",
    "почем",
    "по чем",
    "почём",
    "стоимость",
)
ORDER_SUMMARY_WORDS = (
    "что я заказываю",
    "что выбрано",
    "мой заказ",
    "что в заказе",
    "что взял",
)
ADD_ITEM_WORDS = (
    "добавьте",
    "добавь",
    "и это",
    "тоже",
)
UNKNOWN_PRODUCT_WORDS = ("банан", "рис", "сахар", "макарон", "греч", "масло", "яблок", "африкан")
TELEGRAM_ONLY_WORDS = ("telegram", "телеграм", "тг", "напишите сюда", "можно тут", "свяжитесь здесь")
YES_WORDS = ("да", "хочу", "оформ", "соглас", "передайте", "можно")
BUDGET_MARKERS = ("бюджет", "тг", "тенге", "₸", "к", "тыс", "тысяч", "сумма", "цена")
MIN_BUDGET_KZT = 1_000
MAX_BUDGET_KZT = 9_999_999_999
COMPANY_QUESTION_PATTERNS = (
    "вы оптовая компания",
    "оптовая компания",
    "оптом работаете",
    "кто вы",
    "чем занимаетесь",
)


@dataclass
class ExtractedEntities:
    intent: str = "unknown"
    product_query: str | None = None
    brand: str | None = None
    grade: str | None = None
    pack_weight_kg: int | None = None
    quantity_value: float | None = None
    quantity_unit: str | None = None
    budget_kzt: float | None = None
    city: str | None = None
    phone: str | None = None
    contact_via_telegram_only: bool = False
    explicit_interest: bool = False
    asks_assortment: bool = False
    asks_availability: bool = False
    asks_alternative: bool = False
    asks_price_filter: bool = False
    asks_price_question: bool = False
    asks_order_summary: bool = False
    asks_add_item: bool = False
    asks_flour: bool = False
    unknown_product: bool = False
    unknown_token: str | None = None
    ordinal_selection: int | None = None
    company_question: bool = False


@dataclass
class CatalogSearchResult:
    confidence: float = 0.0
    matches: list[Product] = field(default_factory=list)
    clarify_options: list[Product] = field(default_factory=list)
    entities: ExtractedEntities = field(default_factory=ExtractedEntities)
    reason: str = "no_match"

    @property
    def best(self) -> Product | None:
        return self.matches[0] if self.matches else None


def normalize_text(text: str) -> str:
    normalized = text.lower().replace("ё", "е")
    normalized = re.sub(r"(?<=\d)\s*(?:кг|kg|кило|килограмм(?:ов|а)?)\b", " кг", normalized)
    normalized = re.sub(r"[^\w\s/+-]", " ", normalized, flags=re.UNICODE)
    normalized = re.sub(r"\s+", " ", normalized)
    return normalized.strip()


def extract_entities(text: str) -> ExtractedEntities:
    normalized = normalize_text(text)
    entities = ExtractedEntities(intent=detect_intent(text))
    entities.phone = extract_phone(normalized)
    budget_text = mask_phone_numbers(normalized)
    entities.company_question = any(pattern in normalized for pattern in COMPANY_QUESTION_PATTERNS)
    if entities.company_question:
        entities.intent = "company_question"
    entities.ordinal_selection = detect_ordinal_selection(normalized)
    entities.brand = detect_brand(normalized)
    entities.grade = detect_grade(normalized)
    entities.pack_weight_kg = detect_weight(normalized)
    quantity = detect_quantity(normalized)
    if quantity and not (
        quantity[1] == "кг"
        and entities.pack_weight_kg == int(quantity[0])
        and (entities.asks_flour or entities.brand)
    ):
        entities.quantity_value, entities.quantity_unit = quantity
    entities.budget_kzt = extract_budget_extended(budget_text)
    entities.city = extract_city(text)
    entities.contact_via_telegram_only = any(word in normalized for word in TELEGRAM_ONLY_WORDS)
    entities.explicit_interest = any(word in normalized for word in YES_WORDS) or entities.intent in {"order_request", "price", "stock"}
    entities.asks_assortment = any(word in normalized for word in ASSORTMENT_WORDS)
    entities.asks_availability = any(word in normalized for word in AVAILABILITY_WORDS)
    entities.asks_alternative = any(word in normalized for word in ALTERNATIVE_WORDS)
    entities.asks_price_filter = any(word in normalized for word in PRICE_FILTER_WORDS)
    if entities.asks_price_filter:
        entities.intent = "price_filter"
    entities.asks_price_question = any(word in normalized for word in PRICE_QUESTION_WORDS) or (
        normalized == "сколько" and not entities.pack_weight_kg
    )
    if entities.asks_price_question:
        entities.intent = "price"
    entities.asks_order_summary = any(word in normalized for word in ORDER_SUMMARY_WORDS)
    entities.asks_add_item = any(word in normalized for word in ADD_ITEM_WORDS)
    entities.asks_flour = any(word in normalized for word in FLOUR_WORDS)
    entities.unknown_product = any(word in normalized for word in UNKNOWN_PRODUCT_WORDS)
    entities.unknown_token = detect_unknown_known_category_token(normalized, entities)
    if entities.unknown_token:
        entities.unknown_product = True
    entities.product_query = extract_product_query(normalized, entities)
    return entities


def search_catalog(db: Session, text: str) -> CatalogSearchResult:
    entities = extract_entities(text)
    products = list(db.scalars(select(Product).where(Product.is_active.is_(True)).order_by(Product.brand, Product.weight_kg, Product.grade)))
    if not products:
        return CatalogSearchResult(confidence=0.0, entities=entities, reason="empty_catalog")

    if entities.asks_assortment and not (entities.brand or entities.pack_weight_kg or entities.grade):
        return CatalogSearchResult(confidence=1.0, matches=products, entities=entities, reason="assortment")

    if not (
        entities.brand
        or entities.pack_weight_kg
        or entities.grade
        or entities.asks_flour
        or entities.unknown_product
        or entities.asks_price_filter
        or entities.asks_price_question
        or entities.asks_alternative
        or entities.asks_order_summary
        or entities.asks_add_item
    ):
        return CatalogSearchResult(confidence=0.0, entities=entities, reason="not_catalog")

    if entities.unknown_token:
        return CatalogSearchResult(confidence=0.0, entities=entities, reason="unknown_product")

    if (entities.asks_price_question or entities.asks_order_summary or entities.asks_add_item) and not (
        entities.brand or entities.pack_weight_kg or entities.grade or entities.asks_flour or entities.unknown_product
    ):
        return CatalogSearchResult(confidence=0.0, entities=entities, reason="not_catalog")

    if entities.asks_flour and not (entities.brand or entities.pack_weight_kg or entities.grade):
        return CatalogSearchResult(confidence=0.55, matches=products, clarify_options=products[:3], entities=entities, reason="flour_needs_spec")

    if entities.unknown_product and not (entities.brand or entities.pack_weight_kg or entities.grade or entities.asks_flour):
        return CatalogSearchResult(confidence=0.0, entities=entities, reason="unknown_product")

    matches = filter_products(products, entities.brand, entities.pack_weight_kg, entities.grade)
    if len(matches) == 1:
        return CatalogSearchResult(confidence=0.95, matches=matches, entities=entities, reason="exact")
    if len(matches) > 1:
        confidence = 0.75 if entities.brand or entities.pack_weight_kg or entities.grade else 0.55
        return CatalogSearchResult(confidence=confidence, matches=matches, clarify_options=matches[:3], entities=entities, reason="ambiguous")

    fuzzy = fuzzy_products(products, entities)
    if len(fuzzy) == 1:
        return CatalogSearchResult(confidence=0.86, matches=fuzzy, entities=entities, reason="fuzzy")
    if len(fuzzy) > 1:
        return CatalogSearchResult(confidence=0.70, matches=fuzzy, clarify_options=fuzzy[:3], entities=entities, reason="fuzzy_ambiguous")

    if entities.unknown_product:
        return CatalogSearchResult(confidence=0.0, entities=entities, reason="unknown_product")
    return CatalogSearchResult(confidence=0.0, entities=entities, reason="no_match")


def choose_best_match(result: CatalogSearchResult) -> Product | None:
    return result.best if result.reason in {"exact", "fuzzy"} and result.confidence >= 0.85 else None


def filter_products(products: list[Product], brand: str | None, weight: int | None, grade: str | None) -> list[Product]:
    result = []
    for product in products:
        if brand and product.brand != brand:
            continue
        if weight and int(Decimal(product.weight_kg or 0)) != weight:
            continue
        if grade and product.grade != grade:
            continue
        result.append(product)
    return result


def fuzzy_products(products: list[Product], entities: ExtractedEntities) -> list[Product]:
    query_parts = [entities.product_query or "", str(entities.pack_weight_kg or ""), entities.grade or ""]
    query = normalize_text(" ".join(query_parts))
    if not query:
        return []
    scored: list[tuple[float, Product]] = []
    for product in products:
        haystack = product.search_text or product.name
        aliases = []
        if product.aliases:
            try:
                aliases = json.loads(product.aliases)
            except json.JSONDecodeError:
                aliases = []
        normalized_haystack = normalize_text(" ".join([haystack, *(str(alias) for alias in aliases)]))
        score = SequenceMatcher(None, query, normalized_haystack).ratio()
        if entities.pack_weight_kg and str(entities.pack_weight_kg) in normalized_haystack:
            score += 0.12
        if entities.grade and entities.grade in normalized_haystack:
            score += 0.10
        if entities.brand and product.brand == entities.brand:
            score += 0.25
        if any(token and token in normalized_haystack for token in query.split()):
            score += 0.10
        if score >= 0.55:
            scored.append((score, product))
    scored.sort(key=lambda item: item[0], reverse=True)
    return [product for _, product in scored[:5]]


def detect_brand(normalized: str) -> str | None:
    for alias, brand in BRAND_ALIASES.items():
        if alias in normalized:
            return brand
    tokens = normalized.split()
    for token in tokens:
        for alias, brand in BRAND_ALIASES.items():
            if len(alias) >= 5 and SequenceMatcher(None, token, alias).ratio() >= 0.78:
                return brand
    return None


def detect_weight(normalized: str) -> int | None:
    match = re.search(r"\b(5|10|25)\s*(?:кг|kg|кило|килограмм)", normalized)
    if match:
        return int(match.group(1))
    if any(word in normalized for word in FLOUR_WORDS):
        if re.search(r"\b(5|10|25)\s*(?:мешков|мешка|мешок|меш)\b", normalized):
            return None
        bare_match = re.search(r"\b(5|10|25)\b", normalized)
        if bare_match:
            return int(bare_match.group(1))
    return None


def detect_grade(normalized: str) -> str | None:
    if any(token in normalized for token in ("в/с", "вс", "высший сорт", "высшего сорта")):
        return "в/с"
    if any(token in normalized for token in ("1с", "1 с", "первый сорт", "первого сорта")):
        return "1с"
    return None


def detect_quantity(normalized: str) -> tuple[float, str] | None:
    match = re.search(r"\b(\d+(?:[.,]\d+)?)\s*(мешков|мешка|мешок|меш|ящиков|ящика|ящик|коробок|коробка|box|bags?|sacks?|кг|kg)\b", normalized)
    if not match:
        return None
    value = float(match.group(1).replace(",", "."))
    unit = normalize_unit(match.group(2))
    return value, unit


def detect_bare_quantity(normalized: str) -> tuple[float, str] | None:
    if not re.fullmatch(r"\d+(?:[.,]\d+)?", normalized):
        return None
    return float(normalized.replace(",", ".")), "мешок"


def normalize_unit(unit: str) -> str:
    if unit.startswith("меш") or unit in {"bag", "bags", "sack", "sacks"}:
        return "мешок"
    if unit.startswith("ящ") or unit.startswith("короб") or unit == "box":
        return "ящик"
    return "кг"


def extract_budget_extended(normalized: str) -> float | None:
    if not any(marker in normalized for marker in BUDGET_MARKERS):
        return None
    compact_match = re.search(r"\b(\d+(?:[.,]\d+)?)\s*(?:к|тыс|тысяч)\b", normalized)
    if compact_match:
        return validate_budget(float(compact_match.group(1).replace(",", ".")) * 1000)
    marked_match = re.search(r"(?:бюджет|сумма|цена)?\s*(\d[\d\s]{2,})(?:\s*(?:₸|тг|тенге|kzt))", normalized)
    if marked_match:
        return validate_budget(float(marked_match.group(1).replace(" ", "")))
    if any(marker in normalized for marker in ("бюджет", "сумма", "цена")):
        legacy_budget = extract_budget(normalized)
        return validate_budget(legacy_budget)
    return None


def extract_phone(normalized: str) -> str | None:
    match = re.search(r"(?<!\d)(?:\+?7|8)?[\s(-]*(\d{3})[\s)-]*(\d{3})[\s-]*(\d{2})[\s-]*(\d{2})(?!\d)", normalized)
    if not match:
        return None
    return "+7" + "".join(match.groups())


def mask_phone_numbers(normalized: str) -> str:
    return re.sub(r"(?<!\d)(?:\+?7|8)?[\s(-]*\d{3}[\s)-]*\d{3}[\s-]*\d{2}[\s-]*\d{2}(?!\d)", " phone ", normalized)


def validate_budget(value: float | None) -> float | None:
    if value is None:
        return None
    if value < MIN_BUDGET_KZT or value > MAX_BUDGET_KZT:
        return None
    return value


def detect_ordinal_selection(normalized: str) -> int | None:
    stripped = normalized.strip()
    if re.search(r"\b(?:1|номер 1|первая|первую|первый|первое|перв(?:ая|ую|ый|ое) позици[яю]|1 позици[яю])\b", stripped):
        return 1
    if re.search(r"\b(?:2|номер 2|вторая|вторую|второй|второе|втор(?:ая|ую|ой|ое) позици[яю]|2 позици[яю])\b", stripped):
        return 2
    if re.search(r"\b(?:последн(?:ий|ее|яя|юю)|последняя позиция|последнюю позицию)\b", stripped):
        return -1
    return None


def extract_product_query(normalized: str, entities: ExtractedEntities) -> str | None:
    if entities.unknown_token:
        if entities.asks_flour:
            return f"мука {entities.unknown_token}"
        return entities.unknown_token
    if entities.brand:
        parts = [entities.brand]
        if entities.pack_weight_kg:
            parts.append(f"{entities.pack_weight_kg} кг")
        if entities.grade:
            parts.append(entities.grade)
        return " ".join(parts)
    for word in UNKNOWN_PRODUCT_WORDS:
        if word in normalized:
            return normalized
    if entities.asks_flour:
        return "мука"
    return None


def detect_unknown_known_category_token(normalized: str, entities: ExtractedEntities) -> str | None:
    if not entities.asks_flour:
        return None
    ignored = {
        "есть",
        "мука",
        "муки",
        "муку",
        "мучное",
        "мучная",
        "мне",
        "нужна",
        "нужно",
        "нужен",
        "надо",
        "интересует",
        "хочу",
        "хотел",
        "хотела",
        "мешок",
        "мешка",
        "мешков",
        "меш",
        "кг",
        "kg",
        "какая",
        "какую",
        "у",
        "вас",
        "в",
        "наличии",
        "цена",
        "сколько",
        "стоит",
    }
    known_alias_tokens = set()
    for alias in BRAND_ALIASES:
        known_alias_tokens.update(alias.split())
    for token in normalized.split():
        if token in ignored or token in known_alias_tokens or token.isdigit():
            continue
        if len(token) >= 4 and not detect_brand(token):
            return token
    return None
