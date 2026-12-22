"""VERS warning log: every PAGASA rainfall bulletin and GDACS cyclone fix VERS sees is
stored here, so any period can be replayed later (dashboard "Rewind").

Tables (data/warning_log.db):
  bulletins   one row per distinct warning state (issued time + areas per level)
  storm_fixes one row per cyclone position (GDACS/JTWC), keyed by event + time
  events      timeline notes shown during a replay (dam levels, casualties, ...)
"""

import hashlib
import json
import os
import re
import sqlite3
from datetime import datetime, timedelta, timezone

PH = timezone(timedelta(hours=8))
DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "warning_log.db")
RANK = ["Red", "Orange", "Yellow", "Advisory"]


def _db():
    con = sqlite3.connect(DB, timeout=10)
    con.execute("""CREATE TABLE IF NOT EXISTS bulletins (
        id INTEGER PRIMARY KEY, t TEXT NOT NULL, observed TEXT NOT NULL, source TEXT, url TEXT,
        no TEXT, complete INTEGER DEFAULT 1, note TEXT, levels TEXT NOT NULL, raw TEXT,
        digest TEXT UNIQUE)""")
    con.execute("CREATE INDEX IF NOT EXISTS bulletins_t ON bulletins(t)")
    con.execute("""CREATE TABLE IF NOT EXISTS storm_fixes (
        eventid INTEGER, name TEXT, alertlevel TEXT, t TEXT, lat REAL, lon REAL,
        severity TEXT, report TEXT, source TEXT, PRIMARY KEY (eventid, t))""")
    con.execute("""CREATE TABLE IF NOT EXISTS events (
        id INTEGER PRIMARY KEY, t TEXT, text TEXT, url TEXT, UNIQUE (t, text))""")
    return con


def _iso(dt):
    return dt.astimezone(PH).isoformat(timespec="seconds")


def _norm_t(t):
    """Any ISO string -> PH-time ISO string (sortable as text within one offset)."""
    dt = datetime.fromisoformat(t.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=PH)
    return _iso(dt)


def _last(con, source_prefix):
    row = con.execute("SELECT t, levels FROM bulletins WHERE source LIKE ? ORDER BY t DESC, id DESC LIMIT 1",
                      (source_prefix + "%",)).fetchone()
    return row


