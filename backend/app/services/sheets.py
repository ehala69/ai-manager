import json
from typing import Any

import httpx
from google.auth.transport.requests import Request
from google.oauth2.service_account import Credentials
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import (
    AiLog,
    Category,
    Client,
    Inventory,
    KnowledgeBase,
    KnowledgeType,
    Lead,
    Message,
    Price,
    Product,
    Setting,
    SyncJob,
    SyncJobStatus,
)


SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]


class SheetsService:
    def run_export(self, db: Session, job: SyncJob) -> SyncJob:
        job.status = SyncJobStatus.running
        db.commit()
        try:
            self.export_rows(db)
        except Exception as exc:
            job.status = SyncJobStatus.failed
            job.error = str(exc)
            db.commit()
            return job
        job.status = SyncJobStatus.success
        db.commit()
        return job

    def run_import(self, db: Session, job: SyncJob) -> SyncJob:
        job.status = SyncJobStatus.running
        db.commit()
        try:
            self.import_rows(db)
        except Exception as exc:
            job.status = SyncJobStatus.failed
            job.error = str(exc)
            db.commit()
            return job
        job.status = SyncJobStatus.success
        db.commit()
        return job

    def export_rows(self, db: Session) -> None:
        leads = db.scalars(select(Lead).order_by(Lead.created_at)).all()
        self._append(
            "leads",
            [
                [
                    lead.id,
                    lead.client_id,
                    lead.assigned_user_id or "",
                    lead.status.value,
                    lead.source,
                    lead.intent or "",
                    lead.city or "",
                    str(lead.estimated_budget or ""),
                    lead.ai_score,
                    lead.summary or "",
                    lead.created_at.isoformat(),
                    lead.updated_at.isoformat(),
                ]
                for lead in leads
            ],
        )

        clients = db.scalars(select(Client).order_by(Client.created_at)).all()
        self._append(
            "clients",
            [
                [c.id, c.telegram_user_id or "", c.telegram_chat_id or "", c.name or "", c.phone or "", c.company_name or "", c.city or "", c.client_type or "", c.created_at.isoformat()]
                for c in clients
            ],
        )

        ai_logs = db.scalars(select(AiLog).order_by(AiLog.created_at)).all()
        self._append(
            "ai_logs",
            [[log.id, log.lead_id or "", log.model, log.prompt_version, log.input_tokens or "", log.output_tokens or "", log.latency_ms or "", log.error_code or "", log.created_at.isoformat()] for log in ai_logs],
        )

        messages = db.scalars(select(Message).order_by(Message.created_at)).all()
        self._append(
            "messages",
            [[m.id, m.lead_id or "", m.client_id or "", m.direction.value, m.text, m.intent or "", m.telegram_update_id or "", m.telegram_message_id or "", m.created_at.isoformat()] for m in messages],
        )

    def import_rows(self, db: Session) -> None:
        for row in self._read_table("categories"):
            name = row.get("name")
            if not name:
                continue
            category = db.scalar(select(Category).where(Category.name == name)) or Category(name=name)
            category.parent_id = row.get("parent_id") or None
            db.add(category)

        for row in self._read_table("products"):
            sku = row.get("sku")
            name = row.get("name")
            if not sku or not name:
                continue
            product = db.scalar(select(Product).where(Product.sku == sku)) or Product(sku=sku, name=name)
            product.name = name
            product.unit = row.get("unit") or None
            product.description = row.get("description") or None
            product.is_active = (row.get("is_active") or "true").lower() != "false"
            db.add(product)

        db.flush()
        products_by_sku = {p.sku: p for p in db.scalars(select(Product)).all()}
        for row in self._read_table("inventory"):
            product = products_by_sku.get(row.get("sku", ""))
            if not product:
                continue
            inventory = Inventory(product_id=product.id, warehouse=row.get("warehouse") or "", qty_available=float(row.get("qty_available") or 0), lead_time_days=int(row["lead_time_days"]) if row.get("lead_time_days") else None)
            db.add(inventory)

        for row in self._read_table("prices"):
            product = products_by_sku.get(row.get("sku", ""))
            if not product or not row.get("price"):
                continue
            db.add(
                Price(
                    product_id=product.id,
                    min_qty=float(row.get("min_qty") or 1),
                    price=float(row["price"]),
                    currency=row.get("currency") or "KZT",
                )
            )

        for row in self._read_table("knowledge_base"):
            title = row.get("title")
            content = row.get("content")
            if not title or not content:
                continue
            kb_type = row.get("type") if row.get("type") in KnowledgeType._value2member_map_ else "faq"
            db.add(KnowledgeBase(type=KnowledgeType(kb_type), title=title, content=content, is_active=(row.get("is_active") or "true").lower() != "false"))

        for row in self._read_table("settings"):
            key = row.get("key")
            value = row.get("value")
            if key is None or value is None:
                continue
            setting = db.get(Setting, key) or Setting(key=key, value=value)
            setting.value = value
            setting.description = row.get("description") or None
            db.add(setting)
        db.commit()

    def _read_table(self, tab: str) -> list[dict[str, str]]:
        values = self._request("GET", f"/values/{tab}!A:Z").get("values", [])
        if len(values) < 2:
            return []
        headers = [str(header).strip() for header in values[0]]
        return [dict(zip(headers, [str(value) for value in row])) for row in values[1:]]

    def _append(self, tab: str, values: list[list[Any]]) -> None:
        if not values:
            return
        self._request(
            "POST",
            f"/values/{tab}!A:Z:append",
            params={"valueInputOption": "USER_ENTERED", "insertDataOption": "INSERT_ROWS"},
            json_body={"majorDimension": "ROWS", "values": values},
        )

    def _request(self, method: str, path: str, params: dict[str, str] | None = None, json_body: dict | None = None) -> dict:
        settings = get_settings()
        if not settings.google_sheets_spreadsheet_id or not settings.google_service_account_json:
            raise RuntimeError("Google Sheets is not configured")
        credentials = self._credentials(settings.google_service_account_json)
        credentials.refresh(Request())
        url = f"https://sheets.googleapis.com/v4/spreadsheets/{settings.google_sheets_spreadsheet_id}{path}"
        response = httpx.request(
            method,
            url,
            params=params,
            json=json_body,
            headers={"Authorization": f"Bearer {credentials.token}"},
            timeout=30,
        )
        response.raise_for_status()
        return response.json()

    def _credentials(self, source: str) -> Credentials:
        try:
            info = json.loads(source)
        except json.JSONDecodeError:
            with open(source, "r", encoding="utf-8") as handle:
                info = json.load(handle)
        return Credentials.from_service_account_info(info, scopes=SCOPES)


sheets_service = SheetsService()
