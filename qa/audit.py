"""The full data-quality audit of the approved incidents behind The Wounded. Read-only.

Needs a direct database connection (the credentials export_data.py reads). Writes qa/out/audit.json and
qa/out/audit.csv, one row per flagged incident; qa/worklist.py turns those into the curators' workbook.
qa/CHECKS.md says what each check means and how to resolve it. Run export_data.py first: the featured
stories are read from data/wounded.json.

    python qa/audit.py gfkt_data --start 2024-07-01 --end 2026-06-30
"""
import argparse, csv, json, math, re, sys
import datetime as dt
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.stdout.reconfigure(encoding="utf-8")
from export_data import (connect, query, incident_day, load_places, resolve_place, SEVERITY, norm,
                         display_name, age_of, ARABIC_DIGITS, MEMORIAL, PARENTHETICAL)

ap = argparse.ArgumentParser()
ap.add_argument("database")
ap.add_argument("--start", default="2024-07-01")
ap.add_argument("--end", default="2026-06-30")
args = ap.parse_args()
OUT = HERE / "out"
OUT.mkdir(exist_ok=True)
S, E = dt.date.fromisoformat(args.start), dt.date.fromisoformat(args.end)
c = connect(args.database)
places = load_places(c)
incs = {r["id"]: r for r in query(c, "SELECT id, data, edited_fields, create_date, update_date FROM incident WHERE approved='approved' AND hide=0")}
reps = defaultdict(list)
for r in query(c, """SELECT r.id, r.incident_id, r.data, r.screening_status, r.credibility_level, p.publication_date, p.source_id,
                     COALESCE(p.final_url, p.url) url FROM incident_report r JOIN post p ON p.id=r.post_id
                     JOIN incident i ON i.id=r.incident_id WHERE i.approved='approved' AND i.hide=0"""):
    try: r["d"] = json.loads(r["data"] or "{}")
    except ValueError: r["d"] = {}
    reps[r["incident_id"]].append(r)

def good_pub(x):
    p = x["publication_date"]
    return bool(p) and p.year >= 2015 and not (p.month == 1 and p.day == 1 and p.hour == 0 and p.minute == 0)
def sev(v): return SEVERITY.get(norm(v.get("severity_of_injury")))
def counted(vs): return [v for v in vs or [] if sev(v)]
def km(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a["lat"], a["lng"], b["lat"], b["lng"]))
    h = math.sin((la2-la1)/2)**2 + math.cos(la1)*math.cos(la2)*math.sin((lo2-lo1)/2)**2
    return 12742 * math.asin(math.sqrt(h))
def txt(x):
    if isinstance(x, dict): return " ".join(str(v) for k, v in x.items() if not k.startswith("__") and v)
    return str(x or "")

KILL = re.compile(r"נהרג|נרצח|נקבע מות|הרוג|ללא רוח חיים|מת מפצעיו|מתה|נפטר|\bמת\b|وفاة|وفاته|وفاتها|متأثر|قتل|قُتل|مقتل|لقي حتف|لقيت حتف|توفي|مصرع|جثة|استشهد|killed|dead\b|died|murdered", re.I)
WOUND = re.compile(r"נפצע|פצוע|פצע|أصيب|أُصيب|إصاب|جروح|جراح|مصاب|wounded|injur", re.I)
SEVERE = re.compile(r"קשה|אנוש|خطيرة|بالغة|حرجة|critical|serious|severe", re.I)
MODERATE = re.compile(r"בינוני|متوسطة|moderate", re.I)
LIGHT = re.compile(r"\bקל|\bקלה|طفيفة|خفيفة|\blight|minor", re.I)
FEM = re.compile(r"אישה|אשה|צעירה|נערה|ילדה|\bבת\b|קטינה|תושבת|נפצעה|נרצחה|נהרגה|אמא|امرأة|سيدة|شابة|فتاة|طفلة|مواطنة|أصيبت|قتلت|توفيت|\bwoman|\bgirl|female|\bshe\b", re.I)
MASC = re.compile(r"\bגבר|\bצעיר\b|\bנער\b|\bילד\b|\bבן\b|\bקטין\b|\bתושב\b|נפצע\b|נרצח\b|נהרג\b|\bرجل|\bشاب\b|\bفتى|\bطفل\b|\bمواطن\b|\bman\b|\bboy\b|\bmale\b|\bhe\b", re.I)
AGE_IN_TEXT = re.compile(r"(?:בן|בת)\s*-?\s*(\d{1,2})\b|(\d{1,2})-year-old|aged (\d{1,2})|يبلغ(?: من العمر)?\s*\(?(\d{1,2})|\((\d{1,2})\s*(?:عاما|عامًا|سنة)?\)|(\d{1,2})\s*(?:عاما|عامًا|سنة)\b|,\s*(\d{1,2})\s*,", re.I)
TERROR = re.compile(r"פיגוע|מחבל|טרור|terror|إرهاب|عملية (?:طعن|إطلاق نار) فلسطينية|mehabel", re.I)
NONGUN = {"ied", "grenade", "drone"}
HEB_AR = re.compile(r"[֐-׿؀-ۿ]")

