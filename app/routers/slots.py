from datetime import date
from fastapi import Query
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app import cache
from app.database import get_db
from app.models import Slot

from app.auth import get_current_user

router = APIRouter(
    prefix="/slots",
    tags=["Slots"]
)


def _slot_to_dict(slot: Slot) -> dict:
    return {
        "id": slot.id,
        "specialist_id": slot.specialist_id,
        "slot_date": slot.slot_date.isoformat(),
        "start_time": slot.start_time.isoformat(),
        "end_time": slot.end_time.isoformat(),
        "status": slot.status,
    }


@router.get("/")
def get_slots(
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=100),
    specialist_id: int | None = None,
    slot_date: date | None = None,
    status: str | None = None,
    db: Session = Depends(get_db),
    current_user = Depends(get_current_user)
):
    key = cache.make_key(specialist_id, slot_date, status, page, page_size)

    cached = cache.get(key)
    if cached is not None:
        return cached

    gen = cache.generation()  # до первого чтения слотов
    query = db.query(Slot)

    if specialist_id:
        query = query.filter(
            Slot.specialist_id == specialist_id
        )

    if slot_date:
        query = query.filter(
            Slot.slot_date == slot_date
        )

    if status:
        query = query.filter(
            Slot.status == status
        )

    total = query.count()

    slots = (
        query
        .order_by(Slot.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    payload = {
        "items": [_slot_to_dict(s) for s in slots],
        "page": page,
        "page_size": page_size,
        "total": total
    }
    cache.put(key, payload, gen)
    return payload


@router.get("/cache")
def view_cache(current_user = Depends(get_current_user)):
    """Просмотр содержимого кеша расписания (для отчёта)."""
    data = cache.contents()
    return {
        "ttl_seconds": cache.TTL_SECONDS,
        "entries": len(data),
        "keys": list(data.keys()),
        "values": data,
    }
