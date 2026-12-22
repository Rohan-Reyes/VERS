"""Keep earthquake records current from the USGS public catalogue."""

import json
import threading
import time
from datetime import datetime, timedelta, timezone
from urllib.request import Request, urlopen

URL = ("https://earthquake.usgs.gov/fdsnws/event/1/query?format=geojson&starttime={day}"
       "&minlatitude=4&maxlatitude=22&minlongitude=114&maxlongitude=128&minmagnitude=3&orderby=time-asc")
SCHEMA = ("CREATE TABLE IF NOT EXISTS seismic_events (id TEXT PRIMARY KEY, title TEXT, magnitude REAL, depth REAL, "
          "lat REAL, lon REAL, place TEXT, timestamp TEXT, epoch_ms INTEGER, source TEXT DEFAULT 'USGS', "
          "significance INTEGER DEFAULT 0, felt_intensity TEXT DEFAULT '')")

STATE = {"last_ok": None, "every": 3600}


def store(conn, features):
    rows = []
    for feature in features:
        p = feature.get("properties") or {}
        c = (feature.get("geometry") or {}).get("coordinates") or []
        if not feature.get("id") or len(c) < 2 or p.get("mag") is None or not p.get("time"):
            continue
        stamp = datetime.fromtimestamp(p["time"] / 1000, timezone.utc).isoformat()
        rows.append((feature["id"], p.get("title") or "", p["mag"], c[2] if len(c) > 2 else 0, c[1], c[0],
                     p.get("place") or "", stamp, p["time"], p.get("sig") or 0))
    conn.execute(SCHEMA)
    conn.executemany(
        "INSERT OR REPLACE INTO seismic_events (id, title, magnitude, depth, lat, lon, place, timestamp, epoch_ms, "
        "source, significance) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'USGS', ?)", rows)
    conn.commit()
    return len(rows)


def start(db_connect, every=3600):
    STATE["every"] = every
    def run():
        time.sleep(20)
        while True:
            try:
                day = (datetime.now(timezone.utc) - timedelta(days=180)).strftime("%Y-%m-%d")
                request = Request(URL.format(day=day), headers={"User-Agent": "VERS-Emergency-Monitor/1.0"})
                with urlopen(request, timeout=30) as response:
                    features = json.load(response).get("features", [])
                conn = db_connect()
                try:
                    print(f"[SEISMIC] Stored {store(conn, features)} events")
                    STATE["last_ok"] = time.time()
                finally:
                    conn.close()
            except Exception as error:
                print(f"[SEISMIC] Sync failed ({type(error).__name__})")
            time.sleep(every)

    threading.Thread(target=run, daemon=True).start()