def text_ages(s):
    out = set()
    for m in AGE_IN_TEXT.finditer((s or "").translate(ARABIC_DIGITS)):
        n = next(int(g) for g in m.groups() if g)
        if 0 < n < 100: out.add(n)
    return out

flags = defaultdict(list)   # incident id -> [(code, detail)]
info = {}
def flag(i, code, detail): flags[i].append((code, detail))

in_window = {}
for i, r in incs.items():
    d = json.loads(r["data"])
    day = incident_day(d.get("date"))
    vs = counted(d.get("victims"))
    if not day:
        if vs or any(counted(x["d"].get("victims")) for x in reps[i]):
            pubs = sorted(x["publication_date"] for x in reps[i] if x["publication_date"])
            if not pubs or S <= pubs[0].date() <= E + dt.timedelta(days=10):
                in_window[i] = (d, None)
                flag(i, "A_DATE_MISSING", f"date={d.get('date')!r}; {len(vs)} injured/killed victims are dropped from the story; first report {pubs[0].date() if pubs else 'none'}")
        continue
    if S <= day <= E:
        in_window[i] = (d, day)
    elif vs:
        pubs = sorted(x["publication_date"].date() for x in reps[i] if good_pub(x))
        if pubs and S <= pubs[0] <= E and abs((pubs[0] - day).days) > 30:
            in_window[i] = (d, day)
            flag(i, "A_DATED_OUT_OF_WINDOW", f"dated {day}, so left out of the story, but its first article was published {pubs[0]}")

