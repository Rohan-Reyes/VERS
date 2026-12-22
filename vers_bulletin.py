"""Read PAGASA regional heavy rainfall warnings into municipality features.

Names match exactly after normalisation. Anything that cannot be placed is kept in
INFO["unmatched"], so a gap is shown instead of silently reading as "no warning".
"""

import json
import re
import threading
import unicodedata
from datetime import datetime, timedelta, timezone

PH = timezone(timedelta(hours=8))
DETAILS = {
    "Red": ("Torrential (>30 mm/h)", "Serious FLOODING is expected in low-lying & lakeshore areas. Evacuation advised."),
    "Orange": ("Intense (15-30 mm/h)", "FLOODING is THREATENING in flood-prone areas. High alert active."),
    "Yellow": ("Heavy (7.5-15 mm/h)", "Possible FLOODING in low-lying areas. Community preparedness active."),
    "Advisory": ("Light-to-Moderate with Occasional Heavy (2.5-7.5 mm/h)", "Light to moderate rain with occasional heavy rain."),
}
RANK = list(DETAILS)
INFO = {"recognized": None, "issued": None, "unmatched": []}
_BOUNDARIES = None
_BOUNDARIES_LOCK = threading.Lock()


def boundaries(path="static/municities.json"):
    """Municipal boundaries, parsed once and shared by every caller."""
    global _BOUNDARIES
    with _BOUNDARIES_LOCK:
        if _BOUNDARIES is None:
            with open(path, encoding="utf-8") as handle:
                _BOUNDARIES = json.load(handle)
    return _BOUNDARIES

# The boundary file lost every n-with-tilde; these are the affected names, plus renamed towns.
ALIASES = {
    "doaremediostrinidad": "donaremediostrinidad", "dasmarias": "dasmarinas", "bian": "binan", "losbaos": "losbanos",
    "pearanda": "penaranda", "muoz": "munoz", "scienceofmunoz": "munoz", "kalookan": "caloocan",
    "montalban": "rodriguez", "baliwag": "baliuag", "generalnatividad": "generalmamertonatividad", "bulakan": "bulacan",
}
MANILA = {"metromanila", "metropolitanmanila", "ncr", "nationalcapitalregion", "ncrnationalcapitalregion"}


def norm(name):
    text = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode().lower()
    for short, full in (("gen", "general"), ("sta", "santa"), ("sto", "santo")):
        text = re.sub(rf"\b{short}\b\.?", full, text)
    text = re.sub(r"\b(city of|city|the rest of|rest of|portions? of|province of|province)\b", " ", text)
    key = re.sub(r"[^a-z0-9]", "", text)
    key = "metromanila" if key in MANILA else key
    return ALIASES.get(key, key)


def split_areas(text):
    """'A, B(x, y) and C(z)' -> [('A', []), ('B', ['x', 'y']), ('C', ['z'])]"""
    parts, depth, current = [], 0, ""
    for token in re.split(r"([(),;]|\band\b)", text):
        depth += (token == "(") - (token == ")")
        if depth <= 0 and token in (",", ";", "and"):
            parts.append(current)
            current = ""
        else:
            current += token
    areas = []
    for part in parts + [current]:
        match = re.match(r"\s*([^()]*?)\s*(?:\((.*)\)?)?\s*\.?\s*$", part, re.S)
        if match and match.group(1).strip(" ."):
            inside = (match.group(2) or "").rstrip(") .")
            towns = [t.strip() for t in re.split(r"[,;]|\band\b", inside) if t.strip()]
            areas.append((match.group(1).strip(" ."), towns))
    return areas


def sections(body):
    levels = re.finditer(
        r"\b(RED|ORANGE|YELLOW)\s+WARNING\s+LEVEL\s*:?\s*(.*?)"
        r"(?=ASSOCIATED|\b(?:RED|ORANGE|YELLOW)\s+WARNING|Meanwhile|The public|$)", body, re.I | re.S)
    found = [(m.group(1).title(), m.group(2)) for m in levels]
    lighter = re.finditer(
        r"(?:light|moderate)\s+to\s+(?:moderate|heavy)\b[^:()]{0,90}?\b(?:over|affecting|across|in)\s+(.*?)"
        r"(?=\s+within\b|\s+which\b|\s+that\b|Meanwhile|ASSOCIATED|The public|$)", body, re.I | re.S)
    return found + [("Advisory", m.group(1)) for m in lighter]


def parse(text, all_provinces):
    text = re.sub(r"\s+", " ", text)
    info = {"recognized": True, "issued": None, "unmatched": []}
    start = (re.search(r"Heavy Rainfall (?:Warning|Advisory)\s+No", text, re.I)
             or re.search(r"\b(?:RED|ORANGE|YELLOW) WARNING LEVEL", text, re.I))
    if not start:
        info["recognized"] = bool(re.search(r"\bno\s+(?:heavy\s+)?rainfall\s+(?:warning|advisory)", text, re.I))
        INFO.update(info)
        return []
    body = re.split(r"For more information|no Thunderstorm Advisory", text[start.start():], maxsplit=1)[0]
    stamp = re.search(r"Issued at:?\s*(\d{1,2}:\d{2})\s*([AP]M),?\s*(\d{1,2})\s+([A-Za-z]+),?\s+(\d{4})", body, re.I)
    if stamp:
        try:
            moment = datetime.strptime(" ".join(stamp.groups()).upper(), "%I:%M %p %d %B %Y")
            info["issued"] = moment.replace(tzinfo=PH).isoformat()
        except ValueError:
            pass

    towns = {}
    for feature in all_provinces.get("features", []):
        props = feature.get("properties", {})
        name = str(props.get("NAME_2", ""))
        if not re.search(r"\blake\b|waterbody", name, re.I):
            towns.setdefault(norm(props.get("PROVINCE", "")), {}).setdefault(norm(name), []).append(feature)

    chosen = {}
    found = sections(body)
    for level, areas in found:
        for province, names in split_areas(areas):
            group = towns.get(norm(province))
            if group is None:
                info["unmatched"].append(province)
                continue
            info["unmatched"] += [f"{n}, {province}" for n in names if norm(n) not in group]
            keys = [norm(n) for n in names if norm(n) in group] if names else list(group)
            for key in keys:
                for feature in group[key]:
                    old = chosen.get(id(feature))
                    if old is None or RANK.index(level) < RANK.index(old[0]):
                        chosen[id(feature)] = (level, feature)
    if not found and not re.search(r"terminat|lifted|\bno\s+(?:heavy\s+)?rainfall", body, re.I):
        info["recognized"] = False
    INFO.update(info)

    warnings = []
    for level, feature in chosen.values():
        props = dict(feature["properties"])
        rate, effect = DETAILS[level]
        town = props.get("NAME_2", "")
        if town == "Quezon City" and norm(props.get("PROVINCE")) != "metromanila":
            town = "Quezon"
        props.update(name=f"{town}, {props.get('PROVINCE', '')}", alertlevel=level,
                     rainfall_rate=rate, description=effect)
        warnings.append({**feature, "properties": props})
    return warnings


def trustworthy(now=None):
    """False when the page was not understood or the bulletin is over four hours old."""
    if INFO["recognized"] is False:
        return False
    if INFO["issued"]:
        return (now or datetime.now(PH)) - datetime.fromisoformat(INFO["issued"]) < timedelta(hours=4)
    return True
