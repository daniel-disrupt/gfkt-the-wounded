# The Wounded (draft)

A draft data story on gun violence in Israel, July 2024 to June 2026, built on Gun Free Kitchen Tables'
incident data. Shared for internal review only.

Names, ages and summaries are extracted automatically from news reports and have not yet been reviewed
by Gun Free Kitchen Tables. Do not cite or republish.

## Working on it

A standalone scrollytelling story built on one Magrefa instance's approved incidents: every person
shot is one dot, regrouped as the reader scrolls (the dead and their names, the wounded, map, time,
severity, age, who the shooter was). It reads a snapshot and is not part of the app.

It expects to sit next to an `IncidentAggregator` checkout, whose `.venv2` and `scraper/.env` it uses.

```bash
# from this folder: export a dated snapshot of the instance to data/wounded.json
../IncidentAggregator/.venv2/Scripts/python.exe export_data.py gfkt_data --start 2024-07-01 --end 2026-06-30

# view it
../IncidentAggregator/.venv2/Scripts/python.exe -m http.server 8765 --bind 127.0.0.1   # then open http://127.0.0.1:8765
```

Every figure in the text is computed in the page from the snapshot, so a new export updates the story.
The export holds, per person shot: date, town, condition, age, gender, community, who the shooter was
to them, the number of outlets that covered the incident, and their name where a report gave one
(descriptions such as "unknown" or "a young man" are filtered out). It also holds the cleaned summaries
of incidents in which women were shot by a relative or partner.

## Hebrew and Arabic

`?lang=he` and `?lang=ar` (or the `/he/` and `/ar/` folders, which forward there) show the story in Hebrew or
Arabic, right to left, with every chart but the maps mirrored. English is written in `index.html`; the other two
languages live in `i18n.js`, keyed the same way, so translators edit that file alone. People's names, town names
and the women's story summaries come from the data in each script where the Magrefa has them; a name only held in
Latin letters stays Latin, and a summary not yet translated shows in English. The translations are drafts for
Gun Free Kitchen Tables to review.

## Checking the data

`qa/` checks the approved incidents before they reach the story: dates that drop an incident out of the
window, deaths a report records but the incident does not, duplicates, wrong towns, misattached articles, and
questions of scope for GFKT to decide. `qa/CHECKS.md` describes every check and how a curator resolves it.

```bash
../IncidentAggregator/.venv2/Scripts/python.exe qa/audit.py gfkt_data      # every check, into qa/out/
uv run --no-project --with openpyxl python qa/worklist.py                   # the curators' workbook
```

`qa/checks.sql` holds the main checks as plain SQL for the Magrefa MCP's `sql_query`, so a Claude Code session
connected to the instance can run them, and fix what they find, without database access (see
`.claude/skills/data-qa/`).

The map outlines in `geo/region.json` are cut from Natural Earth's public-domain 1:10m countries. To
rebuild them, download `ne_10m_admin_0_countries.geojson` and `ne_10m_admin_0_disputed_areas.geojson` from
github.com/nvkelso/natural-earth-vector and run
`../IncidentAggregator/.venv2/Scripts/python.exe build_geo.py path/to/countries.geojson path/to/disputed_areas.geojson`.
