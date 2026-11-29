"""Counts that describe the built library. ``vedic lib check`` prints them.

The numbers in docs/DATA.md come from here. A change in the export or in the build rules
shows up as a change in these counts.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import Engine, text

_QUERIES: dict[str, str] = {
    "mantras_by_veda": "SELECT veda, count(*) FROM lib.mantras GROUP BY veda",
    "works": "SELECT count(*), count(*) FILTER (WHERE searched) FROM lib.works",
    "works_by_lang": "SELECT lang, count(*) FROM lib.works GROUP BY lang",
    "records": """
        SELECT count(*),
               count(*) FILTER (WHERE searched),
               coalesce(sum(char_count) FILTER (WHERE searched), 0)
        FROM lib.records
    """,
    "coverage": """
        WITH per AS (
            SELECT m.mantra_id,
                   count(DISTINCT r.work_id) AS works,
                   bool_or(r.lang = 'hi') AS hi,
                   bool_or(r.lang = 'en') AS en,
                   bool_or(r.lang = 'sa') AS sa
            FROM lib.mantras m
            LEFT JOIN lib.records r ON r.mantra_id = m.mantra_id AND r.searched
            GROUP BY m.mantra_id
        )
        SELECT count(*) FILTER (WHERE works > 0),
               min(works),
               percentile_disc(0.5) WITHIN GROUP (ORDER BY works),
               max(works),
               count(*) FILTER (WHERE hi),
               count(*) FILTER (WHERE en),
               count(*) FILTER (WHERE sa)
        FROM per
    """,
    "issues": "SELECT kind, count(*) FROM lib.data_issues GROUP BY kind",
    "build": """
        SELECT fingerprint, finished_at FROM lib.builds
        WHERE finished_at IS NOT NULL ORDER BY build_id DESC LIMIT 1
    """,
}


def library_report(engine: Engine) -> dict[str, Any]:
    with engine.connect() as connection:

        def rows(name: str) -> list[Any]:
            return list(connection.execute(text(_QUERIES[name])).all())

        works_total, works_searched = rows("works")[0]
        records_total, records_searched, chars = rows("records")[0]
        covered, works_min, works_median, works_max, has_hi, has_en, has_sa = rows("coverage")[0]
        build = rows("build")
        return {
            "mantras": {veda: count for veda, count in rows("mantras_by_veda")},
            "works": {"total": works_total, "searched": works_searched},
            "works_by_lang": {lang: count for lang, count in rows("works_by_lang")},
            "records": {"total": records_total, "searched": records_searched},
            "searched_chars": int(chars),
            "mantras_with_commentary": covered,
            "works_per_mantra": {"min": works_min, "median": works_median, "max": works_max},
            "mantras_with_language": {"hi": has_hi, "en": has_en, "sa": has_sa},
            "issues": {kind: count for kind, count in rows("issues")},
            "build": (
                {"fingerprint": build[0][0], "finished_at": build[0][1].isoformat()}
                if build
                else None
            ),
        }
