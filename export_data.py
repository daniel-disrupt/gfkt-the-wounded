"""Export one partner instance's approved incidents into the per-victim dataset "The Wounded" reads.

Standalone: it reads the database named on the command line with the credentials in scraper/.env,
and writes data/wounded.json next to this file. Nothing here touches the Magrefa app itself.

    python export_data.py gfkt_data --start 2024-07-01 --end 2026-06-30
"""
import argparse
import datetime as dt
import json
import re
from collections import defaultdict
from pathlib import Path
from urllib.parse import urlsplit

import mysql.connector
from dotenv import dotenv_values

HERE = Path(__file__).resolve().parent
ENV = dotenv_values(HERE.parent / "IncidentAggregator" / "scraper" / ".env")

SEVERITY = {
    "killed": "K",
    "severely wounded": "S", "seriously wounded": "S", "critically wounded": "S",
    "moderately wounded": "M",
    "lightly wounded": "L",
}
IDENTITY = {"arab": 1, "jewish": 0, "ethiopean": 0, "asylum seeker": 0, "lgbt": 0}
GENDER = {"male": "m", "female": "f"}
RELATION = {
    "family relation": "family", "romantic partner or spouse": "partner",
    "acquaintances": "acquaintance", "work relationship": "acquaintance", "strangers": "stranger",
}
SETTING = {"inside the house": "home", "inside a vehicle": "vehicle", "in a public space": "public"}
# Israel and the territories its press covers; a geocode outside this box is a geocoding error
MAX_SOURCES = 8
BOUNDS = {"lat": (29.3, 33.5), "lng": (34.1, 36.0)}

HEB_ARAB = re.compile(r"[֐-׿؀-ۿ]")
SCRIPT = {"he": re.compile(r"[֐-׿]"), "ar": re.compile(r"[؀-ۿ]")}
LATIN = re.compile(r"[A-Za-z]")
# descriptions the extractor sometimes puts where a name belongs
NOT_A_NAME = re.compile(
    r"\b(unknown|unnamed|unidentified|the|a|an|another|others?|wife|husband|mother|father|sons?|daughters?|"
    r"brothers?|sisters?|man|men|woman|women|boy|girl|young|teen|teenager|child|children|victims?|"
    r"passengers?|individual|person|people|citizen|resident|driver|owner|worker|guard|officer|soldier|"
    r"policeman|suspect|wounded|injured|killed|two|three|four|five)\b|[0-9#]|"
    r"(^|\s)(אשת|אשתו|האם|האב|בנו|בתו|זוגתו|צעיר|צעירה|ילד|ילדה|נער|נערה|גבר|אישה|תושב|נהג|קטין|קטינה|"
    r"פועל|שוטר|חייל|מאבטח|בעל|אחיו|אחותו|ידוע|מחבל|המחבל|"
    r"الأم|زوجة|ابن|ابنة|والد|شاب|شابة|طفل|طفلة|رجل|امرأة|مواطن|سائق|شخص|ضحية|مصاب|مصابين|آخرين|آخر|عامل|صاحب|مجهول)(\s|$)", re.I)
MEMORIAL = re.compile(r'\s*(ז"ל|ז״ל|\(ז"ל\)|رحمه الله|رحمها الله)\s*')
PARENTHETICAL = re.compile(r"\s*[(\[][^)\]]*[)\]]\s*")
# initials such as "W.H." stand for a name the press withheld
INITIALS = re.compile(r"^(\w{1,2}\.\s*)+\w?\.?$")
ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")


def connect(database: str):
    return mysql.connector.connect(
        host=ENV.get("DB_HOST", "localhost"), port=int(ENV.get("DB_PORT", 3306)),
        user=ENV["DB_USER"], password=ENV["DB_PASS"], database=database, charset="utf8mb4",
    )


def query(cnx, sql: str, args=()):
    cur = cnx.cursor(dictionary=True)
    cur.execute(sql, args)
    rows = cur.fetchall()
    cur.close()
    return rows


def norm(value) -> str:
    return (value or "").strip().lower() if isinstance(value, str) else ""


def incident_day(raw):
    """Incident dates are plain days, except some saved as the UTC instant of Israeli midnight."""
    raw = raw or ""
    try:
        if "T" in raw:
            instant = dt.datetime.fromisoformat(raw.replace("Z", "+00:00"))
            return (instant + dt.timedelta(hours=3)).date()
        return dt.date.fromisoformat(raw[:10])
    except ValueError:
        return None


