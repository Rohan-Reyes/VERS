"""Backfill the VERS warning log with PAGASA NCR-PRSD rainfall bulletins for 5-15 Aug 2026,
reconstructed from news reports that reprint each bulletin's area lists, plus GDACS (JTWC)
cyclone tracks and timeline events. Run from ~/vers_project:  venv/bin/python data/rewind/backfill_aug2026.py
Every area list is read from the saved source text; nothing is typed in by hand except the two
PAGASA posts whose text is only partly legible (marked incomplete)."""

import json, re, sys, os, html
sys.path.insert(0, os.getcwd())
import vers_bulletin, vers_warnlog

R = "data/rewind/"
munis = json.load(open("static/municities.json", encoding="utf-8"))
TOWNS = {}
for f in munis["features"]:
    p = f["properties"]
    TOWNS.setdefault(vers_bulletin.norm(p.get("PROVINCE", "")), set()).add(vers_bulletin.norm(p.get("NAME_2", "")))
PROVS = sorted({f["properties"]["PROVINCE"] for f in munis["features"] if f["properties"].get("PROVINCE")} | {"Metro Manila"},
               key=len, reverse=True)
JUNK = [r"Article continues after this advertisement", r"FEATURED STORIES.*?Cavite politics", r"Advertisement",
        r"READ: Pagasa reports increase in water levels of 6 out of 9 in monitored dams",
        r"LIVE UPDATES: Habagat rains affect parts of PH on Friday \(Aug\. 14, 2026\)"]


def src(key):
    p = R + "src/" + key + ".txt"
    return open(p if os.path.exists(p) else R + "art_" + key + ".txt", encoding="utf-8").read()


def gma_item(day_key, title_re):
    raw = open(R + "src/" + day_key + ".html", encoding="utf-8").read()
    for m in re.finditer(r'"update_item_title":"((?:\\.|[^"\\])*)","update_item_body":"((?:\\.|[^"\\])*)"', raw):
        title = json.loads('"' + m.group(1) + '"')
        if re.search(title_re, title):
            body = json.loads('"' + m.group(2) + '"')
            return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", body)))
    raise LookupError(title_re)


def between(t, a, b):
    m = re.search(a, t, re.S)
    assert m, "start not found: " + a
    e = re.search(b, t[m.end():], re.S)
    return t[m.end(): m.end() + (e.start() if e else len(t) - m.end())]


def is_town(prov, words):
    return vers_bulletin.norm(words) in TOWNS.get(vers_bulletin.norm(prov), ())


def to_bulletin(seg):
    """'Metro Manila Zambales Bataan Pampanga (a, b) Cavite: c, d and e Bulacan Hagonoy Paombong'
    -> 'Metro Manila, Zambales, Bataan, Pampanga(a, b), Cavite(c, d, e), Bulacan(Hagonoy, Paombong)'.
    Stops at the first word that is neither a province nor one of the current province's towns."""
    for j in JUNK:
        seg = re.sub(j, " ", seg)
    seg = seg.replace(" ", " ")
    toks = list(re.finditer(r"\(|\)|:|[^\s,;():]+", seg))
    words = [m.group(0) for m in toks]
    out, i, n = [], 0, len(words)

    def skip(i):
        while i < n and words[i].lower() in ("and", "&", ".", "-"):
            i += 1
        return i

    def prov_at(i):
        for p in PROVS:
            k = len(p.split())
            if " ".join(words[i:i + k]).rstrip(".").lower() == p.lower():
                return p, k
        return None, 0

    def town_at(prov, i):
        for k in (4, 3, 2, 1):
            cand = " ".join(words[i:i + k]).rstrip(".")
            if i + k <= n and is_town(prov, cand):
                return cand, k
        return None, 0

    while True:
        i = skip(i)
        if i >= n:
            break
        prov, k = prov_at(i)
        if not prov:
            break
        i += k
        if i < n and words[i] == "(":
            j = next((x for x in range(i, n) if words[x] == ")"), n)
            inner = seg[toks[i].end(): toks[j].start() if j < n else len(seg)]
            parts = [x.strip(" .") for x in re.split(r",|\band\b", inner) if x.strip(" .")]
            out.append(f"{prov}({', '.join(parts)})")
            i = j + 1
            continue
        if i < n and words[i] == ":":
            i += 1
        towns = []
        while True:
            i2 = skip(i)
            if i2 >= n:
                i = i2
                break
            t, k = town_at(prov, i2)
            if not t:
                break
            p2, k2 = prov_at(i2)
            if p2 and p2 != prov:
                nxt = skip(i2 + k2)
                # a word that is both a town here and a province: it is the province if its own towns follow
                if nxt < n and (words[nxt] == "(" or town_at(p2, nxt)[0]) and not town_at(prov, nxt)[0]:
                    break
            towns.append(t)
            i = i2 + k
        out.append(f"{prov}({', '.join(towns)})" if towns else prov)
    return ", ".join(out)


