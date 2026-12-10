"""
Guided BIA Q&A -- replaces the GRC Department course and the AI-draft
generator as the primary "no BCP" path (sir's call: the course takes
~4 weeks and the 6-step AI pipeline isn't reliable; a real person
answering real questions, right here in Slack, is faster and
trustworthy). Ported from the standalone bia-capture reference
project's engine.js/questionnaire.js (step flow, MTPD/tier derivation)
-- adapted to Slack Block Kit modals/messages instead of its generic
step model, and simplified to one "severe" time per impact category
instead of major+severe, to keep each modal's field count sane.

Flow: Start DM card -> Context modal -> Activities modal (up to 8,
"Name | description" lines) -> one Assess modal per activity (impact
categories, RTO/RPO, workaround, resources) -> Review card -> Champion
approval card (sent to the first admin who isn't the submitter) ->
Coordinator countersign card -> writes plan.resilience_map (same shape
plans/resilience_map.py produces) with generation_source=
"bia_questionnaire", so Threat Profile review/Approve keep working
unmodified downstream.
"""

import datetime
import json
import logging

import requests

logger = logging.getLogger(__name__)

SLACK_API_BASE = "https://slack.com/api"

CALLBACK_ID_CONTEXT = "v2_bcp_context_modal"
CALLBACK_ID_ACTIVITIES = "v2_bcp_activities_modal"
CALLBACK_ID_ASSESS = "v2_bcp_assess_modal"

MAX_ACTIVITIES = 8

# Times in minutes, 'never' = doesn't reach that level within 30 days -- same scale as the reference engine.js.
TIME_POINTS = [
    ("1h", "Within 1 hour", 60),
    ("4h", "Within 4 hours", 240),
    ("8h", "Within 8 hours (1 working day)", 480),
    ("24h", "Within 24 hours", 1440),
    ("48h", "Within 48 hours", 2880),
    ("72h", "Within 72 hours", 4320),
    ("1w", "Within 1 week", 10080),
    ("2w", "Within 2 weeks", 20160),
    ("1m", "Within 1 month", 43200),
    ("never", "Not within 1 month", None),
]
RECOVERY_TIMES = [t for t in TIME_POINTS if t[0] != "never"]
RPO_POINTS = [
    ("0", "Zero data loss (real-time)", 0),
    ("15m", "Up to 15 minutes", 15),
    ("1h", "Up to 1 hour", 60),
    ("4h", "Up to 4 hours", 240),
    ("24h", "Up to 24 hours (last daily backup)", 1440),
    ("1w", "Up to 1 week", 10080),
    ("na", "Not applicable (no data created)", None),
]

# 7 core impact categories, ISO 22301 8.2.2 a -- industry packs/tenant
# calibration from the reference project are not ported in this first
# pass (this app is single-tenant per workspace, not multi-tenant).
CORE_CATEGORIES = [
    ("financial", "Financial", "Lost revenue, extra cost, penalties, cash flow"),
    ("operational", "Operational / service delivery", "Ability to deliver products or services"),
    ("customer", "Customers and stakeholders", "Customers, members, partners"),
    ("legal_regulatory", "Legal, regulatory and contractual", "Licence conditions, SLAs, contracts"),
    ("reputational", "Reputation", "Media, social media, investor confidence"),
    ("health_safety", "Health and safety", "Staff, customers, the public"),
    ("environmental", "Environmental", "Pollution, release, damage to environment"),
]

# Tier from MTPD minutes, ISO 22301 8.2.2 f -- same bands as the reference engine.js's DEFAULT_TIERS.
DEFAULT_TIERS = [(1, 240), (2, 1440), (3, 4320), (4, 20160), (5, None)]


def _time_label(minutes) -> str:
    if minutes is None:
        return "more than 1 month"
    for _id, label, m in TIME_POINTS:
        if m == minutes:
            return label.replace("Within ", "")
    return f"{minutes} min"


def _tier_for(mtpd_minutes) -> int:
    for tier, cap in DEFAULT_TIERS:
        if cap is None or (mtpd_minutes is not None and mtpd_minutes <= cap):
            return tier
    return 5


