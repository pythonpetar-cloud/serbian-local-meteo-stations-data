# Local Meteo API

A weather data aggregator built for paragliders and outdoor athletes -- pulls
real-time conditions (wind, pressure, rain, gust alerts) from several
independent Serbian weather station APIs and makes them available through a
REST API and a Telegram bot.

## Why

Paragliding and outdoor sports depend on conditions that generic weather
apps don't surface well -- wind gusts, sudden pressure drops, hyper-local
station readings. This project pulls data straight from the small local
meteo stations pilots already trust, and puts it one command away in
Telegram instead of requiring a browser and a bookmark list.

## How it works

The project has two interfaces on top of the same aggregation logic:

- **REST API** (FastAPI) -- `GET /station/{id}` and `GET /stations` return
  live, normalized data for one or all stations.
- **Telegram bot** (`python-telegram-bot`) -- `/station <name>` fetches a
  station by name (diacritics optional -- "Fruska gora" resolves to
  "Fruška gora"), `/stations` lists all available stations as deep links
  you can tap directly, `/rajac` is a shortcut for a specific station
  with richer data (fog risk, trail state, hiking index, rapid-change alerts),
  and `/map` sends a live wind map image (see below).

Data fetching, message formatting, and bot command handling live in
separate modules, so the same underlying data can be reused by either
interface without duplication.

```
[station APIs] --(httpx, async)--> [aggregator] --+--> [FastAPI REST API]
                                                    +--> [Telegram bot]
```

## Features

- Aggregates multiple independent station APIs behind one consistent shape
- Async, concurrent fetching (httpx) -- multi-station requests don't block
  on each other
- One custom station (Rajac) has a different upstream shape entirely
  (fog risk, trail conditions, rapid-change alerts) and is normalized into
  the same interface as the standard stations
- Wind is shown in m/s, since paragliders think in m/s, with km/h in
  brackets. All station APIs (flumen.club and Rajac) send wind in m/s;
  km/h is derived as m/s × 3.6
- Telegram deep-linking: tapping a station in `/stations` opens the bot
  with that station pre-selected, no typing required
- `/map` wind map: a freshly drawn image of the whole flumen.club network
  (Croatia, Serbia, Bosnia and Herzegovina, Montenegro). Model wind from
  Open-Meteo is the background colour and streamlines; each station's
  measured wind is a coloured dot with its speed in m/s and an arrow
  pointing where the wind blows. `/map serbia`, `/map croatia` and
  `/map montenegro` zoom in (Serbian names work too), buttons under the
  image switch region, and the caption lists the five strongest stations.
  Rajac is not on the map. Maps are cached for 2 minutes and the model
  grid for 1 hour, to stay within Open-Meteo's free limits
- Diacritic-insensitive station name matching for typing convenience
- Per-station error isolation -- one failing station doesn't break a
  multi-station request

## Tech stack

Python · FastAPI · httpx (async) · python-telegram-bot · matplotlib

## Project structure

```
.
├── main.py           # FastAPI app and routes
├── weather.py         # station data fetching, normalization, name matching
├── formatter.py        # Telegram message formatting (HTML)
├── windmap.py          # /map wind map: data fetching and drawing
├── data/borders.json   # country borders for the map (Natural Earth)
└── telegram_bot.py      # bot commands and handlers
```

## Running locally

```bash
git clone https://github.com/pythonpetar-cloud/REPO-NAME.git
cd REPO-NAME
pip install -r requirements.txt
```

Create a `.env` file:

```
TELEGRAM_BOT_TOKEN=your_bot_token
BOT_USERNAME=your_bot_username
```

Run the API:

```bash
uvicorn main:app --reload
```

Run the Telegram bot (separate process):

```bash
python telegram_bot.py
```

## Deploying to the Oracle Cloud VM

The bot runs on an Ubuntu 20.04 VM as the systemd service `meteo-bot`,
from a git clone in `~/serbian-local-meteo-stations-data` (Python 3.8
venv). To ship changes, push to `main`, then run:

```bash
./deploy/deploy.sh
```

It pulls `origin/main` on the VM, installs requirements and restarts the
service. Defaults: host `152.70.46.131`, user `ubuntu`, key
`~/.ssh/oracle_vm_key` (override with `VM_HOST`, `VM_USER`, `SSH_KEY`).
Keep code compatible with Python 3.8. Don't run the bot locally at the
same time: Telegram allows only one polling instance per token.

Logs: `ssh -i ~/.ssh/oracle_vm_key ubuntu@152.70.46.131 'journalctl -u meteo-bot -f'`

## Status

Actively used. Next steps: additional stations, and possibly a simple web
dashboard alongside the API and bot.
