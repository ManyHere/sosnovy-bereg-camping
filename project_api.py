import os
from datetime import date, timedelta
import requests

API_URL = "https://api.open-meteo.com/v1/forecast"
SOURCE_URL = "https://open-meteo.com/"

CAMP_LAT = float(os.getenv("CAMP_LAT", "56.128"))
CAMP_LON = float(os.getenv("CAMP_LON", "40.406"))
REQUEST_TIMEOUT = float(os.getenv("OPEN_METEO_TIMEOUT", "4"))

WEATHER_CODES = {
    0: "Ясно",
    1: "Малооблачно",
    2: "Переменная облачность",
    3: "Облачно",
    45: "Туман",
    48: "Изморозь",
    51: "Лёгкая морось",
    53: "Морось",
    55: "Сильная морось",
    61: "Небольшой дождь",
    63: "Дождь",
    65: "Сильный дождь",
    71: "Небольшой снег",
    73: "Снег",
    75: "Сильный снег",
    77: "Снежные зёрна",
    80: "Небольшой ливень",
    81: "Ливень",
    82: "Сильный ливень",
    95: "Гроза",
    96: "Гроза с градом",
    99: "Сильная гроза с градом",
}


def fetch_forecast_json(params):
    headers = {"User-Agent": os.getenv("CAMP_USER_AGENT", "SosnovyBeregCamping/1.0")}
    response = requests.get(API_URL, params=params, headers=headers, timeout=REQUEST_TIMEOUT)
    response.raise_for_status()
    data = response.json()
    if not isinstance(data, dict) or data.get("error"):
        raise ValueError("Некорректный ответ сервиса погоды")
    return data


def _weather_label(code):
    try:
        key = int(code)
    except (TypeError, ValueError):
        return "Без осадков"
    return WEATHER_CODES.get(key, "Переменная облачность")


def _build_date_params(check_in, check_out):
    # Open-Meteo бесплатно отдаёт прогноз только на 14 дней вперёд.
    if check_in and check_out:
        try:
            d_in = date.fromisoformat(str(check_in).strip())
            d_out = date.fromisoformat(str(check_out).strip())
        except ValueError:
            d_in = None
            d_out = None
        if d_in and d_out and d_out > d_in:
            today = date.today()
            max_day = today + timedelta(days=14)
            if today <= d_in <= max_day:
                bounded_end = min(d_out, d_in + timedelta(days=4), max_day)
                return {
                    "start_date": d_in.isoformat(),
                    "end_date": bounded_end.isoformat(),
                }
    return {"forecast_days": 3}


def camp_weather(check_in=None, check_out=None):
    params = {
        "latitude": CAMP_LAT,
        "longitude": CAMP_LON,
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_sum,wind_speed_10m_max",
        "current": "temperature_2m,wind_speed_10m,weather_code",
        "wind_speed_unit": "ms",
        "timezone": "auto",
    }
    params.update(_build_date_params(check_in, check_out))

    data = fetch_forecast_json(params)
    current_raw = data.get("current", {})
    daily_raw = data.get("daily", {})
    if not isinstance(current_raw, dict) or not isinstance(daily_raw, dict):
        raise ValueError("Некорректный формат погоды")

    times = daily_raw.get("time", [])
    codes = daily_raw.get("weather_code", [])
    t_mins = daily_raw.get("temperature_2m_min", [])
    t_maxs = daily_raw.get("temperature_2m_max", [])
    precips = daily_raw.get("precipitation_sum", [])
    winds = daily_raw.get("wind_speed_10m_max", [])

    if not isinstance(times, list) or not times:
        raise ValueError("Пустой прогноз")

    days = []
    for i in range(min(len(times), 5)):
        t_min = t_mins[i] if i < len(t_mins) and t_mins[i] is not None else 0
        t_max = t_maxs[i] if i < len(t_maxs) and t_maxs[i] is not None else 0
        precip = precips[i] if i < len(precips) and precips[i] is not None else 0
        wind = winds[i] if i < len(winds) and winds[i] is not None else 0
        code = codes[i] if i < len(codes) else 0
        days.append(
            {
                "date": str(times[i]),
                "t_min": round(float(t_min), 1),
                "t_max": round(float(t_max), 1),
                "precip": round(float(precip), 1),
                "wind": round(float(wind), 1),
                "condition": _weather_label(code),
            }
        )

    cur_temp = current_raw.get("temperature_2m")
    cur_wind = current_raw.get("wind_speed_10m")
    cur_cond = _weather_label(current_raw.get("weather_code"))
    current = {
        "temperature": round(float(cur_temp), 1) if cur_temp is not None else days[0]["t_max"],
        "wind": round(float(cur_wind), 1) if cur_wind is not None else days[0]["wind"],
        "condition": cur_cond,
    }
    summary_text = f"{current['condition']}, {current['temperature']} °C, ветер {current['wind']} м/с"

    payload = {
        "current": current,
        "days": days,
        "summary_text": summary_text,
    }
    return payload, "Open-Meteo", SOURCE_URL


def get_camp_weather(check_in=None, check_out=None):
    try:
        data, source, url = camp_weather(check_in, check_out)
        return {
            "data": data,
            "source": source,
            "url": url,
            "error": None,
        }
    except requests.Timeout:
        message = "Время ожидания ответа от сервиса погоды истекло. Повторите позже."
    except requests.ConnectionError:
        message = "Нет связи с внешним сервисом погоды."
    except requests.RequestException:
        message = "Сервис погоды временно недоступен."
    except (KeyError, ValueError, TypeError, AttributeError):
        message = "Не удалось обработать данные о погоде."
    return {
        "data": None,
        "source": "Open-Meteo",
        "url": SOURCE_URL,
        "error": message,
    }
