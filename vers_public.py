"""Read-only data for the public VERS site. Nothing here exposes nodes, reports or operator controls."""

import time
from datetime import datetime, timezone

import vers_bulletin
from flask import jsonify, render_template, request

FRESH_SECONDS = 720
LEVELS = ("Red", "Orange", "Yellow", "Advisory")
ENDPOINTS = {"public_landing", "public_summary", "public_area_check"}


def _in_ring(lon, lat, ring):
    inside = False
    j = len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        if (yi > lat) != (yj > lat) and lon < (xj - xi) * (lat - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def contains(geometry, lon, lat):
    geometry = geometry or {}
    kind = geometry.get("type")
    coordinates = geometry.get("coordinates", [])
    polygons = coordinates if kind == "MultiPolygon" else [coordinates] if kind == "Polygon" else []
    for rings in polygons:
        if rings and _in_ring(lon, lat, rings[0]) and not any(_in_ring(lon, lat, hole) for hole in rings[1:]):
            return True
    return False


def register(app, warnings, feed_updates, db_connect):
    def feed_state():
        feeds = {}
        for name in ("pagasa", "gdacs"):
            last = feed_updates.get(name)
            feeds[name] = {
                "updated": datetime.fromtimestamp(last, timezone.utc).isoformat() if last else None,
                "fresh": bool(last and time.time() - last < FRESH_SECONDS
                              and (name != "pagasa" or vers_bulletin.trustworthy())),
            }
        return feeds

    def rainfall(feature):
        props = feature.get("properties", {})
        area = props.get("name") or ""
        # The boundary file labels every municipality named Quezon as "Quezon City".
        if area.startswith("Quezon City, ") and "manila" not in area.lower():
            area = area.replace("Quezon City, ", "Quezon, ", 1)
        return {"level": props.get("alertlevel"), "area": area,
                "effect": props.get("description")}

    def public_summary():
        groups = {level: [] for level in LEVELS}
        for feature in (warnings.get("pagasa") or {}).get("features", []):
            item = rainfall(feature)
            if item["level"] in groups and item["area"] not in groups[item["level"]]:
                groups[item["level"]].append(item["area"])
        cyclones = {}
        for feature in (warnings.get("gdacs") or {}).get("features", []):
            props = feature.get("properties", {})
            if props.get("name"):
                cyclones.setdefault(props["name"], {
                    "name": props["name"], "level": props.get("alertlevel"), "country": props.get("country")})
        conn = db_connect()
        try:
            # Only entries an operator recorded; automatic guesses are not published.
            suspension = conn.execute(
                "SELECT level, scope, reason, issued_by, timestamp FROM class_suspensions "
                "WHERE active = 1 ORDER BY id DESC LIMIT 1").fetchone()
            quakes = []
            if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='seismic_events'").fetchone():
                cutoff = int((time.time() - 30 * 86400) * 1000)
                quakes = conn.execute(
                    "SELECT magnitude, place, epoch_ms FROM seismic_events "
                    "WHERE epoch_ms >= ? ORDER BY epoch_ms DESC LIMIT 5", (cutoff,)).fetchall()
        finally:
            conn.close()
        return jsonify({
            "feeds": feed_state(),
            "bulletin": {k: vers_bulletin.INFO[k] for k in ("issued", "unmatched")},
            "rainfall": groups,
            "cyclones": list(cyclones.values()),
            "suspension": dict(zip(("level", "scope", "reason", "issued_by", "timestamp"), suspension)) if suspension else None,
            "earthquakes": [dict(zip(("magnitude", "place", "epoch_ms"), row)) for row in quakes],
        })

    def public_area_check():
        # POST keeps the visitor's coordinates out of URLs and access logs; nothing is stored.
        data = request.get_json(silent=True)
        try:
            lat, lon = float(data["lat"]), float(data["lon"])
        except (TypeError, KeyError, ValueError):
            return jsonify({"message": "Send a latitude and longitude."}), 400
        if not (4 <= lat <= 22 and 115 <= lon <= 128):
            return jsonify({"message": "This check covers the Philippines only."}), 400
        hits = [rainfall(f) for f in (warnings.get("pagasa") or {}).get("features", [])
                if contains(f.get("geometry"), lon, lat)]
        hits.sort(key=lambda hit: LEVELS.index(hit["level"]) if hit["level"] in LEVELS else len(LEVELS))
        return jsonify({"feeds": feed_state(), "warnings": hits, "complete": not vers_bulletin.INFO["unmatched"]})

    app.add_url_rule("/api/public/summary", "public_summary", public_summary)
    app.add_url_rule("/api/public/area-check", "public_area_check", public_area_check, methods=["POST"])
    app.add_url_rule("/welcome", "public_landing", lambda: render_template("landing.html"))
