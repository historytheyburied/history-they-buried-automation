"""Channel-level SEO maintenance (owner-approved 2026-12-24).

Idempotent, metadata-only: sets channel keywords + description via
brandingSettings (preserving every other existing field) and ensures
the category playlists exist with keyword-rich descriptions. Uses
the existing OAuth secrets; never prints them. Run manually:
  python -m src.channel_seo
"""
from . import seo, youtube
from .config import load_config

CHANNEL_KEYWORDS = (
    '"history documentary" "forgotten empires" "lost civilizations" '
    '"abandoned cities" "unsolved historical mysteries" "ghost towns" '
    '"ancient mysteries" "forgotten history" "buried ruins" '
    '"vanished kingdoms" "ancient ruins" "empire collapse" '
    '"archaeology documentary" "world history"')

CHANNEL_DESCRIPTION = (
    "History They Buried — documentaries about forgotten empires, "
    "lost civilizations, abandoned cities, ghost towns and unsolved "
    "historical mysteries.\n\n"
    "Every documentary separates evidence from legend: what the "
    "sources show, what historians believe, and which parts remain "
    "theory. Ancient ruins, buried cities, vanished kingdoms and "
    "empires that collapsed — researched, sourced, and told as a "
    "story.\n\n"
    "New documentaries every day at 12 PM and 7 PM Eastern.\n\n"
    "Disclosure: narration is AI-assisted and illustrations are "
    "AI-generated artistic recreations, not archival photographs. "
    "Historical claims are based on the sources listed in each "
    "video description.")


def main(log=print):
    cfg = load_config()
    token = youtube.access_token()
    import requests
    r = requests.get(f"{youtube.API}/channels?part=brandingSettings,snippet&mine=true",
                     headers=youtube._auth(token), timeout=60)
    r.raise_for_status()
    items = r.json().get("items") or []
    if not items:
        raise RuntimeError("no channel found for OAuth account")
    ch = items[0]
    log(f"[channel-seo] channel {ch['snippet']['title']} ({ch['id']})")
    branding = ch.get("brandingSettings") or {}
    channel = dict(branding.get("channel") or {})
    channel["keywords"] = CHANNEL_KEYWORDS
    channel["description"] = CHANNEL_DESCRIPTION
    channel.setdefault("defaultLanguage", "en")
    branding["channel"] = channel
    r = requests.put(f"{youtube.API}/channels?part=brandingSettings",
                     headers=youtube._auth(token), timeout=60,
                     json={"id": ch["id"], "brandingSettings": branding})
    if r.ok:
        log("[channel-seo] channel keywords + description updated")
    else:
        raise RuntimeError(
            f"channels.update failed HTTP {r.status_code}: {r.text[:300]}")
    for category in cfg.get("playlists", []):
        title, desc = seo.playlist_for({"category": category})
        pid = youtube.find_or_create_playlist(token, title, log, desc)
        log(f"[channel-seo] playlist ready: {title} ({pid})")
    log("[channel-seo] done (metadata only, no videos touched)")


if __name__ == "__main__":
    main()
