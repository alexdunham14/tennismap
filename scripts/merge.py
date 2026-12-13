#!/usr/bin/env python3
"""Merge what the seeds wrote into tournaments.json. Called by ./refresh.

    ./scripts/merge.py 2026 2027      # the seasons just fetched, from seed/out/

The file holds up to three seasons, each event tagged with its own: last season, this one,
and next once its calendars are out. A tennis season opens in the last days of December, so
a file of one season alone ends in an empty January for most of the winter, and loses the
year just played on 1 January. Last season is carried over from the file once it is no
longer fetched.

Refuses to write when a page that was on file comes back with far fewer events than it
had: Wikipedia has changed its layout, or the parser has lost the plot.
"""
import datetime as dt
import json
import os
import sys
import unicodedata

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "seed", "out")
FILE = os.path.join(ROOT, "tournaments.json")
# One name per country. The sources spell some of them several ways, and an event under
# another spelling is missed by the search and by the merging of the men's and women's halves.
COUNTRY = {"Turkiye": "Turkey", "Türkiye": "Turkey", "Czechia": "Czech Republic", "UAE": "United Arab Emirates",
           "USA": "United States", "D.C., United States": "United States", "Great Britain": "United Kingdom", "Korea": "South Korea"}
KEPT = 0.8      # a page may lose this much of itself to corrections, no more


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def country(name):
    name = unicodedata.normalize("NFC", name)
    return COUNTRY.get(name, name)


def itf_key(e):
    # Same tour, week, grade, and the first letters of the city: the two sites spell cities
    # differently (Sharm El Sheikh / Sharm ElSheikh).
    city = unicodedata.normalize("NFD", e["city"]).encode("ascii", "ignore").decode().lower().replace(" ", "")[:5]
    return (e["tour"], e["start"], e["grade"], city)


def itf_season(e):
    """The year most of an event's week is in, as the tours count it."""
    return (dt.date.fromisoformat(e["start"]) + dt.timedelta(days=3)).year


def main():
    today = dt.date.today()
    fetched = [int(a) for a in sys.argv[1:]]
    old = load(FILE) if os.path.exists(FILE) else {"season": today.year, "tournaments": []}
    for e in old["tournaments"]:
        e.setdefault("season", old["season"])
        e["country"] = country(e["country"])

    events = []
    for year in fetched:
        got = load(os.path.join(OUT, f"tour-{year}.json"))["tournaments"] + load(os.path.join(OUT, f"cups-{year}.json"))["tournaments"]
        for e in got:
            e["season"] = year
            e["country"] = country(e["country"])
        had, has = {}, {}
        for e in old["tournaments"]:
            if e["season"] == year and e["page"] != "itftennis.com":
                had[e["page"]] = had.get(e["page"], 0) + 1
        for e in got:
            has[e["page"]] = has.get(e["page"], 0) + 1
        lost = [f"{p}: {has.get(p, 0)} events, {n} last time" for p, n in had.items() if has.get(p, 0) < KEPT * n]
        if lost:
            sys.exit("refusing to write, the page layout may have changed: " + "; ".join(lost))
        events += got
    events += [e for e in old["tournaments"] if e["season"] not in fetched and e["season"] >= today.year - 1 and e["page"] != "itftennis.com"]

    # Wikipedia's ITF pages only cover played weeks; the weeks ahead come from itftennis.com,
    # Wikipedia winning where both have a row. If that could not be read this time, what it
    # said last time is better than months with no ITF events in them.
    path = os.path.join(OUT, "itf.json")
    if os.path.exists(path):
        ahead = load(path)["tournaments"]
    else:
        ahead = [e for e in old["tournaments"] if e["page"] == "itftennis.com" and e["end"] >= today.isoformat()]
        print(f"itftennis.com was not read; keeping {len(ahead)} events it listed last time", file=sys.stderr)
    have = {itf_key(e) for e in events if e["category"] == "ITF"}
    added = [e for e in ahead if itf_key(e) not in have]
    for e in added:
        e["season"] = itf_season(e)
        e["country"] = country(e["country"])
    events += added
    print(f"{len(added)} upcoming ITF events added from itftennis.com")

    # Verified cancellations found by the sweep (scripts/suspects.py + a human or agent check).
    overrides = {(c["name"], c["start"]): c for c in load(os.path.join(ROOT, "cancellations.json"))}
    for e in events:
        c = overrides.get((e["name"], e["start"]))
        if c and c.get("status") in ("cancelled", "postponed"):
            e["cancelled"] = True
            e["cancellation_source"] = c.get("source")
    events.sort(key=lambda e: (e["start"], e["tour"], e["name"]))
    with open(FILE, "w", encoding="utf-8") as f:
        json.dump({"season": today.year, "generated": today.isoformat(), "tournaments": events}, f, ensure_ascii=False, indent=0)
    seasons = sorted({e["season"] for e in events})
    print(f"{len(events)} events written to tournaments.json: " + ", ".join(f"{sum(e['season'] == y for e in events)} in {y}" for y in seasons))


if __name__ == "__main__":
    main()
