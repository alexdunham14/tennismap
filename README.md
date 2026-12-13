# Tennis Map

Live at https://protennismap.com (tennismap.alexdunham14.workers.dev also serves it).

Every professional tennis tournament of the season on a map, from the Grand
Slams down to the ITF World Tennis Tour, plus Davis Cup and Billie Jean King
Cup ties. Filterable by tour, level, surface, and date. City-level, because
that is how you plan a trip, and exact venues are often not even known.

## Definition of done

- A static page: map with a point per city, sized by the highest level of event
  that city holds in the selected range, and a plain list by week underneath.
  Filters for date range, men's/women's, level (Grand Slam, 1000, 500, 250,
  Challenger and WTA 125, ITF, team events), and surface.
- Three tiers of data, each with its own seed script:
  1. ATP, WTA, ATP Challenger, WTA 125: Wikipedia's yearly tour pages, refreshed monthly
     (the Challenger and 125 ones are filled in a few weeks ahead as the year goes).
  2. ITF World Tennis Tour, men's and women's: about 1,200 events a year,
     published a few months ahead and changed weekly, so refreshed monthly.
  3. Davis Cup and Billie Jean King Cup ties: dated, with host city, refreshed monthly.
- A monthly workflow that reruns the ITF and cup seeds, geocodes new cities,
  and commits. If a source's format changes, that seed fails loudly and
  the site keeps the last good data.
- **The turn of the year is not an edge.** The file holds last season, this one, and
  next once its calendars are out, so that in December the weeks ahead run on into
  January and on 1 January the year just played is still there. Each event carries its
  season; the date pickers run over all of them, each season is a preset, and the tier
  counts are those of the season the range starts in.
- Cities geocoded once into `cities.json`, hand-corrected where needed.

Out of scope: draws, results, players, junior and wheelchair circuits.

## The page

Combined men's and women's events (the Slams, Indian Wells, Adelaide's 250
and 500) come once from each tour's Wikipedia page and are shown once, tagged
"men & women", merged at display time by name, country, city (or two cities within
60 km: one page says Mason, the other Cincinnati), and overlapping
or back-to-back dates. The "How the levels fit together" block is generated
from the data with a count per level and per ITF grade; clicking a level sets
the filter. Only the seven rungs of the ranking ladder are numbered there. Team
events, the Olympics and anything unclassified are listed separately underneath,
because numbering them continued the ladder and put a Davis Cup tie below an
M15. They are drawn at the 500 size on the map. Weeks are grouped by the Monday of the start date, so a Davis Cup
tie played Friday to Sunday lists under its week. The search box matches
tournament, city, or country; the URL carries every filter (`from`, `to`,
`tour`, `cat`, `surface`, `q`).

## Refresh

```
./refresh          # this season, and next once its pages exist; in January last season too
./refresh 2026     # one season, the others kept as they are on file
```

