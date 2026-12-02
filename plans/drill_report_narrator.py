"""
Drill Report Narrator -- after a drill finishes, writes a short,
plain-English summary paragraph from that run's own real computed
numbers (cards/drill_analytics.py's compute_overview + real RTO-impact
and compliance hits already surfaced on the Preparedness report) --
never a narrative invented from nothing. Only ever reads numbers it is
explicitly given; never asked to guess at anything not present.

Shown once, cached on AIExerciseRun.narrative_summary (cards/models_v2.py)
the first time the Preparedness report is opened for a COMPLETED run, so
re-opening the same finished drill's report doesn't call the AI again.
"""

import logging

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
{rto_section}{compliance_section}
"""


def narrate_drill(overview: dict, rto_hits: list[dict], compliance_hits: list[dict]) -> str | None:
    """
    overview: cards/drill_analytics.py's compute_overview(run) dict.
    rto_hits: [{"service", "hours", "rating"}, ...] -- already-real,
    already-computed simulated RTO impacts for this run (or []).
    compliance_hits: [{"framework", "clause", "status", "note"}, ...] --
    already-real Compliance Mapper output for this run (or []).

    Returns the summary text, or None if the AI call fails -- never a
    fallback made-up summary (the report screen just omits this section
    in that case, same as any other best-effort AI text in this app).
    """
    rto_section = ""
    if rto_hits:
        lines = "; ".join(f"{h['service']}: +{h['hours']:g}h from \"{h['rating']}\"" for h in rto_hits)
        rto_section = f"Simulated RTO impact from choices made (this drill only): {lines}\n"

    compliance_section = ""
    if compliance_hits:
        lines = "; ".join(f"{h['framework']} {h['clause']} ({h['status']})" for h in compliance_hits)
        compliance_section = f"Compliance clauses touched: {lines}\n"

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
        compliance_section=compliance_section,
    )

    text = generate(prompt, system=_SYSTEM_PROMPT, max_tokens=300, temperature=0.4)
    if text is None:
        logger.warning("NVIDIA drill-narration failed -- falling back to Gemini")
        from .gemini_client import generate as gemini_generate

        text = gemini_generate(f"{_SYSTEM_PROMPT}\n\n{prompt}")

    return (text or "").strip() or None
