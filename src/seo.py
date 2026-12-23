"""Deterministic SEO layer (owner-approved fix, 2026-12-24).

Channel check found the first uploads missing the primary keyword
("Kolmanskop") from title and description opening, with only generic
hashtags. Prompt instructions alone do not guarantee SEO fields, so
this module enforces them deterministically from data already in the
package/topic - never inventing claims:

- primary keyword: topic["keyword"] if set, else the LLM's
  seo.primary_keyword validated against the script/sources, else the
  proper-noun subject extracted from hook/title/tags by narration
  frequency, else the region.
- title must contain the primary keyword (repaired with a
  ": <Keyword>" suffix, <= 95 chars).
- description opening must name keyword + region.
- hashtags/tags: topic-specific first (#Kolmanskop #Namibia
  #GhostTown style), then 2-3 channel-generic.
"""
import re

AI_DISCLOSURE = ("Disclosure: This documentary uses AI-assisted narration and AI-generated "
                 "illustrations. AI images are artistic recreations, not archival photographs. "
                 "Historical claims are based on the sources listed below; legends and theories "
                 "are identified as such in the narration.")

_CATEGORY_HASHTAGS = {
    "Abandoned & Buried Cities": ["#AbandonedCities", "#GhostTown"],
    "Lost Civilizations": ["#LostCivilizations", "#AncientRuins"],
    "Forgotten Empires": ["#ForgottenEmpires", "#AncientHistory"],
    "Unsolved Historical Mysteries": ["#HistoricalMysteries",
                                       "#UnsolvedHistory"],
    "Rise and Fall of Empires": ["#EmpireCollapse", "#ForgottenHistory"],
}
_NOT_SUBJECT = {"The", "A", "An", "Around", "His", "Her", "It", "Was",
                "Were", "One", "Two", "Centuries", "Thousands",
                "Millions", "Legend", "Legends", "History", "Earth",
                "World", "King", "Queen", "Emperor", "Empire", "City",
                "Town", "Island", "Lost", "Forgotten", "Great", "First",
                "Last", "Ancient", "Medieval", "Bronze", "Age"}


def fmt_ts(seconds):
    s = int(seconds)
    return f"{s//3600:02d}:{s%3600//60:02d}:{s%60:02d}" if s >= 3600 else f"{s//60:02d}:{s%60:02d}"


def _script_text(pkg):
    parts = [s.get("narration", "") for s in pkg.get("scenes") or []
             if isinstance(s, dict)]
    parts += [str(s) for s in pkg.get("sources") or []]
    return " ".join(parts)


def _contains(text, phrase):
    return bool(phrase) and phrase.lower() in (text or "").lower()


def _proper_noun_candidates(text):
    out = []
    for m in re.finditer(
            r"\b[A-Z][a-z]+(?:\s+(?:of|the|de|di|von)\s+[A-Z][a-z]+|"
            r"\s+[A-Z][a-z]+)*\b", text or ""):
        words = m.group(0).strip().split()
        while words and words[0] in _NOT_SUBJECT:
            words = words[1:]
        if words:
            out.append(" ".join(words))
    return out


def primary_keyword(pkg):
    """The exact-match subject name SEO must carry (e.g. Kolmanskop)."""
    topic = pkg.get("topic") or {}
    seo = pkg.get("seo") or {}
    script = _script_text(pkg)
    explicit = str(topic.get("keyword") or "").strip()
    if explicit:
        return explicit
    llm_kw = re.sub(r"\s+", " ",
                    str(seo.get("primary_keyword") or "")).strip()
    # Trust the LLM keyword only if the script actually uses it;
    # otherwise it may be an invented/unrelated name.
    if llm_kw and (not script or _contains(script, llm_kw)
                   or _contains(" ".join(seo.get("tags") or []), llm_kw)):
        return llm_kw
    candidates = []
    for text in (topic.get("hook"), topic.get("title_angle")):
        candidates += _proper_noun_candidates(text)
    for tag in seo.get("tags") or []:
        candidates += _proper_noun_candidates(str(tag).title())
    best, best_score = "", 0
    for cand in candidates:
        if cand.lower() in (topic.get("region") or "").lower():
            continue
        freq = script.lower().count(cand.lower())
        # Subject names recur in narration; one-off comparisons
        # (e.g. "larger than medieval London") must not win.
        score = freq * 10 + len(cand.split())
        if freq >= 2 and score > best_score:
            best, best_score = cand, score
    if best:
        return best
    return str(topic.get("region") or topic.get("category")
               or "Forgotten History").strip()


def ensure_title_keyword(title, keyword, limit=95):
    """Title must contain the primary keyword; append ': <Keyword>'
    (trimming the head at a word boundary) when missing."""
    title = re.sub(r"\s+", " ", str(title or "")).strip()
    keyword = str(keyword or "").strip()
    if not keyword or _contains(title, keyword):
        return title[:limit].rsplit(" ", 1)[0] if len(title) > limit else title
    suffix = f": {keyword}"
    head = title.rstrip(" ?!.:")
    if len(head) + len(suffix) > limit:
        head = head[:limit - len(suffix)].rsplit(" ", 1)[0].rstrip(" ,:-")
    return head + suffix


def _hashtag(phrase):
    words = re.findall(r"[A-Za-z0-9]+", str(phrase or ""))
    if not words:
        return ""
    return "#" + "".join(w[:1].upper() + w[1:] for w in words)