name_index = defaultdict(set)
loc_day = []
for i, (d, day) in in_window.items():
    vs = counted(d.get("victims"))
    rs = reps[i]
    place = resolve_place(d.get("location"), places)
    info[i] = {"date": str(day), "loc": d.get("location"), "n": len(vs), "k": sum(sev(v) == "K" for v in vs),
               "outlets": len({x["source_id"] for x in rs}), "reports": len(rs),
               "summary": (d.get("summary") or {}).get("en") if isinstance(d.get("summary"), dict) else d.get("summary"),
               "edited": r["edited_fields"] not in (None, "null", "[]") if (r := incs[i]) else False}

    # --- sourcing
    if not rs: flag(i, "C_NO_REPORTS", "no linked news report at all")
    elif all(x["screening_status"] not in ("relevant", None) for x in rs):
        flag(i, "C_SCREENED_OUT", "every linked report was screened " + "/".join(sorted({str(x['screening_status']) for x in rs})))
    if vs and len(rs) == 1 and any(sev(v) == "K" for v in vs):
        flag(i, "D_SINGLE_REPORT_DEATH", "a death resting on one report from one outlet")

    # --- dates
    junk = [x for x in rs if x["publication_date"] and not good_pub(x)]
    if junk: flag(i, "C_PUB_DATE_GARBLED", f"{len(junk)} linked post(s) carry a garbled publication date ({junk[0]['publication_date'].date()}), so their report dates are unreliable")
    pubs = sorted(x["publication_date"].date() for x in rs if good_pub(x))
    if day and pubs:
        old = [x for x in rs if good_pub(x) and (day - x["publication_date"].date()).days > 30]
        if old: flag(i, "A_OLD_ARTICLE_ATTACHED", f"incident dated {day}; {len(old)} linked article(s) were published before it, e.g. {old[0]['publication_date'].date()} {old[0]['url']}")
        elif (day - pubs[0]).days > 1: flag(i, "B_DATE_AFTER_PUB", f"incident dated {day}, but a report was published {pubs[0]}")
        elif (pubs[0] - day).days > 30: flag(i, "B_DATE_LONG_BEFORE_PUB", f"incident dated {day}, first report {pubs[0]} ({(pubs[0]-day).days} days later)")
    rdays = {incident_day(x["d"].get("date")) for x in rs if good_pub(x)} - {None}
    far = sorted(str(x) for x in rdays if day and abs((x - day).days) > 30)
    if far: flag(i, "B_REPORT_DATES_DIFFER", f"incident {day}; reports say {', '.join(far)}")

    # --- location
    if vs and not place: flag(i, "B_LOCATION_UNRESOLVED", f"location {d.get('location')!r} is not on the map; victims count as 'town not recorded'")
    if place:
        bad = set()
        for x in rs:
            if re.fullmatch(r"[\d\s,]+", str(x["d"].get("location") or "")): continue
            rp = resolve_place(x["d"].get("location"), places)
            if rp and km(rp, place) > 15: bad.add(f"{x['d'].get('location')} ({km(rp, place):.0f} km)")
        if bad: flag(i, "A_LOCATION_CONFLICT", f"incident at {d.get('location')}; report(s) place it at {'; '.join(sorted(bad))}")
        if day: loc_day.append((i, (round(place['lat'], 2), round(place['lng'], 2)), day))

    # --- victims vs reports
    rcounts = [len(counted(x["d"].get("victims"))) for x in rs]
    rkilled = [sum(sev(v) == "K" for v in counted(x["d"].get("victims"))) for x in rs]
    k = info[i]["k"]
    if rs and max(rkilled) > k:
        later = [x for x in rs if sum(sev(v) == "K" for v in counted(x["d"].get("victims"))) > k]
        flag(i, "A_DEATH_NOT_RECORDED", f"incident records {k} killed; {len(later)} report(s) say {max(rkilled)} killed")
    if rs and k > max(rkilled):
        flag(i, "A_DEATH_UNSUPPORTED", f"incident records {k} killed; no linked report has more than {max(rkilled)}")
    if rs and max(rcounts) > len(vs):
        flag(i, "B_VICTIMS_MISSING", f"incident lists {len(vs)} injured/killed; a report lists {max(rcounts)}")
    if rs and len(vs) > max(rcounts) and len(vs) - max(rcounts) >= 1:
        flag(i, "B_VICTIMS_EXTRA", f"incident lists {len(vs)} injured/killed; no report lists more than {max(rcounts)}")

    # --- scope
    ft = norm(d.get("firearm_type"))
    if vs and (any(t.strip() in NONGUN for t in ft.split(",")) or norm(str(d.get("shots_fired"))) == "false"):
        flag(i, "A_SCOPE_NOT_GUNFIRE", f"firearm_type={d.get('firearm_type')!r}, shots_fired={d.get('shots_fired')!r}, yet {len(vs)} counted as shot")
    secs = {norm(s.get("security_services_membership")) for s in d.get("shooters") or []}
    if vs and secs & {"police", "military"}:
        flag(i, "A_SCOPE_SECURITY_SHOOTER", f"shooter: {', '.join(sorted(secs & {'police','military'}))}; {len(vs)} counted")
    alltext = txt(d.get("summary")) + " " + " ".join(txt(x["d"].get("summary")) for x in rs)
    if vs and TERROR.search(alltext):
        flag(i, "A_SCOPE_TERROR", "summary or reports describe a terror attack: " + TERROR.search(alltext).group())

    # --- per victim consistency
    for n, v in enumerate(d.get("victims") or [], 1):
        s = sev(v)
        if not s and norm(v.get("severity_of_injury")) != "unhurt":
            flag(i, "B_SEVERITY_MISSING", f"victim {n}: severity {v.get('severity_of_injury')!r}; left out of every count")
        src = str(v.get("_source_severity_of_injury") or "")
        if s and src:
            if s == "K" and WOUND.search(src) and not KILL.search(src): flag(i, "A_SEVERITY_VS_SOURCE", f"victim {n}: marked killed, source says {src!r}")
            if s != "K" and KILL.search(src) and not WOUND.search(src): flag(i, "A_SEVERITY_VS_SOURCE", f"victim {n}: marked wounded, source says {src!r}")
            if s == "S" and not SEVERE.search(src) and (MODERATE.search(src) or LIGHT.search(src)): flag(i, "B_DEGREE_VS_SOURCE", f"victim {n}: serious, source says {src!r}")
            if s in "ML" and SEVERE.search(src) and not (MODERATE.search(src) or LIGHT.search(src)): flag(i, "B_DEGREE_VS_SOURCE", f"victim {n}: {'moderate' if s=='M' else 'light'}, source says {src!r}")
        g, gs = norm(v.get("gender")), str(v.get("_source_gender") or "")
        if s and gs:
            if g == "male" and FEM.search(gs) and not MASC.search(gs): flag(i, "B_GENDER_VS_SOURCE", f"victim {n}: male, source says {gs!r}")
            if g == "female" and MASC.search(gs) and not FEM.search(gs): flag(i, "B_GENDER_VS_SOURCE", f"victim {n}: female, source says {gs!r}")
        if s and g not in ("male", "female") and display_name(v.get("name")):
            flag(i, "C_GENDER_MISSING_NAMED", f"victim {n} is named ({display_name(v.get('name'))}) but gender is {v.get('gender')!r}")
        a = v.get("age") if isinstance(v.get("age"), dict) else {"en": v.get("age")}
        nums = {}
        for lang in ("he", "ar", "en"):
            m = re.search(r"\d+", str(a.get(lang) or "").translate(ARABIC_DIGITS))
            if m: nums[lang] = int(m.group())
        if s and len(set(nums.values())) > 1: flag(i, "B_AGE_LANGS_DISAGREE", f"victim {n}: ages {nums}; the story shows {age_of(v.get('age'))}")
        srca = text_ages(str(v.get("_source_age") or "")) or {int(x) for x in re.findall(r"\b\d{1,2}\b", str(v.get("_source_age") or "").translate(ARABIC_DIGITS))}
        if s and srca and age_of(v.get("age")) is not None and age_of(v.get("age")) not in srca:
            flag(i, "B_AGE_VS_SOURCE", f"victim {n}: age {age_of(v.get('age'))}, source says {v.get('_source_age')!r}")
        ag = age_of(v.get("age"))
        if s and ag is not None and (ag == 0 or ag > 95): flag(i, "B_AGE_IMPLAUSIBLE", f"victim {n}: age {ag}")
        nm = v.get("name") if isinstance(v.get("name"), dict) else {}
        for lang, t in nm.items():
            if not isinstance(t, str) or lang.startswith("__"): continue
            if re.search(r"\s(and|ו)\s|،|,|\sו[א-ת]", t) and len(t.split()) >= 4:
                flag(i, "B_NAME_TWO_PEOPLE", f"victim {n}: name[{lang}]={t!r} may hold more than one person"); break
        if s:
            for lang, t in nm.items():
                if isinstance(t, str) and not lang.startswith("__"):
                    key = re.sub(r"[^\w\s]", " ", PARENTHETICAL.sub(" ", MEMORIAL.sub(" ", t))).lower().split()
                    if len(key) >= 2 and display_name(nm): name_index[" ".join(key)].add((i, n))

    # --- summaries
    sm = d.get("summary") if isinstance(d.get("summary"), dict) else {"en": d.get("summary")}
    en = str(sm.get("en") or "")
    if HEB_AR.search(en) or "\n" in en: flag(i, "C_SUMMARY_RAW_TEXT", "English summary contains raw article text / another script")
    sa = {l: text_ages(str(sm.get(l) or "")) for l in ("en", "he", "ar")}
    sa["en"] = text_ages(re.split(r"\n", en)[0])
    have = {l: x for l, x in sa.items() if x}
    if len(have) >= 2 and any(not (have[a] & have[b]) for a in have for b in have if a < b):
        flag(i, "A_SUMMARIES_DISAGREE", "summary ages by language: " + "; ".join(f"{l}={sorted(x)}" for l, x in have.items()))
    vages = {age_of(v.get("age")) for v in vs} - {None}
    if vages and sa.get("he") and not (vages & sa["he"]):
        flag(i, "B_SUMMARY_VS_VICTIMS", f"victim ages {sorted(vages)}; Hebrew summary mentions {sorted(sa['he'])}")

    # --- category hygiene
    for f, ok in [("legal_firearm", {"yes", "no", "unknown", ""}), ("setting", {"in a public space", "inside a vehicle", "inside the house", "other", "unknown", ""})]:
        if norm(d.get(f)) not in ok: flag(i, "C_FIELD_VALUE", f"{f}={d.get(f)!r}")
    for n, v in enumerate(d.get("victims") or [], 1):
        if norm(v.get("identity")) == "no": flag(i, "C_FIELD_VALUE", f"victim {n}: identity='No'")
    lf, ow = norm(d.get("legal_firearm")), norm(d.get("firearm_owner"))
    if lf == "no" and ow in ("policeman", "soldier", "security guard"): flag(i, "B_FIREARM_CONTRADICTION", f"legal_firearm=No but owner={d.get('firearm_owner')}")
    if vs and lf == "yes" and ow in ("", "unknown"): flag(i, "C_FIREARM_OWNER_MISSING", "legal firearm but owner not recorded")

