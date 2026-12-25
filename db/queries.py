from datetime import date


def validate_date_range(check_in, check_out):
    raw_in = (check_in or "").strip()
    raw_out = (check_out or "").strip()
    if not raw_in and not raw_out:
        return None, None
    if not raw_in or not raw_out:
        raise ValueError("Укажите обе даты: заезд и выезд.")
    try:
        d_in = date.fromisoformat(raw_in)
        d_out = date.fromisoformat(raw_out)
    except ValueError:
        raise ValueError("Некорректный формат дат. Используйте ГГГГ-ММ-ДД.")
    if d_out <= d_in:
        raise ValueError("Дата выезда должна быть позже даты заезда.")
    return d_in.isoformat(), d_out.isoformat()


def format_db_error(exc):
    text = str(exc)
    if "UNIQUE constraint failed: users.email" in text:
        return "Пользователь с таким email уже зарегистрирован."
    if "UNIQUE constraint failed: spots.code" in text:
        return "Локация с таким кодом уже существует."
    if "UNIQUE constraint failed: reviews.booking_id" in text:
        return "Отзыв по этому бронированию уже оставлен."
    if "CHECK constraint failed" in text or "NOT NULL constraint failed" in text:
        return "Проверьте корректность введённых данных."
    if "FOREIGN KEY constraint failed" in text:
        return "Выбрана несуществующая связанная запись."
    return text


def get_zones_with_stats(conn):
    return conn.execute(
        """
        SELECT z.*, va.total_spots, va.active_spots, va.bookings_count, va.total_revenue, va.avg_rating
        FROM zones z
        JOIN v_zone_analytics va ON va.id = z.id
        ORDER BY z.distance_to_water ASC
        """
    ).fetchall()


def get_amenities(conn):
    return conn.execute("SELECT * FROM amenities ORDER BY category, name").fetchall()


def get_spot_types(conn):
    return conn.execute("SELECT * FROM spot_types ORDER BY category, id").fetchall()


def get_spots(
    conn,
    category=None,
    zone_id=None,
    spot_type_id=None,
    guests=None,
    amenity_ids=None,
    check_in=None,
    check_out=None,
    include_maintenance=False,
):
    sql = ["SELECT * FROM v_spots_catalog WHERE 1=1"]
    params = []

    if not include_maintenance:
        sql.append("AND status = 'available'")

    if category in ("cabin", "pitch"):
        sql.append("AND type_category = ?")
        params.append(category)

    if zone_id:
        sql.append("AND zone_id = ?")
        params.append(zone_id)

    if spot_type_id:
        sql.append("AND spot_type_id = ?")
        params.append(spot_type_id)

    if guests and guests > 0:
        sql.append("AND capacity >= ?")
        params.append(guests)

    if amenity_ids:
        placeholders = ",".join("?" for _ in amenity_ids)
        sql.append(
            f"""
            AND id IN (
                SELECT spot_id
                FROM spot_amenities
                WHERE amenity_id IN ({placeholders})
                GROUP BY spot_id
                HAVING COUNT(DISTINCT amenity_id) = ?
            )
            """
        )
        params.extend(amenity_ids)
        params.append(len(amenity_ids))

    valid_in, valid_out = None, None
    if check_in and check_out:
        try:
            valid_in, valid_out = validate_date_range(check_in, check_out)
        except ValueError:
            valid_in, valid_out = None, None

    if valid_in and valid_out:
        # Исключаем локации с пересечением по полуинтервалу [check_in, check_out):
        # заезд в день выезда предыдущего гостя считается свободным.
        sql.append(
            """
            AND NOT EXISTS (
                SELECT 1
                FROM bookings b
                WHERE b.spot_id = v_spots_catalog.id
                  AND b.status != 'cancelled'
                  AND date(?) < date(b.check_out)
                  AND date(?) > date(b.check_in)
            )
            """
        )
        params.extend([valid_in, valid_out])

    sql.append("ORDER BY type_category ASC, price_per_night ASC")
    return conn.execute("\n".join(sql), params).fetchall()