def _derive_activity(activity: dict) -> dict:
    """Computes mtpd_minutes (earliest category reaching Severe),
    rto_minutes, rpo_minutes and tier for one activity -- same method
    as the reference engine.js's _deriveMtpd + tier lookup."""
    impact = activity.get("impact") or {}
    mtpd_minutes = None
    for cat_id, _label, _ask in CORE_CATEGORIES:
        m = impact.get(cat_id)
        if m is not None and (mtpd_minutes is None or m < mtpd_minutes):
            mtpd_minutes = m

    recovery = activity.get("recovery") or {}
    rto_minutes = recovery.get("rto_minutes")
    rpo_minutes = recovery.get("rpo_minutes")
    tier = _tier_for(mtpd_minutes)

    activity["mtpd_minutes"] = mtpd_minutes
    activity["rto_minutes"] = rto_minutes
    activity["tier"] = tier
    return activity


def _get_or_create(team_id: str, started_by_user_id: str = ""):
    from .models_v2 import BiaQuestionnaire

    q = BiaQuestionnaire.objects(team_id=team_id).first()
    if q is None:
        q = BiaQuestionnaire(team_id=team_id, started_by_user_id=started_by_user_id)
        q.save()
    return q


# ---------- DM cards (block_actions) ----------


def build_start_card() -> dict:
    return {
        "blocks": [
            {"type": "header", "text": {"type": "plain_text", "text": ":clipboard: Business Impact Analysis", "emoji": True}},
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": (
                        "A few short steps instead of a multi-week course or an AI guess: tell us about your "
                        "department, list what it does, and we'll work out recovery times from your own answers. "
                        "Takes about 10-15 minutes, and you can save and come back any time."
                    ),
                },
            },
            {
                "type": "actions",
                "elements": [
                    {"type": "button", "text": {"type": "plain_text", "text": ":rocket: Start", "emoji": True}, "action_id": "v2_bcp_start", "style": "primary"},
                ],
            },
        ]
    }


def build_activities_card(q) -> dict:
    lines = []
    for i, a in enumerate(q.activities):
        done = "impact" in a and "recovery" in a and "resources" in a
        mark = ":white_check_mark:" if done else ":hourglass_flowing_sand:"
        lines.append(f"{mark} *{i + 1}. {a.get('name', '')}* -- {a.get('description', '')}")

    blocks = [
        {"type": "header", "text": {"type": "plain_text", "text": ":clipboard: Activities", "emoji": True}},
    ]
    if lines:
        blocks.append({"type": "section", "text": {"type": "mrkdwn", "text": "\n".join(lines)}})
    else:
        blocks.append({"type": "section", "text": {"type": "mrkdwn", "text": "No activities added yet."}})

    elements = []
    if len(q.activities) < MAX_ACTIVITIES:
        elements.append({"type": "button", "text": {"type": "plain_text", "text": "+ Add / edit activities", "emoji": True}, "action_id": "v2_bcp_activities_open"})
    not_assessed = [i for i, a in enumerate(q.activities) if not ("impact" in a and "recovery" in a and "resources" in a)]
    if not_assessed:
        elements.append(
            {
                "type": "button",
                "text": {"type": "plain_text", "text": f"Assess \"{q.activities[not_assessed[0]].get('name', '')[:40]}\"", "emoji": True},
                "action_id": "v2_bcp_assess_open",
                "value": str(not_assessed[0]),
                "style": "primary",
            }
        )
    elif q.activities:
        elements.append({"type": "button", "text": {"type": "plain_text", "text": "→ Review and submit", "emoji": True}, "action_id": "v2_bcp_review_open", "style": "primary"})
    blocks.append({"type": "actions", "elements": elements})
    return {"blocks": blocks}


def build_review_card(q) -> dict:
    lines = []
    for a in q.activities:
        _derive_activity(a)
        lines.append(
            f"*{a.get('name', '')}* -- Tier {a.get('tier')}, MTPD {_time_label(a.get('mtpd_minutes'))}, "
            f"RTO {_time_label(a.get('recovery', {}).get('rto_minutes'))}"
        )
    blocks = [
        {"type": "header", "text": {"type": "plain_text", "text": ":mag: Review and submit", "emoji": True}},
        {
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": "Check the summary below. After you submit, your BCM Champion reviews it and the Coordinator countersigns.\n\n" + "\n".join(lines),
            },
        },
        {
            "type": "actions",
            "elements": [
                {"type": "button", "text": {"type": "plain_text", "text": ":white_check_mark: Submit", "emoji": True}, "action_id": "v2_bcp_submit", "style": "primary"},
            ],
        },
    ]
    return {"blocks": blocks}


