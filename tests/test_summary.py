"""Сводка: слот, который бронировали и отменяли несколько раз, считается один раз."""

from datetime import date, time

from app.models import Appointment, Service, Slot, Specialist


def test_summary_counts_rebooked_slot_once(client, db_session):
    specialist = Specialist(name="Иванов Иван", specialization="Терапевт")
    service = Service(name="Консультация", duration_minutes=30)
    db_session.add_all([specialist, service])
    db_session.commit()

    slot = Slot(
        specialist_id=specialist.id,
        slot_date=date(2026, 1, 15),
        start_time=time(9, 0),
        end_time=time(9, 30),
        status="free",
    )
    db_session.add(slot)
    db_session.commit()

    # один и тот же слот: две отменённые записи и одна действующая
    for status in ("cancelled", "cancelled", "active"):
        db_session.add(Appointment(
            slot_id=slot.id, service_id=service.id,
            client_name="Клиент", status=status,
        ))
    db_session.commit()

    response = client.get(
        "/summary/",
        params={"date_from": "2026-01-01", "date_to": "2026-12-31"},
    )
    assert response.status_code == 200
    item = response.json()["items"][0]
    assert item["total_slots"] == 1
    assert item["booked_slots"] == 1
    assert item["cancelled_slots"] == 2
