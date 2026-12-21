"""
Drill Report Narrator -- after a drill finishes, writes a short,
plain-English summary paragraph from that run's own real computed
numbers (cards/drill_analytics.py's compute_overview + real RTO-impact
already surfaced on the Preparedness report) -- never a narrative
invented from nothing. Only ever reads numbers it is explicitly given;
never asked to guess at anything not present.

Shown once, cached on AIExerciseRun.narrative_summary (cards/models_v2.py)
the first time the Preparedness report is opened for a COMPLETED run, so
re-opening the same finished drill's report doesn't call the AI again.
"""

import json
import logging
import re

from .nvidia_client import generate

logger = logging.getLogger(__name__)

_SYSTEM_PROMPT = (
    "You write a short, plain-English summary of one completed incident-response drill, for a "
    "report screen a real admin will read. Use ONLY the real numbers given to you -- never invent "
    "a number, name, or event that isn't in the data. Write 2-4 sentences, no bullet points, no "
    "headers, plain Slack text (no markdown tables). Be direct and factual, like a short after-"
    "action note, not a sales pitch."
)

_PROMPT_TEMPLATE = """Write a short summary of this completed drill using only these real facts:

Scenario: {title} ({breadcrumb})
Preparedness score: {preparedness}/100 ({bucket_label})
People notified: {notified_count}, people who responded: {responded_count} ({participation_pct}% participation)
Actions answered on time: {actions_on_time} of {actions_total}
Backup responders activated (primary missed their window): {backups_activated}
{rto_section}
"""


def narrate_drill(overview: dict, rto_hits: list[dict]) -> str | None:
    """
    overview: cards/drill_analytics.py's compute_overview(run) dict.
    rto_hits: [{"service", "hours", "rating"}, ...] -- already-real,
    already-computed simulated RTO impacts for this run (or []).

    Returns the summary text, or None if the AI call fails -- never a
    fallback made-up summary (the report screen just omits this section
    in that case, same as any other best-effort AI text in this app).
    """
    rto_section = ""
    if rto_hits:
        lines = "; ".join(f"{h['service']}: +{h['hours']:g}h from \"{h['rating']}\"" for h in rto_hits)
        rto_section = f"Simulated RTO impact from choices made (this drill only): {lines}\n"

    prompt = _PROMPT_TEMPLATE.format(
        title=overview.get("title", "Drill"),
        breadcrumb=overview.get("breadcrumb", ""),
        preparedness=overview.get("preparedness", 0),
        bucket_label=overview.get("bucket_label", ""),
        notified_count=overview.get("notified_count", 0),
        responded_count=overview.get("responded_count", 0),
        participation_pct=overview.get("participation_pct", 0),
        actions_on_time=overview.get("actions_on_time", 0),
        actions_total=overview.get("actions_total", 0),
        backups_activated=overview.get("backups_activated", 0),
        rto_section=rto_section,
    )

    text = generate(prompt, system=_SYSTEM_PROMPT, max_tokens=300, temperature=0.4)
    if text is None:
        logger.warning("NVIDIA drill-narration failed -- falling back to Gemini")
        from .gemini_client import generate as gemini_generate

        text = gemini_generate(f"{_SYSTEM_PROMPT}\n\n{prompt}")

    if text is None:
        # Same real third-option fix already applied to Agent 2
        # (scenario_generator.py), Agent 1 (threat_profile_generator.py)
        # and Agent 1.5 (threat_map_generator.py): NVIDIA and Gemini can
        # both fail at once, so a different provider with its own
        # separate quota/infra is a genuine second backup, not just
        # another retry against an already-struggling pair.
        logger.warning("Gemini drill-narration fallback also failed -- falling back to OpenAI")
        from .openai_client import generate as openai_generate

        text = openai_generate(prompt, system=_SYSTEM_PROMPT)

    return _unwrap(text)


def _unwrap(text: str | None) -> str | None:
    """Despite the prompt asking for plain prose, both providers
    sometimes wrap the summary in JSON anyway (e.g. {"summary": "..."})
    -- confirmed live, shown raw on the report screen instead of the
    prose inside it. Unwrap that case; otherwise use the text as-is."""
    text = (text or "").strip()
    if not text:
        return None

    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    try:
        data = json.loads(cleaned)
    except (ValueError, TypeError):
        return text

    if isinstance(data, dict):
        for value in data.values():
            if isinstance(value, str) and value.strip():
                return value.strip()
        return text

    return text