def build_champion_approval_card(q) -> dict:
    lines = [f"*{a.get('name', '')}* -- Tier {a.get('tier')}" for a in q.activities]
    return {
        "blocks": [
            {"type": "header", "text": {"type": "plain_text", "text": ":mag: BIA submitted for your review", "emoji": True}},
            {"type": "section", "text": {"type": "mrkdwn", "text": "\n".join(lines) or "No activities."}},
            {
                "type": "actions",
                "elements": [
                    {"type": "button", "text": {"type": "plain_text", "text": ":white_check_mark: Approve", "emoji": True}, "action_id": "v2_bcp_champion_approve", "style": "primary"},
                    {"type": "button", "text": {"type": "plain_text", "text": "Request changes", "emoji": True}, "action_id": "v2_bcp_champion_changes"},
                ],
            },
        ]
    }


def build_countersign_card(q) -> dict:
    return {
        "blocks": [
            {"type": "header", "text": {"type": "plain_text", "text": ":pencil2: Countersign", "emoji": True}},
            {"type": "section", "text": {"type": "mrkdwn", "text": "Your BCM Champion approved this BIA. Countersign to finish and send it to your Threat Profile."}},
            {
                "type": "actions",
                "elements": [
                    {"type": "button", "text": {"type": "plain_text", "text": ":white_check_mark: Countersign", "emoji": True}, "action_id": "v2_bcp_countersign", "style": "primary"},
                ],
            },
        ]
    }


# ---------- modals ----------


def _push_update(bot_token: str, channel_id: str, message_ts: str, card: dict) -> None:
    if not (bot_token and channel_id and message_ts):
        return
    from .nav_v2 import with_nav_bar_v2
    from .slack_client import SlackApiError, _call

    try:
        _call("chat.update", bot_token, channel=channel_id, ts=message_ts, **with_nav_bar_v2(card, "bia_upload"))
    except SlackApiError:
        logger.exception("Couldn't push BIA questionnaire update to %s/%s", channel_id, message_ts)


def open_context_modal(trigger_id: str, q, bot_token: str, channel_id: str = "", message_ts: str = "") -> None:
    ctx = q.context or {}
    view = {
        "type": "modal",
        "callback_id": CALLBACK_ID_CONTEXT,
        "private_metadata": json.dumps({"team_id": q.team_id, "channel_id": channel_id, "message_ts": message_ts}),
        "title": {"type": "plain_text", "text": "Department context"},
        "submit": {"type": "plain_text", "text": "Next"},
        "close": {"type": "plain_text", "text": "Cancel"},
        "blocks": [
            {"type": "input", "block_id": "dept_purpose", "label": {"type": "plain_text", "text": "What does your department do?"}, "element": {"type": "plain_text_input", "action_id": "value", "multiline": True, "initial_value": ctx.get("dept_purpose", "")}},
            {"type": "input", "block_id": "dept_head", "label": {"type": "plain_text", "text": "Department head (name and role)"}, "element": {"type": "plain_text_input", "action_id": "value", "initial_value": ctx.get("dept_head", "")}},
            {"type": "input", "block_id": "headcount", "label": {"type": "plain_text", "text": "Number of staff"}, "element": {"type": "plain_text_input", "action_id": "value", "initial_value": str(ctx.get("headcount", "") or "")}},
            {"type": "input", "block_id": "sites", "label": {"type": "plain_text", "text": "Locations (one per line)"}, "element": {"type": "plain_text_input", "action_id": "value", "multiline": True, "initial_value": ctx.get("sites", "")}},
            {"type": "input", "block_id": "peak_periods", "optional": True, "label": {"type": "plain_text", "text": "Busy periods when a disruption would hurt more"}, "element": {"type": "plain_text_input", "action_id": "value", "multiline": True, "initial_value": ctx.get("peak_periods", "")}},
        ],
    }
    requests.post(f"{SLACK_API_BASE}/views.open", headers={"Authorization": f"Bearer {bot_token}"}, json={"trigger_id": trigger_id, "view": view}, timeout=10)


def _text_value(values: dict, block_id: str) -> str:
    return (values.get(block_id, {}).get("value", {}).get("value") or "").strip()


def handle_context_submission(payload: dict, bot_token: str) -> None:
    view = payload.get("view", {})
    try:
        meta = json.loads(view.get("private_metadata") or "{}")
    except json.JSONDecodeError:
        return
    team_id = meta.get("team_id", "")
    if not team_id:
        return
    q = _get_or_create(team_id)
    values = view.get("state", {}).get("values", {})
    q.context = {
        "dept_purpose": _text_value(values, "dept_purpose"),
        "dept_head": _text_value(values, "dept_head"),
        "headcount": _text_value(values, "headcount"),
        "sites": _text_value(values, "sites"),
        "peak_periods": _text_value(values, "peak_periods"),
    }
    q.step = "activities"
    q.save()
    _push_update(bot_token, meta.get("channel_id", ""), meta.get("message_ts", ""), build_activities_card(q))