def _commas(prov, words):
    names, i = [], 0
    s = " ".join(words)
    parts = [x.strip(" .") for x in re.split(r",|\band\b", s) if x.strip(" .")]
    return ", ".join(parts)


def bulletin_text(no, issued, red="", orange="", yellow="", adv=""):
    parts = [f"Heavy Rainfall Warning No. {no} Issued at: {issued}"]
    for lvl, v in (("RED", red), ("ORANGE", orange), ("YELLOW", yellow)):
        if v:
            parts.append(f"{lvl} WARNING LEVEL: {v}. ASSOCIATED HAZARD: flooding.")
    if adv:
        parts.append(f"Meanwhile, light to moderate with occasional heavy rains are affecting {adv} which may persist within 3 hours.")
    return " ".join(parts)


MT = lambda k: src(k)
REC = []


def rec(t, no, source, url, red="", orange="", yellow="", adv="", complete=True, note=None, lifted=False):
    REC.append(dict(t=t, no=no, source=source, url=url, red=red, orange=orange, yellow=yellow, adv=adv,
                    complete=complete, note=note, lifted=lifted))


# --- 8 Aug -----------------------------------------------------------------
t = MT("0808_1400_mt")
rec("2026-08-08T14:00:00+08:00", "(2:00 PM)", "archive: The Manila Times",
    "https://www.manilatimes.net/2026/08/08/news/red-rainfall-warning-issued-over-metro-manila-central-and-southern-luzon-due-to-heavy-monsoon-rains/2401361",
    red=between(t, r"red rainfall warning has been issued for ", r"\. Areas under red"),
    orange=between(t, r"Orange rainfall warning was declared in ", r"\. Get the latest"),
    yellow=between(t, r"yellow rainfall warning was declared in ", r"\. Advertisement"),
    adv=between(t, r"heavy rains are affecting ", r" which may persist"))
t = MT("0808_1700_mt")
rec("2026-08-08T17:00:00+08:00", "(5:00 PM)", "archive: The Manila Times",
    "https://www.manilatimes.net/2026/08/09/news/metro-manila-six-other-areas-remain-on-red-rainfall-warning/2401484",
    red=between(t, r"warning level has been decleared for ", r"\. Areas under red"),
    orange=between(t, r"Orange rainfall warning is declared in ", r"\. Get the latest"),
    yellow=between(t, r"Yellow rainfall warning is declared in ", r"\. Advertisement"),
    adv=between(t, r"heavy rains are affecting ", r" which may persist"))
rec("2026-08-08T23:00:00+08:00", "30", "archive: PAGASA-DOST on X", "https://x.com/dost_pagasa/status/2086107278521020677",
    red="Metro Manila, Cavite, Batangas, Bataan, Laguna(San Pedro, Binan, Santa Rosa, Cabuyao), Rizal(Taytay, Cainta, Angono)",
    complete=False, note="Only the start of the RED list was recoverable; the rest of this bulletin is not shown.")
# --- 9 Aug -----------------------------------------------------------------
t = src("inq_2280735")
rec("2026-08-09T20:00:00+08:00", "(8:00 PM)", "archive: Inquirer",
    "https://newsinfo.inquirer.net/2280735/heavy-rainfall-warning-stays-in-11-luzon-areas-red-warning-lifted",
    orange=to_bulletin(between(t, r"Areas under orange rainfall warning", r"Under the orange")),
    yellow=to_bulletin(between(t, r"Areas under yellow rainfall warning", r"Under the yellow|Meanwhile|$")))
# --- 10 Aug ----------------------------------------------------------------
rec("2026-08-10T02:00:00+08:00", "39", "archive: PAGASA-DOST on X", "https://x.com/dost_pagasa/status/2086513524520706335",
    orange="Zambales and Bataan", yellow="Metro Manila", complete=False,
    note="The YELLOW list was cut off after Metro Manila; only the legible part is shown.")
