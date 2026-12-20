from __future__ import annotations
import sys
import httpx
from datetime import datetime, timezone
import unicodedata

print(sys.version)


def format_time(value) -> str:
    if not value:
        return "N/A"

    dt = datetime.fromisoformat(value)

    return dt.strftime("%d-%m-%Y %H:%M:%S")


def normalize_station_name(name: str) -> str:
    name = name.lower().strip()

    # Allow users to omit Serbian diacritics
    replacements = {
        "š": "s",
        "đ": "dj",
        "č": "c",
        "ć": "c",
        "ž": "z",
    }

    for old, new in replacements.items():
        name = name.replace(old, new)

    return " ".join(name.split())


def get_station_id(name: str) -> int | None:
    normalized = normalize_station_name(name)

    all_stations = {
        **stations,
        25: "Rajac",
    }

    for station_id, station_name in all_stations.items():
        if normalize_station_name(station_name) == normalized:
            return station_id

    return None


stations = {
    14: "Zlatibor-Vojska",
    16: "Vršac-Kula",
    24: "Stolovi",
    26: "Višegradska stena",
    27: "Titelski breg",
    30: "Veliki Radinci",
    33: "Fruška gora",
    35: "Sekulića brdo",
    46: "Klokoč",
}

CUSTOM_STATIONS = {
    25: {
        "name": "Rajac",
        "url": "https://piorajac.rs/amsrajac/api.php?nocache=1",
    }
}


def rf(value) -> float | None:
    if value is None:
        return None

    return round(float(value), 2)


def local_station_tz():
    try:
        try:
            from zoneinfo import ZoneInfo
        except ImportError:
            # Python 3.8 (the Oracle VM): pip package backports.zoneinfo
            from backports.zoneinfo import ZoneInfo
        return ZoneInfo("Europe/Belgrade")
    except Exception:
        # No tz support at all: fall back to machine local time
        return None


def data_age_seconds(value) -> int | None:
    if not value:
        return None

    try:
        observed = datetime.fromisoformat(value)
    except ValueError:
        return None

    if observed.tzinfo is None:
        # flumen.club sends Serbian local time without an offset
        tz = local_station_tz()
        if tz is None:
            return int((datetime.now() - observed).total_seconds())
        observed = observed.replace(tzinfo=tz)

    return int((datetime.now(timezone.utc) - observed).total_seconds())


def wind_pair(value, unit: str):
    """Return (km/h, m/s) for a wind value given in m/s or km/h."""
    if value is None:
        return None, None

    value = float(value)
    if unit == "m/s":
        return round(value * 3.6, 1), round(value, 1)
    return round(value, 2), round(value / 3.6, 1)


async def get_rajac_data():
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.get(CUSTOM_STATIONS[25]["url"])
        resp.raise_for_status()

        data = resp.json()

    v = data["values"]
    # Rajac declares its units; wind is "m/s" (not km/h like flumen.club)
    wind_unit = data.get("units", {}).get("wind", "m/s")
    speed_kmh, speed_ms = wind_pair(v["wind_speed"], wind_unit)
    gust_kmh, gust_ms = wind_pair(v["wind_gust"], wind_unit)
    d = data["derived"]
    f = data["rapid_change_flags"]
    deltas = data["nowcast_meta"]["recent_deltas"]
    delta_kmh, delta_ms = wind_pair(deltas["gust_10min"], wind_unit)

    return {
        "station": "Rajac",
        "station_id": 25,
        "time": format_time(data["nowcast_meta"]["source_observed_at"]),
        "data_age_sec": data_age_seconds(
            data["nowcast_meta"]["source_observed_at"]
        ),
        "conditions": {
            "temperature": rf(v["temp"]),
            "humidity": rf(v["humidity"]),
            "pressure": rf(v["pressure_hpa"]),
            "dew_point": rf(v["dew_point"]),
            "bar_trend": v["bar_trend"],
        },

        "wind": {
            "speed": speed_kmh,
            "speed_ms": speed_ms,

            "angle": rf(v["wind_dir"]),

            "gust": gust_kmh,
            "gust_ms": gust_ms,

            "gust_delta_10min": delta_kmh,
            "gust_delta_10min_ms": delta_ms,
        },

        "rain": {
            "rate": rf(v["rain_rate"]),
            "day": rf(v["rain_day"]),
            "last_24h": rf(v["rain_24h"]),
        },

        "alerts": {
            "gust_alert": f["gust_alert"],
            "storm_wind_alert": f["storm_wind_alert"],
            "pressure_drop_alert": f["pressure_drop_alert"],
            "sudden_rain_alert": f["sudden_rain_alert"],
        },

        "extras": {
            "fog_risk": d["fog_risk"],
            "trail_state": d["trail_state"],
            "hiking_index": d["hiking_index"],
        },
    }


def first_item(items) -> dict:
    return items[0] if items else {}


def first_record(payload, key: str) -> dict:
    table = payload[key]
    if not table["records"]:
        return {}
    return dict(zip(table["columns"], table["records"][0]))