def log_bulletin(raw, features, info=None, source="pagasa-ncrprsd", url=None, no=None,
                 note=None, complete=True, t=None):
    """Store a warning state if it differs from the last one logged for this source.
    features: the GeoJSON features vers_bulletin.parse returned. Returns True if stored."""
    info = info or {}
    if info.get("recognized") is False:
        return False          # page not understood: never log a guess
    levels = {}
    for f in features or []:
        p = f.get("properties", {})
        if p.get("name") and p.get("alertlevel"):
            levels[p["name"]] = p["alertlevel"]
    now = datetime.now(PH)
    t = _norm_t(t) if t else (_norm_t(info["issued"]) if info.get("issued") else _iso(now))
    if no is None and raw:
        m = re.search(r"Heavy Rainfall (?:Warning|Advisory)\s+No\.?\s*([\w-]+)", raw, re.I)
        no = m.group(1) if m else None
    lv_json = json.dumps(levels, sort_keys=True)
    con = _db()
    try:
        if source.startswith("pagasa"):
            last = _last(con, source)
            if last and last[1] == lv_json:
                return False  # same state as the previous poll
        digest = hashlib.sha1(f"{source}|{t}|{lv_json}".encode()).hexdigest()
        con.execute("INSERT OR IGNORE INTO bulletins (t, observed, source, url, no, complete, note, levels, raw, digest)"
                    " VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (t, _iso(now), source, url, no, int(bool(complete)), note, lv_json, raw, digest))
        con.commit()
        return con.total_changes > 0
    finally:
        con.close()


def log_gdacs(fc, source="gdacs-live"):
    """Store the current position of every tropical cyclone in a GDACS event list."""
    con = _db()
    try:
        for f in (fc or {}).get("features", []):
            p = f.get("properties", {})
            g = f.get("geometry") or {}
            if p.get("eventtype") != "TC" or g.get("type") != "Point":
                continue
            when = p.get("todate") or p.get("datemodified")
            if not when:
                continue
            t = _norm_t(when if re.search(r"[Z+]", when[10:]) else when + "Z")
            con.execute("INSERT OR IGNORE INTO storm_fixes VALUES (?,?,?,?,?,?,?,?,?)",
                        (p.get("eventid"), p.get("name") or p.get("eventname"), p.get("alertlevel"), t,
                         g["coordinates"][1], g["coordinates"][0],
                         (p.get("severitydata") or {}).get("severitytext"),
                         (p.get("url") or {}).get("report"), source))
        con.commit()
    finally:
        con.close()


def log_fix(eventid, name, alertlevel, t, lat, lon, severity=None, report=None, source="archive"):
    con = _db()
    try:
        con.execute("INSERT OR IGNORE INTO storm_fixes VALUES (?,?,?,?,?,?,?,?,?)",
                    (eventid, name, alertlevel, _norm_t(t), lat, lon, severity, report, source))
        con.commit()
    finally:
        con.close()


def log_event(t, text, url=None):
    con = _db()
    try:
        con.execute("INSERT OR IGNORE INTO events (t, text, url) VALUES (?,?,?)", (_norm_t(t), text, url))
        con.commit()
    finally:
        con.close()


_GEOM = {}


def _town_geometry(municities):
    """name ('Town, Province' exactly as vers_bulletin names it) -> slimmed geometry.
    municities: the boundary FeatureCollection (or a path to it)."""
    if _GEOM:
        return _GEOM
    if isinstance(municities, dict):
        fc = municities
    else:
        with open(municities, encoding="utf-8") as f:
            fc = json.load(f)

    def slim(c):
        if isinstance(c[0], (int, float)):
            return [round(c[0], 4), round(c[1], 4)]
        pts = [slim(x) for x in c]
        if pts and isinstance(pts[0][0], float) and len(pts) > 60:
            keep = pts[::2]
            if keep[-1] != pts[-1]:
                keep.append(pts[-1])
            pts = keep
        return pts
    for feat in fc.get("features", []):
        props = feat.get("properties", {})
        town, prov = props.get("NAME_2", ""), props.get("PROVINCE", "")
        if town == "Quezon City" and "manila" not in prov.lower():
            town = "Quezon"
        name = f"{town}, {prov}"
        if name not in _GEOM and feat.get("geometry"):
            _GEOM[name] = {"type": feat["geometry"]["type"], "coordinates": slim(feat["geometry"]["coordinates"])}
    return _GEOM


def rewind(start, end, municities):
    """Everything needed to replay [start, end]: bulletin states, cyclone tracks, events."""
    start, end = _norm_t(start), _norm_t(end)
    con = _db()
    try:
        cols = "t, source, url, no, complete, note, levels"
        # carry in the state in force at the start, but only if it is recent (bulletins last hours, not months)
        recent = _iso(datetime.fromisoformat(start) - timedelta(hours=24))
        prev = con.execute(f"SELECT {cols} FROM bulletins WHERE t < ? AND t >= ? ORDER BY t DESC, id DESC LIMIT 1", (start, recent)).fetchall()
        rows = con.execute(f"SELECT {cols} FROM bulletins WHERE t >= ? AND t <= ? ORDER BY t, id", (start, end)).fetchall()
        fixes = con.execute("SELECT eventid, name, alertlevel, t, lat, lon, severity, report FROM storm_fixes"
                            " WHERE t >= ? AND t <= ? ORDER BY eventid, t",
                            (_iso(datetime.fromisoformat(start) - timedelta(days=2)), end)).fetchall()
        events = con.execute("SELECT t, text, url FROM events WHERE t >= ? AND t <= ? ORDER BY t", (start, end)).fetchall()
    finally:
        con.close()
    geom = _town_geometry(municities)
    frames, towns = [], {}
    for t, source, url, no, complete, note, levels in prev + rows:
        lv = json.loads(levels)
        for name in lv:
            if name in geom:
                towns[name] = geom[name]
        mm = sorted({v for k, v in lv.items() if k.endswith("Metropolitan Manila")}, key=RANK.index)
        frames.append({"t": t, "no": no or "", "source": source, "url": url, "complete": bool(complete),
                       "note": note, "levels": lv, "metro_manila": mm[0] if mm else None})
    storms = {}
    for eventid, name, alert, t, lat, lon, sev, report in fixes:
        s = storms.setdefault(eventid, {"name": name, "alertlevel": alert, "severitytext": sev or "",
                                        "report": report, "track": []})
        s["track"].append({"t": t, "lat": lat, "lon": lon})
        s["alertlevel"] = alert or s["alertlevel"]
    return {"range": [start, end], "frames": frames, "towns": towns,
            "storms": [s for s in storms.values() if len(s["track"]) > 0],
            "events": [{"t": t, "text": x, "url": u} for t, x, u in events]}


def coverage():
    con = _db()
    try:
        b = con.execute("SELECT MIN(t), MAX(t), COUNT(*) FROM bulletins").fetchone()
        s = con.execute("SELECT COUNT(*) FROM storm_fixes").fetchone()[0]
        return {"first": b[0], "last": b[1], "bulletins": b[2], "storm_fixes": s}
    finally:
        con.close()