# Common department activities, offered as a checklist so people don't have
# to guess what counts as an "activity" -- the checkbox label IS the name;
# anything not listed goes in the free-text "Other" box below.
COMMON_ACTIVITIES = [
    "Payroll processing", "Customer support / ticketing", "Order fulfillment / shipping",
    "Invoice & billing", "Email & communications", "Website / checkout",
    "Data backup & storage", "HR onboarding", "IT helpdesk",
    "Accounting / finance ops", "Procurement / vendor management", "Sales / CRM",
][:10]  # Slack's checkboxes element caps at 10 options per block


def open_activities_modal(trigger_id: str, q, bot_token: str, channel_id: str = "", message_ts: str = "") -> None:
    existing_names = {a.get("name", "") for a in q.activities}
    other_lines = "\n".join(a.get("name", "") for a in q.activities if a.get("name", "") not in COMMON_ACTIVITIES)
    checkbox_options = [{"text": {"type": "plain_text", "text": name}, "value": name} for name in COMMON_ACTIVITIES]
    initial_options = [opt for opt in checkbox_options if opt["value"] in existing_names]
    checkboxes_element = {"type": "checkboxes", "action_id": "value", "options": checkbox_options}
    if initial_options:
        checkboxes_element["initial_options"] = initial_options
    view = {
        "type": "modal",
        "callback_id": CALLBACK_ID_ACTIVITIES,
        "private_metadata": json.dumps({"team_id": q.team_id, "channel_id": channel_id, "message_ts": message_ts}),
        "title": {"type": "plain_text", "text": "Activities"},
        "submit": {"type": "plain_text", "text": "Save"},
        "close": {"type": "plain_text", "text": "Cancel"},
        "blocks": [
            {
                "type": "input",
                "block_id": "common_activities",
                "optional": True,
                "label": {"type": "plain_text", "text": f"Pick the ones your department does (up to {MAX_ACTIVITIES})"},
                "element": checkboxes_element,
            },
            {
                "type": "input",
                "block_id": "other_activities",
                "optional": True,
                "label": {"type": "plain_text", "text": "Other activities (one per line, optional)"},
                "element": {"type": "plain_text_input", "action_id": "value", "multiline": True, "initial_value": other_lines},
            },
        ],
    }
    requests.post(f"{SLACK_API_BASE}/views.open", headers={"Authorization": f"Bearer {bot_token}"}, json={"trigger_id": trigger_id, "view": view}, timeout=10)


def handle_activities_submission(payload: dict, bot_token: str) -> None:
    view = payload.get("view", {})
    try:
        meta = json.loads(view.get("private_metadata") or "{}")
    except json.JSONDecodeError:
        return
    team_id = meta.get("team_id", "")
    if not team_id:
        return
    q = _get_or_create(team_id)
    values = view.get("state", {}).get("values", {})
    selected = values.get("common_activities", {}).get("value", {}).get("selected_options") or []
    checked_names = [opt.get("value", "").strip()[:150] for opt in selected if opt.get("value", "").strip()]
    raw_other = _text_value(values, "other_activities")

    existing_by_name = {a.get("name", ""): a for a in q.activities}
    new_activities = []
    for name in checked_names:
        prior = existing_by_name.get(name, {})
        new_activities.append({**prior, "name": name, "description": ""})
        if len(new_activities) >= MAX_ACTIVITIES:
            break
    for line in raw_other.splitlines():
        if len(new_activities) >= MAX_ACTIVITIES:
            break
        line = line.strip()
        if not line:
            continue
        name, _, description = line.partition("|")
        name = name.strip()[:150]
        description = description.strip()[:500]
        if not name or name in {a["name"] for a in new_activities}:
            continue
        prior = existing_by_name.get(name, {})
        new_activities.append({**prior, "name": name, "description": description})
    q.activities = new_activities
    q.step = "assess" if new_activities else "activities"
    q.save()
    _push_update(bot_token, meta.get("channel_id", ""), meta.get("message_ts", ""), build_activities_card(q))


