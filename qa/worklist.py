"""Turn qa/out/audit.json into the curators' workbook, qa/out/worklist.xlsx: four tabs (Fix first, Check
details, Policy questions, Featured stories), each row with a status dropdown. Needs openpyxl, which the
Magrefa venv lacks, so run it in a throwaway environment:

    uv run --no-project --with openpyxl python qa/worklist.py
"""
import json
from pathlib import Path
from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

OUT = Path(__file__).resolve().parent / "out"
rows = json.loads((OUT / "audit.json").read_text(encoding="utf-8"))

FIX1 = {"A_DATED_OUT_OF_WINDOW": "Date puts it outside the story", "A_DATE_MISSING": "No date: left out of the story",
        "A_DEATH_NOT_RECORDED": "A report says someone died; incident has them wounded",
        "A_DEATH_UNSUPPORTED": "Incident says killed; no linked report says so", "A_POSSIBLE_DUPLICATE": "Possible duplicate of another incident",
        "A_SAME_NAME_ELSEWHERE": "Same victim name in another incident", "B_VICTIMS_MISSING": "Fewer victims than a report lists",
        "B_VICTIMS_EXTRA": "More victims than any report lists", "A_LOCATION_CONFLICT": "A report places it in another town",
        "A_OLD_ARTICLE_ATTACHED": "An older, likely unrelated article is attached",
        "A_SUMMARIES_DISAGREE": "Summaries in different languages describe different people"}
FIX2 = {"A_SEVERITY_VS_SOURCE": "Killed/wounded vs the source quote (often 'died later': confirm)", "B_DEGREE_VS_SOURCE": "Injury degree vs the source quote",
        "B_AGE_LANGS_DISAGREE": "Age differs between languages", "B_AGE_VS_SOURCE": "Age vs the source quote", "B_AGE_IMPLAUSIBLE": "Implausible age",
        "B_GENDER_VS_SOURCE": "Gender vs the source quote", "C_GENDER_MISSING_NAMED": "Named victim without a gender",
        "B_LOCATION_UNRESOLVED": "Town not on the map", "B_SEVERITY_MISSING": "Victim without severity: left out of every count",
        "B_SUMMARY_VS_VICTIMS": "Summary ages vs victim ages", "B_POSSIBLE_DUPLICATE_WEAK": "Possible duplicate (weak match: same town, days, count)",
        "B_FIREARM_CONTRADICTION": "Firearm fields contradict each other", "B_DATE_AFTER_PUB": "Dated after its first article",
        "B_DATE_LONG_BEFORE_PUB": "Dated over 30 days before its first article", "B_REPORT_DATES_DIFFER": "Reports give dates over 30 days apart"}
POLICY = {"A_SCOPE_NOT_GUNFIRE": "Explosive, grenade or no gunfire", "A_SCOPE_SECURITY_SHOOTER": "Shot by police or soldiers",
          "A_SCOPE_TERROR": "Terror attack mentioned (check: victims, or the attacker?)"}
OTHER = {"C_SUMMARY_RAW_TEXT": "English summary holds raw article text", "C_FIELD_VALUE": "Odd category value", "D_SINGLE_REPORT_DEATH": "Death resting on one report",
         "C_PUB_DATE_GARBLED": "Linked post has a garbled publication date", "C_FIREARM_OWNER_MISSING": "Legal firearm, owner missing", "S_FEATURED_STORY": "Featured story"}
LABEL = {**FIX1, **FIX2, **POLICY, **OTHER}

def details(r, keep):
    out = []
    for d in r["details"].split(" || "):
        code, _, text = d.partition(": ")
        if code in keep: out.append(f"{LABEL[code]}: {text}")
    return "\n".join(dict.fromkeys(out))

def issues(r, keep): return "; ".join(dict.fromkeys(LABEL[c] for c in r["issues"].split(" | ") if c in keep))