t = src("0810_0800_inq")
rec("2026-08-10T08:00:00+08:00", "(8:00 AM)", "archive: Inquirer",
    "https://newsinfo.inquirer.net/2280976/metro-manila-6-other-areas-under-orange-rainfall-warning-on-aug-10",
    orange=to_bulletin(between(t, r"flooding was .threatening:. ", r" The orange heavy")),
    yellow=to_bulletin(between(t, r"cautions residents to be alert: ", r" The yellow heavy")),
    adv=to_bulletin(between(t, r"persist within three hours: ", r" /apl/")))
t = src("inq_2281107")
rec("2026-08-10T11:00:00+08:00", "(11:00 AM)", "archive: Inquirer",
    "https://newsinfo.inquirer.net/2281107/fwd-rainfall-warning-over-metro-manila-nearby-areas-downgraded-to-yellow",
    yellow=to_bulletin(between(t, r"The yellow level covered the following areas:", r"Earlier at 8")),
    adv=to_bulletin(between(t, r"These include the following areas:", r"$")))
# --- 11 Aug ----------------------------------------------------------------
rec("2026-08-11T05:00:00+08:00", "48-Final", "archive: PAGASA-DOST on X", "https://x.com/dost_pagasa/status/2086920764578726147",
    lifted=True, note="Light to moderate rains observed over Zambales, Pampanga, Batangas and Bataan; all rainfall warnings lifted.")
# --- 12 Aug ----------------------------------------------------------------
t = src("inq_2283143")
rec("2026-08-12T14:00:00+08:00", "(2:00 PM)", "archive: Inquirer",
    "https://newsinfo.inquirer.net/2283143/heavy-rainfall-warning-in-ncr-7-other-parts-of-luzon-wednesday-afternoon-pagasa",
    yellow=to_bulletin(between(t, r"f.r the follwing areas:", r"Areas with a yellow")))
# --- 13 Aug ----------------------------------------------------------------
for key, when, url in (("gma_998388", "2026-08-13T10:15:00+08:00", "https://www.gmanetwork.com/news/weather/content/998388/yellow-rainfall-warning-over-ncr-6-other-areas-on-thursday-morning/story/"),
                       ("gma_998395", "2026-08-13T11:00:00+08:00", "https://www.gmanetwork.com/news/weather/content/998395/yellow-rainfall-warning-up-in-ncr-8-areas/story/")):
    t = src(key)
    rec(when, "(" + ("10:15 AM" if "10:15" in when else "11:00 AM") + ")", "archive: GMA News", url,
        yellow=to_bulletin(between(t, r"flood-prone areas of the following locations:", r"PAGASA issues")),
        adv=to_bulletin(between(t, r"persist for up to three hours:", r"PAGASA advised|Other Stories|$")))
t = src("mt_2404577")
rec("2026-08-13T14:00:00+08:00", "(2:00 PM)", "archive: The Manila Times",
    "https://www.manilatimes.net/2026/08/13/news/metro-manila-stays-under-yellow-rainfall-alert-as-more-areas-affected/2404577",
    yellow=between(t, r"the alert has been issued in ", r"\. Moderate rains"),
    adv=to_bulletin(between(t, r"Meanwhile,", r"$")))
t = src("mt_2404651")
rec("2026-08-13T17:00:00+08:00", "11", "archive: The Manila Times",
    "https://www.manilatimes.net/2026/08/13/news/yellow-alert-lifted-in-metro-manila-nearby-areas-pagasa/2404651",
    yellow=between(t, r"alert, however, remains in ", r"\. Areas under"),
    adv=to_bulletin(between(t, r"within the next 3 hours in ", r"$")))
# --- 14 Aug ----------------------------------------------------------------
b = gma_item("gma_live_0814", r"^Orange rainfall warning raised in Zambales")
rec("2026-08-14T05:00:00+08:00", "(5:00 AM)", "archive: GMA News",
    "https://www.gmanetwork.com/news/weather/content/998510/orange-rainfall-warning-raised-in-zambales-bataan-yellow-warning-up-in-metro-manila-5-areas/story/",
    orange=to_bulletin(between(b, r"\(Flooding is threatening\)", r"Yellow Rainfall Warning")),
    yellow=to_bulletin(between(b, r"\(Possible flood in flood prone areas\)", r"PAGASA|$")))
t = src("gma_998513")
rec("2026-08-14T08:00:00+08:00", "(8:00 AM)", "archive: GMA News",
    "https://www.gmanetwork.com/news/weather/content/998513/orange-rainfall-warning-still-up-in-zambales-bataan-yellow-warning-in-metro-manila-6-areas/story/",
    orange=to_bulletin(between(t, r"\(Flooding is still threatening\)", r"Yellow Rainfall Warning")),
    yellow=to_bulletin(between(t, r"\(Possible flood in flood prone areas\)", r"$")))
