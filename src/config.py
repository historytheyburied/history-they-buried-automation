import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

def load_config(path=None):
    p = Path(path) if path else ROOT / "config.json"
    return json.loads(p.read_text(encoding="utf-8"))

def font_path(bold=True, serif=False):
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf" if serif else "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "DejaVuSans-Bold.ttf",
    ]
    for c in candidates:
        if Path(c).exists():
            return c
    return candidates[-1]
