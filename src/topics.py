import json
from datetime import datetime, timezone
from pathlib import Path
from .config import ROOT

def load_topics(path=None):
    p = Path(path) if path else ROOT / "data" / "topics.json"
    return json.loads(p.read_text(encoding="utf-8"))["topics"]

def load_ledger(path=None):
    p = Path(path) if path else ROOT / "data" / "ledger.json"
    if not p.exists():
        return {"used_topics": [], "runs": []}
    return json.loads(p.read_text(encoding="utf-8"))

def save_ledger(ledger, path=None):
    p = Path(path) if path else ROOT / "data" / "ledger.json"
    p.write_text(json.dumps(ledger, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

def used_ids(ledger):
    return {u["topic_id"] for u in ledger.get("used_topics", [])}

def pick_topic(topics, ledger, topic_id=None):
    """Pick the first unused topic (deterministic order = bank order). Never repeats."""
    used = used_ids(ledger)
    if topic_id:
        for t in topics:
            if t["id"] == topic_id:
                if t["id"] in used:
                    raise ValueError(f"Topic {topic_id} already used; refusing to repeat")
                return t
        raise ValueError(f"Unknown topic id {topic_id}")
    for t in topics:
        if t["id"] not in used:
            return t
    raise RuntimeError("Topic bank exhausted: every topic is already in the ledger")

def mark_used(ledger, topic, *, video_id=None, publish_at=None, mode="daily"):
    """Call ONLY after a successful render and (for daily) successful scheduled upload,
    or after a successful test render that the owner will review. Mock runs never mark."""
    ledger.setdefault("used_topics", []).append({
        "topic_id": topic["id"],
        "title_angle": topic["title_angle"],
        "used_at": datetime.now(timezone.utc).isoformat(),
        "mode": mode,
        "video_id": video_id,
        "publish_at": publish_at,
    })
    return ledger
