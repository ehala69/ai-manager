import asyncio

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.ai_manager.adapters.local_db import LocalDbStoreAdapter
from app.ai_manager.replies import build_v2_customer_reply
from app.ai_manager.schemas import AIManagerResult, ToolResult
from app.db.models import Base
from app.db.seed_catalog import seed_demo_catalog
from app.services.nlu import extract_entities, search_catalog


def make_seeded_db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    seed_demo_catalog(db)
    return db


def test_v2_catalog_adapter_searches_seeded_products() -> None:
    db = make_seeded_db()

    products = asyncio.run(LocalDbStoreAdapter(db).search_products("100pudov"))

    assert products
    assert any(product.id.startswith("100-pudov") for product in products)
    assert all(product.name for product in products)


def test_v2_catalog_adapter_get_product_by_id() -> None:
    db = make_seeded_db()
    products = asyncio.run(LocalDbStoreAdapter(db).search_products("100pudov"))

    product = asyncio.run(LocalDbStoreAdapter(db).get_product(products[0].id))

    assert product is not None
    assert product.id == products[0].id


def test_v2_reply_builder_lists_tool_result_options_without_inventing_terms() -> None:
    result = AIManagerResult(
        actions_executed=[
            ToolResult(
                tool="search_products",
                data={"products": [{"id": "p1", "name": "Known Product"}, {"id": "p2", "name": "Second Product"}]},
            )
        ]
    )

    reply = build_v2_customer_reply(result)

    assert "1. Known Product" in reply
    assert "2. Second Product" in reply
    assert "Какая позиция подходит?" in reply
    lowered = reply.lower()
    assert "discount" not in lowered
    assert "delivery" not in lowered
    assert "payment" not in lowered


def test_v2_reply_builder_unknown_product_does_not_invent() -> None:
    result = AIManagerResult(actions_executed=[ToolResult(tool="search_products", data={"products": []})])

    reply = build_v2_customer_reply(result)

    assert "Не нашел точных вариантов" in reply
    assert "Уточните" in reply


def test_entity_extraction_handles_russian_sales_message() -> None:
    entities = extract_entities("африканские бананы, 5 ящиков по 10кг, бюджет 50тыс, Алматы, +7 701 222 33 44")

    assert entities.product_query is not None
    assert entities.quantity_value == 5
    assert entities.quantity_unit == "ящик"
    assert entities.pack_weight_kg == 10
    assert entities.budget_kzt == 50000
    assert entities.city == "Алматы"
    assert entities.phone == "+77012223344"


def test_phone_number_is_not_budget() -> None:
    entities = extract_entities("+77051438610")

    assert entities.phone == "+77051438610"
    assert entities.budget_kzt is None


def test_bare_long_number_is_not_budget() -> None:
    entities = extract_entities("77051438610")

    assert entities.phone == "+77051438610"
    assert entities.budget_kzt is None


def test_budget_requires_marker_and_validation() -> None:
    assert extract_entities("бюджет 50тыс").budget_kzt == 50000
    assert extract_entities("бюджет 999999999999999 тг").budget_kzt is None


def test_typo_search_returns_known_catalog_options() -> None:
    db = make_seeded_db()
    result = search_catalog(db, "снежынка 25")

    assert 0.60 <= result.confidence < 0.85
    assert result.clarify_options
    assert all("Снежинка" in product.name for product in result.clarify_options)