def open_assess_modal(trigger_id: str, q, activity_index: int, bot_token: str, channel_id: str = "", message_ts: str = "") -> None:
    if activity_index < 0 or activity_index >= len(q.activities):
        return
    activity = q.activities[activity_index]
    impact = activity.get("impact") or {}
    recovery = activity.get("recovery") or {}
    resources = activity.get("resources") or {}

    blocks = [
        {"type": "section", "text": {"type": "mrkdwn", "text": f"*{activity.get('name', '')}* -- {activity.get('description', '')}"}},
        {"type": "divider"},
        {"type": "header", "text": {"type": "plain_text", "text": "If this stopped completely...", "emoji": True}},
    ]
    for cat_id, label, ask in CORE_CATEGORIES:
        current = impact.get(cat_id)
        initial_id = next((t[0] for t in TIME_POINTS if t[2] == current), "never")
        blocks.append(
            {
                "type": "input",
                "block_id": f"impact__{cat_id}",
                "label": {"type": "plain_text", "text": f"{label}: when would it become unacceptable (SEVERE)?"[:150]},
                "element": {
                    "type": "static_select",
                    "action_id": "value",
                    "initial_option": next(({"text": {"type": "plain_text", "text": t[1]}, "value": t[0]} for t in TIME_POINTS if t[0] == initial_id), None),
                    "options": [{"text": {"type": "plain_text", "text": t[1]}, "value": t[0]} for t in TIME_POINTS],
                },
            }
        )

    rto_initial = next((t[0] for t in RECOVERY_TIMES if t[2] == recovery.get("rto_minutes")), RECOVERY_TIMES[0][0])
    rpo_initial = next((t[0] for t in RPO_POINTS if t[2] == recovery.get("rpo_minutes")), RPO_POINTS[0][0])
    blocks += [
        {"type": "divider"},
        {"type": "header", "text": {"type": "plain_text", "text": "Recovery", "emoji": True}},
        {
            "type": "input",
            "block_id": "rto",
            "label": {"type": "plain_text", "text": "Recovery Time Objective (RTO)"},
            "element": {
                "type": "static_select",
                "action_id": "value",
                "initial_option": next(({"text": {"type": "plain_text", "text": t[1]}, "value": t[0]} for t in RECOVERY_TIMES if t[0] == rto_initial), None),
                "options": [{"text": {"type": "plain_text", "text": t[1]}, "value": t[0]} for t in RECOVERY_TIMES],
            },
        },
        {
            "type": "input",
            "block_id": "rpo",
            "label": {"type": "plain_text", "text": "Recovery Point Objective (RPO)"},
            "element": {
                "type": "static_select",
                "action_id": "value",
                "initial_option": next(({"text": {"type": "plain_text", "text": t[1]}, "value": t[0]} for t in RPO_POINTS if t[0] == rpo_initial), None),
                "options": [{"text": {"type": "plain_text", "text": t[1]}, "value": t[0]} for t in RPO_POINTS],
            },
        },
        {
            "type": "input",
            "block_id": "workaround",
            "optional": True,
            "label": {"type": "plain_text", "text": "Manual workaround available today (if any)"},
            "element": {"type": "plain_text_input", "action_id": "value", "multiline": True, "initial_value": recovery.get("workaround", "")},
        },
        {"type": "divider"},
        {"type": "header", "text": {"type": "plain_text", "text": "Resources", "emoji": True}},
        {
            "type": "input",
            "block_id": "min_staff",
            "label": {"type": "plain_text", "text": "Minimum people needed at minimum service level"},
            "element": {"type": "plain_text_input", "action_id": "value", "initial_value": str(resources.get("min_staff", "") or "")},
        },
        {
            "type": "input",
            "block_id": "key_roles",
            "optional": True,
            "label": {"type": "plain_text", "text": "Key roles/skills (one per line, \"Role | how many can do it\")"},
            "element": {"type": "plain_text_input", "action_id": "value", "multiline": True, "initial_value": resources.get("key_roles", "")},
        },
        {
            "type": "input",
            "block_id": "applications",
            "optional": True,
            "label": {"type": "plain_text", "text": "Applications/systems this depends on (one per line)"},
            "element": {"type": "plain_text_input", "action_id": "value", "multiline": True, "initial_value": resources.get("applications", "")},
        },
    ]

    view = {
        "type": "modal",
        "callback_id": CALLBACK_ID_ASSESS,
        "private_metadata": json.dumps({"team_id": q.team_id, "activity_index": activity_index, "channel_id": channel_id, "message_ts": message_ts}),
        "title": {"type": "plain_text", "text": activity.get("name", "Assess")[:24] or "Assess"},
        "submit": {"type": "plain_text", "text": "Save"},
        "close": {"type": "plain_text", "text": "Cancel"},
        "blocks": blocks,
    }
    requests.post(f"{SLACK_API_BASE}/views.open", headers={"Authorization": f"Bearer {bot_token}"}, json={"trigger_id": trigger_id, "view": view}, timeout=10)


