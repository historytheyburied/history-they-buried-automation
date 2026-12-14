AI_DISCLOSURE = ("Disclosure: This documentary uses AI-assisted narration and AI-generated "
                 "illustrations. AI images are artistic recreations, not archival photographs. "
                 "Historical claims are based on the sources listed below; legends and theories "
                 "are identified as such in the narration.")

def fmt_ts(seconds):
    s = int(seconds)
    return f"{s//3600:02d}:{s%3600//60:02d}:{s%60:02d}" if s >= 3600 else f"{s//60:02d}:{s%60:02d}"

def build_description(pkg, config, chapters=None, attributions=None):
    seo = pkg.get("seo", {})
    lines = [seo.get("hook_summary", pkg["topic"]["hook"]), ""]
    lines.append(f"In this History They Buried documentary, we examine {pkg['topic']['title_angle'].lower()} "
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
              "", " ".join(config.get("hashtags", []))]
    return "\n".join(lines)[:4900]

def build_tags(pkg, config):
    tags, seen = [], set()
    for t in (pkg.get("seo", {}).get("tags") or []) + config.get("default_tags", []):
        k = t.strip().lower()
        if k and k not in seen and len(",".join(tags + [t])) <= 480:
            tags.append(t.strip()); seen.add(k)
    return tags[:30]

def clean_title(title, limit=100):
    t = " ".join(str(title).split())
    return t if len(t) <= limit else t[:limit-1].rsplit(" ", 1)[0] + "…"
