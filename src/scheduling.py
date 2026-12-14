from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

EASTERN = ZoneInfo("America/New_York")
SLOTS = {"noon": (12, 0), "evening": (19, 0)}

def next_publish_at(slot, now=None, min_lead_minutes=45, offset_days=0):
    """Next future publish instant for a slot, computed in America/New_York so
    daylight saving is handled. Returns an aware datetime in UTC.
    If today's slot is too close/past, rolls to tomorrow (late GitHub cron safe)."""
    if slot not in SLOTS:
        raise ValueError(f"Unknown slot {slot!r}; expected one of {sorted(SLOTS)}")
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    h, m = SLOTS[slot]
    local_now = now.astimezone(EASTERN)
    candidate = local_now.replace(hour=h, minute=m, second=0, microsecond=0)
    if offset_days:
        candidate = candidate + timedelta(days=offset_days)
    if candidate.astimezone(timezone.utc) <= now + timedelta(minutes=min_lead_minutes):
        candidate = candidate + timedelta(days=1)
        # Re-anchor wall time after DST transition
        candidate = candidate.replace(hour=h, minute=m, second=0, microsecond=0)
    return candidate.astimezone(timezone.utc)

def publish_at_iso(slot, now=None, min_lead_minutes=45, offset_days=0):
    return next_publish_at(slot, now, min_lead_minutes, offset_days=offset_days).strftime("%Y-%m-%dT%H:%M:%SZ")