`refresh` runs all three seeds, merges them into `tournaments.json`
(`scripts/merge.py`), and geocodes any city not yet in `cities.json`. A GitHub Actions workflow runs it
on the first of every month and commits the result; deploying is a `wrangler
deploy` by hand afterwards. The runner needs a Chrome for the ITF lookahead
below; `ubuntu-latest` ships `google-chrome`, which `seed/itf.py` finds. `seed/wikipedia.py` parses the schedule
tables of the `<year> ATP Tour`, `WTA Tour`, `ATP Challenger Tour`, `WTA 125
tournaments`, and the quarterly `ITF Men's/Women's World Tennis Tour` pages;
`seed/cups.py` parses the tie tables of the `<year> Davis Cup` and `Billie
Jean King Cup` pages. Wikipedia reorganises tables occasionally; if a page
comes back with under four fifths of the events it had on file, `scripts/merge.py` says so
and exits without writing. (Until December 2026 each page had a fixed minimum instead, 120
for the Challengers, which a new season's page does not meet until spring.) A December
week on a page belongs to the year before only if the page has not got past January: read
as always the year before, the Challengers of December 2026 were dropped from the site.

The official ITF, Davis Cup, and Billie Jean King Cup sites were checked and
rejected as the primary source: itftennis.com sits behind bot protection that
blocks plain HTTP clients, and the cup sites render their draws client-side
with no data in the page. Wikipedia's tables are maintained within days of the
official calendars and are parseable with the standard library. (itftennis.com
is reached after all, but only for the weeks ahead and only through a real
browser: see `seed/itf.py` below.)

One consequence: the tour calendars are published for the whole year and
transcribed up front, but the quarterly ITF pages are filled in week by week
as events are played, so on their own they never show more than a week or
two ahead. `seed/itf.py` fills the weeks ahead from itftennis.com's own
calendar API. The site sits behind an Incapsula JavaScript challenge, so the
script starts a headless Chrome, opens the calendar page (which passes the
challenge), and asks the page to call the API over the DevTools protocol; the
Python side is standard library, Chrome is the one outside dependency (set
`ITF_CHROME`, or it finds a Playwright chromium or google-chrome). The calendar is
out about five months ahead, and the API gives at most 250 events an answer, so it is read
in pages. If it cannot be read, `refresh` keeps the events it listed last time, writes the
rest, and exits 1, which fails the workflow's run after the commit. `refresh`
adds the itftennis.com rows that Wikipedia does not already have (same tour,
week, grade, and start of the city name), so played weeks keep Wikipedia's
row and results. Each row from itftennis.com carries a `link` to its page.

## Cancellations

Tournaments get announced and then cancelled, and the official sites are slow
to say so: the ATP's page for the 2026 Durham Challenger still presented it as
an active event months after it was dropped. Two signals catch this:

1. **Wikipedia's "Cancelled tournaments" section.** The yearly Challenger page
   has one ("The following tournaments were formally announced by the ATP
   before being cancelled"). The seed reads any table under a heading
   containing "Cancel" and marks those events `cancelled`, which the site
   hides. The ATP, WTA, WTA 125, and ITF pages had no such section in 2026;
   the seed handles one if it appears.
2. **A past event with no champion recorded.** The seed records `played` from
   the Champions cell. `./scripts/suspects.py` lists events more than two
   weeks past with no result, which is either a cancellation or Wikipedia
   lagging. Those candidates need a check against news or the tournament's
   own page; verdicts go in `cancellations.json` as
   `{"name", "start", "status", "source", "note"}`: `refresh` applies the
   cancelled ones, and any entry, including verified `played`, stops the
   sweep from raising that event again.

A third source, found while verifying Durham: the ATP publishes dated
calendar PDFs (`atptour.com/-/media/files/calendar-pdfs/<year>/...`) whose
Challenger edition marks weeks "Cancelled" and "Added". The 18 June 2026
revision shows Durham cancelled and Plovdiv added in its place, while the
February revision still listed Durham. That is first-party and readable with
`pdftotext`, so it is the natural next automation if the sweep keeps finding
Challenger changes. The first sweep (September 2026) checked eleven suspects:
three real cancellations (Durham, and the M25 and W15 Antalya weeks of 19
January, lost to weather), eight Wikipedia lag or walkover formatting.

Run the sweep after each monthly refresh:

```
./scripts/suspects.py > seed/out/suspects.json   # then verify each, by hand or with an agent
```

## Layout

- `tournaments.json`: the data, one object per event.
- `cities.json`: coordinates per "City, Country" key. Hand fixes stick. American names are
  the ones to check after a refresh: the sources mostly leave the state out, and until
  December 2026 the Cincinnati Open was in Mason County, Texas. itftennis.com names the
  state, which `seed/itf.py` passes on as `region` for the geocoder.
- `index.html`, `styles.css`, `app.js`: the site. Leaflet from cdnjs, tiles
  from OpenStreetMap. No build step.
- `seed/wikipedia.py`, `seed/cups.py`, `seed/itf.py`, `scripts/merge.py`, `scripts/geocode.py`, `refresh`: the scripts. Standard library.

## Hosting

Cloudflare Workers static assets (`wrangler.jsonc`). Deploy by hand with `wrangler deploy` from a checkout. The GitHub Actions deploy was removed on 2026-09-06 because the `CLOUDFLARE_API_TOKEN` secret is not set and every push failed; put it back (cloudflare/wrangler-action with the token and `CLOUDFLARE_ACCOUNT_ID`) once the token exists.
The monthly refresh workflow commits new data but does not deploy it.
