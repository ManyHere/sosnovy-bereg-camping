from unittest.mock import MagicMock, patch
import requests

from project_api import get_camp_weather

SAMPLE_OPEN_METEO_RESPONSE = {
    "current": {
        "temperature_2m": 17.6,
        "wind_speed_10m": 3.4,
        "weather_code": 1,
    },
    "daily": {
        "time": ["2026-07-10", "2026-07-11", "2026-07-12"],
        "weather_code": [0, 2, 61],
        "temperature_2m_min": [11.2, 12.0, 10.4],
        "temperature_2m_max": [22.5, 21.0, 18.3],
        "precipitation_sum": [0.0, 0.4, 3.2],
        "wind_speed_10m_max": [3.1, 4.0, 5.2],
    },
}


def _mock_response(payload):
    resp = MagicMock()
    resp.raise_for_status.return_value = None
    resp.json.return_value = payload
    return resp


def test_weather_success_parsing_and_routes(client):
    with patch("project_api.requests.get", return_value=_mock_response(SAMPLE_OPEN_METEO_RESPONSE)):
        result = get_camp_weather()
        assert result["error"] is None
        assert result["source"] == "Open-Meteo"
        assert result["data"]["current"]["temperature"] == 17.6
        assert result["data"]["current"]["wind"] == 3.4
        assert result["data"]["current"]["condition"] == "Малооблачно"
        assert len(result["data"]["days"]) == 3
        assert "м/с" in result["data"]["summary_text"]

        r_api = client.get("/api/weather")
        assert r_api.status_code == 200
        assert r_api.get_json()["data"]["current"]["temperature"] == 17.6

        r_html = client.get("/spot/1?weather=1")
        html = r_html.get_data(as_text=True)
        assert r_html.status_code == 200
        assert "17.6 °C" in html
        assert "Open-Meteo" in html


def test_weather_timeout_handled_cleanly(client):
    with patch("project_api.requests.get", side_effect=requests.Timeout("timed out")):
        result = get_camp_weather()
        assert result["data"] is None
        assert "Время ожидания" in result["error"]

        r_api = client.get("/api/weather")
        assert r_api.status_code == 503
        assert "Время ожидания" in r_api.get_json()["error"]

        r_html = client.get("/spot/1?weather=1")
        html = r_html.get_data(as_text=True)
        assert r_html.status_code == 200
        assert "weather-api-error" in html
        assert "Время ожидания" in html


def test_weather_connection_and_bad_payload_errors(client):
    with patch("project_api.requests.get", side_effect=requests.ConnectionError("offline")):
        result = get_camp_weather()
        assert result["data"] is None
        assert "Нет связи" in result["error"]

    with patch("project_api.requests.get", return_value=_mock_response({"current": {}, "daily": {"time": []}})):
        result = get_camp_weather()
        assert result["data"] is None
        assert "Не удалось обработать" in result["error"]
        assert client.get("/?weather=1").status_code == 200