def get_spot_detail(conn, spot_id):
    spot = conn.execute("SELECT * FROM v_spots_catalog WHERE id = ?", (spot_id,)).fetchone()
    if not spot:
        return None

    amenities = conn.execute(
        """
        SELECT a.id, a.name, a.category
        FROM amenities a
        JOIN spot_amenities sa ON sa.amenity_id = a.id
        WHERE sa.spot_id = ?
        ORDER BY a.category, a.name
        """,
        (spot_id,),
    ).fetchall()

    booked_ranges = conn.execute(
        """
        SELECT check_in, check_out, status
        FROM bookings
        WHERE spot_id = ?
          AND status != 'cancelled'
          AND date(check_out) >= date('now', 'localtime')
        ORDER BY check_in ASC
        """,
        (spot_id,),
    ).fetchall()

    reviews = conn.execute(
        """
        SELECT r.id, r.rating, r.comment, r.created_at, u.full_name
        FROM reviews r
        JOIN users u ON u.id = r.user_id
        WHERE r.spot_id = ?
        ORDER BY r.created_at DESC
        """,
        (spot_id,),
    ).fetchall()

    return {
        "spot": spot,
        "amenities": amenities,
        "booked_ranges": booked_ranges,
        "reviews": reviews,
    }


def get_equipment_with_availability(conn, check_in=None, check_out=None):
    # Свободный остаток на выбранные даты = общий склад минус суммарное количество
    # по всем неотменённым броням, пересекающимся с интервалом [check_in, check_out).
    valid_in, valid_out = None, None
    if check_in and check_out:
        try:
            valid_in, valid_out = validate_date_range(check_in, check_out)
        except ValueError:
            valid_in, valid_out = None, None

    if valid_in and valid_out:
        return conn.execute(
            """
            SELECT
                e.*,
                e.total_stock - COALESCE((
                    SELECT SUM(be.quantity)
                    FROM booking_equipment be
                    JOIN bookings b ON b.id = be.booking_id
                    WHERE be.equipment_id = e.id
                      AND b.status != 'cancelled'
                      AND date(?) < date(b.check_out)
                      AND date(?) > date(b.check_in)
                ), 0) AS available_stock
            FROM equipment e
            ORDER BY e.category, e.name
            """,
            (valid_in, valid_out),
        ).fetchall()

    today = date.today().isoformat()
    return conn.execute(
        """
        SELECT
            e.*,
            e.total_stock - COALESCE((
                SELECT SUM(be.quantity)
                FROM booking_equipment be
                JOIN bookings b ON b.id = be.booking_id
                WHERE be.equipment_id = e.id
                  AND b.status IN ('confirmed', 'checked_in')
                  AND date(?) >= date(b.check_in)
                  AND date(?) < date(b.check_out)
            ), 0) AS available_stock
        FROM equipment e
        ORDER BY e.category, e.name
        """,
        (today, today),
    ).fetchall()


def get_services(conn):
    return conn.execute("SELECT * FROM services ORDER BY price DESC").fetchall()


