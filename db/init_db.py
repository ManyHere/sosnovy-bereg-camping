import os
import sqlite3
from datetime import date, timedelta
from werkzeug.security import generate_password_hash

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DB_PATH = os.path.join(BASE_DIR, "camp.db")
DB_PATH = os.environ.get("CAMP_DB_PATH") or DEFAULT_DB_PATH
SCHEMA_PATH = os.path.join(BASE_DIR, "schema.sql")


def resolve_db_path(db_path=None):
    if db_path:
        return db_path
    return os.environ.get("CAMP_DB_PATH") or DB_PATH


def get_connection(db_path=None):
    conn = sqlite3.connect(resolve_db_path(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_database(reset=False, db_path=None):
    target_path = resolve_db_path(db_path)
    if reset and os.path.exists(target_path):
        os.remove(target_path)

    is_new = not os.path.exists(target_path)
    conn = get_connection(target_path)
    try:
        with open(SCHEMA_PATH, "r", encoding="utf-8") as f:
            conn.executescript(f.read())

        user_count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        if is_new or user_count == 0:
            seed_data(conn)
            conn.commit()
    finally:
        conn.close()


def seed_data(conn):
    users = [
        ("Алексей Громов", "admin@pinecamp.ru", "+7 (912) 440-10-01", generate_password_hash("admin123"), "admin"),
        ("Марина Соколова", "marina@example.ru", "+7 (922) 510-28-14", generate_password_hash("guest123"), "guest"),
        ("Дмитрий Волков", "volkov@example.ru", "+7 (904) 815-77-30", generate_password_hash("guest123"), "guest"),
        ("Ольга Кузнецова", "olga.k@example.ru", "+7 (950) 312-09-42", generate_password_hash("guest123"), "guest"),
        ("Сергей Лебедев", "lebedev@example.ru", "+7 (919) 604-55-18", generate_password_hash("guest123"), "guest"),
        ("Екатерина Морозова", "morozova@example.ru", "+7 (963) 220-11-89", generate_password_hash("guest123"), "guest"),
    ]
    conn.executemany(
        "INSERT INTO users (full_name, email, phone, password_hash, role) VALUES (?, ?, ?, ?, ?)",
        users,
    )

    zones = [
        ("Берег озера", "БРГ", "Первая линия у тихой бухты с пирсом и утренним солнцем.", 25, "Деревянный настил и песок", 70, 32),
        ("Сосновый бор", "БОР", "Высокий строевой сосняк, тень днём и мягкая хвойная подстилка.", 110, "Хвойный грунт", 33, 35),
        ("Тихая поляна", "ПОЛ", "Удалённая лесная поляна для спокойного отдыха с палатками.", 180, "Луговой газон", 25, 68),
        ("Автокемпинг", "АВТ", "Ровные отсыпанные площадки с удобным заездом и колонками 220В.", 140, "Утрамбованный щебень", 69, 71),
    ]
    conn.executemany(
        """INSERT INTO zones (name, code, description, distance_to_water, surface_type, map_x, map_y)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        zones,
    )

    spot_types = [
        ("Домик-шалаш", "cabin", "Тёплый треугольный деревянный домик с террасой, спальным вторым ярусом и печкой.", "images/spot-aframe.svg"),
        ("Жилой шатёр", "cabin", "Просторный хлопковый шатёр на деревянном подиуме с кроватями и мебелью.", "images/spot-safari.svg"),
        ("Участок под палатку", "pitch", "Подготовленная ровная площадка с деревянным настилом и каменным кострищем.", "images/spot-pitch.svg"),
        ("Стоянка для автодома", "pitch", "Отсыпанная стоянка с прямым подъездом, подключением 220В и столом.", "images/spot-rv.svg"),
    ]
    conn.executemany(
        "INSERT INTO spot_types (name, category, description, image_path) VALUES (?, ?, ?, ?)",
        spot_types,
    )

    spots = [
        ("Д-01", "Домик у пирса", 1, 1, 4, 36, 6800, "available",
         "Панорамное окно на озеро, собственная терраса с двумя креслами и мангальной зоной в 25 метрах от воды.", "images/spot-d01.svg"),
        ("Д-02", "Сосновый домик", 2, 1, 4, 38, 6200, "available",
         "Уютный треугольный домик в глубине соснового бора с дровяной печью и навесом от дождя.", "images/spot-d02.svg"),
        ("Д-03", "Семейный домик", 2, 1, 6, 48, 7900, "available",
         "Расширенная планировка с отдельной спальней, мини-кухней и большим столом на веранде.", "images/spot-d03.svg"),
        ("Ш-01", "Шатёр «Заря»", 1, 2, 3, 28, 4900, "available",
         "Просторный жилой шатёр на высоком подиуме у самой кромки воды с двуспальной кроватью и плетёными креслами.", "images/spot-sh01.svg"),
        ("Ш-02", "Шатёр «Хвоя»", 2, 2, 2, 24, 4400, "maintenance",
         "Камерный шатёр для двоих среди вековых сосен. Плановая обработка деревянного настила.", "images/spot-sh02.svg"),
        ("П-01", "Береговой участок №1", 1, 3, 4, 45, 1600, "available",
         "Ровный настил 3×4 м под палатку, каменное кострище и прямой спуск к лодочному причалу.", "images/spot-p01.svg"),
        ("П-02", "Поляна под соснами", 2, 3, 4, 50, 1300, "available",
         "Просторный участок на мягкой хвойной подстилке со столом под навесом и защитой от ветра.", "images/spot-p02.svg"),
        ("П-03", "Дальний привал", 3, 3, 6, 70, 1450, "available",
         "Большой участок на тихой поляне для компании до 2 палаток, рядом родник и тропа в лес.", "images/spot-p03.svg"),
        ("П-04", "Тихий угол", 3, 3, 2, 35, 1100, "available",
         "Уединённая точка в конце поляны без близких соседей, подходит для спокойного отдыха вдвоём.", "images/spot-p04.svg"),
        ("А-01", "Стоянка автодома №1", 4, 4, 5, 65, 2200, "available",
         "Ровный заезд для автодома или каравана до 8 м, колонка 220В, залив технической воды и стол.", "images/spot-a01.svg"),
        ("А-02", "Стоянка автодома №2", 4, 4, 4, 60, 2000, "available",
         "Удобная площадка на границе автокемпинга и бора, электричество 16А и выделенная зона костра.", "images/spot-a02.svg"),
    ]
    conn.executemany(
        """INSERT INTO spots (code, title, zone_id, spot_type_id, capacity, area_sqm, price_per_night, status, description, image_path)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        spots,
    )

    amenities = [
        ("Электричество 220В", "utility"),
        ("Кострище и мангал", "comfort"),
        ("Вид на озеро", "comfort"),
        ("Дровяная печь", "comfort"),
        ("Можно с питомцами", "rules"),
        ("Парковка рядом", "utility"),
        ("Деревянный настил", "utility"),
        ("Беспроводной интернет", "utility"),
        ("Собственная терраса", "comfort"),
    ]
    conn.executemany("INSERT INTO amenities (name, category) VALUES (?, ?)", amenities)

    spot_amenities = [
        (1, 1), (1, 2), (1, 3), (1, 4), (1, 8), (1, 9),
        (2, 1), (2, 2), (2, 4), (2, 5), (2, 8), (2, 9),
        (3, 1), (3, 2), (3, 4), (3, 5), (3, 6), (3, 8), (3, 9),
        (4, 1), (4, 2), (4, 3), (4, 7), (4, 9),
        (5, 1), (5, 2), (5, 7), (5, 5),
        (6, 2), (6, 3), (6, 5), (6, 7),
        (7, 2), (7, 5), (7, 7), (7, 1),
        (8, 2), (8, 5), (8, 7),
        (9, 2), (9, 5),
        (10, 1), (10, 2), (10, 5), (10, 6), (10, 8),
        (11, 1), (11, 2), (11, 5), (11, 6),
    ]
    conn.executemany("INSERT INTO spot_amenities (spot_id, amenity_id) VALUES (?, ?)", spot_amenities)

    equipment = [
        ("Палатка 3-местная походная", "shelter", 650, 8, "Двухслойная с тамбуром и защитой от дождя 4000 мм."),
        ("Спальный мешок (-5 °C) и коврик", "sleep", 300, 16, "Тёплый спальник с чистым хлопковым вкладышем после стирки."),
        ("Набор для костра (котелок, тренога, решётка)", "kitchen", 350, 10, "Чугунный котелок 6 л, стальная тренога и решётка для углей."),
        ("Газовая плитка с баллоном", "kitchen", 400, 7, "Переносная плитка в чехле с защитой от ветра."),
        ("Байдарка надувная с вёслами и жилетами", "active", 900, 6, "Двухместная устойчивая лодка для прогулок по озеру."),
        ("Велосипед горный", "active", 700, 6, "Для прогулок по лесным дорожкам, шлем и замок в комплекте."),
        ("Походный фонарь-аккумулятор", "sleep", 200, 14, "Тёплый рассеянный свет, зарядка от сети, до 24 часов работы."),
    ]
    conn.executemany(
        "INSERT INTO equipment (name, category, price_per_day, total_stock, description) VALUES (?, ?, ?, ?, ?)",
        equipment,
    )

    services = [
        ("Русская баня у озера", "2 часа", 3200, "Топится берёзовыми дровами, веник и травяной чай включены."),
        ("Вязка сухих берёзовых дров", "вязка", 450, "Колотые сухие дрова с растопкой и доставкой к участку."),
        ("Подключение к колонке 220В", "сутки", 350, "Удлинитель 20 м и защищённая розетка для палаточных участков."),
        ("Доставка от ж/д станции", "поездка", 1200, "Встреча до 4 человек с багажом на полноприводной машине."),
        ("Поздний выезд до 18:00", "услуга", 1500, "Продление пребывания на участке или в домике при свободных датах."),
    ]
    conn.executemany(
        "INSERT INTO services (name, unit, price, description) VALUES (?, ?, ?, ?)",
        services,
    )

    today = date.today()

    def d(offset_days):
        return (today + timedelta(days=offset_days)).isoformat()

    bookings = [
        (2, 1, d(-18), d(-15), 2, "completed", "Просим заранее протопить печку к 17:00."),
        (3, 6, d(-14), d(-11), 3, "completed", "Приедем с собакой, есть своя палатка."),
        (4, 2, d(-10), d(-8),  4, "completed", "Семейный выезд на выходные."),
        (5, 10, d(-9), d(-6),  3, "completed", "Автодом длиной 6.5 м."),
        (6, 4, d(-7), d(-5),   2, "completed", "Хотим ранний заезд если получится."),
        (2, 7, d(-25), d(-23), 2, "completed", "Выезд с палаткой на выходные."),
        (3, 1, d(-1), d(2),    3, "checked_in", "Заселились вовремя, взяли байдарку."),
        (4, 8, d(0), d(3),     4, "checked_in", "Две палатки, компания друзей."),
        (5, 3, d(4), d(7),     5, "confirmed", "День рождения на природе, нужна баня на субботу."),
        (6, 6, d(5), d(8),     2, "pending",   "Уточним время прибытия за день."),
        (2, 11, d(10), d(13),  2, "confirmed", "Прицеп-дача, нужно подключение 220В."),
        (4, 4, d(12), d(15),   2, "cancelled", "Перенесли отпуск на следующий месяц."),
    ]
    conn.executemany(
        """INSERT INTO bookings (user_id, spot_id, check_in, check_out, guests_count, status, notes)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        bookings,
    )

    booking_equipment = [
        (1, 5, 2, 2, 900),
        (2, 3, 1, 3, 350),
        (2, 7, 2, 3, 200),
        (3, 6, 2, 2, 700),
        (6, 1, 1, 2, 650),
        (6, 2, 2, 2, 300),
        (7, 5, 2, 2, 900),
        (8, 1, 1, 3, 650),
        (8, 3, 1, 3, 350),
        (9, 6, 2, 2, 700),
        (10, 1, 1, 3, 650),
        (10, 4, 1, 3, 400),
    ]
    conn.executemany(
        """INSERT INTO booking_equipment (booking_id, equipment_id, quantity, days, price_snapshot)
           VALUES (?, ?, ?, ?, ?)""",
        booking_equipment,
    )

    booking_services = [
        (1, 1, 1, 3200),
        (1, 2, 2, 450),
        (2, 2, 2, 450),
        (3, 1, 1, 3200),
        (4, 2, 1, 450),
        (5, 4, 1, 1200),
        (7, 2, 2, 450),
        (8, 3, 3, 350),
        (9, 1, 1, 3200),
        (9, 2, 3, 450),
        (11, 2, 2, 450),
    ]
    conn.executemany(
        """INSERT INTO booking_services (booking_id, service_id, quantity, price_snapshot)
           VALUES (?, ?, ?, ?)""",
        booking_services,
    )

    totals = {
        row["id"]: row["total_price"]
        for row in conn.execute("SELECT id, total_price FROM bookings").fetchall()
    }
    payments = [
        (1, totals[1], "card", "paid", d(-18) + " 14:20:00"),
        (2, totals[2], "sbp",  "paid", d(-14) + " 11:05:00"),
        (3, totals[3], "card", "paid", d(-10) + " 16:40:00"),
        (4, totals[4], "cash", "paid", d(-9)  + " 13:15:00"),
        (5, totals[5], "sbp",  "paid", d(-7)  + " 18:00:00"),
        (6, totals[6], "card", "paid", d(-25) + " 10:12:00"),
        (7, totals[7], "card", "paid", d(-1)  + " 15:30:00"),
        (8, totals[8] // 2, "sbp", "paid", d(0) + " 12:10:00"),
        (9, totals[9], "sbp",  "paid", d(-2)  + " 19:45:00"),
        (11, totals[11] // 2, "card", "paid", d(-1) + " 09:20:00"),
    ]
    conn.executemany(
        "INSERT INTO payments (booking_id, amount, method, status, paid_at) VALUES (?, ?, ?, ?, ?)",
        payments,
    )


if __name__ == "__main__":
    target = resolve_db_path()
    init_database(reset=True, db_path=target)
    print(f"База данных инициализирована: {target}")
