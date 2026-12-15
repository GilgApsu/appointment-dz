from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Specialist, Slot, Appointment

from app.auth import get_current_user

router = APIRouter(
    prefix="/summary",
    tags=["Summary"]
)


@router.get("/")
def get_summary(
    date_from: date = Query(...),
    date_to: date = Query(...),
    db: Session = Depends(get_db),
    current_user = Depends(get_current_user)
):
    # два агрегирующих запроса вместо трёх на каждого специалиста.
    # Слоты и записи считаются отдельно: слот могли бронировать и отменять
    # несколько раз, и при соединении в одном запросе он считался бы дважды.
    slot_filter = (
        Slot.slot_date >= date_from,
        Slot.slot_date <= date_to,
    )

    slot_totals = dict(
        db.query(Slot.specialist_id, func.count(Slot.id))
        .filter(*slot_filter)
        .group_by(Slot.specialist_id)
        .all()
    )

    appointment_stats = {
        row.specialist_id: row
        for row in (
            db.query(
                Slot.specialist_id.label("specialist_id"),
                func.count(Appointment.id)
                    .filter(Appointment.status == "active")
                    .label("booked_slots"),
                func.count(Appointment.id)
                    .filter(Appointment.status == "cancelled")
                    .label("cancelled_slots"),
            )
            .join(Slot, Appointment.slot_id == Slot.id)
            .filter(*slot_filter)
            .group_by(Slot.specialist_id)
            .all()
        )
    }

    specialists = db.query(Specialist).all()

    result = []

    for specialist in specialists:
        total_slots = slot_totals.get(specialist.id, 0)
        stats = appointment_stats.get(specialist.id)
        booked_slots = stats.booked_slots if stats else 0
        cancelled_slots = stats.cancelled_slots if stats else 0

        total_appointments = booked_slots + cancelled_slots

        cancellation_share = (
            cancelled_slots / total_appointments
            if total_appointments > 0
            else 0
        )

        result.append({
            "specialist_id": specialist.id,
            "specialist_name": specialist.name,
            "specialization": specialist.specialization,
            "total_slots": total_slots,
            "booked_slots": booked_slots,
            "cancelled_slots": cancelled_slots,
            "cancellation_share": round(cancellation_share, 4)
        })

    return {
        "date_from": date_from,
        "date_to": date_to,
        "items": result
    }