LIVE14 = "https://www.gmanetwork.com/news/weather/content/998524/live-updates-habagat-rains-affect-parts-of-ph-on-friday-aug-14-2026/story/"
b = gma_item("gma_live_0814", r"Friday, 11 am")
rec("2026-08-14T11:00:00+08:00", "(11:00 AM)", "archive: GMA News", LIVE14,
    orange=to_bulletin(between(b, r"\(Flooding is still threatening\)", r"Yellow Rainfall Warning")),
    yellow=to_bulletin(between(b, r"\(Flooding in flood-prone areas\)", r"PAGASA said|$")),
    adv=to_bulletin(between(b, r"over the following areas:", r"$")))
for title, when in ((r"Friday, 2 pm", "2026-08-14T14:00:00+08:00"), (r"Friday, 5 pm", "2026-08-14T17:00:00+08:00")):
    b = gma_item("gma_live_0814", title)
    rec(when, "(" + {"2": "2:00 PM", "5": "5:00 PM"}[title.split(", ")[1][0]] + ")", "archive: GMA News", LIVE14,
        orange=to_bulletin(between(b, r"\(Flooding is still threatening\)", r"Yellow Rainfall Warning")),
        yellow=to_bulletin(between(b, r"\(Flooding in flood-prone areas\)", r"PAGASA said|$")))
b = gma_item("gma_live_0814", r"RAINFALL ADVISORY")
rec("2026-08-14T23:00:00+08:00", "(11:00 PM advisory)", "archive: GMA News", LIVE14,
    adv=to_bulletin(between(b, r"in the following areas:", r"Light to moderate rains affecting")) + ", " +
        to_bulletin(between(b, r"Light to moderate rains affecting", r"which may persist")),
    note="Rainfall warnings lifted in Zambales and Bataan; light to moderate rains only.")

# --- write to the log ---------------------------------------------------------
import sqlite3
con = sqlite3.connect(vers_warnlog.DB) if os.path.exists(vers_warnlog.DB) else None
if con:
    con.execute("DELETE FROM bulletins WHERE source LIKE 'archive:%' AND t >= '2026-08-05' AND t < '2026-08-16'")
    con.execute("DELETE FROM storm_fixes WHERE source='archive-gdacs' AND t >= '2026-07-27' AND t < '2026-08-16'")
    con.execute("DELETE FROM events WHERE t >= '2026-08-05' AND t < '2026-08-16'")
    con.commit(); con.close()

for r in REC:
    text = None
    feats, unmatched = [], []
    if not r["lifted"]:
        text = bulletin_text(r["no"], r["t"], r["red"], r["orange"], r["yellow"], r["adv"])
        feats = vers_bulletin.parse(text, munis)
        unmatched = vers_bulletin.INFO["unmatched"]
    counts = {}
    for f in feats:
        counts[f["properties"]["alertlevel"]] = counts.get(f["properties"]["alertlevel"], 0) + 1
    mm = [f["properties"]["alertlevel"] for f in feats if f["properties"]["name"].endswith("Metropolitan Manila")]
    print(f"{r['t'][5:16]} {r['no']:>20} {str(counts):60} MM={sorted(set(mm))} unmatched={unmatched}")
    vers_warnlog.log_bulletin(text, feats, {"recognized": True}, source=r["source"], url=r["url"], no=r["no"],
                              note=r["note"], complete=r["complete"], t=r["t"])

for key, eventid, report in (("dolphin", 1001297, "https://www.gdacs.org/report.aspx?eventid=1001297&episodeid=55&eventtype=TC"),
                             ("peilou", 1001298, "https://www.gdacs.org/report.aspx?eventid=1001298&episodeid=28&eventtype=TC")):
    g = json.load(open(R + key + "_geom.json"))
    for f in g["features"]:
        p = f["properties"]
        if not p.get("Class", "").startswith("Point_Polygon_Point_"):
            continue
        ring = f["geometry"]["coordinates"][0]
        k = p["key"]
        vers_warnlog.log_fix(eventid, "Tropical Cyclone " + p["eventname"], p.get("alertlevel"),
                             f"2026-{k[:2]}-{k[2:4]}T{k[4:6]}:{k[6:]}:00Z",
                             round(sum(c[1] for c in ring) / len(ring), 2), round(sum(c[0] for c in ring) / len(ring), 2),
                             (p.get("severitydata") or {}).get("severitytext"), report, source="archive-gdacs")

