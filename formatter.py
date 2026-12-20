def format_standard_station(data):
    c = data["conditions"]
    w = data["wind"]
    r = data["rain"]
    t = data["trends"]

    return (
        f"🪂 <b>{data['station'].upper()}</b>\n"
        f"🕐 {data['time']}\n"
        f"━━━━━━━━━━━━━━━━━━\n\n"

        f"🌡️ <b>CONDITIONS</b>\n"
        f"Temperature: {c['temperature']}°C\n"
        f"Humidity: {c['humidity']}%\n"
        f"Pressure: {c['pressure']} hPa\n"
        f"Dew point: {c['dew_point']}°C\n"
        f"☁️ Cloud base: {c['cloud_base']} m\n\n"

        f"💨 <b>CURRENT WIND</b>\n"
        f"Speed: {w['speed_ms']} m/s ({w['speed']} km/h)\n"
        f"Direction: {w['direction']} ({w['angle']}°)\n"
        f"Max gust: {w['gust_ms']} m/s ({w['gust']} km/h)\n\n"

        f"📊 <b> WIND AVERAGES</b>\n"
        f"15 min: {w['avg_15']['speed_ms']} m/s "
        f"💨 gust {w['avg_15']['gust_ms']} m/s "
        f"🔺 max {w['avg_15']['max_ms']} m/s "
        f"({w['avg_15']['direction']})\n"
        f"30 min: {w['avg_30']['speed_ms']} m/s "
        f"💨 gust {w['avg_30']['gust_ms']} m/s "
        f"🔺 max {w['avg_30']['max_ms']} m/s "
        f"({w['avg_30']['direction']})\n"
        f"60 min: {w['avg_60']['speed_ms']} m/s "
        f"💨 gust {w['avg_60']['gust_ms']} m/s "
        f"🔺 max {w['avg_60']['max_ms']} m/s "
        f"({w['avg_60']['direction']})\n\n"

        f"🌧️ <b>RAIN</b>\n"
        f"Current: {r['current']} mm\n"
        f"Last hour: {r['1h']} mm\n"
        f"Today: {r['day']} mm\n\n"

        f"📈 <b>TRENDS (1h)</b>\n"
        f"Temperature: {t['temperature']:+}°C\n"
        f"Pressure: {t['pressure']:+} hPa\n"
        f"Humidity: {t['humidity']:+}%\n"
        f"Dew point: {t['dew_point']:+}°C"
    )


STALE_AFTER_SEC = 3600


def format_age(seconds: int) -> str:
    days, rem = divmod(seconds, 86400)
    hours, rem = divmod(rem, 3600)
    minutes = rem // 60

    if days:
        return f"{days} day{'s' if days != 1 else ''}"
    if hours:
        return f"{hours} hour{'s' if hours != 1 else ''}"
    return f"{minutes} minute{'s' if minutes != 1 else ''}"


def stale_warning(data) -> str:
    age = data.get("data_age_sec")

    if age is None or age <= STALE_AFTER_SEC:
        return ""

    return (
        f"⚠️ <b>STATION OFFLINE</b>\n"
        f"Data is {format_age(age)} old. "
        f"Values below are not current.\n\n"
    )


def format_rajac(data):
    c = data["conditions"]
    w = data["wind"]
    r = data["rain"]
    a = data["alerts"]
    e = data["extras"]

    return (
        f"🪂 <b>RAJAC</b>\n"
        f"🕐 {data['time']}\n"
        f"━━━━━━━━━━━━━━━━━━\n\n"

        f"{stale_warning(data)}"

        f"🌡️ <b>CONDITIONS</b>\n"
        f"Temperature: {c['temperature']}°C\n"
        f"Humidity: {c['humidity']}%\n"
        f"Pressure: {c['pressure']} hPa\n"
        f"Dew point: {c['dew_point']}°C\n"
        f"Pressure trend: {c['bar_trend']}\n\n"

        f"💨 <b>WIND</b>\n"
        f"Speed: {w['speed_ms']} m/s ({w['speed']} km/h)\n"
        f"Direction: {w['angle']}°\n"
        f"Gusts: {w['gust_ms']} m/s ({w['gust']} km/h)\n"
        f"Gust change: "
        f"{'N/A' if w['gust_delta_10min_ms'] is None else format(w['gust_delta_10min_ms'], '+') + ' m/s'}\n\n"

        f"🌧️ <b>RAIN</b>\n"
        f"Rate: {r['rate']} mm/h\n"
        f"Today: {r['day']} mm\n"
        f"24h: {r['last_24h']} mm\n\n"

        f"⚠️ <b>ALERTS</b>\n"
        f"{'🔴' if a['gust_alert'] else '🟢'} Gust alert\n"
        f"{'🔴' if a['storm_wind_alert'] else '🟢'} Storm wind\n"
        f"{'🔴' if a['pressure_drop_alert'] else '🟢'} Pressure drop\n"
        f"{'🔴' if a['sudden_rain_alert'] else '🟢'} Sudden rain\n\n"

        f"🥾 <b>EXTRAS</b>\n"
        f"Fog risk: {e['fog_risk']}\n"
        f"Trail: {e['trail_state']}\n"
        f"Hiking index: {e['hiking_index']}"
    )


def format_station(data):
    if data["station_id"] == 25:
        return format_rajac(data)

    return format_standard_station(data)
