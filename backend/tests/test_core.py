from app.db.models import Lead
from app.schemas import LoginRequest
from app.services.lead_logic import calculate_ai_score, detect_intent, extract_budget, extract_city


def test_intent_detection() -> None:
    assert detect_intent("Нужен оптовый прайс") == "price"
    assert detect_intent("Есть наличие?") == "stock"


def test_extractors() -> None:
    assert extract_city("Доставка в Астану") == "Астана"
    assert extract_budget("бюджет 300 000 тг") == 300000


def test_score_increases_with_fields() -> None:
    lead = Lead(client_id="c1", intent="price", city="Астана", estimated_budget=100000)
    assert calculate_ai_score(lead, has_phone=True) >= 70


def test_login_request_accepts_local_dev_admin_email() -> None:
    payload = LoginRequest(email=" admin@example.local ", password="password")

    assert payload.email == "admin@example.local"