# --- cross-incident duplicates
for key, ids in name_index.items():
    inc_ids = sorted({i for i, _ in ids})
    if len(inc_ids) > 1:
        for i in inc_ids:
            others = [str(j) for j in inc_ids if j != i]
            flag(i, "A_SAME_NAME_ELSEWHERE", f"'{key}' also appears in incident(s) {', '.join(others)}")
by_place = defaultdict(list)
for i, key, day in loc_day: by_place[key].append((day, i))
for key, lst in by_place.items():
    lst.sort()
    for a in range(len(lst)):
        for b in range(a + 1, len(lst)):
            if (lst[b][0] - lst[a][0]).days > 2: break
            i, j = lst[a][1], lst[b][1]
            di, dj = in_window[i][0], in_window[j][0]
            vi, vj = counted(di.get("victims")), counted(dj.get("victims"))
            if not vi or not vj: continue
            ai, aj = {age_of(v.get("age")) for v in vi} - {None}, {age_of(v.get("age")) for v in vj} - {None}
            if (ai & aj) or (not ai and not aj and len(vi) == len(vj)):
                det = f"same town, {abs((lst[b][0]-lst[a][0]).days)} day(s) apart, shared ages {sorted(ai & aj) or 'n/a'}"
                code = "A_POSSIBLE_DUPLICATE" if ai & aj else "B_POSSIBLE_DUPLICATE_WEAK"
                flag(i, code, f"with incident {j}: {det}")
                flag(j, code, f"with incident {i}: {det}")

