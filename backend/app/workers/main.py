import argparse
import logging
import time

from sqlalchemy import select

from app.db.models import Lead, Message, SyncJob, SyncJobType, TelegramUpdate, TelegramUpdateStatus
from app.db.session import SessionLocal
from app.services.escalation import scan_stale_ai_handoffs
from app.services.followup_reminders import process_overdue_followups
from app.services.leads import save_inbound_message
from app.services.message_processing import process_customer_message
from app.services.notifications import handle_lead_take
from app.services.queue import queue_service
from app.services.sheets import sheets_service
from app.services.telegram import get_updates, parse_callback_update, parse_message_update

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def handle_inbound(payload: dict) -> None:
    with SessionLocal() as db:
        lead = db.get(Lead, payload["lead_id"])
        message = db.get(Message, payload["message_id"])
        if not lead or not message:
            logger.warning("inbound_missing payload=%s", payload)
            return
        process_customer_message(db, lead, message)


def handle_sync(payload: dict) -> None:
    with SessionLocal() as db:
        job = db.get(SyncJob, payload["job_id"])
        if not job:
            return
        if job.type == SyncJobType.sheets_import:
            sheets_service.run_import(db, job)
        else:
            sheets_service.run_export(db, job)


def handle_manager_notify(payload: dict) -> None:
    if payload.get("action") != "lead_take":
        logger.info("ignored_manager_notify payload=%s", payload)
        return
    lead_id = str(payload.get("data", "")).replace("lead_take:", "", 1)
    with SessionLocal() as db:
        handle_lead_take(db, lead_id, payload.get("telegram_user_id"), payload.get("name"))


def poll_telegram_once(offset: int | None) -> int | None:
    next_offset = offset
    for update in get_updates(offset=offset):
        update_id = str(update.get("update_id"))
        try:
            next_offset = int(update_id) + 1
            if should_skip_update(update_id):
                continue
            callback = parse_callback_update(update)
            parsed = parse_message_update(update)
            message_id = parsed.get("message_id") if parsed else None
            mark_update_processing(update_id, message_id)
            if callback and callback["data"].startswith("lead_take:"):
                queue_service.enqueue("manager_notify", {"action": "lead_take", **callback})
                mark_update_processed(update_id, message_id)
                continue
            if not parsed:
                mark_update_processed(update_id, message_id)
                continue
            with SessionLocal() as db:
                try:
                    lead, message, created = save_inbound_message(db, parsed)
                    if created:
                        queued = queue_service.enqueue("inbound_updates", {"lead_id": lead.id, "message_id": message.id})
                        if not queued:
                            process_customer_message(db, lead, message)
                    mark_update_processed(update_id, message_id)
                except Exception:
                    db.rollback()
                    raise
        except Exception as exc:
            logger.exception("telegram_update_failed update_id=%s error=%s", update_id, exc)
            mark_update_failed(update_id, None, str(exc))
            queue_service.enqueue("dead_letter", {"queue": "telegram_polling", "update_id": update_id, "error": str(exc)})
    return next_offset


def should_skip_update(update_id: str) -> bool:
    with SessionLocal() as db:
        existing = db.scalar(select(TelegramUpdate).where(TelegramUpdate.update_id == update_id))
        return existing is not None and existing.status in {TelegramUpdateStatus.processed, TelegramUpdateStatus.failed}


def mark_update_processing(update_id: str, message_id: str | None) -> None:
    with SessionLocal() as db:
        existing = db.scalar(select(TelegramUpdate).where(TelegramUpdate.update_id == update_id))
        if existing:
            if message_id and not existing.message_id:
                existing.message_id = message_id
            existing.status = TelegramUpdateStatus.processing
            existing.error = None
        else:
            db.add(TelegramUpdate(update_id=update_id, message_id=message_id, status=TelegramUpdateStatus.processing))
        db.commit()


def mark_update_processed(update_id: str, message_id: str | None) -> None:
    mark_update_status(update_id, message_id, TelegramUpdateStatus.processed, None)


def mark_update_failed(update_id: str, message_id: str | None, error: str) -> None:
    mark_update_status(update_id, message_id, TelegramUpdateStatus.failed, error[:2000])


def mark_update_status(update_id: str, message_id: str | None, status: TelegramUpdateStatus, error: str | None) -> None:
    with SessionLocal() as db:
        existing = db.scalar(select(TelegramUpdate).where(TelegramUpdate.update_id == update_id))
        if not existing:
            existing = TelegramUpdate(update_id=update_id, message_id=message_id)
            db.add(existing)
        if message_id and not existing.message_id:
            existing.message_id = message_id
        existing.status = status
        existing.error = error
        db.commit()


def run_once(queue: str) -> bool:
    payload = queue_service.dequeue(queue, timeout=1)
    if not payload:
        return False
    try:
        if queue == "inbound_updates":
            handle_inbound(payload)
        elif queue in {"sheets_import", "sheets_export"}:
            handle_sync(payload)
        elif queue == "manager_notify":
            handle_manager_notify(payload)
        else:
            logger.info("ignored_queue queue=%s payload=%s", queue, payload)
        return True
    except Exception as exc:
        logger.exception("job_failed queue=%s error=%s", queue, exc)
        queue_service.enqueue("dead_letter", {"queue": queue, "payload": payload, "error": str(exc)})
        return False


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--no-polling", action="store_true")
    args = parser.parse_args()
    queues = ["inbound_updates", "sheets_import", "sheets_export", "manager_notify"]
    offset: int | None = None
    last_stale_scan = 0.0
    last_followup_scan = 0.0
    while True:
        worked = any(run_once(queue) for queue in queues)
        now = time.monotonic()
        if now - last_stale_scan >= 60:
            with SessionLocal() as db:
                try:
                    worked = scan_stale_ai_handoffs(db) > 0 or worked
                except Exception as exc:
                    logger.exception("stale_escalation_scan_failed error=%s", exc)
            last_stale_scan = now
        if now - last_followup_scan >= 60:
            with SessionLocal() as db:
                try:
                    result = process_overdue_followups(db)
                    logger.info(
                        "followup_reminder_scan scanned=%s sent=%s errors=%s",
                        result["scanned"],
                        result["sent"],
                        result["errors"],
                    )
                    worked = result["sent"] > 0 or worked
                except Exception as exc:
                    logger.exception("followup_reminder_scan_failed error=%s", exc)
            last_followup_scan = now
        if not args.no_polling:
            new_offset = poll_telegram_once(offset)
            worked = worked or new_offset != offset
            offset = new_offset
        if args.once:
            return
        if not worked:
            time.sleep(1)


if __name__ == "__main__":
    main()
