"""Render a live wind map (PNG) of the flumen.club station network.

Background colour and streamlines: Open-Meteo model wind at 10 m.
Dots and arrows: wind measured at each flumen.club station (m/s).
Rajac is left out on purpose.
"""
from __future__ import annotations

import asyncio
import io
import json
import os
import time
from datetime import datetime
from html import escape

import httpx
import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap, Normalize  # noqa: E402
from matplotlib.patches import PathPatch  # noqa: E402
from matplotlib.path import Path  # noqa: E402

FLUMEN = "https://flumen.club/wp/data/rest.php"
OPEN_METEO = "https://api.open-meteo.com/v1/forecast"

EXCLUDED_STATIONS = {25}  # Rajac
LIVE_MAX_AGE_SEC = 3600

# key: (title, (west, east, south, north), country code for the caption)
VIEWS = {
    "all": ("Whole network", (13.3, 23.0, 41.8, 46.7), None),
    "rs": ("Serbia", (18.6, 23.0, 42.2, 46.3), "RS"),
    "hr": ("Croatia", (13.3, 19.6, 42.3, 46.6), "HR"),
    "me": ("Montenegro", (18.2, 20.6, 41.8, 43.7), "ME"),
}
VIEW_ALIASES = {
    "": "all", "all": "all", "sve": "all",
    "serbia": "rs", "srbija": "rs", "rs": "rs",
    "croatia": "hr", "hrvatska": "hr", "hr": "hr",
    "montenegro": "me", "crna gora": "me", "cg": "me", "me": "me",
}

# Names the bot already uses, where flumen.club's differ.
NAME_OVERRIDES = {30: "Veliki Radinci (LYSM)"}

FLAGS = {"RS": "🇷🇸", "HR": "🇭🇷", "BA": "🇧🇦", "ME": "🇲🇪"}

CITIES = [
    ("Belgrade", 20.457, 44.787), ("Novi Sad", 19.833, 45.267),
    ("Niš", 21.896, 43.320), ("Zagreb", 15.982, 45.815),
    ("Rijeka", 14.442, 45.327), ("Split", 16.440, 43.508),
    ("Sarajevo", 18.413, 43.856), ("Banja Luka", 17.191, 44.772),
    ("Podgorica", 19.263, 42.441), ("Ljubljana", 14.506, 46.056),
]

# Model grid: 0.5 degree over the whole network (11 x 21 = 231 points).
GRID_LATS = [round(41.75 + 0.5 * i, 2) for i in range(11)]
GRID_LONS = [round(13.25 + 0.5 * j, 2) for j in range(21)]

STATIONS_TTL = 6 * 3600  # station list rarely changes
MODEL_TTL = 3600  # each model fetch costs 231 Open-Meteo calls
IMAGE_TTL = 120  # reuse a rendered map for 2 minutes

_cache: dict = {}

_STOPS = [(0, "#3b4fd8"), (5, "#4fc1c6"), (10, "#f7e463"),
          (15, "#e8452c"), (20, "#a3164b"), (25, "#60105a")]
CMAP = LinearSegmentedColormap.from_list(
    "wind", [(v / 25, c) for v, c in _STOPS])
NORM = Normalize(0, 25)
NAVY = "#0b1433"

_BORDERS_PATH = os.path.join(os.path.dirname(__file__), "data", "borders.json")
with open(_BORDERS_PATH, encoding="utf-8") as fh:
    BORDERS = json.load(fh)  # Natural Earth 1:50m, clipped and simplified


def parse_view(text: str) -> str | None:
    return VIEW_ALIASES.get(" ".join(text.lower().split()))


def _cached(key: str, ttl: float):
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    return None