EVENTS = [
    ("2026-08-06T18:00:00+08:00", "PAGASA Impact-Based Warning No. 1 (heavy rainfall/flood) for 6–9 Aug: habagat enhanced by TC Maymay and Dolphin.", "https://x.com/dost_pagasa/status/2085312607486091277"),
    ("2026-08-08T14:00:00+08:00", "PAGASA raises RED rainfall warning over Metro Manila.", "https://www.manilatimes.net/2026/08/08/news/red-rainfall-warning-issued-over-metro-manila-central-and-southern-luzon-due-to-heavy-monsoon-rains/2401361"),
    ("2026-08-08T16:30:00+08:00", "MMDA reports flooding in parts of Manila, Parañaque, Malabon and Makati; roads still passable.", "https://tribune.net.ph/2026/08/08/habagat-floods-parts-of-ncr"),
    ("2026-08-09T10:20:00+08:00", "La Mesa Dam at 79.77 m, above its 79.50 m critical level.", "https://www.gmanetwork.com/news/topstories/nation/997868/live-updates-habagat-and-its-effects-on-sunday-august-9-2026/story/"),
    ("2026-08-09T18:00:00+08:00", "NDRRMC: 8 reported dead amid Habagat, Luis and Maymay (as of 6 PM).", "https://www.gmanetwork.com/news/topstories/nation/997868/live-updates-habagat-and-its-effects-on-sunday-august-9-2026/story/"),
    ("2026-08-09T20:00:00+08:00", "Red warnings lifted in three provinces; orange stays over parts of Zambales, Bataan, Pampanga, Bulacan.", "https://newsinfo.inquirer.net/2280735/heavy-rainfall-warning-stays-in-11-luzon-areas-red-warning-lifted"),
    ("2026-08-09T20:00:00+08:00", "Typhoon Dolphin crosses into eastern China (GDACS track).", "https://www.gdacs.org/report.aspx?eventid=1001297&episodeid=55&eventtype=TC"),
    ("2026-08-10T08:00:00+08:00", "Metro Manila back under ORANGE warning.", "https://newsinfo.inquirer.net/2280976/metro-manila-6-other-areas-under-orange-rainfall-warning-on-aug-10"),
    ("2026-08-10T11:00:00+08:00", "Metro Manila downgraded to YELLOW.", "https://newsinfo.inquirer.net/2281107/fwd-rainfall-warning-over-metro-manila-nearby-areas-downgraded-to-yellow"),
    ("2026-08-10T14:16:00+08:00", "OCD: 12 dead, 8 missing, 11 injured as Habagat batters PH.", "https://www.gmanetwork.com/news/topstories/nation/997981/ocd-12-dead-8-missing-11-injured-as-habagat-batters-ph/story/"),
    ("2026-08-10T20:04:00+08:00", "Reported: PAGASA red warning on Monday afternoon over Caloocan and parts of Bulacan and Rizal (bulletin not archived).", "https://www.gmanetwork.com/news/topstories/nation/997940/live-updates-habagat-and-its-effects-on-sunday-august-10-2026/story/"),
    ("2026-08-11T05:00:00+08:00", "Heavy Rainfall Warning No. 48-Final: all rainfall warnings lifted.", "https://x.com/dost_pagasa/status/2086920764578726147"),
    ("2026-08-11T09:06:00+08:00", "OCD: 19 dead, 15 injured from Luis, Maymay and the habagat.", "https://www.gmanetwork.com/news/topstories/nation/998069/live-updates-habagat-and-its-effects-on-tuesday-august-11-2026/story/"),
    ("2026-08-13T17:00:00+08:00", "Yellow warning lifted in Metro Manila (Heavy Rainfall Warning No. 11).", "https://www.manilatimes.net/2026/08/13/news/yellow-alert-lifted-in-metro-manila-nearby-areas-pagasa/2404651"),
    ("2026-08-14T11:00:00+08:00", "Metro Manila raised to ORANGE.", "https://www.gmanetwork.com/news/weather/content/998533/orange-rainfall-alert-metro-manila-yellow-alert-habagat/story/"),
    ("2026-08-14T23:00:00+08:00", "Rainfall warnings lifted in Zambales and Bataan.", LIVE14),
]
for t, text, url in EVENTS:
    vers_warnlog.log_event(t, text, url)
print(vers_warnlog.coverage())