def _select_value(values: dict, block_id: str) -> str:
    opt = values.get(block_id, {}).get("value", {}).get("selected_option")
    return (opt or {}).get("value", "")


def _minutes_for(point_id: str, points: list):
    return next((t[2] for t in points if t[0] == point_id), None)


def handle_assess_submission(payload: dict, bot_token: str) -> None:
    view = payload.get("view", {})
    try:
        meta = json.loads(view.get("private_metadata") or "{}")
    except json.JSONDecodeError:
        return
    team_id = meta.get("team_id", "")
    idx = meta.get("activity_index")
    if not team_id or idx is None:
        return
    q = _get_or_create(team_id)
    if idx < 0 or idx >= len(q.activities):
        return
    values = view.get("state", {}).get("values", {})

    impact = {}
    for cat_id, _label, _ask in CORE_CATEGORIES:
        impact[cat_id] = _minutes_for(_select_value(values, f"impact__{cat_id}"), TIME_POINTS)

    recovery = {
        "rto_minutes": _minutes_for(_select_value(values, "rto"), RECOVERY_TIMES),
        "rpo_minutes": _minutes_for(_select_value(values, "rpo"), RPO_POINTS),
        "workaround": _text_value(values, "workaround"),
    }
    resources = {
        "min_staff": _text_value(values, "min_staff"),
        "key_roles": _text_value(values, "key_roles"),
        "applications": _text_value(values, "applications"),
    }

    activities = q.activities
    activities[idx] = {**activities[idx], "impact": impact, "recovery": recovery, "resources": resources}
    activities[idx] = _derive_activity(activities[idx])
    q.activities = activities

    if all("impact" in a and "recovery" in a and "resources" in a for a in q.activities):
        q.step = "review"
    q.save()
    card = build_review_card(q) if q.step == "review" else build_activities_card(q)
    _push_update(bot_token, meta.get("channel_id", ""), meta.get("message_ts", ""), card)


# ---------- completion: feed the existing Threat Profile pipeline ----------


def _resilience_map_from(q) -> dict:
    """Same shape plans/resilience_map.py produces, so downstream
    (threat_profile_review_v2.ensure_profile, etc.) keeps working
    unmodified regardless of which path produced it."""
    services = []
    for a in q.activities:
        services.append(
            {
                "name": a.get("name", ""),
                "rto": _time_label(a.get("recovery", {}).get("rto_minutes")),
                "rpo": _time_label(a.get("recovery", {}).get("rpo_minutes")),
                "tier": a.get("tier"),
                "mtpd": _time_label(a.get("mtpd_minutes")),
                "source": "BIA questionnaire (client-answered)",
            }
        )
    return {"services": services, "candidate_services_full": services}


def _build_summary_docx(q) -> bytes:
    """A real minimal .docx of the questionnaire answers -- Plan.file_data
    is required, same as the ai_draft path (plans/draft_generation.py's
    _build_docx), since there's no uploaded source file for this path either."""
    import docx

    doc = docx.Document()
    doc.add_paragraph("Business Impact Analysis -- guided questionnaire")
    for a in q.activities:
        doc.add_paragraph(f"{a.get('name', '')}: {a.get('description', '')}")
    buf = __import__("io").BytesIO()
    doc.save(buf)
    return buf.getvalue()


def countersign_and_publish(q) -> None:
    """Writes the finished BIA into a real Plan, same fields the
    AI-draft/upload paths use, so Approve / Threat Profile keep working
    unmodified downstream."""
    from plans.models import STATUS_PARSED, Plan

    rm = _resilience_map_from(q)
    Plan.objects(slack_team_id=q.team_id, is_latest=True).update(is_latest=False)
    plan = Plan(
        filename="BIA questionnaire.docx",
        file_extension="docx",
        slack_team_id=q.team_id,
        version=1,
        is_latest=True,
        status=STATUS_PARSED,
        generation_source="bia_questionnaire",
    )
    plan.file_data.put(_build_summary_docx(q), content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    plan.resilience_map = rm
    plan.resilience_map_status = "approved"
    plan.save()

    q.countersigned_at = datetime.datetime.utcnow()
    q.step = "countersigned"
    q.save()
