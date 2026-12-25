from datetime import date, timedelta


def _iso(days_ahead):
    return (date.today() + timedelta(days=days_ahead)).isoformat()


def test_public_pages_and_catalog_filters(client):
    assert client.get("/").status_code == 200
    assert client.get("/catalog").status_code == 200
    assert client.get("/equipment").status_code == 200
    assert client.get("/spot/1").status_code == 200

    missing = client.get("/spot/9999")
    assert missing.status_code == 302
    assert "/catalog" in missing.headers["Location"]

    bad_dates = client.get("/catalog?check_in=bad&check_out=date")
    assert bad_dates.status_code == 200
    assert "Некорректный формат дат" in bad_dates.get_data(as_text=True)


def test_register_login_and_booking_flow(client):
    r_reg = client.post(
        "/register",
        data={
            "full_name": "Иван Петров",
            "phone": "+7 (912) 000-11-22",
            "email": "ivan.petrov@example.ru",
            "password": "secret123",
        },
        follow_redirects=True,
    )
    assert r_reg.status_code == 200
    assert "Аккаунт создан" in r_reg.get_data(as_text=True)

    # Повторная регистрация с тем же email отклоняется.
    client.post("/logout")
    r_dup = client.post(
        "/register",
        data={
            "full_name": "Другой Гость",
            "email": "ivan.petrov@example.ru",
            "password": "secret123",
        },
    )
    assert "уже зарегистрирован" in r_dup.get_data(as_text=True)

    # Вход и оформление бронирования.
    r_login = client.post(
        "/login",
        data={"email": "ivan.petrov@example.ru", "password": "secret123"},
        follow_redirects=True,
    )
    assert r_login.status_code == 200

    d1, d2 = _iso(70), _iso(73)
    r_book = client.post(
        "/spot/1",
        data={
            "check_in": d1,
            "check_out": d2,
            "guests_count": "2",
            "eq_3": "1",
            "srv_2": "1",
            "notes": "Приедем вечером",
        },
        follow_redirects=True,
    )
    html = r_book.get_data(as_text=True)
    assert r_book.status_code == 200
    assert "Домик у пирса" in html
    assert "создано" in html


def test_internal_json_api(client):
    r_zones = client.get("/api/zones")
    assert r_zones.status_code == 200
    assert r_zones.get_json()["count"] == 4

    r_spots = client.get("/api/spots?category=cabin")
    assert r_spots.status_code == 200
    assert r_spots.get_json()["count"] >= 1

    r_bad = client.get(f"/api/spots?check_in={_iso(10)}&check_out={_iso(8)}")
    assert r_bad.status_code == 400

    r_one = client.get("/api/spots/1")
    assert r_one.status_code == 200
    assert r_one.get_json()["spot"]["id"] == 1

    assert client.get("/api/spots/9999").status_code == 404


def test_spot_images_exist_and_serve(client, db_conn):
    resp = client.get("/api/spots")
    assert resp.status_code == 200
    assert len(resp.get_json()["spots"]) == 10

    spot_paths = [
        row["image_path"]
        for row in db_conn.execute("SELECT image_path FROM spots").fetchall()
    ]
    type_paths = [
        row["image_path"]
        for row in db_conn.execute("SELECT image_path FROM spot_types").fetchall()
    ]
    assert len(spot_paths) == 11
    assert len(type_paths) == 4

    for image_path in set(spot_paths + type_paths):
        assert image_path.endswith(".jpg")
        assert not image_path.endswith(".svg")
        img_resp = client.get(f"/static/{image_path}")
        assert img_resp.status_code == 200
        assert len(img_resp.data) > 0
