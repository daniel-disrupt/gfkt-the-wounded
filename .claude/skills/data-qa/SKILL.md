---
name: data-qa
description: Check and correct the GFKT incident data behind The Wounded through the Magrefa MCP. Use whenever someone wants to audit the curated data, work through the QA worklist, review a flagged incident, check a number before publication, or fix an incident in the live Magrefa (a wrong date, a death not recorded, a duplicate, a wrong town, a misattached article). Also use when asked what a QA check means or how many issues remain.
---

# Data QA for The Wounded

The story counts every person in the approved incidents of the GFKT Magrefa instance. This skill is how a
session checks that data and corrects it in the live Magrefa through its MCP server. `qa/CHECKS.md`
defines every check and how each is resolved: read it before working a finding.

## Before anything

1. Call `server_info` on the Magrefa MCP. It says which instance this is and what the connection may do.
   Checks need `sql_read`; fixes need `write`. If a scope is missing, say so and stop: an admin issues a
   key with it, or connects through OAuth.
2. Never change data the user did not ask you to change. Every write is a curator's decision: show the
   evidence, propose the change, and make it once they agree.

## Running the checks

Each `-- @check` block in `qa/checks.sql` is one statement for `sql_query`. Run the ones asked for, or all
of them for a full pass. Results are cut at 60,000 characters and `max_rows` defaults to 200: pass
`max_rows` up to what fits, and page with `LIMIT … OFFSET …` when a check returns more (`scope` and
`possible_duplicates` often do). Report counts per check, then the incidents, highest priority first.

The full battery (`qa/audit.py`) needs a direct database connection and does not run over MCP. If its
output is in `qa/out/audit.json`, or the team's worklist Sheet is open, work from that.

## Reviewing one incident

1. `call_endpoint GET /api/incident/<id>`: the incident as curated.
2. Its sources, through `sql_query`:
   ```sql
   SELECT r.id AS report, p.id AS post, p.publication_date, p.title, COALESCE(p.final_url, p.url) AS url,
          JSON_EXTRACT(r.data, '$.victims') AS victims, JSON_EXTRACT(r.data, '$.date') AS date,
          JSON_EXTRACT(r.data, '$.location') AS location
   FROM incident_report r JOIN post p ON p.id = r.post_id WHERE r.incident_id = <id> ORDER BY p.publication_date
   ```
   For an article's text: `SELECT LEFT(content, 4000) FROM post WHERE id = <post>`.
3. Compare what the incident says with what the articles say, field by field, quoting the article. Name the
   check from `qa/CHECKS.md` that applies and what you would change. A publication date of 1 January 2018 at
   midnight is a known parsing default: ignore it, and any report date in late December 2017 that came from it.

## Fixing

Open one write session per batch of work, before the first change: `begin_write_session` with a title such
as "Pre-QA dates batch". The user is asked whether to take a restore point first; recommend yes. Then call
each fix with `call_write_endpoint` and that session's id. Confirm the exact path with `list_endpoints` if a
call is refused. Read the incident again right before each write, since curators may be editing it too.

| To fix | Call |
|---|---|
| A date, location, firearm or relation field | `POST /api/incident` `{"id": 123, "changes": {"date": "2024-09-30"}, "edited_fields": ["date"]}`. This route is marked *spends*: a new town may be geocoded. |
| A victim's severity, age, gender or name, or the number of victims | `POST /api/incident` with `"changes": {"victims": [...]}`: the whole array as read, with only the intended values changed (keep the `_source_…` keys). `edited_fields` names the paths, e.g. `["victims>$>severity_of_injury"]`. |
| A summary | `"changes": {"summary": {...the stored languages, "he": "new text", "__SYNC_TO_LANGUAGE__": "he"}}`. The marker sends the edit to the other languages at the next translation sync. |
| A duplicate | `POST /api/incident/merge` `{"incident_ids": [123, 456], "merge_into": 123}`. Undo: `POST /api/incident/merge/undo` with the merge action ids. Not duplicates: `POST /api/incident/merge/dismiss` `{"incident_ids": [456], "dismiss_from": 123}`. |
| An article attached to the wrong incident | `POST /api/incident_report/split` `{"incident_report_ids": [789], "split_into_existing_id": 456}` moves it to incident 456; leave `split_into_existing_id` out to make a new incident of it. |
| Out of scope (only after GFKT has decided the policy) | `POST /api/incident/status` `{"status": {"123": "removed"}}` |

After each fix, leave the reason on the incident, where curators will see it:
`POST /api/incident/comment` `{"incident_id": 123, "incident_comment": {"comment": "QA (A_DATED_OUT_OF_WINDOW): year corrected 2023 → 2024; ynet 30 Sep 2024 <url>"}}`.
For a finding that needs a person's judgement, leave the comment without fixing, and say so.

If the team's worklist Sheet is open, set the row's status (Fixed, Correct as is, Needs discussion).

## After a batch

Run the checks you fixed against again and report what moved. The story's own numbers change only when
someone re-runs `export_data.py` and publishes; say so, and that it needs the database connection.