def display_name(value):
    """The name as an English reader should see it: Latin where the record has it, else the original script."""
    if not isinstance(value, dict):
        return None
    candidates = [value.get("en"), value.get("he"), value.get("ar")]
    candidates = [PARENTHETICAL.sub(" ", MEMORIAL.sub(" ", c)).strip(" -,\"'") for c in candidates if isinstance(c, str) and c.strip()]
    candidates = [c for c in candidates if not NOT_A_NAME.search(c) and not INITIALS.match(c) and len(c) > 2]
    if not candidates:
        return None
    for c in candidates:
        latin = " ".join(w for w in c.split() if LATIN.search(w) and not HEB_ARAB.search(w))
        if latin and len(latin) > 3:
            return latin
    return candidates[0]


def local_name(value, lang):
    """The name in the Hebrew or Arabic reader's own script, from whichever language slot the record filed it under."""
    if not isinstance(value, dict):
        return None
    for key in (lang, *value):
        text = value.get(key)
        if not isinstance(text, str):
            continue
        text = PARENTHETICAL.sub(" ", MEMORIAL.sub(" ", text)).strip(" -,\"'")
        text = " ".join(w for w in text.split() if not LATIN.search(w))
        if len(text) >= 3 and SCRIPT[lang].search(text) and not NOT_A_NAME.search(text) and not INITIALS.match(text):
            return text
    return None


def age_of(value):
    """The age where the languages agree, or the Hebrew/Arabic record, which the source articles are written in."""
    if not isinstance(value, dict):
        value = {"en": value}
    ages = {}
    for lang in ("he", "ar", "en"):
        m = re.search(r"\d+", str(value.get(lang) or "").translate(ARABIC_DIGITS))
        if m and int(m.group()) < 110:
            ages[lang] = int(m.group())
    if not ages:
        return None
    return ages.get("he", ages.get("ar", ages.get("en")))


def clean_summary(summary, lang="en"):
    text = summary.get(lang) if isinstance(summary, dict) else summary if lang == "en" else None
    if not isinstance(text, str):
        return None
    text = re.split(r"\n|\|", text)[0]
    sentences = re.split(r"(?<=[.!?؟])\s+", text.strip())
    kept = [s for s in sentences if s and (lang != "en" or not HEB_ARAB.search(s))]
    return " ".join(kept).strip() or None


def sources_of(urls):
    """One link per news site, earliest report first, labelled by the site's domain."""
    seen = {}
    for url in urls:
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https"):
            continue
        host = parts.netloc.lower().removeprefix("www.")
        seen.setdefault(host, parts._replace(fragment="").geturl())
    return [[host, url] for host, url in seen.items()]


def load_places(cnx):
    places = {}
    for row in query(cnx, "SELECT name, langs, geocoding_result FROM location"):
        try:
            loc = json.loads(row["geocoding_result"] or "null")["geometry"]["location"]
        except (TypeError, KeyError):
            continue
        lat, lng = loc["lat"], loc["lng"]
        if not (BOUNDS["lat"][0] <= lat <= BOUNDS["lat"][1] and BOUNDS["lng"][0] <= lng <= BOUNDS["lng"][1]):
            continue
        langs = json.loads(row["langs"] or "{}")
        places[row["name"]] = {"lat": lat, "lng": lng, "names": langs or {"en": row["name"]}}
    return places


