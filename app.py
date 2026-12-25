import os
import secrets
import sqlite3
from datetime import date, timedelta
from functools import wraps
from flask import Flask, flash, g, jsonify, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from db.init_db import get_connection, init_database, resolve_db_path
from db import queries
from project_api import get_camp_weather

app = Flask(__name__)
app.config["SECRET_KEY"] = (
    os.environ.get("FLASK_SECRET_KEY")
    or os.environ.get("CAMP_SECRET_KEY")
    or secrets.token_hex(32)
)
app.config["DATABASE"] = resolve_db_path()

init_database(reset=False, db_path=app.config["DATABASE"])


def get_db():
    if "db" not in g:
        g.db = get_connection(app.config["DATABASE"])
    return g.db


@app.teardown_appcontext
def close_db(exc=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


@app.before_request
def load_current_user():
    user_id = session.get("user_id")
    if user_id:
        g.user = get_db().execute(
            "SELECT id, full_name, email, phone, role FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
    else:
        g.user = None


@app.context_processor
def inject_helpers():
    today = date.today()
    return {
        "current_user": g.user,
        "default_check_in": (today + timedelta(days=2)).isoformat(),
        "default_check_out": (today + timedelta(days=5)).isoformat(),
        "status_labels": {
            "pending": "Ожидает оплаты",
            "confirmed": "Подтверждена",
            "checked_in": "Заселён",
            "completed": "Завершена",
            "cancelled": "Отменена",
            "available": "Свободен",
            "maintenance": "На обслуживании",
        },
        "method_labels": {
            "card": "Банковская карта",
            "sbp": "СБП",
            "cash": "Наличные на месте",
        },
        "eq_category_labels": {
            "shelter": "Палатки и укрытие",
            "sleep": "Сон и свет",
            "kitchen": "Костёр и кухня",
            "active": "Активный отдых",
        },
    }


@app.template_filter("rub")
def format_rub(value):
    try:
        n = int(round(float(value or 0)))
    except (ValueError, TypeError):
        n = 0
    return f"{n:,}".replace(",", " ") + " ₽"


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            flash("Войдите в аккаунт, чтобы продолжить.", "warning")
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)
    return wrapped


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            flash("Требуется вход администратора.", "warning")
            return redirect(url_for("login", next=request.path))
        if g.user["role"] != "admin":
            flash("Доступ к этому разделу открыт только администратору кемпинга.", "error")
            return redirect(url_for("index"))
        return view(*args, **kwargs)
    return wrapped


@app.route("/")
def index():
    conn = get_db()
    zones = queries.get_zones_with_stats(conn)
    spots = queries.get_spots(conn)
    cabins = [s for s in spots if s["type_category"] == "cabin"][:3]
    tent_pitches = [s for s in spots if s["spot_type_id"] == 3][:2]
    rv_pitches = [s for s in spots if s["spot_type_id"] == 4][:1]
    pitches = tent_pitches + rv_pitches
    equipment = queries.get_equipment_with_availability(conn)[:4]
    services = queries.get_services(conn)[:4]
    reviews = queries.get_recent_reviews(conn, limit=3)

    summary = conn.execute(
        """
        SELECT
            (SELECT COUNT(*) FROM spots WHERE status = 'available') AS available_spots,
            (SELECT COUNT(*) FROM zones) AS zones_count,
            (SELECT COUNT(*) FROM equipment) AS equipment_types,
            COALESCE((SELECT ROUND(AVG(rating), 1) FROM reviews), 0) AS avg_rating
        """
    ).fetchone()

    weather_extra = None
    if request.args.get("weather") == "1":
        weather_extra = get_camp_weather()

    return render_template(
        "index.html",
        zones=zones,
        cabins=cabins,
        pitches=pitches,
        equipment=equipment,
        services=services,
        reviews=reviews,
        summary=summary,
        weather_extra=weather_extra,
    )


@app.route("/catalog")
def catalog():
    conn = get_db()
    category = request.args.get("category", "").strip()
    zone_id = request.args.get("zone_id", type=int)
    spot_type_id = request.args.get("spot_type_id", type=int)
    guests = request.args.get("guests", type=int)
    check_in = request.args.get("check_in", "").strip()
    check_out = request.args.get("check_out", "").strip()
    amenity_ids = [int(a) for a in request.args.getlist("amenity") if a.isdigit()]

    date_error = None
    try:
        valid_in, valid_out = queries.validate_date_range(check_in, check_out)
        check_in, check_out = valid_in or "", valid_out or ""
    except ValueError as exc:
        date_error = str(exc)
        check_in, check_out = "", ""

    spots = queries.get_spots(
        conn,
        category=category or None,
        zone_id=zone_id,
        spot_type_id=spot_type_id,
        guests=guests,
        amenity_ids=amenity_ids or None,
        check_in=check_in or None,
        check_out=check_out or None,
    )

    return render_template(
        "catalog.html",
        spots=spots,
        zones=queries.get_zones_with_stats(conn),
        spot_types=queries.get_spot_types(conn),
        amenities=queries.get_amenities(conn),
        selected={
            "category": category,
            "zone_id": zone_id,
            "spot_type_id": spot_type_id,
            "guests": guests,
            "check_in": check_in,
            "check_out": check_out,
            "amenity_ids": amenity_ids,
        },
        date_error=date_error,
    )


@app.route("/spot/<int:spot_id>", methods=["GET", "POST"])
def spot_detail(spot_id):
    conn = get_db()
    detail = queries.get_spot_detail(conn, spot_id)
    if not detail:
        flash("Локация не найдена.", "error")
        return redirect(url_for("catalog"))

    today = date.today()
    default_in = (today + timedelta(days=2)).isoformat()
    default_out = (today + timedelta(days=5)).isoformat()
    raw_in = request.values.get("check_in", "").strip()
    raw_out = request.values.get("check_out", "").strip()

    if not raw_in and not raw_out:
        check_in, check_out = default_in, default_out
    else:
        try:
            check_in, check_out = queries.validate_date_range(raw_in, raw_out)
        except ValueError as exc:
            if request.method == "GET":
                flash(str(exc), "error")
                check_in, check_out = default_in, default_out
            else:
                check_in, check_out = raw_in, raw_out

    equipment_list = queries.get_equipment_with_availability(conn, check_in, check_out)
    services_list = queries.get_services(conn)

    if request.method == "POST":
        if g.user is None:
            flash("Войдите или зарегистрируйтесь, чтобы оформить бронирование.", "warning")
            return redirect(url_for("login", next=url_for("spot_detail", spot_id=spot_id)))

        guests_count = request.form.get("guests_count", type=int) or 1
        notes = request.form.get("notes", "")

        equipment_items = []
        for eq in equipment_list:
            qty = request.form.get(f"eq_{eq['id']}", type=int) or 0
            if qty > 0:
                equipment_items.append((eq["id"], qty))

        service_items = []
        for srv in services_list:
            qty = request.form.get(f"srv_{srv['id']}", type=int) or 0
            if qty > 0:
                service_items.append((srv["id"], qty))

        try:
            booking_id = queries.create_booking(
                conn=conn,
                user_id=g.user["id"],
                spot_id=spot_id,
                check_in=check_in,
                check_out=check_out,
                guests_count=guests_count,
                notes=notes,
                equipment_items=equipment_items,
                service_items=service_items,
            )
            flash(f"Бронирование №{booking_id} создано. Итоговая сумма рассчитана базой данных.", "success")
            return redirect(url_for("cabinet"))
        except (sqlite3.IntegrityError, ValueError) as exc:
            flash(queries.format_db_error(exc), "error")

    weather_extra = None
    if request.args.get("weather") == "1":
        weather_extra = get_camp_weather(check_in, check_out)

    return render_template(
        "spot_detail.html",
        spot=detail["spot"],
        amenities=detail["amenities"],
        booked_ranges=detail["booked_ranges"],
        reviews=detail["reviews"],
        equipment_list=equipment_list,
        services_list=services_list,
        check_in=check_in,
        check_out=check_out,
        weather_extra=weather_extra,
    )


@app.route("/equipment")
def equipment_page():
    conn = get_db()
    equipment_list = queries.get_equipment_with_availability(conn)
    services_list = queries.get_services(conn)
    return render_template(
        "equipment.html",
        equipment_list=equipment_list,
        services_list=services_list,
    )


@app.route("/register", methods=["GET", "POST"])
def register():
    if g.user:
        return redirect(url_for("cabinet"))
    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        phone = request.form.get("phone", "").strip()
        password = request.form.get("password", "")

        if len(full_name) < 2 or "@" not in email or len(password) < 4:
            flash("Заполните имя, корректный email и пароль не короче 4 символов.", "error")
        else:
            conn = get_db()
            try:
                cur = conn.execute(
                    "INSERT INTO users (full_name, email, phone, password_hash, role) VALUES (?, ?, ?, ?, 'guest')",
                    (full_name, email, phone or "+7 (900) 000-00-00", generate_password_hash(password)),
                )
                conn.commit()
                session["user_id"] = cur.lastrowid
                flash("Аккаунт создан. Теперь можно оформлять бронирования.", "success")
                return redirect(url_for("cabinet"))
            except sqlite3.IntegrityError as exc:
                flash(queries.format_db_error(exc), "error")
    return render_template("auth.html", mode="register")


@app.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(url_for("admin_dashboard") if g.user["role"] == "admin" else url_for("cabinet"))
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        user = get_db().execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        if user and check_password_hash(user["password_hash"], password):
            session["user_id"] = user["id"]
            next_url = request.args.get("next")
            if next_url and next_url.startswith("/"):
                return redirect(next_url)
            return redirect(url_for("admin_dashboard") if user["role"] == "admin" else url_for("cabinet"))
        flash("Неверный email или пароль.", "error")
    return render_template("auth.html", mode="login")


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("Вы вышли из аккаунта.", "info")
    return redirect(url_for("index"))


@app.route("/cabinet")
@login_required
def cabinet():
    conn = get_db()
    bookings = queries.get_user_bookings(conn, g.user["id"])
    return render_template("cabinet.html", bookings=bookings)


@app.route("/booking/<int:booking_id>/pay", methods=["POST"])
@login_required
def pay_booking(booking_id):
    conn = get_db()
    booking = conn.execute("SELECT * FROM v_booking_details WHERE id = ?", (booking_id,)).fetchone()
    if not booking or (booking["user_id"] != g.user["id"] and g.user["role"] != "admin"):
        flash("Бронирование не найдено.", "error")
        return redirect(url_for("cabinet"))

    method = request.form.get("method", "sbp")
    amount = request.form.get("amount", type=int) or booking["balance_due"]
    try:
        queries.add_payment(conn, booking_id, amount, method)
        flash(f"Платёж на {format_rub(amount)} проведён.", "success")
    except ValueError as exc:
        flash(str(exc), "error")
    return redirect(request.referrer or url_for("cabinet"))


@app.route("/booking/<int:booking_id>/cancel", methods=["POST"])
@login_required
def cancel_booking(booking_id):
    conn = get_db()
    booking = conn.execute("SELECT id, user_id, status FROM bookings WHERE id = ?", (booking_id,)).fetchone()
    if not booking or (booking["user_id"] != g.user["id"] and g.user["role"] != "admin"):
        flash("Бронирование не найдено.", "error")
        return redirect(url_for("cabinet"))
    if booking["status"] in ("completed", "cancelled"):
        flash("Это бронирование уже нельзя отменить.", "warning")
    else:
        conn.execute("UPDATE bookings SET status = 'cancelled' WHERE id = ?", (booking_id,))
        conn.commit()
        flash(f"Бронирование №{booking_id} отменено.", "info")
    return redirect(request.referrer or url_for("cabinet"))


@app.route("/booking/<int:booking_id>/review", methods=["POST"])
@login_required
def submit_review(booking_id):
    conn = get_db()
    rating = request.form.get("rating", type=int) or 5
    comment = request.form.get("comment", "")
    try:
        queries.add_review(conn, booking_id, g.user["id"], rating, comment)
        flash("Отзыв опубликован.", "success")
    except (sqlite3.IntegrityError, ValueError) as exc:
        flash(str(exc), "error")
    return redirect(url_for("cabinet"))


@app.route("/admin")
@admin_required
def admin_dashboard():
    conn = get_db()
    analytics = queries.get_admin_analytics(conn)
    status_filter = request.args.get("status", "").strip()
    bookings = queries.get_all_bookings(conn, status_filter or None)
    return render_template(
        "admin/dashboard.html",
        active_tab="overview",
        analytics=analytics,
        bookings=bookings,
        status_filter=status_filter,
    )


@app.route("/admin/bookings/<int:booking_id>/status", methods=["POST"])
@admin_required
def admin_booking_status(booking_id):
    new_status = request.form.get("status", "")
    if new_status not in ("pending", "confirmed", "checked_in", "completed", "cancelled"):
        flash("Недопустимый статус.", "error")
        return redirect(url_for("admin_dashboard"))
    conn = get_db()
    try:
        conn.execute("UPDATE bookings SET status = ? WHERE id = ?", (new_status, booking_id))
        conn.commit()
        flash(f"Статус бронирования №{booking_id} обновлён.", "success")
    except sqlite3.IntegrityError as exc:
        flash(queries.format_db_error(exc), "error")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/spots", methods=["GET", "POST"])
@admin_required
def admin_spots():
    conn = get_db()
    if request.method == "POST":
        action = request.form.get("action", "create")
        if action == "toggle_status":
            spot_id = request.form.get("spot_id", type=int)
            spot = conn.execute("SELECT status FROM spots WHERE id = ?", (spot_id,)).fetchone()
            if spot:
                next_status = "maintenance" if spot["status"] == "available" else "available"
                conn.execute("UPDATE spots SET status = ? WHERE id = ?", (next_status, spot_id))
                conn.commit()
                flash("Статус локации обновлён.", "success")
        elif action == "create":
            code = request.form.get("code", "").strip().upper()
            title = request.form.get("title", "").strip()
            zone_id = request.form.get("zone_id", type=int)
            spot_type_id = request.form.get("spot_type_id", type=int)
            capacity = request.form.get("capacity", type=int) or 2
            area_sqm = request.form.get("area_sqm", type=int) or 30
            price_per_night = request.form.get("price_per_night", type=int) or 1500
            description = request.form.get("description", "").strip()
            amenity_ids = [int(a) for a in request.form.getlist("amenities") if a.isdigit()]
            try:
                cur = conn.execute(
                    """
                    INSERT INTO spots (code, title, zone_id, spot_type_id, capacity, area_sqm, price_per_night, status, description)
                    VALUES (?, ?, ?, ?, ?, ?, ?, 'available', ?)
                    """,
                    (code, title, zone_id, spot_type_id, capacity, area_sqm, price_per_night, description),
                )
                spot_id = cur.lastrowid
                for am_id in amenity_ids:
                    conn.execute(
                        "INSERT INTO spot_amenities (spot_id, amenity_id) VALUES (?, ?)",
                        (spot_id, am_id),
                    )
                conn.commit()
                flash(f"Локация {code} добавлена в базу данных.", "success")
            except sqlite3.IntegrityError as exc:
                conn.rollback()
                flash(queries.format_db_error(exc), "error")
        return redirect(url_for("admin_spots"))

    spots = queries.get_spots(conn, include_maintenance=True)
    return render_template(
        "admin/spots.html",
        active_tab="spots",
        spots=spots,
        zones=queries.get_zones_with_stats(conn),
        spot_types=queries.get_spot_types(conn),
        amenities=queries.get_amenities(conn),
    )


@app.route("/admin/inventory", methods=["GET", "POST"])
@admin_required
def admin_inventory():
    conn = get_db()
    if request.method == "POST":
        kind = request.form.get("kind")
        if kind == "equipment_update":
            eq_id = request.form.get("id", type=int)
            price = request.form.get("price_per_day", type=int)
            stock = request.form.get("total_stock", type=int)
            if eq_id and price and price > 0 and stock is not None and stock >= 0:
                conn.execute(
                    "UPDATE equipment SET price_per_day = ?, total_stock = ? WHERE id = ?",
                    (price, stock, eq_id),
                )
                conn.commit()
                flash("Параметры снаряжения обновлены.", "success")
        elif kind == "service_update":
            srv_id = request.form.get("id", type=int)
            price = request.form.get("price", type=int)
            if srv_id and price and price > 0:
                conn.execute("UPDATE services SET price = ? WHERE id = ?", (price, srv_id))
                conn.commit()
                flash("Стоимость услуги обновлена.", "success")
        return redirect(url_for("admin_inventory"))

    equipment_stats = conn.execute("SELECT * FROM v_equipment_usage ORDER BY category, name").fetchall()
    services = queries.get_services(conn)
    return render_template(
        "admin/inventory.html",
        active_tab="inventory",
        equipment_stats=equipment_stats,
        services=services,
    )


@app.route("/admin/database")
@admin_required
def admin_database():
    conn = get_db()
    schema_info = queries.get_schema_overview(conn)
    return render_template(
        "admin/database.html",
        active_tab="database",
        schema_info=schema_info,
    )


@app.route("/api/zones")
def api_zones():
    conn = get_db()
    zones = [dict(z) for z in queries.get_zones_with_stats(conn)]
    return jsonify({"count": len(zones), "zones": zones})


@app.route("/api/spots")
def api_spots():
    conn = get_db()
    category = request.args.get("category", "").strip()
    zone_id = request.args.get("zone_id", type=int)
    spot_type_id = request.args.get("spot_type_id", type=int)
    guests = request.args.get("guests", type=int)
    check_in = request.args.get("check_in", "").strip()
    check_out = request.args.get("check_out", "").strip()

    try:
        valid_in, valid_out = queries.validate_date_range(check_in, check_out)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    rows = queries.get_spots(
        conn,
        category=category or None,
        zone_id=zone_id,
        spot_type_id=spot_type_id,
        guests=guests,
        check_in=valid_in,
        check_out=valid_out,
    )
    spots = [dict(s) for s in rows]
    return jsonify({"count": len(spots), "spots": spots})


@app.route("/api/spots/<int:spot_id>")
def api_spot_detail(spot_id):
    conn = get_db()
    detail = queries.get_spot_detail(conn, spot_id)
    if not detail:
        return jsonify({"error": "Локация не найдена."}), 404
    return jsonify(
        {
            "spot": dict(detail["spot"]),
            "amenities": [dict(a) for a in detail["amenities"]],
            "booked_ranges": [dict(b) for b in detail["booked_ranges"]],
            "reviews": [dict(r) for r in detail["reviews"]],
        }
    )


@app.route("/api/weather")
def api_weather():
    check_in = request.args.get("check_in", "").strip() or None
    check_out = request.args.get("check_out", "").strip() or None
    result = get_camp_weather(check_in, check_out)
    status_code = 503 if result.get("error") else 200
    return jsonify(result), status_code


if __name__ == "__main__":
    host = os.environ.get("FLASK_HOST", "127.0.0.1")
    port = int(os.environ.get("FLASK_PORT", "5000"))
    debug = os.environ.get("FLASK_DEBUG", "0") == "1"
    app.run(debug=debug, host=host, port=port)
