-- Data-quality checks for The Wounded that run through the Magrefa MCP's sql_query (read-only, MySQL 8).
-- Each block is one statement; results stay small enough for one call. Window: 2024-07-01 to 2026-06-30.
-- qa/audit.py runs the full battery (it needs a direct database connection); these are the checks
-- that matter most and that a Claude Code session can run on its own.

-- @check undated: approved incidents with no usable date. The story drops them silently.
SELECT i.id, JSON_UNQUOTE(JSON_EXTRACT(i.data, '$.date')) AS date, JSON_LENGTH(i.data, '$.victims') AS victims,
       MIN(p.publication_date) AS first_article
FROM incident i LEFT JOIN incident_report r ON r.incident_id = i.id LEFT JOIN post p ON p.id = r.post_id
WHERE i.approved = 'approved' AND i.hide = 0
  AND (JSON_EXTRACT(i.data, '$.date') IS NULL OR JSON_UNQUOTE(JSON_EXTRACT(i.data, '$.date')) NOT REGEXP '^[0-9]{4}-[0-9]{2}-[0-9]{2}')
GROUP BY i.id ORDER BY i.id;

-- @check out_of_window: dated before the window, but first published inside it more than 30 days later.
-- Same month and day with the year one short is almost always a typo; older events reported later are fine.
-- Publication dates of exactly 1 January at midnight are a known parsing default and are ignored.
SELECT i.id, LEFT(JSON_UNQUOTE(JSON_EXTRACT(i.data, '$.date')), 10) AS date, MIN(DATE(p.publication_date)) AS first_article,
       JSON_UNQUOTE(JSON_EXTRACT(i.data, '$.summary.en')) AS summary
FROM incident i JOIN incident_report r ON r.incident_id = i.id JOIN post p ON p.id = r.post_id
WHERE i.approved = 'approved' AND i.hide = 0 AND p.publication_date >= '2015-01-01'
  AND NOT (MONTH(p.publication_date) = 1 AND DAY(p.publication_date) = 1 AND TIME(p.publication_date) = '00:00:00')
  AND LEFT(JSON_UNQUOTE(JSON_EXTRACT(i.data, '$.date')), 10) REGEXP '^[0-9]{4}-[0-9]{2}-[0-9]{2}$'
  AND LEFT(JSON_UNQUOTE(JSON_EXTRACT(i.data, '$.date')), 10) < '2024-07-01'
GROUP BY i.id, date, summary
HAVING first_article BETWEEN '2024-07-01' AND '2026-06-30' AND DATEDIFF(first_article, date) > 30
ORDER BY date;

-- @check severity_missing: victims with no severity, left out of every count.
SELECT i.id, LEFT(JSON_UNQUOTE(JSON_EXTRACT(i.data, '$.date')), 10) AS date, v.n AS victim, v.severity,
       JSON_UNQUOTE(JSON_EXTRACT(i.data, '$.summary.en')) AS summary
FROM incident i, JSON_TABLE(i.data, '$.victims[*]' COLUMNS (n FOR ORDINALITY, severity VARCHAR(64) PATH '$.severity_of_injury')) v
WHERE i.approved = 'approved' AND i.hide = 0
  AND LEFT(JSON_UNQUOTE(JSON_EXTRACT(i.data, '$.date')), 10) BETWEEN '2024-07-01' AND '2026-06-30'
  AND (v.severity IS NULL OR LOWER(v.severity) IN ('unknown', '', 'null'))
ORDER BY date;

-- @check same_name: one victim name (in any language slot) in two or more incidents. A duplicate, or a
-- wounded person who later died and was entered again.
SELECT v.name, GROUP_CONCAT(DISTINCT i.id ORDER BY i.id) AS incidents, COUNT(DISTINCT i.id) AS n
FROM incident i, JSON_TABLE(i.data, '$.victims[*]' COLUMNS (
    en VARCHAR(255) PATH '$.name.en', he VARCHAR(255) PATH '$.name.he', ar VARCHAR(255) PATH '$.name.ar')) j,
    LATERAL (SELECT j.en AS name UNION SELECT j.he UNION SELECT j.ar) v
WHERE i.approved = 'approved' AND i.hide = 0 AND CHAR_LENGTH(v.name) >= 6 AND v.name LIKE '% %'
  AND LOWER(v.name) NOT REGEXP 'unknown|unnamed|not (reported|named)|לא ידוע|غير معروف|مجهول'
GROUP BY v.name HAVING n > 1 ORDER BY n DESC, v.name;

-- @check possible_duplicates: two approved incidents in the same place within two days, both with victims.
SELECT a.id AS incident, b.id AS other, JSON_UNQUOTE(JSON_EXTRACT(a.data, '$.location')) AS location,
       LEFT(JSON_UNQUOTE(JSON_EXTRACT(a.data, '$.date')), 10) AS date, LEFT(JSON_UNQUOTE(JSON_EXTRACT(b.data, '$.date')), 10) AS other_date,
       JSON_LENGTH(a.data, '$.victims') AS victims, JSON_LENGTH(b.data, '$.victims') AS other_victims