t1 = [r for r in rows if any(c in r["issues"] for c in FIX1)]
t1.sort(key=lambda r: (-sum(c in r["issues"] for c in FIX1), -(r["killed"] or 0), -(r["victims"] or 0), str(r["date"])))
t2 = [r for r in rows if r not in t1 and any(c in r["issues"] for c in FIX2)]
t2.sort(key=lambda r: (-sum(c in r["issues"] for c in FIX2), str(r["date"])))
pol = [r for r in rows if any(c in r["issues"] for c in POLICY)]
pol.sort(key=lambda r: (issues(r, POLICY), str(r["date"])))
st = sorted([r for r in rows if "S_FEATURED_STORY" in r["issues"]], key=lambda r: str(r["date"]))

wb = Workbook()
HEAD = PatternFill("solid", fgColor="F3F3F3")
# commas separate a list validation's options, so no option may contain one
STATUS = ["To check", "Fixed", "Correct as is", "Needs discussion"]

def table(ws, header, data, widths, status=True):
    ws.append(header)
    for c in ws[1]: c.fill = HEAD; c.font = Font(bold=True)
    for row in data: ws.append(row)
    for col, w in widths.items(): ws.column_dimensions[col].width = w
    for row in ws.iter_rows(min_row=2):
        for c in row: c.alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "C2"
    if status and data:
        dv = DataValidation(type="list", formula1='"' + ",".join(STATUS) + '"', allow_blank=True)
        ws.add_data_validation(dv); dv.add(f"A2:A{len(data) + 1}")

def base(r): return [r["incident"], f"/incident/{r['incident']}", r["date"], (r["location"] or "").replace(", Israel", ""), r["victims"], r["killed"], r["reports"]]

ws = wb.active; ws.title = "Fix first"
table(ws, ["Status", "Incident", "Page", "Date", "Town", "Shot", "Killed", "Reports", "What to check", "Details", "Summary"],
      [["To check", *base(r), issues(r, FIX1), details(r, FIX1), r["summary"]] for r in t1],
      {"A": 16, "B": 9, "C": 15, "D": 11, "E": 16, "F": 6, "G": 6, "H": 8, "I": 40, "J": 70, "K": 60})
ws = wb.create_sheet("Check details")
table(ws, ["Status", "Incident", "Page", "Date", "Town", "Shot", "Killed", "Reports", "What to check", "Details", "Summary"],
      [["To check", *base(r), issues(r, FIX2), details(r, FIX2), r["summary"]] for r in t2],
      {"A": 16, "B": 9, "C": 15, "D": 11, "E": 16, "F": 6, "G": 6, "H": 8, "I": 40, "J": 70, "K": 60})
ws = wb.create_sheet("Policy questions")
table(ws, ["Decision", "Incident", "Page", "Date", "Town", "Shot", "Killed", "Reports", "Question", "Details", "Summary"],
      [[None, *base(r), issues(r, POLICY), details(r, POLICY), r["summary"]] for r in pol],
      {"A": 16, "B": 9, "C": 15, "D": 11, "E": 16, "F": 6, "G": 6, "H": 8, "I": 40, "J": 70, "K": 60}, status=False)
dv = DataValidation(type="list", formula1='"Keep in the count,Remove from the count,Undecided"', allow_blank=True)
ws.add_data_validation(dv); dv.add(f"A2:A{len(pol) + 1}")
ws = wb.create_sheet("Featured stories")
allk = {**FIX1, **FIX2, **POLICY, **{k: v for k, v in OTHER.items() if k != "S_FEATURED_STORY"}}
table(ws, ["Status", "Incident", "Page", "Date", "Town", "Shot", "Killed", "Reports", "Flags", "Details", "Summary"],
      [["To check", *base(r), issues(r, allk) or "No automatic flags: read the record against its sources", details(r, allk), r["summary"]] for r in st],
      {"A": 16, "B": 9, "C": 15, "D": 11, "E": 16, "F": 6, "G": 6, "H": 8, "I": 40, "J": 70, "K": 60})
wb.save(OUT / "worklist.xlsx")
print(len(t1), len(t2), len(pol), len(st))
