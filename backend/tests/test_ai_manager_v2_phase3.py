import asyncio

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.ai_manager.adapters.local_db import LocalDbStoreAdapter
from app.ai_manager.memory.repository import ConversationMemoryRepository
from app.ai_manager.replies import build_v2_customer_reply
from app.ai_manager.schemas import AIAction, AIDecision, AIManagerResult, ConversationMemorySnapshot, ConversationStage, PresentedOption
from app.ai_manager.tools.context import ToolContext
from app.ai_manager.tools.defaults import register_phase3_tools
from app.ai_manager.tools.leads import save_customer_contact, save_quantity
from app.ai_manager.tools.products import list_brands, search_products, select_presented_option
from app.ai_manager.tools.registry import ToolRegistry
from app.ai_manager.validators.action_validator import ActionValidator
from app.db.models import Base, Client, Product
from app.db.seed_catalog import seed_demo_catalog


def make_db(seed_catalog: bool = True):
    """Create an in-memory DB for Phase 3 adapter/tool tests."""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    if seed_catalog:
        seed_demo_catalog(db)
    return db


def make_client(db) -> Client:
    """Create a client fixture without invoking production Telegram flow."""
    client = Client(id="client-phase3", telegram_user_id="42", telegram_chat_id="42", name="Buyer")
    db.add(client)
    db.commit()
    return client


def make_context(db, client: Client, memory: ConversationMemorySnapshot) -> ToolContext:
    """Build a ToolContext for direct V2 tool execution."""
    return ToolContext(
        db=db,
        lead_id="lead-phase3",
        client_id=client.id,
        memory=memory,
        store=LocalDbStoreAdapter(db),
        request_metadata={"test": "phase3"},
    )


def test_local_db_search_products_returns_seeded_product_dtos() -> None:
    """LocalDbStoreAdapter searches seeded active products as ProductDTOs."""
    db = make_db()

    products = asyncio.run(LocalDbStoreAdapter(db).search_products("100 Пудов 10 кг"))

    assert products
    assert any(product.id == "100-pudov-10-1s" for product in products)
    assert all(product.name for product in products)


def test_local_db_get_product_by_id_returns_product_dto() -> None:
    """LocalDbStoreAdapter resolves active products by id."""
    db = make_db()

    product = asyncio.run(LocalDbStoreAdapter(db).get_product("100-pudov-10-1s"))

    assert product is not None
    assert product.id == "100-pudov-10-1s"
    assert product.name == "100 Пудов 10кг 1с"


def test_local_db_get_product_by_slug_when_slug_exists() -> None:
    """LocalDbStoreAdapter resolves by slug after id and sku."""
    db = make_db(seed_catalog=False)
    db.add(Product(id="custom-id", sku="custom-sku", slug="custom-slug", name="Custom Flour", is_active=True))
    db.commit()

    product = asyncio.run(LocalDbStoreAdapter(db).get_product("custom-slug"))

    assert product is not None
    assert product.id == "custom-id"
    assert product.sku == "custom-sku"


def test_local_db_check_stock_returns_unknown_quantity_for_active_product_without_inventory() -> None:
    """Stock check treats active products without inventory rows as available with unknown quantity."""
    db = make_db()

    stock = asyncio.run(LocalDbStoreAdapter(db).check_stock("100-pudov-10-1s"))

    assert stock.available is True
    assert stock.quantity is None


def test_search_products_paginates_catalog_and_remembers_displayed_options() -> None:
    """search_products returns one display page and stores only currently visible options."""
    db = make_db()
    client = make_client(db)
    context = make_context(db, client, ConversationMemorySnapshot())

    result = asyncio.run(search_products({"query": "", "filters": {"limit": 5}}, context))
    db.commit()
    loaded = ConversationMemoryRepository(db).load(client.id)

    assert result.data["count"] == 5
    assert result.data["has_more"] is True
    assert result.data["next_offset"] == 5
    assert len(loaded.last_presented_options) == 5
    assert loaded.last_tool_results[0].data["next_offset"] == 5
    assert "Могу показать ещё варианты." in build_v2_customer_reply(AIManagerResult(actions_executed=[result]))


def test_search_products_next_page_uses_offset_for_other_products() -> None:
    """A following catalog page starts from the requested offset."""
    db = make_db()
    client = make_client(db)
    context = make_context(db, client, ConversationMemorySnapshot())

    first = asyncio.run(search_products({"query": "", "filters": {"offset": 0, "limit": 5}}, context))
    second_context = make_context(db, client, ConversationMemoryRepository(db).load(client.id))
    second = asyncio.run(search_products({"query": "", "filters": {"offset": 5, "limit": 5}}, second_context))

    assert first.data["products"][0]["id"] != second.data["products"][0]["id"]
    assert second.data["offset"] == 5
    assert build_v2_customer_reply(AIManagerResult(actions_executed=[second])).startswith("Есть ещё варианты:")


