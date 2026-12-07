"""
Loads the already-built regulator dataset (data/regulators.json, copied
unchanged from website-backend/src/regulators.json -- the Node version
of this same backend already ran tools/build-regulators.js against
regulators/countries.js, so this is just that finished output, not
re-derived here). 212 countries + 41 territory aliases; see that repo's
README for how to regenerate it when a law changes.
"""

import json
from pathlib import Path

_DATA_PATH = Path(__file__).resolve().parent / "data" / "regulators.json"
_REGS: dict | None = None


def _load() -> dict:
    global _REGS
    if _REGS is None:
        _REGS = json.loads(_DATA_PATH.read_text(encoding="utf-8"))
    return _REGS


def regulators_for(code: str) -> dict:
    """Resolves a territory alias to its parent, an unknown code to
    Global -- same fallback order as the Node version."""
    regs = _load()
    code = (code or "").upper()
    via = regs["alias"].get(code)
    if code in regs["countries"]:
        key = code
    elif via and via in regs["countries"]:
        key = via
    else:
        key = regs["global"]
    return {"key": key, "via": via if (via and key == via) else None, "entry": regs["countries"].get(key)}


def country_name(code: str) -> str:
    """Best-effort country name for a code -- used to render feed item
    titles (e.g. "Healthcare · India"), not just the regulator popup.
    Falls back to the bare code for anything not in the dataset (rare:
    this dataset already covers 212 countries + 41 territories)."""
    if not code:
        return ""
    regs = _load()
    entry = regs["countries"].get(code.upper())
    if entry and not entry.get("region"):
        return entry["n"]
    return code.upper()


def full_dataset() -> dict:
    return _load()