def build_hashtags(pkg, config):
    """Topic-specific hashtags first, then channel-generic; cap 8."""
    topic = pkg.get("topic") or {}
    keyword = primary_keyword(pkg)
    region = str(topic.get("region") or "").split(",")[0].strip()
    tags = [_hashtag(keyword), _hashtag(region)]
    tags += _CATEGORY_HASHTAGS.get(topic.get("category"), [])
    hay = " ".join(str(topic.get(k) or "") for k in
                   ("title_angle", "hook", "category")).lower()
    if "#GhostTown" in tags and not re.search(r"\b(town|city)\b", hay):
        tags.remove("#GhostTown")
    tags += ["#HistoryDocumentary", "#ForgottenHistory"]
    tags += list(config.get("hashtags", []))
    out, seen = [], set()
    for t in tags:
        if t and len(t) > 2 and t.lower() not in seen:
            out.append(t)
            seen.add(t.lower())
        if len(out) >= 8:
            break
    return out


def build_description(pkg, config, chapters=None, attributions=None):
    seo = pkg.get("seo", {})
    topic = pkg.get("topic") or {}
    keyword = primary_keyword(pkg)
    region = str(topic.get("region") or "").strip()
    opening = str(seo.get("hook_summary") or topic.get("hook") or "").strip()
    if not _contains(opening, keyword):
        where = f" in {region}" if region and not _contains(opening, region) else ""
        opening = (f"This is the story of {keyword}{where}. " + opening).strip()
    lines = [opening, ""]
    angle = str(topic.get("title_angle") or "").strip()
    if not angle or _contains(angle, keyword):
        subject = keyword
    else:
        subject = f"{keyword} — {angle[0].lower() + angle[1:]}"
    lines.append(f"In this History They Buried documentary, we examine {subject} "
                 f"— what the evidence shows, what historians believe, and which parts remain legend or theory.")
    lines += ["", "Chapters:"]
    if chapters:
        lines += [f"{fmt_ts(t)} {name}" for t, name in chapters]
    else:
        lines.append("00:00 Introduction")
    lines += ["", "Sources:"]
    sources = pkg.get("sources") or []
    lines += [f"- {s}" for s in sources] or ["- Sources listed in the pinned comment."]
    if attributions:
        lines += ["", "Image credits:"]
        lines += [f"- {a}" for a in attributions]
    lines += ["", AI_DISCLOSURE, "",
              "Subscribe to History They Buried for forgotten empires, lost civilizations, abandoned "
              "cities, and unsolved historical mysteries — new documentaries every day at 12 PM and 7 PM Eastern.",
              "", " ".join(build_hashtags(pkg, config))]
    return "\n".join(lines)[:4900]


def build_tags(pkg, config):
    topic = pkg.get("topic") or {}
    keyword = primary_keyword(pkg)
    region = str(topic.get("region") or "").split(",")[0].strip()
    lead = [keyword, f"{keyword} history", region,
            f"{keyword} {region}".strip(),
            str(topic.get("category") or "").replace(" & ", " and ")]
    tags, seen = [], set()
    for t in lead + (pkg.get("seo", {}).get("tags") or []) \
            + config.get("default_tags", []):
        t = re.sub(r"\s+", " ", str(t)).strip()
        k = t.lower()
        if k and k not in seen and len(",".join(tags + [t])) <= 480:
            tags.append(t)
            seen.add(k)
    return tags[:30]


def clean_title(title, limit=100):
    t = " ".join(str(title).split())
    return t if len(t) <= limit else t[:limit-1].rsplit(" ", 1)[0] + "…"

# Category -> (playlist title, playlist description). Playlist titles
# carry search terms viewers actually type; descriptions are keyword
# rich and factual about the series, never about a single video.
PLAYLISTS = {
    "Abandoned & Buried Cities": (
        "Abandoned Cities & Ghost Towns",
        "Ghost towns and abandoned cities swallowed by desert, jungle "
        "and time — history documentaries from History They Buried. "
        "Forgotten places, buried ruins and the evidence behind why "
        "everyone left."),
    "Lost Civilizations": (
        "Lost Civilizations & Ancient Ruins",
        "Lost civilizations and ancient ruins that vanished from the "
        "map — history documentaries separating evidence from legend, "
        "from History They Buried."),
    "Forgotten Empires": (
        "Forgotten Empires That Vanished",
        "Forgotten empires and vanished kingdoms — how they rose, "
        "how they fell, and what they left behind. History "
        "documentaries from History They Buried."),
    "Unsolved Historical Mysteries": (
        "Unsolved Historical Mysteries",
        "Unsolved historical mysteries and ancient secrets — what "
        "the evidence shows, what historians believe, and what "
        "remains legend. History They Buried documentaries."),
    "Rise and Fall of Empires": (
        "Rise and Fall of Empires",
        "The rise and fall of great empires — empire collapse, "
        "vanished kingdoms and buried capitals, in History They "
        "Buried documentaries."),
}


def playlist_for(topic):
    """(title, description) for the topic's category playlist."""
    category = str((topic or {}).get("category") or "")
    if category in PLAYLISTS:
        return PLAYLISTS[category]
    title = category or "History Documentaries"
    return title, (f"{title} — history documentaries from History "
                   "They Buried: forgotten empires, lost civilizations, "
                   "abandoned cities and unsolved historical mysteries.")


def build_pinned_comment(pkg):
    """Engagement question for the pinned comment. Uses only the
    keyword/region already in the package; pinning itself is not in
    the YouTube API, so the owner pins it in Studio (logged)."""
    topic = pkg.get("topic") or {}
    keyword = primary_keyword(pkg)
    region = str(topic.get("region") or "").split(",")[0].strip()
    where = f" in {region}" if region else ""
    return (f"What do YOU think really happened to {keyword}{where} — "
            "the evidence, or the legend? Tell us below. "
            "New History They Buried documentaries every day at "
            "12 PM and 7 PM Eastern.")
