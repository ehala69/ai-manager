import re

from app.db.models import Lead


INTENT_KEYWORDS: list[tuple[str, tuple[str, ...]]] = [
    ("price", ("прайс", "цена", "стоимость", "price")),
    ("stock", ("налич", "остат", "stock")),
    ("delivery", ("достав", "город", "астана", "алматы", "шымкент")),
    ("manager", ("менеджер", "оператор", "человек")),
    ("order_request", ("заяв", "заказ", "купить", "нужно", "интересует")),
]


def detect_intent(text: str) -> str:
    lowered = text.lower()
    for intent, keywords in INTENT_KEYWORDS:
        if any(keyword in lowered for keyword in keywords):
            return intent
    return "unknown"


def extract_city(text: str) -> str | None:
    aliases = {
        "Астана": ("астана", "астану", "астане"),
        "Алматы": ("алматы",),
        "Шымкент": ("шымкент", "шымкенте"),
        "Караганда": ("караганда", "караганде", "караганды"),
        "Костанай": ("костанай", "костанае"),
        "Павлодар": ("павлодар", "павлодаре"),
    }
    lowered = text.lower()
    for city, forms in aliases.items():
        if any(form in lowered for form in forms):
            return city
    return None


def extract_budget(text: str) -> float | None:
    match = re.search(r"(\d[\d\s]{3,})(?:\s*(?:₸|тг|тенге|kzt))?", text.lower())
    if not match:
        return None
    return float(match.group(1).replace(" ", ""))


def calculate_ai_score(lead: Lead, has_phone: bool = False) -> int:
    score = 15
    if lead.intent in {"price", "stock", "order_request"}:
        score += 20
    if lead.city:
        score += 15
    if lead.estimated_budget:
        score += 20 if float(lead.estimated_budget) >= 50_000 else 10
    if has_phone:
        score += 20
    status = getattr(lead.status, "value", lead.status)
    if status in {"handoff", "qualified"}:
        score += 10
    return min(score, 100)

