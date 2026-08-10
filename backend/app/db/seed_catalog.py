import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.data.demo_catalog import DEMO_CATEGORY, DEMO_PRODUCTS
from app.db.models import Category, Price, Product


def seed_demo_catalog(db: Session) -> None:
    category = db.get(Category, DEMO_CATEGORY["id"])
    if not category:
        category = Category(id=DEMO_CATEGORY["id"], name=DEMO_CATEGORY["name"])
        db.add(category)
        db.flush()
    else:
        category.name = DEMO_CATEGORY["name"]

    for item in DEMO_PRODUCTS:
        product = db.get(Product, item["slug"]) or db.scalar(select(Product).where(Product.slug == item["slug"]))
        if not product:
            product = Product(id=item["slug"], sku=item["slug"], slug=item["slug"])
            db.add(product)
        product.name = item["name"]
        product.category_id = category.id
        product.brand = item["brand"]
        product.weight_kg = item["weight_kg"]
        product.grade = item["grade"]
        product.price_kzt = item["price_kzt"]
        product.unit = "мешок"
        product.description = build_description(item)
        product.aliases = json.dumps(build_aliases(item), ensure_ascii=False)
        product.search_text = build_search_text(item)
        product.is_demo = True
        product.is_active = True
        db.flush()

        price = db.scalar(select(Price).where(Price.product_id == product.id, Price.min_qty == 1))
        if not price:
            price = Price(product_id=product.id, min_qty=1)
            db.add(price)
        price.price = item["price_kzt"]
        price.currency = "KZT"
    db.commit()


def build_description(item: dict) -> str:
    grade = f", сорт {item['grade']}" if item.get("grade") else ""
    return f"Мука {item['brand']}, фасовка {item['weight_kg']} кг{grade}, цена {item['price_kzt']} KZT за мешок."


def build_aliases(item: dict) -> list[str]:
    brand_aliases = {
        "Снежинка": ["snezhinka", "снежынка"],
        "Мастер": ["master"],
        "Цесна": ["cesna", "tsesna"],
        "Дамир": ["damir"],
        "Добрая": ["dobraya"],
        "Пионер": ["pioner", "pioneer"],
        "100 Пудов": ["сто пудов", "100 pudov", "100pudov"],
    }
    grade_aliases = {"в/с": ["вс", "высший сорт", "высшего сорта"], "1с": ["1 с", "первый сорт", "первого сорта"]}
    aliases = list(brand_aliases.get(item["brand"], []))
    aliases += [f"{item['weight_kg']} кг", f"{item['weight_kg']}kg", f"{item['weight_kg']} кило"]
    aliases += grade_aliases.get(item.get("grade"), [])
    return aliases


def build_search_text(item: dict) -> str:
    parts = [
        item["name"],
        "мука",
        item["brand"],
        str(item["weight_kg"]),
        f"{item['weight_kg']} кг",
        item.get("grade") or "",
        *build_aliases(item),
    ]
    return " ".join(part for part in parts if part).lower().replace("ё", "е")