async def get_station_data(station_id: int):
    if station_id == 25:
        return await get_rajac_data()

    # flumen.club sends wind in m/s (its own site shows the raw values as m/s)
    async with httpx.AsyncClient(timeout=10) as client:

        now = await client.get(
            f"https://flumen.club/wp/data/rest.php/Now"
            f"?filter=Station,eq,{station_id}"
        )

        rain_trend = await client.get(
            f"https://flumen.club/wp/zbelacRain.php?station={station_id}"
        )

        avg15 = await client.get(
            f"https://flumen.club/wp/averageDirection.php"
            f"?station={station_id}&interval=15"
        )

        avg30 = await client.get(
            f"https://flumen.club/wp/averageDirection.php"
            f"?station={station_id}&interval=30"
        )

        avg60 = await client.get(
            f"https://flumen.club/wp/averageDirection.php"
            f"?station={station_id}&interval=60"
        )

        interval15 = await client.get(
            f"https://flumen.club/wp/data/rest.php/Interval15"
            f"?filter=Station,eq,{station_id}"
        )

        interval30 = await client.get(
            f"https://flumen.club/wp/data/rest.php/Interval30"
            f"?filter=Station,eq,{station_id}"
        )

        interval60 = await client.get(
            f"https://flumen.club/wp/data/rest.php/Interval60"
            f"?filter=Station,eq,{station_id}"
        )

        for response in (
                now,
                rain_trend,
                avg15,
                avg30,
                avg60,
                interval15,
                interval30,
                interval60,
        ):
            response.raise_for_status()

    now_data = now.json()["Now"]
    now_rec = dict(
        zip(now_data["columns"], now_data["records"][0])
    )

    # Rolling-window endpoints return no rows once a station
    # has been silent for a while, so treat them as optional.
    rt = first_item(rain_trend.json())

    i15_rec = first_record(interval15.json(), "Interval15")
    i30_rec = first_record(interval30.json(), "Interval30")
    i60_rec = first_record(interval60.json(), "Interval60")

    dir15 = first_item(avg15.json()).get("WIND_DIR")
    dir30 = first_item(avg30.json()).get("WIND_DIR")
    dir60 = first_item(avg60.json()).get("WIND_DIR")

    return {
        "station": stations[station_id],
        "station_id": station_id,
        "time": format_time(now_rec["SEND_TIME"]),
        "data_age_sec": data_age_seconds(now_rec["SEND_TIME"]),

        "conditions": {
            "temperature": rf(now_rec["TEMPERATURE"]),
            "humidity": rf(now_rec["MOIST"]),
            "pressure": rf(now_rec["PRESSURE"]),
            "dew_point": rf(now_rec["dewp"]),
            "cloud_base": rf(now_rec["CLOUD"]),
            "sun": rf(now_rec["SUN"]),
        },

        "wind": {
            "speed": wind_pair(now_rec["WIND_SP"], "m/s")[0],
            "speed_ms": wind_pair(now_rec["WIND_SP"], "m/s")[1],
            "direction": now_rec["WIND_DIR"],
            "angle": rf(now_rec["WIND_ANG"]),
            "gust": wind_pair(now_rec["WIND_GUST"], "m/s")[0],
            "gust_ms": wind_pair(now_rec["WIND_GUST"], "m/s")[1],
            "max": wind_pair(now_rec["WIND_MAX"], "m/s")[0],
            "max_ms": wind_pair(now_rec["WIND_MAX"], "m/s")[1],

            "avg_15": {
                "speed": wind_pair(i15_rec.get("AVG(`WIND_SP`)"), "m/s")[0],
                "speed_ms": wind_pair(i15_rec.get("AVG(`WIND_SP`)"), "m/s")[1],
                "gust": wind_pair(i15_rec.get("AVG(`WIND_GUST`)"), "m/s")[0],
                "gust_ms": wind_pair(i15_rec.get("AVG(`WIND_GUST`)"), "m/s")[1],
                "max": wind_pair(i15_rec.get("AVG(`WIND_MAX`)"), "m/s")[0],
                "max_ms": wind_pair(i15_rec.get("AVG(`WIND_MAX`)"), "m/s")[1],
                "direction": dir15,
            },

            "avg_30": {
                "speed": wind_pair(i30_rec.get("AVG(`WIND_SP`)"), "m/s")[0],
                "speed_ms": wind_pair(i30_rec.get("AVG(`WIND_SP`)"), "m/s")[1],
                "gust": wind_pair(i30_rec.get("AVG(`WIND_GUST`)"), "m/s")[0],
                "gust_ms": wind_pair(i30_rec.get("AVG(`WIND_GUST`)"), "m/s")[1],
                "max": wind_pair(i30_rec.get("AVG(`WIND_MAX`)"), "m/s")[0],
                "max_ms": wind_pair(i30_rec.get("AVG(`WIND_MAX`)"), "m/s")[1],
                "direction": dir30,
            },

            "avg_60": {
                "speed": wind_pair(i60_rec.get("AVG(`WIND_SP`)"), "m/s")[0],
                "speed_ms": wind_pair(i60_rec.get("AVG(`WIND_SP`)"), "m/s")[1],
                "gust": wind_pair(i60_rec.get("AVG(`WIND_GUST`)"), "m/s")[0],
                "gust_ms": wind_pair(i60_rec.get("AVG(`WIND_GUST`)"), "m/s")[1],
                "max": wind_pair(i60_rec.get("AVG(`WIND_MAX`)"), "m/s")[0],
                "max_ms": wind_pair(i60_rec.get("AVG(`WIND_MAX`)"), "m/s")[1],
                "direction": dir60,
            },
        },

        "rain": {
            "current": rf(now_rec["RAIN"]),
            "1h": rf(rt.get("rainHour")),
            "day": rf(rt.get("rainDay")),
        },

        "trends": {
            "temperature": rf(rt.get("diff_Temp_hour")),
            "pressure": rf(rt.get("diff_Pressure_hour")),
            "humidity": rf(rt.get("diff_MOIST_hour")),
            "cloud": rf(rt.get("diff_CLOUD_hour")),
            "dew_point": rf(rt.get("diff_D_POINT_hour")),
            "heat_index": rf(rt.get("diff_HEAT_INDEX_hour")),
        },
    }
