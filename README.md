# sosnovy-bereg-camping

Веб-приложение для бронирования мест размещения и проката снаряжения в кемпинге «Сосновый берег» на Flask и SQLite.

Поддерживает подбор свободных домиков, шатров, палаточных участков и автостоянок по датам, оформление бронирований со снаряжением и услугами, учёт оплат, отзывы после заезда, прогноз погоды через Open-Meteo и панель администратора.

## Стек и структура

- Python 3.10+, Flask, Jinja2, SQLite 3 (`PRAGMA foreign_keys = ON`), Werkzeug, requests, pytest.
- `app.py` - маршруты сайта, авторизация, панель администратора и внутренний JSON API.
- `project_api.py` - интеграция с внешним сервисом погоды Open-Meteo.
- `db/schema.sql` - схема БД (13 таблиц в 3НФ, 4 `VIEW`, 8 `TRIGGER`).
- `db/init_db.py` - создание `db/camp.db` и заполнение начальными данными.
- `db/queries.py` - SQL-запросы каталога, бронирования, аналитики и инспектора БД.
- `templates/` - шаблоны Jinja2 (`_project_api.html`, клиентские страницы и `admin/`).
- `static/` - адаптивные стили `css/style.css` и изображения локаций `images/`.
- `tests/` - автотесты `pytest` (триггеры БД, маршруты Flask, моки Open-Meteo).

## Основные маршруты

- `/` - главная страница, схема зон кемпинга и запрос текущей погоды.
- `/catalog` - подбор свободных локаций по датам, зоне, типу, вместимости и удобствам.
- `/spot/<id>` - карточка локации, занятые даты, прогноз погоды на даты и форма бронирования.
- `/equipment` - каталог прокатного снаряжения с остатками на складе и услуги.
- `/cabinet` - личный кабинет гостя (бронирования, оплата, отмена, отзывы).
- `/admin`, `/admin/spots`, `/admin/inventory`, `/admin/database` - аналитика на базе `VIEW`, журнал броней, управление локациями, складом и просмотр структуры SQLite.

## Внешний и внутренний API

- **Погода (Open-Meteo):** `project_api.py` обращается к `https://api.open-meteo.com/v1/forecast` по нажатию кнопки на `/` и `/spot/<id>` (скорость ветра в м/с, таймаут 4 с). Ошибки сети и таймауты перехватываются и выводятся в блоке погоды без нарушения работы страниц.
- **JSON API приложения:**
  - `GET /api/zones` - список природных зон со статистикой.
  - `GET /api/spots` - список локаций с фильтрами `category`, `zone_id`, `spot_type_id`, `guests`, `check_in`, `check_out`.
  - `GET /api/spots/<id>` - карточка локации, удобства, занятые даты и отзывы.
  - `GET /api/weather` - прогноз погоды в формате JSON (`503` при недоступности внешнего сервиса).

## База данных

Схема в 3НФ (`db/schema.sql`) содержит 13 таблиц (`users`, `zones`, `spot_types`, `spots`, `amenities`, `spot_amenities`, `equipment`, `services`, `bookings`, `booking_equipment`, `booking_services`, `payments`, `reviews`), 4 представления (`v_spots_catalog`, `v_booking_details`, `v_zone_analytics`, `v_equipment_usage`) и 8 триггеров.

Триггеры на уровне SQLite запрещают пересечение интервалов дат для одной локации, проверяют вместимость и статус обслуживания, а также автоматически пересчитывают `bookings.total_price` при изменении дат, снаряжения или услуг.

## Запуск и тестирование

```bash
git clone https://github.com/ManyHere/sosnovy-bereg-camping.git
cd sosnovy-bereg-camping
pip install -r requirements.txt
python db/init_db.py
python app.py
```

Приложение откроется по адресу `http://127.0.0.1:5000`.

Переменные окружения (необязательные):
- `FLASK_SECRET_KEY` - секретный ключ сессий (если не задан, генерируется при запуске).
- `CAMP_DB_PATH` - путь к файлу SQLite (по умолчанию `db/camp.db`).
- `FLASK_HOST`, `FLASK_PORT`, `FLASK_DEBUG` - адрес, порт и режим отладки (`1` для включения).
- `CAMP_LAT`, `CAMP_LON`, `OPEN_METEO_TIMEOUT` - координаты кемпинга и таймаут запросов к Open-Meteo.

Запуск автотестов:

```bash
pytest -v
```

## Диаграммы проектирования

### Варианты использования (StarUML)

Исходный файл проекта: [sosnovy-bereg.mdj](sosnovy-bereg.mdj).

<img width="1200" alt="StarUML диаграмма" src="staruml-diagram.svg" />

### ER-диаграмма базы данных

<img width="1460" alt="ER-диаграмма базы данных" src="er-diagram.svg" />