def get_recent_reviews(conn, limit=4):
    return conn.execute(
        """
        SELECT r.rating, r.comment, r.created_at, u.full_name, s.code AS spot_code, s.title AS spot_title, z.name AS zone_name
        FROM reviews r
        JOIN users u ON u.id = r.user_id
        JOIN spots s ON s.id = r.spot_id
        JOIN zones z ON z.id = s.zone_id
        ORDER BY r.created_at DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()


def create_booking(
    conn,
    user_id,
    spot_id,
    check_in,
    check_out,
    guests_count,
    notes,
    equipment_items,
    service_items,
):
    valid_in, valid_out = validate_date_range(check_in, check_out)
    if not valid_in or not valid_out:
        raise ValueError("Укажите даты заезда и выезда.")
    nights = (date.fromisoformat(valid_out) - date.fromisoformat(valid_in)).days

    try:
        cur = conn.execute(
            """
            INSERT INTO bookings (user_id, spot_id, check_in, check_out, guests_count, status, notes)
            VALUES (?, ?, ?, ?, ?, 'pending', ?)
            """,
            (user_id, spot_id, valid_in, valid_out, guests_count, notes.strip()),
        )
        booking_id = cur.lastrowid

        # Повторная проверка остатков внутри транзакции исключает саму создаваемую
        # бронь (b.id != ?), чтобы при нехватке склада откатить всю заявку целиком.
        for eq_id, qty in equipment_items:
            if qty <= 0:
                continue
            eq = conn.execute(
                """
                SELECT
                    e.name,
                    e.price_per_day,
                    e.total_stock - COALESCE((
                        SELECT SUM(be.quantity)
                        FROM booking_equipment be
                        JOIN bookings b ON b.id = be.booking_id
                        WHERE be.equipment_id = e.id
                          AND b.id != ?
                          AND b.status != 'cancelled'
                          AND date(?) < date(b.check_out)
                          AND date(?) > date(b.check_in)
                    ), 0) AS available_stock
                FROM equipment e
                WHERE e.id = ?
                """,
                (booking_id, valid_in, valid_out, eq_id),
            ).fetchone()
            if not eq:
                raise ValueError("Выбранное снаряжение не найдено.")
            if qty > eq["available_stock"]:
                raise ValueError(
                    f"Недостаточно снаряжения «{eq['name']}» на выбранные даты (доступно: {max(eq['available_stock'], 0)})."
                )
            conn.execute(
                """
                INSERT INTO booking_equipment (booking_id, equipment_id, quantity, days, price_snapshot)
                VALUES (?, ?, ?, ?, ?)
                """,
                (booking_id, eq_id, qty, nights, eq["price_per_day"]),
            )

        for srv_id, qty in service_items:
            if qty <= 0:
                continue
            srv = conn.execute("SELECT price FROM services WHERE id = ?", (srv_id,)).fetchone()
            if not srv:
                raise ValueError("Выбранная услуга не найдена.")
            conn.execute(
                """
                INSERT INTO booking_services (booking_id, service_id, quantity, price_snapshot)
                VALUES (?, ?, ?, ?)
                """,
                (booking_id, srv_id, qty, srv["price"]),
            )

        conn.commit()
        return booking_id
    except Exception:
        conn.rollback()
        raise


def attach_booking_items(conn, bookings):
    result = []
    for b in bookings:
        eq = conn.execute(
            """
            SELECT e.name, be.quantity, be.days, be.price_snapshot
            FROM booking_equipment be
            JOIN equipment e ON e.id = be.equipment_id
            WHERE be.booking_id = ?
            """,
            (b["id"],),
        ).fetchall()
        srv = conn.execute(
            """
            SELECT s.name, s.unit, bs.quantity, bs.price_snapshot
            FROM booking_services bs
            JOIN services s ON s.id = bs.service_id
            WHERE bs.booking_id = ?
            """,
            (b["id"],),
        ).fetchall()
        item = dict(b)
        item["equipment_items"] = [dict(r) for r in eq]
        item["service_items"] = [dict(r) for r in srv]
        result.append(item)
    return result


def get_user_bookings(conn, user_id):
    rows = conn.execute(
        "SELECT * FROM v_booking_details WHERE user_id = ? ORDER BY created_at DESC, id DESC",
        (user_id,),
    ).fetchall()
    return attach_booking_items(conn, rows)


def get_all_bookings(conn, status_filter=None):
    if status_filter and status_filter in ("pending", "confirmed", "checked_in", "completed", "cancelled"):
        rows = conn.execute(
            "SELECT * FROM v_booking_details WHERE status = ? ORDER BY check_in DESC, id DESC",
            (status_filter,),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM v_booking_details ORDER BY check_in DESC, id DESC"
        ).fetchall()
    return attach_booking_items(conn, rows)


def add_payment(conn, booking_id, amount, method):
    if amount <= 0:
        raise ValueError("Сумма оплаты должна быть больше нуля.")
    if method not in ("card", "sbp", "cash"):
        raise ValueError("Некорректный способ оплаты.")

    booking = conn.execute("SELECT * FROM v_booking_details WHERE id = ?", (booking_id,)).fetchone()
    if not booking:
        raise ValueError("Бронирование не найдено.")
    if booking["status"] == "cancelled":
        raise ValueError("Нельзя оплатить отменённое бронирование.")

    conn.execute(
        "INSERT INTO payments (booking_id, amount, method, status) VALUES (?, ?, ?, 'paid')",
        (booking_id, amount, method),
    )
    if booking["status"] == "pending":
        conn.execute("UPDATE bookings SET status = 'confirmed' WHERE id = ?", (booking_id,))
    conn.commit()


def add_review(conn, booking_id, user_id, rating, comment):
    booking = conn.execute(
        "SELECT id, user_id, spot_id, status FROM bookings WHERE id = ?",
        (booking_id,),
    ).fetchone()
    if not booking or booking["user_id"] != user_id:
        raise ValueError("Бронирование не найдено.")
    if booking["status"] not in ("completed", "checked_in"):
        raise ValueError("Отзыв можно оставить после заезда или завершения отдыха.")
    if rating < 1 or rating > 5:
        raise ValueError("Оценка должна быть от 1 до 5.")
    if len(comment.strip()) < 5:
        raise ValueError("Напишите хотя бы пару слов в отзыве.")

    conn.execute(
        "INSERT INTO reviews (booking_id, user_id, spot_id, rating, comment) VALUES (?, ?, ?, ?, ?)",
        (booking_id, user_id, booking["spot_id"], rating, comment.strip()),
    )
    conn.commit()


def get_admin_analytics(conn):
    kpis = conn.execute(
        """
        SELECT
            (SELECT COUNT(*) FROM spots) AS total_spots,
            (SELECT COUNT(*) FROM spots WHERE status = 'available') AS active_spots,
            (SELECT COUNT(*) FROM bookings WHERE status IN ('confirmed', 'checked_in', 'pending')) AS active_bookings,
            (SELECT COUNT(*) FROM bookings WHERE status != 'cancelled') AS total_bookings,
            COALESCE((SELECT SUM(amount) FROM payments WHERE status = 'paid'), 0) AS paid_revenue,
            COALESCE((SELECT SUM(total_price) FROM bookings WHERE status != 'cancelled'), 0) AS booked_revenue,
            (SELECT COUNT(*) FROM users WHERE role = 'guest') AS total_guests,
            COALESCE((SELECT ROUND(AVG(rating), 1) FROM reviews), 0) AS avg_rating
        """
    ).fetchone()

    zone_stats = conn.execute("SELECT * FROM v_zone_analytics ORDER BY total_revenue DESC").fetchall()
    equipment_stats = conn.execute("SELECT * FROM v_equipment_usage ORDER BY total_revenue DESC").fetchall()

    type_revenue = conn.execute(
        """
        SELECT
            st.name,
            st.category,
            COUNT(DISTINCT b.id) AS bookings_count,
            COALESCE(SUM(b.total_price), 0) AS revenue
        FROM spot_types st
        LEFT JOIN spots s ON s.spot_type_id = st.id
        LEFT JOIN bookings b ON b.spot_id = s.id AND b.status != 'cancelled'
        GROUP BY st.id
        ORDER BY revenue DESC
        """
    ).fetchall()

    return {
        "kpis": dict(kpis),
        "zone_stats": [dict(r) for r in zone_stats],
        "equipment_stats": [dict(r) for r in equipment_stats],
        "type_revenue": [dict(r) for r in type_revenue],
    }


def get_schema_overview(conn):
    table_rows = conn.execute(
        """
        SELECT name FROM sqlite_master
        WHERE type = 'table' AND name NOT LIKE 'sqlite_%'
        ORDER BY name
        """
    ).fetchall()

    tables = []
    for tr in table_rows:
        tname = tr["name"]
        cols = conn.execute(f"PRAGMA table_info({tname})").fetchall()
        fks = conn.execute(f"PRAGMA foreign_key_list({tname})").fetchall()
        count = conn.execute(f"SELECT COUNT(*) FROM {tname}").fetchone()[0]
        tables.append(
            {
                "name": tname,
                "row_count": count,
                "columns": [dict(c) for c in cols],
                "foreign_keys": [dict(fk) for fk in fks],
            }
        )

    views = [
        dict(r)
        for r in conn.execute(
            "SELECT name, sql FROM sqlite_master WHERE type = 'view' ORDER BY name"
        ).fetchall()
    ]
    triggers = [
        dict(r)
        for r in conn.execute(
            "SELECT name, tbl_name, sql FROM sqlite_master WHERE type = 'trigger' ORDER BY tbl_name, name"
        ).fetchall()
    ]
    return {"tables": tables, "views": views, "triggers": triggers}
