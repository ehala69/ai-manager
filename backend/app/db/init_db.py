from sqlalchemy import select

from app.core.config import get_settings
from app.core.security import hash_password
from app.db.models import Setting, User, UserRole
from app.db.seed_catalog import seed_demo_catalog
from app.db.session import Base, SessionLocal, engine


def init_db() -> None:
    settings = get_settings()
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        if settings.app_env == "development" and settings.seed_dev_admin:
            admin_email = settings.effective_local_admin_email
            admin_password = settings.effective_local_admin_password
            admin = db.scalar(select(User).where(User.email == admin_email))
            if not admin:
                db.add(
                    User(
                        name="Local Admin",
                        email=admin_email,
                        password_hash=hash_password(admin_password),
                        role=UserRole.admin,
                    )
                )
            else:
                admin.password_hash = hash_password(admin_password)
                admin.role = UserRole.admin
                admin.is_active = True
        defaults = {
            "moq": ("50000", "Minimum order amount in KZT"),
            "delivery_terms": ("Delivery across Kazakhstan. City is captured in the lead.", "Delivery text"),
            "payment_terms": ("Payment terms are confirmed by a manager.", "Payment text"),
            "handoff_score": ("70", "AI Score threshold for manager handoff"),
        }
        for key, (value, description) in defaults.items():
            if not db.get(Setting, key):
                db.add(Setting(key=key, value=value, description=description))
        db.commit()
        if settings.seed_demo_catalog:
            seed_demo_catalog(db)


if __name__ == "__main__":
    init_db()