def test_list_brands_returns_active_catalog_brands() -> None:
    """list_brands returns brand names from active products without inventing them."""
    db = make_db()
    client = make_client(db)
    context = make_context(db, client, ConversationMemorySnapshot())

    result = asyncio.run(list_brands({}, context))
    reply = build_v2_customer_reply(AIManagerResult(actions_executed=[result]))

    brand_names = {brand["name"] for brand in result.data["brands"]}
    assert {"100 Пудов", "Дамир", "Цесна"}.issubset(brand_names)
    assert "В каталоге есть бренды:" in reply
    assert "100 Пудов" in reply


def test_select_presented_option_stores_product_and_collecting_quantity_stage() -> None:
    """select_presented_option persists selected product and moves to quantity collection."""
    db = make_db()
    client = make_client(db)
    memory = ConversationMemorySnapshot(
        stage=ConversationStage.choosing_product,
        last_presented_options=[
            PresentedOption(index=1, id="100-pudov-10-1s", title="100 Пудов 10кг 1с"),
            PresentedOption(index=2, id="snezhinka-10-vs", title="Снежинка 10кг в/с"),
        ],
    )
    context = make_context(db, client, memory)

    result = asyncio.run(select_presented_option({"option_index": 1}, context))
    db.commit()
    loaded = ConversationMemoryRepository(db).load(client.id)

    assert result.ok is True
    assert loaded.selected_product_id == "100-pudov-10-1s"
    assert loaded.selected_product_name == "100 Пудов 10кг 1с"
    assert loaded.stage == ConversationStage.collecting_quantity


def test_save_quantity_persists_selected_quantity() -> None:
    """save_quantity persists the free-text quantity in V2 memory."""
    db = make_db()
    client = make_client(db)
    context = make_context(db, client, ConversationMemorySnapshot())

    asyncio.run(save_quantity({"quantity": "5 мешков"}, context))
    db.commit()
    loaded = ConversationMemoryRepository(db).load(client.id)

    assert loaded.selected_quantity == "5 мешков"


def test_save_customer_contact_preserves_existing_order_draft_keys() -> None:
    """save_customer_contact merges contact data without replacing other order draft keys."""
    db = make_db()
    client = make_client(db)
    memory = ConversationMemorySnapshot(order_draft={"source": "test", "items": [{"id": "100-pudov-10-1s"}], "customer_contact": {"telegram": "@buyer"}})
    context = make_context(db, client, memory)

    asyncio.run(save_customer_contact({"contact": {"phone": "+77051438610"}}, context))
    db.commit()
    loaded = ConversationMemoryRepository(db).load(client.id)

    assert loaded.order_draft["source"] == "test"
    assert loaded.order_draft["items"] == [{"id": "100-pudov-10-1s"}]
    assert loaded.order_draft["customer_contact"] == {"telegram": "@buyer", "phone": "+77051438610"}


def test_create_order_draft_validation_fails_without_contact() -> None:
    """Validator blocks create_order_draft until selected product, quantity, and contact exist."""
    db = make_db()
    registry = ToolRegistry()
    registry.register("create_order_draft", _dummy_tool)
    decision = AIDecision(confidence=0.9, actions=[AIAction(tool="create_order_draft")])
    memory = ConversationMemorySnapshot(selected_product_id="100-pudov-10-1s", selected_quantity="5 мешков")

    result = ActionValidator(registry, db=db).validate(decision, memory)

    assert result.ok is False
    assert any(error.code == "missing_customer_contact" for error in result.errors)


def test_validator_rejects_unknown_product_id() -> None:
    """Validator rejects product IDs that do not resolve to active products."""
    db = make_db()
    registry = ToolRegistry()
    registry.register("check_stock", _dummy_tool)
    decision = AIDecision(confidence=0.8, actions=[AIAction(tool="check_stock", args={"product_id": "missing-product"})])

    result = ActionValidator(registry, db=db).validate(decision, ConversationMemorySnapshot())

    assert result.ok is False
    assert any(error.code == "unknown_product_id" for error in result.errors)


def test_phase3_registered_tools_exclude_future_order_and_summary_tools() -> None:
    """Phase 3 registration excludes create_order_draft and update_lead_summary."""
    registry = register_phase3_tools(ToolRegistry())

    assert registry.has("list_brands")
    assert registry.has("search_products")
    assert registry.has("get_product_details")
    assert registry.has("select_presented_option")
    assert registry.has("check_stock")
    assert registry.has("save_quantity")
    assert registry.has("save_customer_contact")
    assert not registry.has("create_order_draft")
    assert not registry.has("update_lead_summary")


async def _dummy_tool(args, context):
    """No-op async tool for validator registration."""
    return {"ok": True, "args": args, "context": context}
