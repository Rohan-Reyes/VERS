"""Tropical cyclone data from GDACS, cut down to storms that matter to the Philippines.

The GDACS list is global and slow (about 7 s, 500 KB), so it is fetched with a generous
timeout, trimmed to a watch area around PAGASA's Philippine Area of Responsibility (PAR),
and the last good copy is kept when a fetch fails.
"""

import json
import math
import time
import urllib.request

URL = "https://www.gdacs.org/gdacsapi/api/events/geteventlist/MAP?eventtype=TC"
TIMEOUT = 30
# PAGASA's PAR boundary as (lon, lat).
PAR = [(115, 5), (115, 15), (120, 21), (120, 25), (135, 25), (135, 5)]
# Storms anywhere in this box are kept for the operator map, so approaching ones show early.
WATCH = (105.0, 0.0, 150.0, 30.0)  # min lon, min lat, max lon, max lat
MANILA = (121.0, 14.6)

STATE = {"ok": None, "last_error": None, "last_ok": None}


def _points(geometry):
    coords = (geometry or {}).get("coordinates")
    stack = [coords]
    while stack:
        item = stack.pop()
        if not isinstance(item, list) or not item:
            continue
        if isinstance(item[0], (int, float)):
            if len(item) >= 2:
                yield float(item[0]), float(item[1])
        else:
            stack.extend(item)


def in_par(lon, lat):
    inside = False
    j = len(PAR) - 1
    for i in range(len(PAR)):
        xi, yi = PAR[i]
        xj, yj = PAR[j]
        if (yi > lat) != (yj > lat) and lon < (xj - xi) * (lat - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def distance_km(lon1, lat1, lon2, lat2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(a))


def _watched(geometry):
    x0, y0, x1, y1 = WATCH
    return any(x0 <= lon <= x1 and y0 <= lat <= y1 for lon, lat in _points(geometry))


def trim(collection):
    """Keep every feature of each event that has any point in the watch area."""
    features = (collection or {}).get("features") or []
    keep = {f.get("properties", {}).get("eventid") for f in features if _watched(f.get("geometry"))}
    keep.discard(None)
    return {"type": "FeatureCollection",
            "features": [f for f in features if f.get("properties", {}).get("eventid") in keep]}


def fetch():
    """Return the trimmed collection, or None when GDACS could not be read. Logs only changes of state."""
    error = None
    for attempt in range(2):
        try:
            request = urllib.request.Request(URL, headers={"User-Agent": "VERS-Emergency-Monitor/1.0"})
            with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
                data = trim(json.loads(response.read().decode("utf-8")))
            if STATE["ok"] is not True:
                print(f"[GDACS] Feed OK, {len({f['properties'].get('eventid') for f in data['features']})} storm(s) near PAR")
            STATE.update(ok=True, last_ok=time.time(), last_error=None)
            return data
        except Exception as exc:  # network, HTTP and JSON errors all mean "keep the last copy"
            error = f"{type(exc).__name__}: {exc}"
            if attempt == 0:
                time.sleep(5)
    if STATE["ok"] is not False:
        print(f"[GDACS] Feed unavailable ({error}); keeping the last good copy and retrying every poll")
    STATE.update(ok=False, last_error=error)
    return None


def summary(collection):
    """One entry per storm, nearest to the Philippines first, for the public page."""
    events = {}
    for feature in (collection or {}).get("features") or []:
        props = feature.get("properties") or {}
        geometry = feature.get("geometry") or {}
        eid = props.get("eventid")
        if eid is None:
            continue
        event = events.setdefault(eid, {"props": props, "position": None})
        if geometry.get("type") == "Point" and (props.get("Class") == "Point_Centroid" or event["position"] is None):
            coords = geometry.get("coordinates") or []
            if len(coords) >= 2:
                event["position"] = (float(coords[0]), float(coords[1]))
    out = []
    for event in events.values():
        props, position = event["props"], event["position"]
        if position is None:
            continue
        lon, lat = position
        severity = props.get("severitydata") or {}
        out.append({
            "name": props.get("eventname") or props.get("name") or "Unnamed storm",
            "level": props.get("alertlevel"),
            "strength": severity.get("severitytext"),
            "in_par": in_par(lon, lat),
            "distance_km": round(distance_km(lon, lat, *MANILA)),
            "updated": props.get("todate") or props.get("datemodified"),
            "report": (props.get("url") or {}).get("report"),
        })
    out.sort(key=lambda item: (not item["in_par"], item["distance_km"]))
    return out
