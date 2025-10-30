import json, os
from models import SessionLocal, User, Event
from sqlalchemy import select
from datetime import datetime, timedelta

# Ortam değişkenlerinden kredi ayarları
COST_PER_PAGE = int(os.getenv("COST_PER_PAGE", "3"))
DEFAULT_CREDITS = int(os.getenv("DEFAULT_CREDITS", "50"))

# Aylık kredi yenileme
def ensure_monthly_renew(user: User):
    now = datetime.utcnow()
    if user.renew_at and now >= user.renew_at:
        user.credits = max(user.credits, 0) + DEFAULT_CREDITS
        user.renew_at = now + timedelta(days=30)

# Sayfa başına kredi düşme
def charge_for_pages(user: User, page_count: int, meta: dict | None = None):
    cost = page_count * COST_PER_PAGE
    if user.credits < cost:
        raise ValueError("INSUFFICIENT_CREDITS")
    user.credits -= cost

    e = Event(
        user_id=user.id,
        name="pdf_summarize",
        quantity=page_count,
        unit_cost=COST_PER_PAGE,
        meta=json.dumps(meta or {})
    )

    db = SessionLocal()
    try:
        db.add(e)
        db.merge(user)
        db.commit()
    finally:
        db.close()

    return cost
