#!/usr/bin/env python3
"""One season's tournaments from Wikipedia's yearly tour pages.

    ./seed/wikipedia.py 2026 > seed/out/tour-2026.json

Each page's monthly schedule tables have a Week column (the Monday, with a rowspan
covering that week's events) and a Tournament cell whose lines are:
name / "City, Country" / category / "Surface – $prize – draws" / "Singles – Doubles".

A season's pages exist from the autumn before, the Challenger and 125 ones with a few
weeks filled in, so how many events a page should have is not known here: an empty page is
refused, and scripts/merge.py refuses one with far fewer than last time. Exits 3 when the
season has no ATP page yet.
"""
import datetime as dt
import gzip
import html
import json
import re
import sys
import time
import urllib.error
import urllib.request
from html.parser import HTMLParser

UA = "tennismap/1.0 (github.com/alexdunham14/tennismap)"
PAGES = [  # (tour, page title, minimum events expected; 0 = page may not exist yet)
    ("ATP", "{y}_ATP_Tour", 40),
    ("WTA", "{y}_WTA_Tour", 40),
    ("ATP", "{y}_ATP_Challenger_Tour", 1),
    ("WTA", "{y}_WTA_125_tournaments", 1),
]
# The ITF World Tennis Tour is split into quarterly sub-articles that appear as the year goes on.
QUARTERS = ["January%E2%80%93March", "April%E2%80%93June", "July%E2%80%93September", "October%E2%80%93December"]
PAGES += [("ATP", "{y}_ITF_Men%27s_World_Tennis_Tour_(" + q + ")", 0) for q in QUARTERS]
PAGES += [("WTA", "{y}_ITF_Women%27s_World_Tennis_Tour_(" + q + ")", 0) for q in QUARTERS]
MONTHS = {m: i for i, m in enumerate(["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], 1)}


RANGE_RE = re.compile(r"(\d{1,2})(?: ([A-Z][a-z]{2})[a-z]*)? ?[–-] ?(\d{1,2}) ([A-Z][a-z]{2})[a-z]*")


def week_date(text, year, under_way=True):
    """(start, end) for a Week cell. It names a Monday: '5 Jan', 'Jan 5', 'January 5', and
    end is None; two-week events list both Mondays, and the first is taken. Or it gives the
    days themselves, '29 May – 6 June', '5–13 June'. under_way says whether the page has got
    past January: a December week before that is the one the season opens in, the year
    before, and after it is the season's own December."""
    def date(day, mon):
        return dt.date(year - 1 if mon == "Dec" and not under_way else year, MONTHS[mon], int(day))
    span = RANGE_RE.search(text)
    if span and span.group(4) in MONTHS and (span.group(2) or span.group(4)) in MONTHS:
        d1, m1, d2, m2 = span.groups()
        start, end = date(d1, m1 or m2), date(d2, m2)
        if start <= end:
            return start, end
    found = re.findall(r"(\d{1,2}) ([A-Z][a-z]{2})[a-z]*|([A-Z][a-z]{2})[a-z]* (\d{1,2})", text)
    if not found:
        return None
    d1, m1, m2, d2 = found[0]
    day, mon = (d1, m1) if d1 else (d2, m2)
    return (date(day, mon), None) if mon in MONTHS else None


def fetch(url, tries=4):
    """A page, asked for again after a timeout or a server error: a refresh reads some thirty
    pages once a month, and one slow handshake should not cost the month."""
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "gzip"})
    for attempt in range(1, tries + 1):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                raw = r.read()
                if r.headers.get("Content-Encoding") == "gzip":
                    raw = gzip.decompress(raw)
                return raw.decode("utf-8", errors="replace")
        except OSError as ex:       # URLError, HTTPError and timeouts all are
            code = getattr(ex, "code", None)
            if attempt == tries or (code and code < 500 and code != 429):
                raise
            print(f"{url}: {ex}; trying again", file=sys.stderr)
            time.sleep(10 * attempt)


class Tables(HTMLParser):
    """Collects every <table> as rows of (rowspan, text) cells, keeping <br> as newlines.
    Also records the nearest preceding h2/h3 heading text for each table in .headings."""
    def __init__(self):
        super().__init__(); self.tables = []; self.headings = []; self.row = None; self.cell = None; self.depth = 0; self.attr = {}
        self.heading = None; self.in_heading = False; self.hbuf = []
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("h2", "h3"): self.in_heading = True; self.hbuf = []
        if tag == "table": self.depth += 1; self.tables.append([]); self.headings.append(self.heading)
        elif tag == "tr" and self.depth: self.row = []
        elif tag in ("td", "th") and self.row is not None: self.cell = []; self.attr = a
        elif tag == "br" and self.cell is not None: self.cell.append("\n")
    def handle_endtag(self, tag):
        if tag in ("h2", "h3") and self.in_heading:
            self.in_heading = False; self.heading = re.sub(r"\s+", " ", "".join(self.hbuf)).strip()
        if tag == "table": self.depth -= 1
        elif tag == "tr" and self.row is not None: self.tables[-1].append(self.row); self.row = None
        elif tag in ("td", "th") and self.cell is not None:
            self.row.append((int(self.attr.get("rowspan") or 1), html.unescape("".join(self.cell)))); self.cell = None
    def handle_data(self, d):
        if self.in_heading: self.hbuf.append(d)
        if self.cell is not None: self.cell.append(d)


def clean(s):
    s = re.sub(r"\[[a-z0-9]+\]", "", s)         # footnotes like [3] or [a]
    return [re.sub(r"\s+", " ", l).strip() for l in s.split("\n") if l.strip()]


def parse_page(tour, title, year):
    page = fetch(f"https://en.wikipedia.org/wiki/{title}")
    p = Tables(); p.feed(page)
    out, under_way = [], False
    for table, heading in zip(p.tables, p.headings):
        if not table or not any("Tournament" in c[1] for c in table[0]):
            continue
        header = [re.sub(r"\s+", " ", c[1]).strip() for c in table[0]]
        if "Week" not in header[0] and "Date" not in header[0]:
            continue
        cancelled_table = bool(heading and re.search(r"[Cc]ancel", heading))
        champ_i = next((i for i, h in enumerate(header) if re.search(r"Champion|Winner", h)), None)
        week = until = None
        for row in table[1:]:
            cells = [c for c in row]
            if not cells:
                continue
            first = " ".join(clean(cells[0][1]))
            first = re.sub(r"\s*Provisional$", "", first)
            # A cancelled table restarts the year, and its weeks are the season's own.
            wd = week_date(first, year, under_way or cancelled_table) if len(first) <= 24 else None
            if wd and not cancelled_table and wd[0].year == year and wd[0].month > 1:
                under_way = True
            if wd and len(cells) > 1 and len(clean(cells[1][1])) >= 2:
                week, until = wd
                tcell = cells[1][1]
                champ = cells[2][1] if len(cells) > 2 else ""
            elif wd and len(cells) == 1:
                week, until = wd
                continue
            else:
                # continuation row (doubles line) or a row whose first cell is the tournament
                if len(clean(cells[0][1])) >= 3 and re.search(r"(Hard|Clay|Grass|Carpet)", cells[0][1]) and week:
                    tcell = cells[0][1]
                    champ = cells[1][1] if len(cells) > 1 else ""
                else:
                    continue
            lines = clean(tcell)
            if len(lines) < 3:
                continue
            # The place line is the first "City, Country" line; a long name can spill onto two lines.
            # ITF rows have no name line at all: the place comes first and the grade (M25, W75) names the event.
            pi = next((i for i, l in enumerate(lines) if re.match(r"^[^,$€£]+, [A-Z]", l) and not re.search(r"\d{3},\d{3}", l)), None)
            placed = pi is not None
            pi = pi if placed else 1
            name = " ".join(lines[:pi])
            place = lines[pi]
            rest = " ".join(lines[pi + 1:])
            grade = re.search(r"\b([MW]\d{2,3})\b", rest)
            if not name and grade:
                name = f"{grade.group(1)} {place.split(',')[0]}"
            surface = next((s for s in ("Hard", "Clay", "Grass", "Carpet") if re.search(r"\b" + s + r"\b", rest)), None)
            # A surface is what tells an event's cell from another kind of row; one a season
            # ahead can be without it, and then has to have a name, a place and a week.
            if not surface and not (placed and pi and wd):
                continue
            cat = None
            for pat, label in [
                (r"Grand Slam", "Grand Slam"), (r"ATP Finals|WTA Finals|Next Gen", "Finals"),
                (r"United Cup|Davis Cup|Billie Jean King Cup|Laver Cup|Hopman", "Team"),
                (r"Masters 1000|ATP 1000|WTA 1000|Masters", "1000"), (r"ATP 500|WTA 500", "500"), (r"ATP 250|WTA 250", "250"),
                (r"WTA 125|Challenger", "Challenger/125"), (r"Olympic", "Olympics"),
                (r"\b[MW]\d{2,3}\b", "ITF"),
            ]:
                if re.search(pat, rest) or re.search(pat, name):
                    cat = label; break
            if cat is None:
                cat = "Challenger/125" if "Challenger" in title or "125" in title else "Other"
            if cat == "Team" and re.search(r"Davis Cup|Billie Jean King Cup", name + rest) and not re.search(r"Finals|Final 8", name + rest):
                continue  # qualifying ties are many, home-and-away, and rarely dated by week; keep the Finals only
            draw = re.search(r"(\d+)S", rest)
            days = 13 if cat == "Grand Slam" else (11 if cat == "1000" and draw and int(draw.group(1)) >= 96 else 6)
            if days == 6 and 1 <= week.weekday() <= 4:
                days -= week.weekday()      # a start midweek still ends that Sunday
            prize = re.search(r"(?:\$|€|£|A\$)[\d,]+", rest)
            city, _, country = place.partition(", ")
            if not country:
                country = {"Hong Kong SAR": "Hong Kong", "Hong Kong": "Hong Kong", "Macau": "Macau", "Singapore": "Singapore"}.get(city, "")
                city = city.replace(" SAR", "")
            if not country:
                print(f"{title}: no place yet for {name} ({week}), left out", file=sys.stderr)
                continue
            out.append({
                "tour": tour, "name": name, "city": city, "country": country, "category": cat, "surface": surface,
                "start": week.isoformat(), "end": (until or week + dt.timedelta(days=days)).isoformat(),
                "prize": prize.group(0) if prize else None, "grade": grade.group(1) if grade else None,
                "draw": draw.group(1) + " singles" if draw else None,
                "cancelled": cancelled_table,
                "played": None if cancelled_table or champ_i is None else bool(re.search(r"\d–\d|w/o|walkover|ret\.", champ, re.I)),
                "page": title,
            })
    return out


def main():
    year = int(sys.argv[1]) if len(sys.argv) > 1 else dt.date.today().year
    events = []
    for tour, title, minimum in PAGES:
        title = title.format(y=year)
        try:
            got = parse_page(tour, title, year)
        except Exception as ex:  # noqa: BLE001
            if isinstance(ex, urllib.error.HTTPError) and ex.code == 404 and (tour, minimum) == PAGES[0][::2]:
                print(f"{title}: no such page; the {year} season is not out yet", file=sys.stderr)
                sys.exit(3)
            if minimum == 0:
                print(f"{title}: not available yet ({ex})", file=sys.stderr)
                continue
            sys.exit(f"{title}: failed ({ex})")
        print(f"{title}: {len(got)} events", file=sys.stderr)
        if len(got) < minimum:
            sys.exit(f"{title}: only {len(got)} events parsed, expected at least {minimum}; page layout may have changed")
        events += got
    cancelled = {(e["tour"], e["name"], e["start"]) for e in events if e["cancelled"]}
    for e in events:
        if (e["tour"], e["name"], e["start"]) in cancelled:
            e["cancelled"] = True
    seen = set()
    events = [e for e in events if not ((e["tour"], e["name"], e["start"]) in seen or seen.add((e["tour"], e["name"], e["start"])))]
    # Yearly pages sometimes carry the previous season's December weeks; keep only from mid-December on.
    events = [e for e in events if e["start"] >= f"{year - 1}-12-20"]
    events.sort(key=lambda e: (e["start"], e["tour"], e["name"]))
    json.dump({"season": year, "generated": dt.date.today().isoformat(), "tournaments": events}, sys.stdout, ensure_ascii=False, indent=0)
    print(f"{len(events)} events total", file=sys.stderr)


if __name__ == "__main__":
    main()
