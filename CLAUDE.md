# The Wounded

A scrollytelling data story, in English, Hebrew and Arabic, of everyone shot in Israel from July 2024 to June
2026, built on Gun Free Kitchen Tables' (GFKT) approved incidents in their Magrefa instance. The README says how
it is built and run; this file is what a Claude Code session needs on top of that.

## How the pieces fit

- **The Magrefa** (the `IncidentAggregator` app, a separate repository) holds the incidents. GFKT's curators
  approve and correct them there. Claude Code reaches it through its MCP server (`/api/mcp`): `sql_query` to
  read, and a write session plus `call_write_endpoint` to change things.
- **`export_data.py`** reads the approved incidents into `data/wounded.json` (people) and `data/sources.json`
  (article links). It needs a direct database connection, so it runs where the Magrefa's credentials are.
- **`index.html`** is the whole story: the text, a canvas of one dot per person, and every figure computed
  from the snapshot. **`i18n.js`** holds the Hebrew and Arabic text under the same keys as the English.
- **`qa/`** checks the data: `CHECKS.md` defines the checks, `checks.sql` runs the main ones over MCP,
  `audit.py` runs all of them with a database connection, and `worklist.py` builds the curators' workbook.

## Working on the data

Use the `data-qa` skill (`.claude/skills/data-qa/`) for anything about the data's quality or for changing
incidents in the Magrefa. The rule that matters most: a change to the live data is a curator's decision.
Show the evidence from the articles, propose the change, and make it once the person agrees. Leave a comment
on the incident saying what changed and why.

Some questions are GFKT's to decide, not a curator's: whether bombings, shootings by police or soldiers,
attackers in terror attacks, and incidents abroad or in the West Bank belong in the count (`qa/CHECKS.md`,
"Policy questions"). Do not remove incidents on those grounds until GFKT has decided.

## Working on the story

- Every figure in the text is a `data-k` key that `computeStats()` fills. Change a figure by changing the
  computation, never by typing a number.
- Text changes go in three places: the English in `index.html`, and the same key in `i18n.js` for Hebrew and
  Arabic. Arabic sentences avoid a changing number right before a counted noun (the noun's form depends on
  the number); keep to "label: number" phrasing.
- Check every change in a phone-sized window and a desktop one, and in all three languages.
- The repository is public and served by GitHub Pages from `main`: whatever is pushed is live. Never commit
  `qa/out/`, which names flagged incidents.
- The translations are drafts awaiting GFKT's review, and the draft notices stay until GFKT approves them.
