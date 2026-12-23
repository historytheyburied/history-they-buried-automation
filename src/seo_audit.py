"""Programmer-level SEO audit/score gate (owner-approved 2026-12-24).

Scores the final upload metadata 0-100 with explicit checks, repairs
what is deterministically repairable (ALL-CAPS title spam), and warns
on the rest. Never invents facts or keywords: every check reads the
package/metadata that already exists. The audit is logged and saved
as seo-audit.json; a low score warns loudly but does not block an
otherwise QC-passed upload (metadata repairs already ran upstream).
"""
import re

from . import seo

_CURIOSITY = re.compile(
    r"\b(why|how|who|what|secret|mystery|vanished|disappeared|lost|"
    r"buried|swallowed|hidden|forgotten|never|nobody|impossible)\b|\?",
    re.I)


def _check(name, ok, points, detail):
    return {"check": name, "ok": bool(ok), "points": points if ok else 0,
            "max": points, "detail": detail}


def repair_title_case(title, keyword=""):
    """ALL-CAPS spam titles read as spam; title-case them while
    keeping the primary keyword's own casing."""
    words = [w for w in re.findall(r"[A-Za-z]+", title or "") if len(w) > 2]
    if not words or sum(w.isupper() for w in words) / len(words) < 0.7:
        return title
    fixed = (title or "").title()
    if keyword:
        fixed = re.sub(re.escape(keyword), keyword, fixed, flags=re.I)
    return fixed


def audit_seo(title, description, tags, pkg, thumbnail_present=True):
    keyword = seo.primary_keyword(pkg)
    title = title or ""
    description = description or ""
    tags = tags or []
    hashtags = re.findall(r"#\w+", description)
    kw_pos = title.lower().find(keyword.lower()) if keyword else -1
    checks = [
        _check("title_keyword", kw_pos >= 0, 15,
               f"keyword '{keyword}' at char {kw_pos}"),
        _check("title_keyword_early", 0 <= kw_pos <= 55, 5,
               "keyword visible before truncation" if 0 <= kw_pos <= 55
               else "keyword late in title (truncation risk)"),
        _check("title_length", 40 <= len(title) <= 70, 10,
               f"{len(title)} chars (ideal 40-70)"),
        _check("title_curiosity", bool(_CURIOSITY.search(title)), 10,
               "curiosity/question word present"),
        _check("title_no_caps_spam",
               not (lambda w: w and sum(x.isupper() for x in w) / len(w) >= 0.7)(
                   [w for w in re.findall(r"[A-Za-z]+", title) if len(w) > 2]),
               5, "no ALL-CAPS spam"),
        _check("desc_keyword_first_100",
               keyword.lower() in description[:100].lower(), 15,
               "keyword in first 100 chars of description"),
        _check("desc_chapters",
               bool(re.search(r"(?m)^00:00\s", description))
               and len(re.findall(r"(?m)^\d{2}:\d{2}\s", description)) >= 3,
               10, "timestamped chapters present"),
        _check("desc_sources", "sources:" in description.lower()
               and description.count("\n- ") >= 2, 10,
               "named sources listed"),
        _check("desc_hashtags", 3 <= len(hashtags) <= 8, 5,
               f"{len(hashtags)} hashtags (ideal 3-8)"),
        _check("tags_coverage", len(tags) >= 10
               and any(keyword.lower() in t.lower() for t in tags), 10,
               f"{len(tags)} tags, keyword covered"),
        _check("thumbnail", thumbnail_present, 5,
               "custom thumbnail file present" if thumbnail_present
               else "no custom thumbnail"),
    ]
    score = sum(c["points"] for c in checks)
    warnings = [f"{c['check']}: {c['detail']}" for c in checks if not c["ok"]]
    return {"score": score, "max": 100, "keyword": keyword,
            "checks": checks, "warnings": warnings,
            "grade": ("A" if score >= 90 else "B" if score >= 75
                      else "C" if score >= 60 else "D")}