# --- output
stories = {s["i"] for s in json.loads((HERE.parent / "data" / "wounded.json").read_text(encoding="utf-8"))["stories"]}
for i in stories & in_window.keys():
    flag(i, "S_FEATURED_STORY", "featured in 'Shot by someone they knew' with summary and names")
codes = Counter(code for fl in flags.values() for code, _ in set(fl))
print("incidents in window:", len(in_window), "| with any flag:", len(flags))
for code, n in sorted(codes.items()): print(f"  {code:28} {n}")
rows = []
for i, fl in flags.items():
    tiers = {code[0] for code, _ in fl}
    pri = 1 if "A" in tiers else 2 if "B" in tiers else 3
    inf = info.get(i, {})
    rows.append({"incident": i, "priority": pri, "date": inf.get("date"), "location": inf.get("loc"), "victims": inf.get("n"),
                 "killed": inf.get("k"), "reports": inf.get("reports"), "outlets": inf.get("outlets"),
                 "issues": " | ".join(sorted({code for code, _ in fl})), "details": " || ".join(dict.fromkeys(f"{c}: {t}" for c, t in fl)),
                 "summary": (inf.get("summary") or "").split("\n")[0][:240]})
rows.sort(key=lambda r: (r["priority"], -(r["victims"] or 0), str(r["date"])))
with open(OUT / "audit.csv", "w", encoding="utf-8-sig", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
(OUT / "audit.json").write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
print("priority counts:", Counter(r["priority"] for r in rows))