def _num(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


async def _get_stations(client: httpx.AsyncClient) -> list:
    hit = _cached("stations", STATIONS_TTL)
    if hit is not None:
        return hit

    resp = await client.get(f"{FLUMEN}/stations")
    resp.raise_for_status()
    table = resp.json()["stations"]

    result = []
    for rec in table["records"]:
        row = dict(zip(table["columns"], rec))
        # Keep only public fields; the table also holds credentials.
        sid = int(row["ST_ID"])
        lat, lon = _num(row["LAT"]), _num(row["LONG"])
        if (sid in EXCLUDED_STATIONS or sid >= 997 or row["active"] != "1"
                or lat is None or lon is None
                or not (40 < lat < 48 and 12 < lon < 24)):
            continue
        result.append({
            "id": sid,
            "name": NAME_OVERRIDES.get(
                sid, row["NAME"].replace("poletište ", "").strip()),
            "cc": row["Country_code"] or "",
            "lat": lat,
            "lon": lon,
        })

    _cache["stations"] = (time.time(), result)
    return result


async def _get_now(client: httpx.AsyncClient) -> dict:
    resp = await client.get(f"{FLUMEN}/Now")
    resp.raise_for_status()
    table = resp.json()["Now"]
    return {int(r[0]): dict(zip(table["columns"], r)) for r in table["records"]}


async def _get_model(client: httpx.AsyncClient) -> dict | None:
    hit = _cached("model", MODEL_TTL)
    if hit is not None:
        return hit

    points = [(la, lo) for la in GRID_LATS for lo in GRID_LONS]
    values = []
    model_time = None
    try:
        for k in range(0, len(points), 110):
            chunk = points[k:k + 110]
            resp = await client.get(OPEN_METEO, params={
                "latitude": ",".join(str(a) for a, _ in chunk),
                "longitude": ",".join(str(b) for _, b in chunk),
                "current": "wind_speed_10m,wind_direction_10m",
                "wind_speed_unit": "ms",
                "timezone": "Europe/Belgrade",
            })
            resp.raise_for_status()
            body = resp.json()
            body = body if isinstance(body, list) else [body]
            values += [(b["current"]["wind_speed_10m"],
                        b["current"]["wind_direction_10m"]) for b in body]
            model_time = body[0]["current"]["time"]
    except (httpx.HTTPError, KeyError, ValueError):
        # Rate limit or outage: fall back to the last model we have.
        old = _cache.get("model")
        return old[1] if old else None

    speed = np.array([v[0] for v in values], dtype=float)
    rad = np.radians([v[1] for v in values])
    shape = (len(GRID_LATS), len(GRID_LONS))
    model = {
        # u, v point where the wind blows to
        "u": (-speed * np.sin(rad)).reshape(shape),
        "v": (-speed * np.cos(rad)).reshape(shape),
        "time": model_time,
    }
    _cache["model"] = (time.time(), model)
    return model


def _station_readings(stations: list, now: dict) -> tuple[list, datetime]:
    times = [r["SEND_TIME"] for r in now.values() if r.get("SEND_TIME")]
    latest = max(datetime.fromisoformat(t) for t in times)

    readings = []
    for st in stations:
        rec = now.get(st["id"])
        if not rec or not rec.get("SEND_TIME"):
            continue
        age = (latest - datetime.fromisoformat(rec["SEND_TIME"])).total_seconds()
        readings.append({
            **st,
            "live": age <= LIVE_MAX_AGE_SEC,
            "sp": _num(rec["WIND_SP"]) or 0.0,
            "gu": _num(rec["WIND_GUST"]),
            "ang": _num(rec["WIND_ANG"]) or 0.0,
            "dir": rec["WIND_DIR"] or "",
        })
    return readings, latest


def _in_view(st: dict, box) -> bool:
    w, e, s, n = box
    return w <= st["lon"] <= e and s <= st["lat"] <= n


def _render(view: str, readings: list, model: dict | None,
            observed: datetime) -> bytes:
    title, box, _ = VIEWS[view]
    w, e, s, n = box
    aspect = 1 / np.cos(np.radians((s + n) / 2))

    # Size the figure to the region so the map has no empty bands.
    fig_w, side, top, bottom = 12.0, 0.25, 1.0, 0.85
    map_w = fig_w - 2 * side
    map_h = map_w * (n - s) * aspect / (e - w)
    if map_h > 9.0:  # tall regions: cap height, narrow the map instead
        map_h = 9.0
        map_w = map_h * (e - w) / ((n - s) * aspect)
    fig_h = map_h + top + bottom
    fig = plt.figure(figsize=(fig_w, fig_h), dpi=110, facecolor=NAVY)
    ax = fig.add_axes([(fig_w - map_w) / 2 / fig_w, bottom / fig_h,
                       map_w / fig_w, map_h / fig_h], facecolor="#0a1230")
    ax.set_axis_off()

    land_paths = [Path(np.array(ring)) for country in BORDERS
                  for ring in country["r"]]
    land = Path.make_compound_path(*land_paths)

    if model is not None:
        extent = (GRID_LONS[0], GRID_LONS[-1], GRID_LATS[0], GRID_LATS[-1])
        speed = np.hypot(model["u"], model["v"])
        # Sea dimmed, land at full strength.
        ax.imshow(speed, origin="lower", extent=extent, cmap=CMAP, norm=NORM,
                  interpolation="bicubic", alpha=0.45, zorder=1)
        img = ax.imshow(speed, origin="lower", extent=extent, cmap=CMAP,
                        norm=NORM, interpolation="bicubic", alpha=0.95, zorder=2)
        img.set_clip_path(PathPatch(land, transform=ax.transData))
        # u is scaled so streamlines point the right way on screen.
        flow = ax.streamplot(np.array(GRID_LONS), np.array(GRID_LATS),
                             model["u"] * aspect, model["v"], color="white",
                             linewidth=0.7, density=2.2, arrowsize=0.8,
                             arrowstyle="-|>", zorder=3)
        flow.lines.set_alpha(0.55)
        flow.arrows.set_alpha(0.55)

    for path in land_paths:
        ax.plot(path.vertices[:, 0], path.vertices[:, 1],
                color="white", lw=0.8, alpha=0.6, zorder=4)

    for name, lon, lat in CITIES:
        if w < lon < e and s < lat < n:
            ax.plot(lon, lat, "o", ms=3, color="white", alpha=0.85, zorder=5)
            ax.text(lon + 0.04 * (e - w) / 10, lat, name, color="white",
                    alpha=0.75, fontsize=10, va="center", zorder=5)

    shown = [r for r in readings if _in_view(r, box)]
    offline = [r for r in shown if not r["live"]]
    live = [r for r in shown if r["live"]]

    if offline:
        ax.scatter([r["lon"] for r in offline], [r["lat"] for r in offline],
                   s=70, facecolor="#5b6488", edgecolor=NAVY, lw=1.5, zorder=6)

    moving = [r for r in live if r["sp"] > 0.2]
    if moving:
        # Arrow from the station towards where the wind blows.
        rad = np.radians([r["ang"] + 180 for r in moving])
        ax.quiver([r["lon"] for r in moving], [r["lat"] for r in moving],
                  np.sin(rad), np.cos(rad), angles="uv", pivot="tail",
                  scale=1 / 0.42, scale_units="inches", width=0.0045,
                  headwidth=4, headlength=4.5, headaxislength=4,
                  color="white", edgecolor=NAVY, linewidth=0.8, zorder=7)

    for r in sorted(live, key=lambda x: x["sp"]):
        ax.scatter(r["lon"], r["lat"], s=420, color=CMAP(NORM(r["sp"])),
                   edgecolor=NAVY, lw=2, zorder=8)
        label = f"{r['sp']:.0f}" if r["sp"] >= 10 else f"{r['sp']:.1f}"
        dark = 6 <= r["sp"] < 13
        ax.text(r["lon"], r["lat"], label, ha="center", va="center",
                fontsize=9, fontweight="bold", zorder=9,
                color=NAVY if dark else "white")

    named = live if view != "all" else sorted(live, key=lambda x: -x["sp"])[:3]
    for r in named:
        ax.annotate(r["name"], (r["lon"], r["lat"]), xytext=(13, -13),
                    textcoords="offset points", color="white", fontsize=10,
                    fontweight="bold", zorder=10,
                    bbox=dict(boxstyle="round,pad=0.2", fc=NAVY, ec="none",
                              alpha=0.75))

    # imshow and streamplot reset the limits, so set them last.
    ax.set_xlim(w, e)
    ax.set_ylim(s, n)
    ax.set_aspect(aspect, adjustable="box")

    fig.text(0.03, 1 - 0.45 / fig_h, f"Wind now · {title}", color="white",
             fontsize=20, fontweight="bold")
    model_note = (f"model {model['time'].replace('T', ' ')}" if model
                  else "model unavailable")
    fig.text(0.03, 1 - 0.75 / fig_h,
             f"Stations: {observed:%d.%m.%Y %H:%M} (measured, m/s; arrow = "
             f"where the wind blows)  ·  Background: Open-Meteo 10 m wind, "
             f"{model_note}", color="#a9b3d6", fontsize=10)

    cax = fig.add_axes([0.25, 0.42 / fig_h, 0.5, 0.16 / fig_h])
    bar = fig.colorbar(plt.cm.ScalarMappable(norm=NORM, cmap=CMAP),
                       cax=cax, orientation="horizontal")
    bar.set_ticks([0, 5, 10, 15, 20, 25])
    bar.ax.tick_params(colors="#a9b3d6", labelsize=10)
    bar.outline.set_visible(False)
    fig.text(0.23, 0.44 / fig_h, "m/s", color="#a9b3d6", fontsize=10,
             ha="right")
    fig.text(0.97, 0.08 / fig_h, "Data: flumen.club · Open-Meteo · Natural Earth",
             color="#6f7aa6", fontsize=9, ha="right")

    buf = io.BytesIO()
    fig.savefig(buf, format="png", facecolor=NAVY)
    plt.close(fig)
    return buf.getvalue()


def _caption(view: str, readings: list, observed: datetime) -> str:
    title, box, country = VIEWS[view]
    shown = [r for r in readings
             if (r["cc"] == country if country else _in_view(r, box))]
    live = sorted((r for r in shown if r["live"]), key=lambda r: -r["sp"])

    lines = [
        f"🌬️ <b>Wind map · {escape(title)}</b>",
        f"🕐 {observed:%d-%m-%Y %H:%M}",
        f"{len(live)} of {len(shown)} stations reporting",
        "",
    ]
    if live:
        lines.append("<b>Strongest now</b>")
        for r in live[:5]:
            gust = f", gusts {r['gu']:.1f}" if r["gu"] is not None else ""
            lines.append(
                f"{FLAGS.get(r['cc'], '')} {escape(r['name'])}: "
                f"{r['sp']:.1f} m/s{gust} {escape(r['dir'])}")
    else:
        lines.append("No station in this area is reporting right now.")
    return "\n".join(lines)


async def build_wind_map(view: str = "all") -> tuple[bytes, str]:
    """Return (png_bytes, html_caption) for a view key from VIEWS."""
    hit = _cached(f"image:{view}", IMAGE_TTL)
    if hit is not None:
        return hit

    async with httpx.AsyncClient(timeout=20) as client:
        stations, now, model = await asyncio.gather(
            _get_stations(client), _get_now(client), _get_model(client))

    readings, observed = _station_readings(stations, now)

    loop = asyncio.get_running_loop()
    png = await loop.run_in_executor(
        None, _render, view, readings, model, observed)
    result = (png, _caption(view, readings, observed))
    _cache[f"image:{view}"] = (time.time(), result)
    return result
