# Data-quality checks

What each check looks for, why an outside reviewer would care, and how a curator resolves it. The checks
run in two ways:

- **`qa/audit.py`**: every check below, over all approved incidents in the window. It needs a direct database
  connection, so it runs where the Magrefa's credentials are. Output goes to `qa/out/` (git-ignored), and
  `qa/worklist.py` turns it into the curators' workbook.
- **`qa/checks.sql`**: the checks marked *SQL* below, as statements that run through the Magrefa MCP's
  `sql_query`. Anyone with an MCP connection can run these from Claude Code, with no database access.

A flag means "a person should look", not "this is wrong". Every check has false positives; the notes say
which ones are common.

## Priority A: changes what the story counts

| Check | What it means | Common false positives | Resolve |
|---|---|---|---|
| `A_DATE_MISSING` *SQL: undated* | The incident's date is empty or "unknown", so the story drops it. | none | Set the date from the earliest article. |
| `A_DATED_OUT_OF_WINDOW` *SQL: out_of_window* | Dated before the window, but its articles came out inside it. Same day and month a year early is almost always a typo. | Old events reported later (a trial, an arrest years on) belong outside the window. | Correct the year, or mark the check correct. |
| `A_DEATH_NOT_RECORDED` *SQL: death_mismatch* | A linked report says someone died; the incident still has them wounded. | A report about a different victim attached by mistake. | Read the later reports; set the victim to Killed if they died. |
| `A_DEATH_UNSUPPORTED` *SQL: death_mismatch* | The incident records a death no linked report supports. | Reports that only cover the wounded in a multi-victim incident. | Find the source for the death, or correct the severity. |
| `A_POSSIBLE_DUPLICATE` *SQL: possible_duplicates* | Two incidents in the same town within two days share a victim's age. The SQL version is broader (no age match). | Two shootings in one town on one night happen, especially in Lod, Ramla and Rahat. | Merge, or dismiss the pair so it stops coming up. |
| `A_SAME_NAME_ELSEWHERE` *SQL: same_name* | One victim name appears in two incidents. | Common names. | Merge if it is one event; if a wounded person later died, keep one record and set them to Killed. |
| `A_LOCATION_CONFLICT` | A linked report geocodes more than 15 km from the incident's town. | Neighbouring towns; a victim's home town named instead of where it happened. | Fix the location, or move the stray report out. |
| `A_OLD_ARTICLE_ATTACHED` | An article published more than 30 days before the incident is linked to it. | Background pieces that mention an older event. | Move the article to its own incident (split). |
| `A_SUMMARIES_DISAGREE` | The English, Hebrew and Arabic summaries mention different ages: often two incidents merged. | Ages of suspects rather than victims. | Split the reports apart, or rewrite the summary. |
| `B_VICTIMS_MISSING` / `B_VICTIMS_EXTRA` | The incident lists fewer victims than a report, or more than any report. | Reports that each cover part of a multi-victim incident. | Add or remove victims to match the sources. |

## Priority B: details shown wrong

| Check | What it means | Resolve |
|---|---|---|
| `A_SEVERITY_VS_SOURCE` | Killed/wounded contradicts the quoted source text. Most are "critically wounded, died later", which is correct. | Confirm the death in a later report. |
| `B_DEGREE_VS_SOURCE` | Serious/moderate/light contradicts the source quote. | Set the degree the source gives. |
| `B_AGE_LANGS_DISAGREE`, `B_AGE_VS_SOURCE`, `B_AGE_IMPLAUSIBLE` | Ages differ between language slots or from the source. The story shows the Hebrew age. | Set one age in all three slots. |
| `B_GENDER_VS_SOURCE`, `C_GENDER_MISSING_NAMED` | Gender contradicts the source's wording, or a named victim has none. | Set the gender. |
| `B_LOCATION_UNRESOLVED` *SQL: unmapped_town* | The town is not in the geocoded place list, so the map shows the person as "town not recorded". | Fix the spelling to a known town, or add the place. |
| `B_SEVERITY_MISSING` *SQL: severity_missing* | A victim has no severity and is left out of every count. | Set it from the sources, or remove the victim if they were not hurt. |
| `B_DATE_AFTER_PUB`, `B_DATE_LONG_BEFORE_PUB`, `B_REPORT_DATES_DIFFER` | The date disagrees with when articles came out. | Check the date. |
| `B_FIREARM_CONTRADICTION` | e.g. a police officer's gun marked illegal. | Fix whichever field is wrong. |
| `B_POSSIBLE_DUPLICATE_WEAK` | Same town, within two days, same number of victims, no ages to compare. | As for duplicates. |

## Policy questions: for GFKT to decide, not curators to fix

*SQL: scope.* The story says "people shot in Israel". These incidents may not fit that, and a reviewer will ask:

- `A_SCOPE_NOT_GUNFIRE`: injuries from car bombs, grenades or explosive devices, or with no shots fired.
- `A_SCOPE_SECURITY_SHOOTER`: people shot by police or soldiers, including suspects shot during arrests.
- `A_SCOPE_TERROR`: terror attacks, where the attacker is sometimes among those counted as killed.
- Locations outside Israel (Istanbul, Antalya) and in East Jerusalem or the West Bank.

Once GFKT decides, either remove what is out of scope (status `removed`) or keep it and say so in the
story's "How it was counted" section.

## Lower priority

`C_SUMMARY_RAW_TEXT` (an English summary holding raw article text), `C_FIELD_VALUE` (category values such as
identity "No" or setting "uknown"), `D_SINGLE_REPORT_DEATH` (a death resting on one article), and
`S_FEATURED_STORY`: the 25 women's stories. Read every one of those against its sources, flagged or not;
they are the most visible records in the story.

## Known problem upstream

Ynet articles added through some intake paths carry a publication date of 1 January 2018 at midnight, a
parsing default. The model then dated those reports relative to it, in late December 2017. The checks ignore
those dates, but curators should not trust a report date near the end of 2017. This needs fixing in the
Magrefa itself.

## Baseline, 9 December 2026

Window 1 July 2024 to 30 June 2026: 1,830 approved incidents checked, 949 flagged.

| | Incidents | People | Killed |
|---|---|---|---|
| Fix first (any priority-A check) | 287 | 426 | 196 |
| Check details only | 367 | | |
| Policy questions | 145 | | |
| Dated outside the window | 27 | 31 | 25 |
| Death status disagrees with reports | 69 | 100 | 51 |
| Possible duplicates (strong) | 27 | 50 | 24 |
| Car bombs, grenades, no gunfire | 71 | 127 | 35 |
| Shot by police or soldiers | 68 | 114 | 51 |
