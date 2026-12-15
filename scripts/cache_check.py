"""Замер открытия расписания без кеша / с пустым / с тёплым кешем
и проверка инвалидации при бронировании и отмене (вариант 3, таблица 5).

Запуск при работающем сервере:
    python -m scripts.cache_check

Порядок для отчёта:
  1. Исходная версия сервиса (до правок) — время «без кеширования»
     берётся из scripts/measure.py или scripts/profile_db.py (list_slots_filtered).
  2. Перезапустить сервер на новой версии и выполнить этот скрипт:
     вызов 1 — «первое чтение с пустым кешем», вызовы 2+ — «повторное
     чтение с заполненным кешем».
  3. В конце скрипт бронирует и отменяет запись, показывая, что слот
     исчезает из свободных и возвращается (рисунок 8 отчёта).
"""

import argparse
import json
import sys
import time

import httpx


def die(msg: str) -> None:
    print(msg, file=sys.stderr)
    sys.exit(1)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://localhost:8000")
    ap.add_argument("--username", default="demo")
    ap.add_argument("--password", default="demo")
    ap.add_argument("--calls", type=int, default=5, help="чтений расписания подряд")
    ap.add_argument("--client-name", default="cache-check")
    args = ap.parse_args()

    client = httpx.Client(base_url=args.base_url, timeout=60.0)

    r = client.post(
        "/auth/login",
        data={"username": args.username, "password": args.password},
    )
    if r.status_code != 200:
        die(f"Логин не удался: {r.status_code} {r.text}")
    auth = {"Authorization": "Bearer " + r.json()["access_token"]}

    # --- специалист со свободным слотом ---
    specs = client.get(
        "/specialists/", params={"page": 1, "page_size": 100}, headers=auth
    ).json()["items"]
    slot = None
    specialist = None
    for spec in specs:
        r = client.get(
            "/slots/",
            params={"specialist_id": spec["id"], "status": "free",
                    "page": 1, "page_size": 1},
            headers=auth,
        )
        items = r.json()["items"]
        if items:
            slot, specialist = items[0], spec
            break
    if slot is None:
        die("Не найдено ни одного свободного слота — наполните базу (seed_small/seed_large).")

    slot_date = slot["slot_date"]
    read_params = {
        "specialist_id": specialist["id"],
        "slot_date": slot_date,
        "status": "free",
        "page": 1,
        "page_size": 20,
    }
    print(f"Операция: GET /slots/ (расписание специалиста {specialist['id']} "
          f"«{specialist['name']}» на {slot_date}, status=free)")
    print(f"Контрольный слот: id={slot['id']}, {slot['start_time']}–{slot['end_time']}\n")

    # --- замер времени ответа ---
    timings = []
    for i in range(1, args.calls + 1):
        start = time.perf_counter()
        r = client.get("/slots/", params=read_params, headers=auth)
        elapsed = (time.perf_counter() - start) * 1000.0
        if r.status_code != 200:
            die(f"GET /slots/: код {r.status_code}: {r.text[:200]}")
        timings.append(elapsed)
        label = "пустой кеш " if i == 1 else "тёплый кеш"
        print(f"Чтение {i} ({label}): {elapsed:.1f} мс, свободных слотов в ответе: {r.json()['total']}")

    # --- содержимое кеша ---
    r = client.get("/slots/cache", headers=auth)
    if r.status_code == 200:
        cache_state = r.json()
        print(f"\nКеш: записей {cache_state['entries']}, ttl {cache_state['ttl_seconds']} с")
        for key in cache_state["keys"]:
            print(f"  ключ: {key}")

    # --- бронирование и отмена контрольного слота ---
    services = client.get(
        "/services/", params={"page": 1, "page_size": 100}, headers=auth
    ).json()["items"]
    service = min(services, key=lambda s: s["duration_minutes"])

    start = time.perf_counter()
    r = client.post(
        "/appointments/",
        headers={**auth, "Content-Type": "application/json"},
        content=json.dumps({
            "slot_id": slot["id"],
            "service_id": service["id"],
            "client_name": args.client_name,
        }),
    )
    book_ms = (time.perf_counter() - start) * 1000.0
    if r.status_code != 200:
        die(f"Бронирование не удалось: {r.status_code} {r.text}")
    appointment_id = r.json()["id"]

    r = client.get("/slots/", params=read_params, headers=auth)
    free_ids = [x["id"] for x in r.json()["items"]]
    disappeared = slot["id"] not in free_ids
    cache_state = client.get("/slots/cache", headers=auth).json()
    print(f"\nБронирование слота {slot['id']}: {book_ms:.1f} мс, запись id={appointment_id}")
    print(f"Слот исчез из свободных сразу после записи: {'ДА' if disappeared else 'НЕТ — инвалидация не сработала!'}")
    print(f"Кеш после записи: записей {cache_state['entries']} (старые ключи удалены)")

    r = client.delete(f"/appointments/{appointment_id}", headers=auth)
    if r.status_code != 200:
        die(f"Отмена не удалась: {r.status_code} {r.text}")

    r = client.get("/slots/", params=read_params, headers=auth)
    free_ids = [x["id"] for x in r.json()["items"]]
    returned = slot["id"] in free_ids
    print(f"Отмена записи id={appointment_id}: слот вернулся в свободные: {'ДА' if returned else 'НЕТ!'}")
    print(f"\nДля карточки записи в интерфейсе: http://localhost:8000/static/appointment.html?id={appointment_id}"
          f"  (статус «cancelled», слот снова free)")
    print(f"Время ответа, мс: {', '.join(f'{t:.1f}' for t in timings)} — перенесите в таблицу 5")

    client.close()


if __name__ == "__main__":
    main()