def resolve_place(name, places):
    if not name:
        return None
    return places.get(name) or places.get(f"{name}, Israel")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("database")
    ap.add_argument("--start", default="2024-07-01")
    ap.add_argument("--end", default="2026-06-30")
    args = ap.parse_args()
    start, end = dt.date.fromisoformat(args.start), dt.date.fromisoformat(args.end)

    cnx = connect(args.database)
    places = load_places(cnx)
    incidents = query(cnx, "SELECT id, data FROM incident WHERE approved = 'approved' AND hide = 0")
    outlets, reports = defaultdict(set), defaultdict(list)
    for row in query(cnx, """
            SELECT r.incident_id, p.source_id, COALESCE(p.final_url, p.url) AS url FROM incident_report r
            JOIN post p ON p.id = r.post_id JOIN incident i ON i.id = r.incident_id
            WHERE i.approved = 'approved' AND i.hide = 0 ORDER BY p.publication_date, p.id"""):
        outlets[row["incident_id"]].add(row["source_id"])
        if row["url"]:
            reports[row["incident_id"]].append(row["url"])
    cnx.close()

    # localities keyed by rounded coordinates, so "Tamra" and "Tamra, Israel" are one place
    locality_index, localities = {}, []
    # every geocoded place the instance knows, drawn faintly so the country's shape is legible
    backdrop = sorted({(round(p["lng"], 3), round(p["lat"], 3)) for p in places.values()})

    victims, incident_rows, stories = [], [], []
    unknown_severity = 0
    for row in incidents:
        data = json.loads(row["data"])
        day = incident_day(data.get("date"))
        if not day or not start <= day <= end:
            continue
        place = resolve_place(data.get("location"), places)
        loc = None
        if place:
            key = (round(place["lat"], 3), round(place["lng"], 3))
            if key not in locality_index:
                locality_index[key] = len(localities)
                names = place["names"]
                localities.append({
                    "en": (names.get("en") or "").replace(", Israel", ""),
                    "he": (names.get("he") or "").replace(", ישראל", ""),
                    "ar": (names.get("ar") or "").replace("، إسرائيل", "").replace(", إسرائيل", ""),
                    "lat": round(place["lat"], 4), "lng": round(place["lng"], 4),
                })
            loc = locality_index[key]
        relation = RELATION.get(norm(data.get("shooter_victim_relation")))
        n_outlets = len(outlets.get(row["id"], ()))
        shot = []
        for v in data.get("victims") or []:
            sev = SEVERITY.get(norm(v.get("severity_of_injury")))
            if not sev:
                if norm(v.get("severity_of_injury")) != "unhurt":
                    unknown_severity += 1
                continue
            record = {
                "d": (day - start).days, "s": sev, "l": loc, "i": row["id"],
                "g": GENDER.get(norm(v.get("gender"))),
                "ag": age_of(v.get("age")),
                "a": IDENTITY.get(norm(v.get("identity"))),
                "r": relation,
            }
            # only someone the English pass judged named gets a name in the other scripts
            name = display_name(v.get("name"))
            if name:
                record["nm"] = name
                for lang, key in (("he", "nh"), ("ar", "na")):
                    local = local_name(v.get("name"), lang)
                    if local and local != name:
                        record[key] = local
            shot.append(record)
        victims.extend(shot)
        if shot and n_outlets:
            incident_rows.append({"i": row["id"], "o": n_outlets, "k": 1 if any(v["s"] == "K" for v in shot) else 0})
        women = [v for v in shot if v["g"] == "f"]
        if women and relation in ("family", "partner"):
            stories.append({
                "i": row["id"], "d": (day - start).days, "l": loc, "r": relation,
                "place": SETTING.get(norm(data.get("setting"))),
                "licensed": {"yes": 1, "no": 0}.get(norm(data.get("legal_firearm"))),
                "owner": norm(data.get("firearm_owner")) or None,
                "summary": clean_summary(data.get("summary")),
                "summary_he": clean_summary(data.get("summary"), "he"),
                "summary_ar": clean_summary(data.get("summary"), "ar"),
                "src": sources_of(reports.get(row["id"], [])),
                "women": [{"nm": v.get("nm"), "ag": v["ag"], "s": v["s"], **{k: v[k] for k in ("nh", "na") if k in v}} for v in women],
                "others": len(shot) - len(women),
            })

    victims.sort(key=lambda v: (v["d"], v["i"]))
    stories.sort(key=lambda s: s["d"])
    out = {
        "meta": {
            "instance": args.database, "start": start.isoformat(), "end": end.isoformat(),
            "exported": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "unknown_severity": unknown_severity,
        },
        "localities": localities,
        "backdrop": backdrop,
        "victims": victims,
        "incidents": incident_rows,
        "stories": stories,
    }
    target = HERE / "data" / "wounded.json"
    target.parent.mkdir(exist_ok=True)
    target.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    # the news reports behind every incident, kept apart so the story loads without them; the town finder fetches it
    shown = {v["i"] for v in victims}
    links = {i: sources_of(urls)[:MAX_SOURCES] for i, urls in reports.items() if i in shown}
    counts = {i: len(sources_of(urls)) for i, urls in reports.items() if i in shown}
    (HERE / "data" / "sources.json").write_text(json.dumps(
        {str(i): {"n": counts[i], "s": links[i]} for i in links}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    counts = defaultdict(int)
    for v in victims:
        counts[v["s"]] += 1
    print(f"{len(victims)} victims {dict(counts)}; {sum('nm' in v for v in victims)} named; "
          f"{len(localities)} localities; {sum(v['l'] is None for v in victims)} unlocated; "
          f"{len(stories)} stories -> {target}")


if __name__ == "__main__":
    main()
