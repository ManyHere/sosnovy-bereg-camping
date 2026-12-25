import sqlite3
from datetime import date, timedelta
import pytest

from db import queries


def _iso(days_ahead):
    return (date.today() + timedelta(days=days_ahead)).isoformat()


def test_schema_objects_created(db_conn):
    overview = queries.get_schema_overview(db_conn)
    assert len(overview["tables"]) == 13
    assert len(overview["views"]) == 4
    assert len(overview["triggers"]) == 8


def test_booking_overlap_trigger_and_back_to_back(db_conn):
    d1, d2, d3 = _iso(30), _iso(33), _iso(36)
    first_id = queries.create_booking(db_conn, 2, 1, d1, d2, 2, "", [], [])
    assert first_id > 0

    with pytest.raises(sqlite3.IntegrityError, match="уже занята"):
        queries.create_booking(db_conn, 3, 1, _iso(31), _iso(34), 2, "", [], [])

    # Заезд в день выезда предыдущего гостя разрешён.
    second_id = queries.create_booking(db_conn, 3, 1, d2, d3, 2, "", [], [])
    assert second_id > first_id

    # Отменённая бронь не должна блокировать те же даты.
    db_conn.execute("UPDATE bookings SET status = 'cancelled' WHERE id = ?", (first_id,))
    db_conn.commit()
    rebooked_id = queries.create_booking(db_conn, 4, 1, d1, d2, 2, "", [], [])
    assert rebooked_id > second_id


def test_capacity_and_maintenance_triggers(db_conn):
    d1, d2 = _iso(45), _iso(47)
    with pytest.raises(sqlite3.IntegrityError, match="вместимость"):
        queries.create_booking(db_conn, 2, 1, d1, d2, 10, "", [], [])

    # Локация id=5 (Ш-02) находится в статусе maintenance в тестовых данных.
    with pytest.raises(sqlite3.IntegrityError, match="обслуживании"):
        queries.create_booking(db_conn, 2, 5, d1, d2, 2, "", [], [])


def test_total_price_recalc_triggers(db_conn):
    d1, d2, d3 = _iso(50), _iso(53), _iso(54)
    # Домик id=1: 6800/ночь, снаряжение id=3: 350/сут, услуга id=2: 450/вязка.
    booking_id = queries.create_booking(db_conn, 2, 1, d1, d2, 2, "", [(3, 1)], [(2, 2)])

    def current_total():
        return db_conn.execute(
            "SELECT total_price FROM bookings WHERE id = ?", (booking_id,)
        ).fetchone()["total_price"]

    assert current_total() == 3 * 6800 + 3 * 1 * 350 + 2 * 450

    # Удаление снаряжения пересчитывает total_price триггером trg_be_recalc_delete.
    db_conn.execute("DELETE FROM booking_equipment WHERE booking_id = ?", (booking_id,))
    db_conn.commit()
    assert current_total() == 3 * 6800 + 2 * 450

    # Продление выезда на 1 ночь пересчитывает total_price триггером trg_bookings_recalc_update.
    db_conn.execute("UPDATE bookings SET check_out = ? WHERE id = ?", (d3, booking_id))
    db_conn.commit()
    assert current_total() == 4 * 6800 + 2 * 450


def test_equipment_stock_limit_rolls_back_booking(db_conn):
    d1, d2 = _iso(60), _iso(62)
    before = db_conn.execute("SELECT COUNT(*) FROM bookings").fetchone()[0]
    with pytest.raises(ValueError, match="Недостаточно снаряжения"):
        queries.create_booking(db_conn, 2, 1, d1, d2, 2, "", [(5, 99)], [])
    after = db_conn.execute("SELECT COUNT(*) FROM bookings").fetchone()[0]
    assert after == before