FROM incident a JOIN incident b ON b.id > a.id
  AND JSON_UNQUOTE(JSON_EXTRACT(b.data, '$.location')) = JSON_UNQUOTE(JSON_EXTRACT(a.data, '$.location'))
WHERE a.approved = 'approved' AND a.hide = 0 AND b.approved = 'approved' AND b.hide = 0
  AND LEFT(JSON_UNQUOTE(JSON_EXTRACT(a.data, '$.date')), 10) BETWEEN '2024-07-01' AND '2026-06-30'
  AND LEFT(JSON_UNQUOTE(JSON_EXTRACT(b.data, '$.date')), 10) REGEXP '^[0-9]{4}-[0-9]{2}-[0-9]{2}$'
  AND ABS(DATEDIFF(LEFT(JSON_UNQUOTE(JSON_EXTRACT(a.data, '$.date')), 10), LEFT(JSON_UNQUOTE(JSON_EXTRACT(b.data, '$.date')), 10))) <= 2
  AND JSON_LENGTH(a.data, '$.victims') > 0 AND JSON_LENGTH(b.data, '$.victims') > 0
ORDER BY date;

-- @check death_mismatch: incidents whose killed count differs from the most any linked report gives.
-- report_killed > killed: someone may have died since. killed > report_killed: no source for the death.
SELECT i.id, LEFT(JSON_UNQUOTE(JSON_EXTRACT(i.data, '$.date')), 10) AS date, k.killed, MAX(rk.killed) AS report_killed, COUNT(*) AS reports
FROM incident i
JOIN LATERAL (SELECT COUNT(*) AS killed FROM JSON_TABLE(i.data, '$.victims[*]' COLUMNS (s VARCHAR(64) PATH '$.severity_of_injury')) t
              WHERE LOWER(t.s) = 'killed') k
JOIN incident_report r ON r.incident_id = i.id
JOIN LATERAL (SELECT COUNT(*) AS killed FROM JSON_TABLE(r.data, '$.victims[*]' COLUMNS (s VARCHAR(64) PATH '$.severity_of_injury')) t
              WHERE LOWER(t.s) = 'killed') rk
WHERE i.approved = 'approved' AND i.hide = 0
  AND LEFT(JSON_UNQUOTE(JSON_EXTRACT(i.data, '$.date')), 10) BETWEEN '2024-07-01' AND '2026-06-30'
GROUP BY i.id, date, k.killed HAVING MAX(rk.killed) <> k.killed ORDER BY date;

-- @check unmapped_town: incidents with victims whose location has no geocoded entry in the place list.
SELECT JSON_UNQUOTE(JSON_EXTRACT(i.data, '$.location')) AS location, GROUP_CONCAT(i.id ORDER BY i.id) AS incidents, COUNT(*) AS n
FROM incident i
LEFT JOIN location l ON l.name = JSON_UNQUOTE(JSON_EXTRACT(i.data, '$.location'))
                     OR l.name = CONCAT(JSON_UNQUOTE(JSON_EXTRACT(i.data, '$.location')), ', Israel')
WHERE i.approved = 'approved' AND i.hide = 0 AND JSON_LENGTH(i.data, '$.victims') > 0
  AND LEFT(JSON_UNQUOTE(JSON_EXTRACT(i.data, '$.date')), 10) BETWEEN '2024-07-01' AND '2026-06-30'
  AND (l.name IS NULL OR l.geocoding_result IS NULL)
GROUP BY location ORDER BY n DESC;

-- @check scope: victims in incidents that may sit outside "people shot": explosives, no shots fired,
-- or a police or military shooter. For GFKT to decide on, not to fix.
SELECT i.id, LEFT(JSON_UNQUOTE(JSON_EXTRACT(i.data, '$.date')), 10) AS date,
       JSON_UNQUOTE(JSON_EXTRACT(i.data, '$.firearm_type')) AS firearm, JSON_UNQUOTE(JSON_EXTRACT(i.data, '$.shots_fired')) AS shots_fired,
       JSON_UNQUOTE(JSON_EXTRACT(i.data, '$.shooters[0].security_services_membership')) AS shooter,
       JSON_UNQUOTE(JSON_EXTRACT(i.data, '$.summary.en')) AS summary
FROM incident i
WHERE i.approved = 'approved' AND i.hide = 0 AND JSON_LENGTH(i.data, '$.victims') > 0
  AND LEFT(JSON_UNQUOTE(JSON_EXTRACT(i.data, '$.date')), 10) BETWEEN '2024-07-01' AND '2026-06-30'
  AND (LOWER(JSON_UNQUOTE(JSON_EXTRACT(i.data, '$.firearm_type'))) REGEXP 'ied|grenade|drone'
       OR LOWER(JSON_UNQUOTE(JSON_EXTRACT(i.data, '$.shots_fired'))) = 'false'
       OR JSON_SEARCH(LOWER(JSON_EXTRACT(i.data, '$.shooters[*].security_services_membership')), 'one', 'police') IS NOT NULL
       OR JSON_SEARCH(LOWER(JSON_EXTRACT(i.data, '$.shooters[*].security_services_membership')), 'one', 'military') IS NOT NULL)
ORDER BY date;
