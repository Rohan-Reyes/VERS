"""Checks for vers_gdacs: python test_vers_gdacs.py [saved_gdacs.json]"""
import json
import sys

import vers_gdacs as g


def feature(eid, geom_type, coords, cls="Point_Centroid", **props):
    return {"type": "Feature", "geometry": {"type": geom_type, "coordinates": coords},
            "properties": {"eventid": eid, "Class": cls, **props}}


# PAR membership
assert g.in_par(125, 12)          # east of Samar
assert g.in_par(121, 14.6)        # Manila
assert not g.in_par(118, 20)      # west of the slanted edge (South China Sea)
assert not g.in_par(140, 15)      # east of PAR
assert not g.in_par(78.9, 1.4)    # Indian Ocean
# distance Manila -> Tacloban roughly 580 km
assert 520 < g.distance_km(121.0, 14.6, 125.0, 11.24) < 640

sample = {"features": [
    feature(1, "Point", [78.9, 1.4], name="Far storm"),
    feature(1, "LineString", [[78, 1], [79, 2]], cls="Line_Line_0"),
    feature(2, "Point", [140.0, 14.0], eventname="APPROACHING-26", alertlevel="Orange",
            severitydata={"severitytext": "Typhoon"}, url={"report": "https://example/r"}),
    feature(2, "Polygon", [[[139, 13], [141, 13], [141, 15], [139, 13]]], cls="Poly_Cones"),
    feature(3, "Point", [126.0, 12.0], eventname="INSIDE-26", alertlevel="Red"),
]}
trimmed = g.trim(sample)
ids = {f["properties"]["eventid"] for f in trimmed["features"]}
assert ids == {2, 3}, ids
assert len(trimmed["features"]) == 3   # event 2 keeps its cone polygon too
s = g.summary(trimmed)
assert [x["name"] for x in s] == ["INSIDE-26", "APPROACHING-26"], s
assert s[0]["in_par"] and not s[1]["in_par"]
assert s[1]["strength"] == "Typhoon" and s[1]["report"] == "https://example/r"
assert g.summary(None) == [] and g.trim(None)["features"] == []

if len(sys.argv) > 1:
    live = json.load(open(sys.argv[1]))
    t = g.trim(live)
    print("live:", len(live["features"]), "features ->", len(t["features"]),
          "kept;", len(json.dumps(live)) // 1024, "KB ->", len(json.dumps(t)) // 1024, "KB")
    print("live summary:", g.summary(t), "| untrimmed summary:", [x["name"] for x in g.summary(live)])
print("vers_gdacs checks passed")
