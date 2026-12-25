PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name     TEXT    NOT NULL CHECK (length(trim(full_name)) >= 2),
    email         TEXT    NOT NULL UNIQUE CHECK (instr(email, '@') > 1),
    phone         TEXT    NOT NULL,
    password_hash TEXT    NOT NULL,
    role          TEXT    NOT NULL DEFAULT 'guest' CHECK (role IN ('guest', 'admin')),
    created_at    TEXT    NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS zones (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    name              TEXT    NOT NULL UNIQUE,
    code              TEXT    NOT NULL UNIQUE,
    description       TEXT    NOT NULL,
    distance_to_water INTEGER NOT NULL CHECK (distance_to_water >= 0),
    surface_type      TEXT    NOT NULL,
    map_x             INTEGER NOT NULL CHECK (map_x BETWEEN 0 AND 100),
    map_y             INTEGER NOT NULL CHECK (map_y BETWEEN 0 AND 100)
);

CREATE TABLE IF NOT EXISTS spot_types (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT    NOT NULL UNIQUE,
    category    TEXT    NOT NULL CHECK (category IN ('cabin', 'pitch')),
    description TEXT    NOT NULL,
    image_path  TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS spots (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    code            TEXT    NOT NULL UNIQUE,
    title           TEXT    NOT NULL,
    zone_id         INTEGER NOT NULL REFERENCES zones(id) ON DELETE RESTRICT,
    spot_type_id    INTEGER NOT NULL REFERENCES spot_types(id) ON DELETE RESTRICT,
    capacity        INTEGER NOT NULL CHECK (capacity BETWEEN 1 AND 12),
    area_sqm        INTEGER NOT NULL CHECK (area_sqm > 0),
    price_per_night INTEGER NOT NULL CHECK (price_per_night > 0),
    status          TEXT    NOT NULL DEFAULT 'available' CHECK (status IN ('available', 'maintenance')),
    description     TEXT    NOT NULL,
    image_path      TEXT
);

CREATE TABLE IF NOT EXISTS amenities (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    name     TEXT NOT NULL UNIQUE,
    category TEXT NOT NULL CHECK (category IN ('comfort', 'utility', 'rules'))
);

CREATE TABLE IF NOT EXISTS spot_amenities (
    spot_id    INTEGER NOT NULL REFERENCES spots(id) ON DELETE CASCADE,
    amenity_id INTEGER NOT NULL REFERENCES amenities(id) ON DELETE CASCADE,
    PRIMARY KEY (spot_id, amenity_id)
);

CREATE TABLE IF NOT EXISTS equipment (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    name           TEXT    NOT NULL UNIQUE,
    category       TEXT    NOT NULL CHECK (category IN ('shelter', 'sleep', 'kitchen', 'active')),
    price_per_day  INTEGER NOT NULL CHECK (price_per_day > 0),
    total_stock    INTEGER NOT NULL CHECK (total_stock >= 0),
    description    TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS services (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT    NOT NULL UNIQUE,
    unit        TEXT    NOT NULL,
    price       INTEGER NOT NULL CHECK (price > 0),
    description TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS bookings (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id      INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    spot_id      INTEGER NOT NULL REFERENCES spots(id) ON DELETE RESTRICT,
    check_in     TEXT    NOT NULL,
    check_out    TEXT    NOT NULL,
    guests_count INTEGER NOT NULL CHECK (guests_count >= 1),
    status       TEXT    NOT NULL DEFAULT 'pending'
                 CHECK (status IN ('pending', 'confirmed', 'checked_in', 'completed', 'cancelled')),
    total_price  INTEGER NOT NULL DEFAULT 0 CHECK (total_price >= 0),
    notes        TEXT    NOT NULL DEFAULT '',
    created_at   TEXT    NOT NULL DEFAULT (datetime('now', 'localtime')),
    CHECK (date(check_out) > date(check_in))
);

CREATE TABLE IF NOT EXISTS booking_equipment (
    booking_id     INTEGER NOT NULL REFERENCES bookings(id) ON DELETE CASCADE,
    equipment_id   INTEGER NOT NULL REFERENCES equipment(id) ON DELETE RESTRICT,
    quantity       INTEGER NOT NULL CHECK (quantity >= 1),
    days           INTEGER NOT NULL CHECK (days >= 1),
    price_snapshot INTEGER NOT NULL CHECK (price_snapshot > 0),
    PRIMARY KEY (booking_id, equipment_id)
);

CREATE TABLE IF NOT EXISTS booking_services (
    booking_id     INTEGER NOT NULL REFERENCES bookings(id) ON DELETE CASCADE,
    service_id     INTEGER NOT NULL REFERENCES services(id) ON DELETE RESTRICT,
    quantity       INTEGER NOT NULL CHECK (quantity >= 1),
    price_snapshot INTEGER NOT NULL CHECK (price_snapshot > 0),
    PRIMARY KEY (booking_id, service_id)
);

CREATE TABLE IF NOT EXISTS payments (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    booking_id INTEGER NOT NULL REFERENCES bookings(id) ON DELETE CASCADE,
    amount     INTEGER NOT NULL CHECK (amount > 0),
    method     TEXT    NOT NULL CHECK (method IN ('card', 'sbp', 'cash')),
    status     TEXT    NOT NULL DEFAULT 'paid' CHECK (status IN ('paid', 'refunded')),
    paid_at    TEXT    NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS reviews (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    booking_id INTEGER NOT NULL UNIQUE REFERENCES bookings(id) ON DELETE CASCADE,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    spot_id    INTEGER NOT NULL REFERENCES spots(id) ON DELETE CASCADE,
    rating     INTEGER NOT NULL CHECK (rating BETWEEN 1 AND 5),
    comment    TEXT    NOT NULL CHECK (length(trim(comment)) >= 5),
    created_at TEXT    NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE INDEX IF NOT EXISTS idx_spots_zone       ON spots(zone_id);
CREATE INDEX IF NOT EXISTS idx_spots_type       ON spots(spot_type_id);
CREATE INDEX IF NOT EXISTS idx_bookings_spot    ON bookings(spot_id, check_in, check_out);
CREATE INDEX IF NOT EXISTS idx_bookings_user    ON bookings(user_id);
CREATE INDEX IF NOT EXISTS idx_bookings_status  ON bookings(status);
CREATE INDEX IF NOT EXISTS idx_payments_booking ON payments(booking_id);
CREATE INDEX IF NOT EXISTS idx_reviews_spot     ON reviews(spot_id);

-- Проверка перед вставкой/обновлением брони: статус локации, вместимость
-- и пересечение полуинтервалов [check_in, check_out). Строгие неравенства
-- позволяют новому гостю заехать в день выезда предыдущего.
CREATE TRIGGER IF NOT EXISTS trg_bookings_no_overlap_insert
BEFORE INSERT ON bookings
WHEN NEW.status != 'cancelled'
BEGIN
    SELECT CASE
        WHEN (SELECT status FROM spots WHERE id = NEW.spot_id) = 'maintenance'
        THEN RAISE(ABORT, 'Локация находится на техническом обслуживании')
    END;
    SELECT CASE
        WHEN NEW.guests_count > (SELECT capacity FROM spots WHERE id = NEW.spot_id)
        THEN RAISE(ABORT, 'Количество гостей превышает вместимость локации')
    END;
    SELECT CASE
        WHEN EXISTS (
            SELECT 1 FROM bookings
            WHERE spot_id = NEW.spot_id
              AND status != 'cancelled'
              AND date(NEW.check_in) < date(check_out)
              AND date(NEW.check_out) > date(check_in)
        )
        THEN RAISE(ABORT, 'Выбранная локация уже занята на указанные даты')
    END;
END;

CREATE TRIGGER IF NOT EXISTS trg_bookings_no_overlap_update
BEFORE UPDATE OF spot_id, check_in, check_out, guests_count, status ON bookings
WHEN NEW.status != 'cancelled'
BEGIN
    SELECT CASE
        WHEN NEW.guests_count > (SELECT capacity FROM spots WHERE id = NEW.spot_id)
        THEN RAISE(ABORT, 'Количество гостей превышает вместимость локации')
    END;
    SELECT CASE
        WHEN EXISTS (
            SELECT 1 FROM bookings
            WHERE spot_id = NEW.spot_id
              AND id != NEW.id
              AND status != 'cancelled'
              AND date(NEW.check_in) < date(check_out)
              AND date(NEW.check_out) > date(check_in)
        )
        THEN RAISE(ABORT, 'Выбранная локация уже занята на указанные даты')
    END;
END;

-- Автоматический пересчёт итоговой стоимости брони (проживание + прокат + услуги)
-- на уровне БД по зафиксированным в строках ценам price_snapshot.
CREATE TRIGGER IF NOT EXISTS trg_bookings_recalc_insert
AFTER INSERT ON bookings
BEGIN
    UPDATE bookings
    SET total_price = (
        CAST(julianday(NEW.check_out) - julianday(NEW.check_in) AS INTEGER)
        * (SELECT price_per_night FROM spots WHERE id = NEW.spot_id)
        + COALESCE((SELECT SUM(quantity * days * price_snapshot) FROM booking_equipment WHERE booking_id = NEW.id), 0)
        + COALESCE((SELECT SUM(quantity * price_snapshot) FROM booking_services WHERE booking_id = NEW.id), 0)
    )
    WHERE id = NEW.id;
END;

CREATE TRIGGER IF NOT EXISTS trg_bookings_recalc_update
AFTER UPDATE OF spot_id, check_in, check_out ON bookings
BEGIN
    UPDATE bookings
    SET total_price = (
        CAST(julianday(NEW.check_out) - julianday(NEW.check_in) AS INTEGER)
        * (SELECT price_per_night FROM spots WHERE id = NEW.spot_id)
        + COALESCE((SELECT SUM(quantity * days * price_snapshot) FROM booking_equipment WHERE booking_id = NEW.id), 0)
        + COALESCE((SELECT SUM(quantity * price_snapshot) FROM booking_services WHERE booking_id = NEW.id), 0)
    )
    WHERE id = NEW.id;
END;

-- Пересчёт итоговой суммы брони при добавлении или удалении позиций проката и услуг.
CREATE TRIGGER IF NOT EXISTS trg_be_recalc_insert
AFTER INSERT ON booking_equipment
BEGIN
    UPDATE bookings
    SET total_price = (
        CAST(julianday(check_out) - julianday(check_in) AS INTEGER)
        * (SELECT price_per_night FROM spots WHERE id = bookings.spot_id)
        + COALESCE((SELECT SUM(quantity * days * price_snapshot) FROM booking_equipment WHERE booking_id = NEW.booking_id), 0)
        + COALESCE((SELECT SUM(quantity * price_snapshot) FROM booking_services WHERE booking_id = NEW.booking_id), 0)
    )
    WHERE id = NEW.booking_id;
END;

CREATE TRIGGER IF NOT EXISTS trg_be_recalc_delete
AFTER DELETE ON booking_equipment
BEGIN
    UPDATE bookings
    SET total_price = (
        CAST(julianday(check_out) - julianday(check_in) AS INTEGER)
        * (SELECT price_per_night FROM spots WHERE id = bookings.spot_id)
        + COALESCE((SELECT SUM(quantity * days * price_snapshot) FROM booking_equipment WHERE booking_id = OLD.booking_id), 0)
        + COALESCE((SELECT SUM(quantity * price_snapshot) FROM booking_services WHERE booking_id = OLD.booking_id), 0)
    )
    WHERE id = OLD.booking_id;
END;

CREATE TRIGGER IF NOT EXISTS trg_bs_recalc_insert
AFTER INSERT ON booking_services
BEGIN
    UPDATE bookings
    SET total_price = (
        CAST(julianday(check_out) - julianday(check_in) AS INTEGER)
        * (SELECT price_per_night FROM spots WHERE id = bookings.spot_id)
        + COALESCE((SELECT SUM(quantity * days * price_snapshot) FROM booking_equipment WHERE booking_id = NEW.booking_id), 0)
        + COALESCE((SELECT SUM(quantity * price_snapshot) FROM booking_services WHERE booking_id = NEW.booking_id), 0)
    )
    WHERE id = NEW.booking_id;
END;

CREATE TRIGGER IF NOT EXISTS trg_bs_recalc_delete
AFTER DELETE ON booking_services
BEGIN
    UPDATE bookings
    SET total_price = (
        CAST(julianday(check_out) - julianday(check_in) AS INTEGER)
        * (SELECT price_per_night FROM spots WHERE id = bookings.spot_id)
        + COALESCE((SELECT SUM(quantity * days * price_snapshot) FROM booking_equipment WHERE booking_id = OLD.booking_id), 0)
        + COALESCE((SELECT SUM(quantity * price_snapshot) FROM booking_services WHERE booking_id = OLD.booking_id), 0)
    )
    WHERE id = OLD.booking_id;
END;

CREATE VIEW IF NOT EXISTS v_spots_catalog AS
SELECT
    s.id,
    s.code,
    s.title,
    s.capacity,
    s.area_sqm,
    s.price_per_night,
    s.status,
    s.description,
    z.id                AS zone_id,
    z.name              AS zone_name,
    z.code              AS zone_code,
    z.distance_to_water,
    z.surface_type,
    st.id               AS spot_type_id,
    st.name             AS type_name,
    st.category         AS type_category,
    COALESCE(NULLIF(s.image_path, ''), st.image_path) AS image_path,
    COALESCE((
        SELECT GROUP_CONCAT(a.name, ', ')
        FROM spot_amenities sa
        JOIN amenities a ON a.id = sa.amenity_id
        WHERE sa.spot_id = s.id
    ), '') AS amenities_list,
    COALESCE((SELECT ROUND(AVG(r.rating), 1) FROM reviews r WHERE r.spot_id = s.id), 0) AS avg_rating,
    (SELECT COUNT(*) FROM reviews r WHERE r.spot_id = s.id) AS reviews_count
FROM spots s
JOIN zones z       ON z.id = s.zone_id
JOIN spot_types st ON st.id = s.spot_type_id;

CREATE VIEW IF NOT EXISTS v_booking_details AS
SELECT
    b.id,
    b.user_id,
    u.full_name         AS guest_name,
    u.email             AS guest_email,
    u.phone             AS guest_phone,
    b.spot_id,
    s.code              AS spot_code,
    s.title             AS spot_title,
    z.name              AS zone_name,
    st.name             AS type_name,
    st.category         AS type_category,
    b.check_in,
    b.check_out,
    CAST(julianday(b.check_out) - julianday(b.check_in) AS INTEGER) AS nights,
    b.guests_count,
    b.status,
    CAST(julianday(b.check_out) - julianday(b.check_in) AS INTEGER) * s.price_per_night AS stay_price,
    COALESCE((SELECT SUM(quantity * days * price_snapshot) FROM booking_equipment WHERE booking_id = b.id), 0) AS equipment_price,
    COALESCE((SELECT SUM(quantity * price_snapshot) FROM booking_services WHERE booking_id = b.id), 0) AS services_price,
    b.total_price,
    COALESCE((SELECT SUM(amount) FROM payments WHERE booking_id = b.id AND status = 'paid'), 0) AS paid_amount,
    b.total_price - COALESCE((SELECT SUM(amount) FROM payments WHERE booking_id = b.id AND status = 'paid'), 0) AS balance_due,
    b.notes,
    b.created_at,
    EXISTS (SELECT 1 FROM reviews r WHERE r.booking_id = b.id) AS has_review
FROM bookings b
JOIN users u       ON u.id = b.user_id
JOIN spots s       ON s.id = b.spot_id
JOIN zones z       ON z.id = s.zone_id
JOIN spot_types st ON st.id = s.spot_type_id;

CREATE VIEW IF NOT EXISTS v_zone_analytics AS
SELECT
    z.id,
    z.code,
    z.name,
    z.distance_to_water,
    z.surface_type,
    z.map_x,
    z.map_y,
    (SELECT COUNT(*) FROM spots s WHERE s.zone_id = z.id) AS total_spots,
    (SELECT COUNT(*) FROM spots s WHERE s.zone_id = z.id AND s.status = 'available') AS active_spots,
    (SELECT COUNT(*)
     FROM bookings b
     JOIN spots s ON s.id = b.spot_id
     WHERE s.zone_id = z.id AND b.status != 'cancelled') AS bookings_count,
    COALESCE((SELECT SUM(b.total_price)
     FROM bookings b
     JOIN spots s ON s.id = b.spot_id
     WHERE s.zone_id = z.id AND b.status != 'cancelled'), 0) AS total_revenue,
    COALESCE((SELECT ROUND(AVG(r.rating), 1)
     FROM reviews r
     JOIN spots s ON s.id = r.spot_id
     WHERE s.zone_id = z.id), 0) AS avg_rating
FROM zones z;

CREATE VIEW IF NOT EXISTS v_equipment_usage AS
SELECT
    e.id,
    e.name,
    e.category,
    e.price_per_day,
    e.total_stock,
    COALESCE(SUM(CASE WHEN b.status != 'cancelled' THEN be.quantity ELSE 0 END), 0) AS times_rented,
    COALESCE(SUM(CASE WHEN b.status != 'cancelled' THEN be.quantity * be.days * be.price_snapshot ELSE 0 END), 0) AS total_revenue
FROM equipment e
LEFT JOIN booking_equipment be ON be.equipment_id = e.id
LEFT JOIN bookings b           ON b.id = be.booking_id
GROUP BY e.id;
