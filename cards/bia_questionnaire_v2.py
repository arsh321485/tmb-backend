"""
Guided BIA Q&A -- replaces the GRC Department course and the AI-draft
generator as the only "no BCP" path (sir's call: the course takes
~4 weeks and the 6-step AI pipeline isn't reliable; a real person
answering real questions, right here in Slack, is faster and
trustworthy). Faithfully ported from the standalone bia-capture
reference project's engine.js/questionnaire.js/slack.js -- same step
sequence (Context -> Activities -> per-activity Impact -> Recovery ->
Resources -> Review&attest -> Approval), same scales, categories,
MTPD/tier derivation and early policy checks.

Collapsed the reference's two-stage Champion-approve-then-Coordinator
-countersign sign-off into one single Approve step (sir's call: this
app models one respondent per workspace, so the "two different people"
premise behind a review stage plus a separate attestation stage rarely
holds here -- when they're the same admin the old code already skipped
straight to countersign anyway, so the second stage was dead weight).

Adapted (not simplified) because of real platform/app constraints:
- No admin "dispatch" step with department/recipient/due-date picking:
  this app has one respondent per workspace, not the reference's
  multi-department tenant model, so the existing "Not yet, help me
  build one" entry point (v2_bia_have_doc_no) starts the questionnaire
  directly instead of a Coordinator sending it to someone else.
- Slack modal submissions in this codebase are acknowledged generically
  before processing (cards/views.py's slack_interactivity always
  responds {"ok": true} immediately, then handles the view in a
  background thread) -- so unlike the reference's web server, this app
  cannot use Slack's `response_action: errors`/`update` to show inline
  validation or auto-chain modals. Each step is its own modal reached
  from a button on the Activities/channel card instead, same pattern
  the rest of this codebase already uses for multi-step flows.
- No tenant-level `policyCaps`/industry packs/tenant-calibrated impact
  criteria (single-tenant-per-workspace app) -- the "early policy
  checks" findings that depend on those are left out; the two that
  don't (single point of knowledge, no workaround for Tier 1-2) are
  kept.

Writes plan.resilience_map (same shape plans/resilience_map.py
produces) with generation_source="bia_questionnaire", so Threat
Profile review/Approve keep working unmodified downstream.
"""

import datetime
import json
import logging

import requests

logger = logging.getLogger(__name__)

SLACK_API_BASE = "https://slack.com/api"

CALLBACK_ID_CONTEXT = "v2_bcp_context_modal"
CALLBACK_ID_IMPACT = "v2_bcp_impact_modal"
CALLBACK_ID_RECOVERY = "v2_bcp_recovery_modal"
CALLBACK_ID_RESOURCES = "v2_bcp_resources_modal"
CALLBACK_ID_REVIEW = "v2_bcp_review_modal"

MAX_ACTIVITIES = 8
ACTIVITIES_PAGE_SIZE = 4
APPROVAL_PAGE_SIZE = 3

# Times in minutes, 'never' = doesn't reach that level within 30 days -- exact scale from questionnaire.js's TIME_POINTS.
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
MBCO_PERCENTS = [10, 25, 50, 75, 100]

# 7 core impact categories, ISO 22301 8.2.2 a -- exact id/label/ask/major/severe
# wording from questionnaire.js's CORE_CATEGORIES (industry packs/tenant
# calibration not ported -- see module docstring).
CORE_CATEGORIES = [
    ("financial", "Financial", "Lost revenue, extra cost, penalties, cash flow",
     "Material loss that hits the annual budget", "Loss that threatens the organisation's financial viability"),
    ("operational", "Operational / service delivery", "Ability to deliver products or services, backlogs",
     "Key service unavailable to many users or customers", "Core products or services cannot be delivered at all"),
    ("customer", "Customers and stakeholders", "Customers, members, partners",
     "Widespread complaints, key customers affected", "Loss of major customers or harm to vulnerable people"),
    ("legal_regulatory", "Legal, regulatory and contractual", "Licence conditions, reporting deadlines, SLAs, contracts",
     "Reportable breach, SLA penalties, regulator enquiry", "Enforcement action, licence at risk, major litigation"),
    ("reputational", "Reputation", "Media, social media, investor and public confidence",
     "National media coverage, sustained negative attention", "Long-term loss of public or investor trust"),
    ("health_safety", "Health and safety", "People: staff, customers, public",
     "Serious injury or risk to health", "Loss of life or multiple serious injuries"),
    ("environmental", "Environmental", "Pollution, release, damage to environment",
     "Reportable environmental incident", "Lasting environmental damage"),
]

# Tier from MTPD minutes, ISO 22301 8.2.2 f -- same bands as questionnaire.js's DEFAULT_TIERS.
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


def _derive_impact(impact: dict) -> dict:
    """MTPD = the earliest point at which any impact category becomes
    unacceptable (SEVERE) -- engine.js's _deriveImpact. Picks the
    category(ies) that drive it, same as the reference."""
    mtpd_minutes = None
    drivers = []
    for cat_id, label, _ask, _major, _severe in CORE_CATEGORIES:
        sev = (impact.get(cat_id) or {}).get("severe")
        if sev is None:
            continue
        if mtpd_minutes is None or sev < mtpd_minutes:
            mtpd_minutes = sev
            drivers = [label]
        elif sev == mtpd_minutes:
            drivers.append(label)
    return {"mtpd_minutes": mtpd_minutes, "mtpd_driven_by": " and ".join(drivers) or None}


def _derive_activity(activity: dict) -> dict:
    """Recomputes mtpd/tier from this activity's own answers -- same
    method as engine.js's buildOutput (mtpd_confirm override wins if set)."""
    impact = activity.get("impact") or {}
    derived = _derive_impact(impact)
    recovery = activity.get("recovery") or {}
    if recovery.get("mtpd_confirm") == "override" and recovery.get("mtpd_override_minutes") is not None:
        mtpd_minutes = recovery["mtpd_override_minutes"]
    else:
        mtpd_minutes = derived["mtpd_minutes"]

    activity["mtpd_minutes"] = mtpd_minutes
    activity["mtpd_driven_by"] = derived["mtpd_driven_by"]
    activity["tier"] = _tier_for(mtpd_minutes)
    return activity


def _findings_for(activity: dict) -> list:
    """Early policy checks -- single point of knowledge and no-workaround
    for Tier 1-2, same two checks from engine.js's buildOutput that don't
    depend on a tenant policy document this app doesn't model."""
    out = []
    name = activity.get("name", "")
    resources = activity.get("resources") or {}
    recovery = activity.get("recovery") or {}
    for line in (resources.get("key_roles") or "").splitlines():
        parts = [p.strip() for p in line.split("|")]
        if len(parts) >= 2 and parts[1] == "1":
            out.append(f'{name}: only one person can perform "{parts[0]}".')
    tier = activity.get("tier")
    if tier is not None and tier <= 2 and not (recovery.get("workaround") or "").strip():
        out.append(f"{name} is Tier {tier} with no manual workaround recorded.")
    return out


def _get_or_create(team_id: str, started_by_user_id: str = ""):
    from .models_v2 import BiaQuestionnaire

    q = BiaQuestionnaire.objects(team_id=team_id).first()
    if q is None:
        q = BiaQuestionnaire(team_id=team_id, started_by_user_id=started_by_user_id)
        q.save()
    return q


def _activity_complete(a: dict) -> bool:
    return "impact" in a and "recovery" in a and "resources" in a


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
                        "Tell us about your department and what it does. We'll work out recovery times (MTPD/RTO/RPO) "
                        "from your own answers, ISO 22301 aligned. Answers save after every step; you can save and "
                        "come back any time."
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


def build_bcp_subnav_v2(active: str) -> dict:
    """Second-level nav row for the "no BCP on file" guided Q&A --
    Department/Activities/Review stay reachable from each other at any
    time (sir's call: once Department context was saved, its only
    button disappeared from the Activities screen for good, leaving no
    way back to edit it -- same problem would've hit Review too)."""
    steps = [("Department", "department"), ("Activities", "activities"), ("Review", "review"), ("Approval", "approval")]
    elements = []
    for label, step_id in steps:
        elements.append(
            {
                "type": "button",
                "text": {"type": "plain_text", "text": label, "emoji": True},
                "action_id": f"v2_bcp_subnav__{step_id}",
                **({"style": "primary"} if step_id == active else {}),
            }
        )
    return {"type": "actions", "elements": elements}


def build_department_card(q, bot_token: str = "") -> dict:
    """Inline "Department" tab -- shows what's on file as a real
    template image with an Edit button, instead of popping the modal
    straight open the instant this nav tab is clicked (sir's call:
    clicking a nav tab should land you on a screen in this same space,
    not immediately throw a popup at you)."""
    from django.conf import settings

    from .department_card_image import get_department_card_image_url, get_department_empty_card_image_url

    ctx = q.context or {}
    blocks = [build_bcp_subnav_v2("department")]

    if not ctx:
        image_url = get_department_empty_card_image_url(settings.BACKEND_URL)
        blocks.append({"type": "image", "image_url": image_url, "alt_text": "Department context -- not filled in yet"})
    else:
        dept_head = ctx.get("dept_head") or "not set"
        if ctx.get("dept_head_user_id") and bot_token:
            from .onboarding_v2 import _real_user_name

            dept_head = _real_user_name(ctx["dept_head_user_id"], bot_token)
        fields = [
            ("What does your department do?", ctx.get("dept_purpose") or ""),
            ("Department head", dept_head),
            ("Number of staff", ctx.get("headcount") or ""),
            ("Locations", ctx.get("sites") or ""),
            ("Busy periods", ctx.get("peak_periods") or ""),
        ]
        image_url = get_department_card_image_url(settings.BACKEND_URL, fields)
        blocks.append({"type": "image", "image_url": image_url, "alt_text": "Department context"})

    actions = [{"type": "button", "text": {"type": "plain_text", "text": ":pencil2: Edit", "emoji": True}, "action_id": "v2_bcp_context_open"}]
    if ctx:
        actions.append({"type": "button", "text": {"type": "plain_text", "text": "Approve and Next →", "emoji": True}, "action_id": "v2_bcp_subnav__activities", "style": "primary"})
    blocks.append({"type": "actions", "elements": actions})
    return {"blocks": blocks}


def build_activities_card(q) -> dict:
    from django.conf import settings

    from .activities_card_image import get_activities_empty_card_image_url, get_activities_title_image_url

    blocks = [build_bcp_subnav_v2("activities")]
    if not q.context:
        blocks.append({"type": "image", "image_url": get_activities_title_image_url(settings.BACKEND_URL), "alt_text": "Your Activities"})
        blocks.append({"type": "section", "text": {"type": "mrkdwn", "text": "First, tell us about your department."}})
        blocks.append({"type": "actions", "elements": [{"type": "button", "text": {"type": "plain_text", "text": "Department context", "emoji": True}, "action_id": "v2_bcp_context_open", "style": "primary"}]})
        return {"blocks": blocks}

    if q.activities:
        blocks.append({"type": "image", "image_url": get_activities_title_image_url(settings.BACKEND_URL), "alt_text": "Your Activities"})

        total_pages = max(1, (len(q.activities) + ACTIVITIES_PAGE_SIZE - 1) // ACTIVITIES_PAGE_SIZE)
        current_page = max(0, min(q.activities_page, total_pages - 1))
        start = current_page * ACTIVITIES_PAGE_SIZE
        page_items = list(enumerate(q.activities))[start : start + ACTIVITIES_PAGE_SIZE]

        for i, a in page_items:
            mark = ":white_check_mark:" if _activity_complete(a) else ":hourglass_flowing_sand:"
            text = f"{mark} *{i + 1}. {a.get('name', '')}* -- {a.get('description', '')}".rstrip(" -")
            blocks.append(
                {
                    "type": "section",
                    "text": {"type": "mrkdwn", "text": text},
                    "accessory": {
                        "type": "button",
                        "text": {"type": "plain_text", "text": "Remove", "emoji": True},
                        "action_id": "v2_bcp_activity_remove",
                        "value": str(i),
                    },
                }
            )

        if total_pages > 1:
            # No real "disabled" state on a Slack button -- hide
            # Previous on the first page and Next on the last instead
            # of showing one that would otherwise wrap back around
            # (same fix as the BIA-services pager elsewhere).
            pager_elements = []
            if current_page > 0:
                pager_elements.append({"type": "button", "text": {"type": "plain_text", "text": "← Previous", "emoji": True}, "action_id": "v2_bcp_activities_prev"})
            if current_page < total_pages - 1:
                pager_elements.append({"type": "button", "text": {"type": "plain_text", "text": "Next →", "emoji": True}, "action_id": "v2_bcp_activities_next"})
            blocks.append({"type": "actions", "elements": pager_elements})
            blocks.append({"type": "context", "elements": [{"type": "mrkdwn", "text": f"Page {current_page + 1} of {total_pages} — {ACTIVITIES_PAGE_SIZE} activities per page"}]})
    else:
        # Title + empty-state box in one combined image here (unlike the
        # activities-exist branch above) -- there's no real Slack block
        # right under it to visually anchor to, so a separate title
        # image would leave it floating apart from its own box.
        image_url = get_activities_empty_card_image_url(settings.BACKEND_URL, MAX_ACTIVITIES)
        blocks.append({"type": "image", "image_url": image_url, "alt_text": "No activities added yet"})

    elements = []
    if len(q.activities) < MAX_ACTIVITIES:
        elements.append({"type": "button", "text": {"type": "plain_text", "text": "+ Add activity", "emoji": True}, "action_id": "v2_bcp_activity_add_open"})
    not_assessed = [i for i, a in enumerate(q.activities) if not _activity_complete(a)]
    if not_assessed:
        idx = not_assessed[0]
        a = q.activities[idx]
        if "impact" not in a:
            label, action = f"Assess impact: \"{a.get('name', '')[:30]}\"", "v2_bcp_impact_open"
        elif "recovery" not in a:
            label, action = f"Recovery: \"{a.get('name', '')[:30]}\"", "v2_bcp_recovery_open"
        else:
            label, action = f"Resources: \"{a.get('name', '')[:30]}\"", "v2_bcp_resources_open"
        elements.append({"type": "button", "text": {"type": "plain_text", "text": label, "emoji": True}, "action_id": action, "value": str(idx), "style": "primary"})
    elif q.activities:
        elements.append({"type": "button", "text": {"type": "plain_text", "text": "→ Review and submit", "emoji": True}, "action_id": "v2_bcp_review_open", "style": "primary"})
    blocks.append({"type": "actions", "elements": elements})
    if not_assessed:
        # Without this, the one-step-at-a-time button (Assess impact ->
        # Recovery -> Resources, same cycle repeating per activity) reads
        # as if that's the whole flow -- easy to assume you're stuck or
        # done after just one step. Spell out there's a fixed 3-step
        # sequence per activity, and "Review and submit" only shows up
        # once every activity has been through all three (sir's catch).
        blocks.append(
            {
                "type": "context",
                "elements": [
                    {
                        "type": "mrkdwn",
                        "text": "Each activity needs Impact, Recovery, and Resources filled in. Once every activity shows :white_check_mark:, you'll get the *Review and submit* button here.",
                    }
                ],
            }
        )
    return {"blocks": blocks}


def build_review_card(q) -> dict:
    from django.conf import settings

    from .review_card_image import get_review_card_image_url

    all_lines = []
    for a in q.activities:
        _derive_activity(a)
        all_lines.append(
            f"{a.get('name', '')}  MTPD {_time_label(a.get('mtpd_minutes'))} · "
            f"RTO {_time_label(a.get('recovery', {}).get('rto_minutes'))} · "
            f"RPO {_time_label(a.get('recovery', {}).get('rpo_minutes'))}"
        )

    total_pages = max(1, (len(all_lines) + ACTIVITIES_PAGE_SIZE - 1) // ACTIVITIES_PAGE_SIZE)
    current_page = max(0, min(q.review_page, total_pages - 1))
    start = current_page * ACTIVITIES_PAGE_SIZE
    page_lines = all_lines[start : start + ACTIVITIES_PAGE_SIZE]

    subtitle = "Check the summary below. After you submit, it needs one approval to finish and send it to your Threat Profile."
    image_url = get_review_card_image_url(settings.BACKEND_URL, subtitle, page_lines)
    blocks = [
        build_bcp_subnav_v2("review"),
        {"type": "image", "image_url": image_url, "alt_text": "Review and submit"},
    ]
    findings = [f for a in q.activities for f in _findings_for(a)]
    if findings:
        # Shown here, before Finish & attest, instead of on the later
        # Approval card -- this is the point where it's still easy to
        # go fix the underlying activity (Resources/Recovery step) and
        # come back, not after you've already submitted (sir's call).
        blocks.append({"type": "section", "text": {"type": "mrkdwn", "text": "*Early policy checks*\n" + "\n".join(f":warning: {f}" for f in findings)}})
    if total_pages > 1:
        pager_elements = []
        if current_page > 0:
            pager_elements.append({"type": "button", "text": {"type": "plain_text", "text": "← Previous", "emoji": True}, "action_id": "v2_bcp_review_prev"})
        if current_page < total_pages - 1:
            pager_elements.append({"type": "button", "text": {"type": "plain_text", "text": "Next →", "emoji": True}, "action_id": "v2_bcp_review_next"})
        blocks.append({"type": "actions", "elements": pager_elements})
        blocks.append({"type": "context", "elements": [{"type": "mrkdwn", "text": f"Page {current_page + 1} of {total_pages} — {ACTIVITIES_PAGE_SIZE} activities per page"}]})
    blocks.append(
        {
            "type": "actions",
            "elements": [
                {"type": "button", "text": {"type": "plain_text", "text": "Finish & attest", "emoji": True}, "action_id": "v2_bcp_review_attest_open", "style": "primary"},
            ],
        }
    )
    return {"blocks": blocks}


def build_approval_card(q, for_dept_head: bool = False, show_subnav: bool = False) -> dict:
    """The department head's copy (for_dept_head=True) is approve-only --
    no approver-only "Request changes" button -- that option was removed
    entirely (sir's call), so Approve is the only action here now.

    show_subnav only applies when this card replaces the same
    command-center message the person was already navigating
    (Department/Activities/Review) -- a standalone DM (to a different
    approver, or always to the dept head) never had that nav to begin
    with, so it stays off there (sir's catch).

    Data-only -- no Early policy checks here (sir's call: those now
    show on the Review card instead, before Finish & attest, while
    it's still easy to go fix the underlying activity and resubmit;
    repeating them here, after submission, was too late to act on)."""
    from django.conf import settings

    from .approval_card_image import get_approval_card_image_url

    all_activities = [
        f"{a.get('name', '')}   •   MTPD {_time_label(a.get('mtpd_minutes'))}   •   RTO {_time_label(a.get('recovery', {}).get('rto_minutes'))}   •   Tier {a.get('tier')}"
        for a in q.activities
    ]

    total_pages = max(1, (len(all_activities) + APPROVAL_PAGE_SIZE - 1) // APPROVAL_PAGE_SIZE)
    current_page = max(0, min(q.approval_page, total_pages - 1))
    start = current_page * APPROVAL_PAGE_SIZE
    page_activities = all_activities[start : start + APPROVAL_PAGE_SIZE]

    image_url = get_approval_card_image_url(settings.BACKEND_URL, page_activities, for_dept_head)
    blocks = []
    if show_subnav:
        blocks.append(build_bcp_subnav_v2("approval"))
    blocks.append({"type": "section", "text": {"type": "mrkdwn", "text": f"*Submitted by*\n<@{q.started_by_user_id}>"}})
    blocks.append({"type": "image", "image_url": image_url, "alt_text": "BIA ready for approval"})
    if total_pages > 1:
        pager_elements = []
        if current_page > 0:
            pager_elements.append({"type": "button", "text": {"type": "plain_text", "text": "← Previous", "emoji": True}, "action_id": "v2_bcp_approval_prev"})
        if current_page < total_pages - 1:
            pager_elements.append({"type": "button", "text": {"type": "plain_text", "text": "Next →", "emoji": True}, "action_id": "v2_bcp_approval_next"})
        blocks.append({"type": "actions", "elements": pager_elements})
        blocks.append({"type": "context", "elements": [{"type": "mrkdwn", "text": f"Page {current_page + 1} of {total_pages} — {APPROVAL_PAGE_SIZE} activities per page"}]})
    actions = [{"type": "button", "text": {"type": "plain_text", "text": ":white_check_mark: Approve", "emoji": True}, "action_id": "v2_bcp_dept_approve" if for_dept_head else "v2_bcp_approve", "style": "primary"}]
    blocks.append({"type": "actions", "elements": actions})
    return {"blocks": blocks}


def _dept_head_needs_approval(q) -> bool:
    """A second sign-off is only meaningful when the department head is
    a different person than whoever is approving -- same person
    approving twice would just be busywork."""
    dept_head_user_id = (q.context or {}).get("dept_head_user_id", "")
    return bool(dept_head_user_id) and dept_head_user_id != q.approver_user_id


# ---------- modal plumbing ----------


def _push_update(bot_token: str, channel_id: str, message_ts: str, card: dict) -> None:
    if not (bot_token and channel_id and message_ts):
        return
    from .nav_v2 import with_nav_bar_v2
    from .slack_client import SlackApiError, _call

    try:
        _call("chat.update", bot_token, channel=channel_id, ts=message_ts, **with_nav_bar_v2(card, "bia_upload"))
    except SlackApiError:
        logger.exception("Couldn't push BIA questionnaire update to %s/%s", channel_id, message_ts)


def _open_view(trigger_id: str, bot_token: str, view: dict) -> None:
    requests.post(f"{SLACK_API_BASE}/views.open", headers={"Authorization": f"Bearer {bot_token}"}, json={"trigger_id": trigger_id, "view": view}, timeout=10)


def _text_value(values: dict, block_id: str) -> str:
    return (values.get(block_id, {}).get("value", {}).get("value") or "").strip()


def _select_value(values: dict, block_id: str) -> str:
    opt = values.get(block_id, {}).get("value", {}).get("selected_option")
    return (opt or {}).get("value", "")


def _user_select_value(values: dict, block_id: str) -> str:
    return values.get(block_id, {}).get("value", {}).get("selected_user") or ""


def _user_select_block(block_id: str, label: str, initial_user: str = "", optional: bool = False) -> dict:
    block = {
        "type": "input",
        "block_id": block_id,
        "optional": optional,
        "label": {"type": "plain_text", "text": label[:150]},
        "element": {"type": "users_select", "action_id": "value", "placeholder": {"type": "plain_text", "text": "Select a person"}},
    }
    if initial_user:
        block["element"]["initial_user"] = initial_user
    return block


def _checked(values: dict, block_id: str) -> bool:
    return bool((values.get(block_id, {}).get("value", {}).get("selected_options") or []))


def _minutes_for(point_id: str, points: list):
    return next((t[2] for t in points if t[0] == point_id), None)


def _select_block(block_id: str, label: str, options: list, initial_id, help_text: str = None, optional: bool = False) -> dict:
    opts = [{"text": {"type": "plain_text", "text": lbl[:75]}, "value": pid} for pid, lbl, _m in options]
    initial = next((o for o in opts if o["value"] == initial_id), None)
    block = {
        "type": "input",
        "block_id": block_id,
        "optional": optional,
        "label": {"type": "plain_text", "text": label[:150]},
        "element": {"type": "static_select", "action_id": "value", "options": opts},
    }
    if initial:
        block["element"]["initial_option"] = initial
    if help_text:
        block["hint"] = {"type": "plain_text", "text": help_text[:255]}
    return block


def _text_block(block_id: str, label: str, initial: str = "", multiline: bool = False, optional: bool = False, help_text: str = None) -> dict:
    block = {
        "type": "input",
        "block_id": block_id,
        "optional": optional,
        "label": {"type": "plain_text", "text": label[:150]},
        "element": {"type": "plain_text_input", "action_id": "value", "multiline": multiline},
    }
    if initial:
        block["element"]["initial_value"] = str(initial)
    if help_text:
        block["hint"] = {"type": "plain_text", "text": help_text[:255]}
    return block


# ---------- step 1: context ----------


def _signup_context_defaults(team_id: str) -> dict:
    """Pre-fills this modal from Organization Details (answered on the
    website signup form, cards/models_v2.py's OrgProfile) instead of
    leaving every field blank -- there's only one department per
    workspace right now, so the org's own signup answers double as a
    reasonable starting point for its "department". The admin can still
    edit/clear anything before saving; this only fills gaps, it never
    overrides an answer they already gave here."""
    from .models_v2 import OrgProfile

    profile = OrgProfile.objects(team_id=team_id).first() if team_id else None
    if not profile:
        return {}

    purpose_bits = [b for b in (profile.industry, profile.sub_industry) if b]
    dept_purpose = f"{profile.org_name or 'The organization'} operates in {' / '.join(purpose_bits)}." if purpose_bits else ""

    return {
        "dept_purpose": dept_purpose,
        "headcount": profile.company_size or "",
        "sites": "\n".join(profile.regions or []),
    }


def open_context_modal(trigger_id: str, q, bot_token: str, channel_id: str = "", message_ts: str = "") -> None:
    defaults = _signup_context_defaults(q.team_id)
    ctx = {**defaults, **(q.context or {})}
    view = {
        "type": "modal",
        "callback_id": CALLBACK_ID_CONTEXT,
        "private_metadata": json.dumps({"team_id": q.team_id, "channel_id": channel_id, "message_ts": message_ts}),
        "title": {"type": "plain_text", "text": "Department context"},
        "submit": {"type": "plain_text", "text": "Done"},
        "close": {"type": "plain_text", "text": "Cancel"},
        "blocks": [
            _text_block("dept_purpose", "What does your department do?", ctx.get("dept_purpose", ""), multiline=True,
                        help_text="One or two sentences on the products or services it provides."),
            _user_select_block("dept_head_user", "Department head", ctx.get("dept_head_user_id", "")),
            _text_block("headcount", "Number of staff", str(ctx.get("headcount", "") or "")),
            _text_block("sites", "Locations where the department works (one per line)", ctx.get("sites", ""), multiline=True),
            _text_block("peak_periods", "Busy periods when a disruption would hurt more", ctx.get("peak_periods", ""), multiline=True, optional=True,
                        help_text="For example month-end close, open enrolment, holiday season."),
        ],
    }
    _open_view(trigger_id, bot_token, view)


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

    previous_dept_head_user_id = (q.context or {}).get("dept_head_user_id", "")

    dept_head_user_id = _user_select_value(values, "dept_head_user")
    dept_head = ""
    if dept_head_user_id:
        from .onboarding_v2 import _real_user_name

        dept_head = _real_user_name(dept_head_user_id, bot_token)

    q.context = {
        "dept_purpose": _text_value(values, "dept_purpose")[:1000],
        "dept_head": dept_head[:150],
        "dept_head_user_id": dept_head_user_id,
        "headcount": _text_value(values, "headcount"),
        "sites": _text_value(values, "sites")[:1000],
        "peak_periods": _text_value(values, "peak_periods")[:500],
    }
    q.save()

    if dept_head_user_id and dept_head_user_id != previous_dept_head_user_id:
        _notify_dept_head(team_id, dept_head_user_id, bot_token)

    _push_update(bot_token, meta.get("channel_id", ""), meta.get("message_ts", ""), build_department_card(q, bot_token))


def _notify_dept_head(team_id: str, dept_head_user_id: str, bot_token: str) -> None:
    """Lets the picked department head know they've been set as one --
    they may not be the admin running this questionnaire (sir's call:
    silently picking someone for this role without telling them is
    confusing)."""
    from django.conf import settings

    from .dept_head_notify_card_image import get_dept_head_notify_card_image_url
    from .models_v2 import OrgProfile
    from .onboarding_v2 import _real_user_name
    from .slack_client import SlackApiError, _call

    profile = OrgProfile.objects(team_id=team_id).first()
    org_name = (profile.org_name if profile else "") or "your organization"
    recipient_name = _real_user_name(dept_head_user_id, bot_token)
    image_url = get_dept_head_notify_card_image_url(settings.BACKEND_URL, recipient_name, org_name)
    try:
        dm = _call("conversations.open", bot_token, users=dept_head_user_id)
        dm_channel_id = dm.get("channel", {}).get("id")
        if dm_channel_id:
            _call(
                "chat.postMessage",
                bot_token,
                channel=dm_channel_id,
                blocks=[{"type": "image", "image_url": image_url, "alt_text": "You're the Department head"}],
                text=f"You've been set as the Department head for {org_name}'s Business Continuity Plan (BIA).",
            )
    except SlackApiError:
        logger.exception("Couldn't DM the dept head notification to %s", dept_head_user_id)


# ---------- step 2: activities (real Name/Description fields, 1+ rows per
# modal -- sir's call: the reference's "Name | description" free-text
# convention was error-prone and didn't match the rest of this app's
# modals; a "+ Add another" button inside the modal itself lets several
# be entered in one go without closing back out to the card each time) ----------

CALLBACK_ID_ADD_ACTIVITY = "v2_bcp_add_activity_modal"
ADD_ACTIVITY_ROW_ACTION = "v2_bcp_activity_add_row"


def _add_activity_view(team_id: str, channel_id: str, message_ts: str, row_count: int, remaining_slots: int) -> dict:
    row_count = max(1, min(row_count, remaining_slots))
    blocks = []
    for i in range(row_count):
        blocks.append(_text_block(f"activity_name_{i}", f"Activity {i + 1} name", help_text="For example: Payroll." if i == 0 else None, optional=i > 0))
        blocks.append(_text_block(f"activity_description_{i}", "Description", multiline=True, optional=True,
                                   help_text="What it does and who relies on it." if i == 0 else None))
    if row_count < remaining_slots:
        blocks.append(
            {
                "type": "actions",
                "block_id": "activity_add_row",
                "elements": [
                    {"type": "button", "text": {"type": "plain_text", "text": "+ Add another", "emoji": True}, "action_id": ADD_ACTIVITY_ROW_ACTION},
                ],
            }
        )
    return {
        "type": "modal",
        "callback_id": CALLBACK_ID_ADD_ACTIVITY,
        "private_metadata": json.dumps({"team_id": team_id, "channel_id": channel_id, "message_ts": message_ts, "row_count": row_count}),
        "title": {"type": "plain_text", "text": "Add activity"},
        "submit": {"type": "plain_text", "text": "Add"},
        "close": {"type": "plain_text", "text": "Cancel"},
        "blocks": blocks,
    }


def open_add_activity_modal(trigger_id: str, q, bot_token: str, channel_id: str = "", message_ts: str = "") -> None:
    remaining = MAX_ACTIVITIES - len(q.activities)
    view = _add_activity_view(q.team_id, channel_id, message_ts, 1, remaining)
    _open_view(trigger_id, bot_token, view)


def handle_add_activity_row(payload: dict, bot_token: str) -> None:
    """"+ Add another" clicked inside the still-open modal -- updates
    the view in place (views.update, using this click's own view id/
    hash) with one more Name/Description pair, instead of closing and
    reopening a fresh modal."""
    view = payload.get("view", {})
    try:
        meta = json.loads(view.get("private_metadata") or "{}")
    except json.JSONDecodeError:
        return
    team_id = meta.get("team_id", "")
    if not team_id:
        return
    q = _get_or_create(team_id)
    remaining = MAX_ACTIVITIES - len(q.activities)
    row_count = int(meta.get("row_count", 1)) + 1
    new_view = _add_activity_view(team_id, meta.get("channel_id", ""), meta.get("message_ts", ""), row_count, remaining)

    # Carries forward whatever's already typed into the earlier rows --
    # views.update replaces the whole view, so without this the admin's
    # first row(s) would go blank the moment they add another.
    existing_values = view.get("state", {}).get("values", {})
    for i in range(row_count - 1):
        name_val = _text_value(existing_values, f"activity_name_{i}")
        desc_val = _text_value(existing_values, f"activity_description_{i}")
        for block in new_view["blocks"]:
            if block.get("block_id") == f"activity_name_{i}" and name_val:
                block["element"]["initial_value"] = name_val
            if block.get("block_id") == f"activity_description_{i}" and desc_val:
                block["element"]["initial_value"] = desc_val

    requests.post(
        f"{SLACK_API_BASE}/views.update",
        headers={"Authorization": f"Bearer {bot_token}"},
        json={"view_id": view.get("id", ""), "hash": view.get("hash", ""), "view": new_view},
        timeout=10,
    )


def handle_add_activity_submission(payload: dict, bot_token: str) -> None:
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
    row_count = int(meta.get("row_count", 1))
    added = 0
    for i in range(row_count):
        if len(q.activities) >= MAX_ACTIVITIES:
            break
        name = _text_value(values, f"activity_name_{i}")[:120]
        if not name:
            continue
        description = _text_value(values, f"activity_description_{i}")[:400]
        q.activities.append({"name": name, "description": description})
        added += 1
    if added:
        q.step = "activities"
        q.save()
    _push_update(bot_token, meta.get("channel_id", ""), meta.get("message_ts", ""), build_activities_card(q))


def remove_activity(team_id: str, index: int) -> None:
    q = _get_or_create(team_id)
    if 0 <= index < len(q.activities):
        q.activities.pop(index)
        q.save()


# ---------- step 3: impact (per activity, major + severe per category -- exact reference fields) ----------


def open_impact_modal(trigger_id: str, q, activity_index: int, bot_token: str, channel_id: str = "", message_ts: str = "") -> None:
    if activity_index < 0 or activity_index >= len(q.activities):
        return
    activity = q.activities[activity_index]
    impact = activity.get("impact") or {}

    blocks = [
        {
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": f'If "{activity.get("name", "")}" stopped completely, how quickly would each type of impact get worse? '
                        'Pick "Not within 1 month" where it never gets that bad.',
            },
        },
    ]
    for cat_id, label, ask, major_meaning, severe_meaning in CORE_CATEGORIES:
        current = impact.get(cat_id) or {}
        blocks.append({"type": "divider"})
        blocks.append(
            _select_block(
                f"impact__{cat_id}__major",
                f"{label}: when would impact become MAJOR?",
                TIME_POINTS,
                current.get("major_id"),
                help_text=f"{ask}. Major means: {major_meaning}.",
            )
        )
        blocks.append(
            _select_block(
                f"impact__{cat_id}__severe",
                f"{label}: when would impact become SEVERE (unacceptable)?",
                TIME_POINTS,
                current.get("severe_id"),
                help_text=f"Severe means: {severe_meaning}.",
            )
        )
    blocks.append(
        _text_block(
            "loss_per_day",
            "Estimated financial loss per day of outage (optional)",
            str(activity.get("loss_per_day", "") or ""),
            optional=True,
            help_text="A rough figure in your reporting currency is enough.",
        )
    )

    view = {
        "type": "modal",
        "callback_id": CALLBACK_ID_IMPACT,
        "private_metadata": json.dumps({"team_id": q.team_id, "activity_index": activity_index, "channel_id": channel_id, "message_ts": message_ts}),
        "title": {"type": "plain_text", "text": f"Impact: {activity.get('name', '')}"[:24] or "Impact"},
        "submit": {"type": "plain_text", "text": "Save and continue"},
        "close": {"type": "plain_text", "text": "Close (saved)"},
        "blocks": blocks[:100],
    }
    _open_view(trigger_id, bot_token, view)


def handle_impact_submission(payload: dict, bot_token: str) -> None:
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
    for cat_id, _label, _ask, _major, _severe in CORE_CATEGORIES:
        major_id = _select_value(values, f"impact__{cat_id}__major") or "never"
        severe_id = _select_value(values, f"impact__{cat_id}__severe") or "never"
        major_m = _minutes_for(major_id, TIME_POINTS)
        severe_m = _minutes_for(severe_id, TIME_POINTS)
        # Severe cannot come before major (engine.js's _stepRules) -- clamp
        # rather than block, since this app can't surface a Slack-native
        # inline field error from a backgrounded view_submission (see
        # module docstring).
        if severe_m is not None and major_m is not None and severe_m < major_m:
            severe_id, severe_m = major_id, major_m
        impact[cat_id] = {"major": major_m, "major_id": major_id, "severe": severe_m, "severe_id": severe_id}

    raw_loss = _text_value(values, "loss_per_day")
    loss_per_day = None
    if raw_loss:
        try:
            loss_per_day = float(raw_loss.replace(",", "").replace(" ", ""))
        except ValueError:
            loss_per_day = None

    activities = q.activities
    activities[idx] = {**activities[idx], "impact": impact, "loss_per_day": loss_per_day}
    activities[idx] = _derive_activity(activities[idx])
    q.activities = activities
    q.save()
    _push_update(bot_token, meta.get("channel_id", ""), meta.get("message_ts", ""), build_activities_card(q))


# ---------- step 4: recovery (per activity -- MTPD confirm/override, RTO, MBCO, RPO, workaround) ----------


def open_recovery_modal(trigger_id: str, q, activity_index: int, bot_token: str, channel_id: str = "", message_ts: str = "") -> None:
    if activity_index < 0 or activity_index >= len(q.activities):
        return
    activity = q.activities[activity_index]
    if "impact" not in activity:
        return
    derived = _derive_impact(activity.get("impact") or {})
    mtpd_label = _time_label(derived["mtpd_minutes"])
    recovery = activity.get("recovery") or {}
    # Tier is already known from Impact alone at this point -- require
    # the workaround right here for Tier 1-2 instead of silently
    # letting it through and only flagging it later on Review (sir's
    # call: catch it at the time it should be filled in, not after).
    tier = _tier_for(derived["mtpd_minutes"])
    workaround_required = tier is not None and tier <= 2

    intro = f'From your answers, the Maximum Tolerable Period of Disruption (MTPD) for "{activity.get("name", "")}" is {mtpd_label}'
    if derived["mtpd_driven_by"]:
        intro += f", driven by {derived['mtpd_driven_by']}."
    else:
        intro += "."
    intro += " Recovery must be planned inside that time."

    blocks = [
        {"type": "section", "text": {"type": "mrkdwn", "text": intro}},
        _select_block(
            "mtpd_confirm", "Is that MTPD right?",
            [("yes", "Yes, that is right", None), ("override", "No, use the value below", None)],
            recovery.get("mtpd_confirm", "yes"),
        ),
        _select_block("mtpd_override", "MTPD override (only if you said No)", [t for t in TIME_POINTS if t[0] != "never"],
                      recovery.get("mtpd_override_id"), optional=True),
        _text_block("mtpd_override_reason", "Reason for override", recovery.get("mtpd_override_reason", ""), multiline=True, optional=True),
        _select_block(
            "rto", "Recovery Time Objective (RTO): how quickly must it be running again, at least at minimum level?",
            RECOVERY_TIMES, recovery.get("rto_id"), help_text="Must be shorter than the MTPD, leaving time to work through the incident.",
        ),
        _select_block(
            "mbco_percent", "Minimum Business Continuity Objective (MBCO): minimum capacity needed at the RTO",
            [(str(p), f"{p}% of normal", None) for p in MBCO_PERCENTS], str(recovery.get("mbco_percent", "")) if recovery.get("mbco_percent") else None,
        ),
        _text_block(
            "mbco_description", "What does that minimum service look like?", recovery.get("mbco_description", ""), multiline=True,
            help_text='For example "urgent payments only", "one production line", "phone support for priority customers".',
        ),
        _select_block("rpo", "Recovery Point Objective (RPO): how much recent data could you afford to lose?", RPO_POINTS, recovery.get("rpo_id")),
        _text_block(
            "workaround",
            "Manual workaround available today, and how long it can be sustained" if workaround_required else "Manual workaround available today (if any), and how long it can be sustained",
            recovery.get("workaround", ""), multiline=True, optional=not workaround_required,
            help_text="Required for Tier 1-2 activities (short MTPD) -- what you'd do manually if systems were down." if workaround_required else None,
        ),
    ]

    view = {
        "type": "modal",
        "callback_id": CALLBACK_ID_RECOVERY,
        "private_metadata": json.dumps({"team_id": q.team_id, "activity_index": activity_index, "channel_id": channel_id, "message_ts": message_ts}),
        "title": {"type": "plain_text", "text": f"Recovery: {activity.get('name', '')}"[:24] or "Recovery"},
        "submit": {"type": "plain_text", "text": "Save and continue"},
        "close": {"type": "plain_text", "text": "Close (saved)"},
        "blocks": blocks[:100],
    }
    _open_view(trigger_id, bot_token, view)


def handle_recovery_submission(payload: dict, bot_token: str) -> None:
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

    mtpd_confirm = _select_value(values, "mtpd_confirm") or "yes"
    mtpd_override_id = _select_value(values, "mtpd_override")
    rto_id = _select_value(values, "rto")
    rpo_id = _select_value(values, "rpo")
    mbco_percent = _select_value(values, "mbco_percent")

    mtpd_override_minutes = _minutes_for(mtpd_override_id, TIME_POINTS) if mtpd_confirm == "override" else None
    rto_minutes = _minutes_for(rto_id, RECOVERY_TIMES)

    # RTO must be shorter than the MTPD (engine.js's _stepRules) -- clamp
    # to the shortest valid option rather than block (see module docstring).
    effective_mtpd = mtpd_override_minutes if mtpd_confirm == "override" and mtpd_override_minutes is not None else _derive_impact(q.activities[idx].get("impact") or {})["mtpd_minutes"]
    if effective_mtpd is not None and rto_minutes is not None and rto_minutes >= effective_mtpd:
        shorter = [t for t in RECOVERY_TIMES if t[2] < effective_mtpd]
        if shorter:
            rto_id, rto_minutes = shorter[-1][0], shorter[-1][2]

    recovery = {
        "mtpd_confirm": mtpd_confirm,
        "mtpd_override_id": mtpd_override_id or None,
        "mtpd_override_minutes": mtpd_override_minutes,
        "mtpd_override_reason": _text_value(values, "mtpd_override_reason")[:500],
        "rto_id": rto_id or None,
        "rto_minutes": rto_minutes,
        "mbco_percent": int(mbco_percent) if mbco_percent else None,
        "mbco_description": _text_value(values, "mbco_description")[:500],
        "rpo_id": rpo_id or None,
        "rpo_minutes": _minutes_for(rpo_id, RPO_POINTS),
        "workaround": _text_value(values, "workaround")[:800],
    }

    activities = q.activities
    activities[idx] = {**activities[idx], "recovery": recovery}
    activities[idx] = _derive_activity(activities[idx])
    q.activities = activities
    q.save()
    _push_update(bot_token, meta.get("channel_id", ""), meta.get("message_ts", ""), build_activities_card(q))


# ---------- step 5: resources (per activity) ----------


def open_resources_modal(trigger_id: str, q, activity_index: int, bot_token: str, channel_id: str = "", message_ts: str = "") -> None:
    if activity_index < 0 or activity_index >= len(q.activities):
        return
    activity = q.activities[activity_index]
    if "recovery" not in activity:
        return
    resources = activity.get("resources") or {}

    blocks = [
        {"type": "section", "text": {"type": "mrkdwn", "text": f'What does "{activity.get("name", "")}" need to run at the minimum level, and who does it depend on?'}},
        _text_block("min_staff", "Minimum number of people needed at the minimum service level", str(resources.get("min_staff", "") or "")),
        _text_block("key_roles", 'Key roles or skills (one per line, "Role | how many people can do it")', resources.get("key_roles", ""),
                    multiline=True, optional=True, help_text='Flag single points of knowledge, for example "Treasury approver | 1".'),
        _text_block("applications", 'Applications, systems and data (one per line, "System | what it is used for")', resources.get("applications", ""), multiline=True, optional=True),
        _text_block("facilities", "Facilities and equipment (one per line)", resources.get("facilities", ""), multiline=True, optional=True,
                    help_text="Buildings, labs, vehicles, specialist devices, OT."),
        _text_block("vital_records", "Vital records or information (one per line)", resources.get("vital_records", ""), multiline=True, optional=True,
                    help_text="Paper or electronic records that cannot be recreated."),
        _text_block("suppliers", 'External suppliers and partners (one per line, "Supplier | service | agreed recovery time")', resources.get("suppliers", ""), multiline=True, optional=True),
    ]

    view = {
        "type": "modal",
        "callback_id": CALLBACK_ID_RESOURCES,
        "private_metadata": json.dumps({"team_id": q.team_id, "activity_index": activity_index, "channel_id": channel_id, "message_ts": message_ts}),
        "title": {"type": "plain_text", "text": f"Resources: {activity.get('name', '')}"[:24] or "Resources"},
        "submit": {"type": "plain_text", "text": "Save"},
        "close": {"type": "plain_text", "text": "Close (saved)"},
        "blocks": blocks[:100],
    }
    _open_view(trigger_id, bot_token, view)


def handle_resources_submission(payload: dict, bot_token: str) -> None:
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

    resources = {
        "min_staff": _text_value(values, "min_staff"),
        "key_roles": _text_value(values, "key_roles")[:1000],
        "applications": _text_value(values, "applications")[:1500],
        "facilities": _text_value(values, "facilities")[:800],
        "vital_records": _text_value(values, "vital_records")[:800],
        "suppliers": _text_value(values, "suppliers")[:1500],
    }

    activities = q.activities
    activities[idx] = {**activities[idx], "resources": resources}
    activities[idx] = _derive_activity(activities[idx])
    q.activities = activities
    if all(_activity_complete(a) for a in q.activities):
        q.step = "review"
    q.save()

    # Flag a single point of knowledge the moment Resources is saved,
    # not just later at Review -- can't force a required field here
    # (unlike the workaround at Recovery) since the fix is "name a
    # second person", which isn't always something the field itself
    # can guarantee, so this surfaces immediately instead of silently
    # waiting for Review to catch it (sir's call).
    findings = _findings_for(activities[idx])
    card = build_review_card(q) if q.step == "review" else build_activities_card(q)
    if findings:
        card["blocks"].insert(0, {"type": "section", "text": {"type": "mrkdwn", "text": "*Early policy checks*\n" + "\n".join(f":warning: {f}" for f in findings)}})
    _push_update(bot_token, meta.get("channel_id", ""), meta.get("message_ts", ""), card)


# ---------- step 6: review & attest ----------


def open_review_attest_modal(trigger_id: str, q, bot_token: str, channel_id: str = "", message_ts: str = "") -> None:
    # Department head review happens AFTER this submission (she gets
    # her own Approve card once you submit), not before it -- wording
    # must say so, not claim a review that hasn't happened yet (sir's
    # catch: the old copy, ported from the reference project's
    # before-submission review model, was just flat wrong here).
    dept_head_user_id = (q.context or {}).get("dept_head_user_id", "")
    dept_head_name = (q.context or {}).get("dept_head", "") or "your department head"
    if dept_head_user_id:
        hint = f"I confirm this is accurate to the best of my knowledge. It will then be sent to {dept_head_name} for their approval."
        description = f"To the best of my knowledge -- sent to {dept_head_name} to approve next"
    else:
        hint = "I confirm this is accurate to the best of my knowledge."
        description = "To the best of my knowledge"
    view = {
        "type": "modal",
        "callback_id": CALLBACK_ID_REVIEW,
        "private_metadata": json.dumps({"team_id": q.team_id, "channel_id": channel_id, "message_ts": message_ts}),
        "title": {"type": "plain_text", "text": "Review and submit"},
        "submit": {"type": "plain_text", "text": "Submit BIA"},
        "close": {"type": "plain_text", "text": "Cancel"},
        "blocks": [
            {
                "type": "input",
                "block_id": "attest",
                "label": {"type": "plain_text", "text": "Confirmation"},
                "hint": {"type": "plain_text", "text": hint},
                "element": {
                    "type": "checkboxes",
                    "action_id": "value",
                    "options": [
                        {
                            "text": {"type": "plain_text", "text": "I confirm this BIA is accurate"},
                            "description": {"type": "plain_text", "text": description},
                            "value": "true",
                        }
                    ],
                },
            },
        ],
    }
    _open_view(trigger_id, bot_token, view)


def handle_review_submission(payload: dict, bot_token: str, user_id: str = "") -> None:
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
    if not _checked(values, "attest"):
        # Can't surface a Slack-native inline error from a backgrounded
        # view_submission (see module docstring) -- re-show the modal is
        # not possible either, so just don't advance; the review card's
        # button lets them retry.
        return
    q.attested_by_user_id = (payload.get("user") or {}).get("id") or user_id
    q.attested_at = datetime.datetime.utcnow()
    q.step = "approval"
    q.save()

    from .slack_client import SlackApiError, _call
    from workspaces.models import Workspace

    channel_id = meta.get("channel_id", "")
    message_ts = meta.get("message_ts", "")
    ws = Workspace.objects(team_id=team_id).first()
    bot_token_ws = ws.bot_token if ws else bot_token
    if bot_token_ws:
        approver = _approver_for(team_id, q.attested_by_user_id)
        q.approver_user_id = approver or q.attested_by_user_id
        q.save()

        waiting_on = []
        if approver:
            try:
                dm = _call("conversations.open", bot_token_ws, users=approver)
                dm_channel_id = dm.get("channel", {}).get("id")
                if dm_channel_id:
                    _call("chat.postMessage", bot_token_ws, channel=dm_channel_id, **build_approval_card(q))
            except SlackApiError:
                logger.exception("Couldn't DM BIA approval card to %s", approver)
            waiting_on.append(approver)

        needs_dept_head = _dept_head_needs_approval(q)
        if needs_dept_head:
            dept_head_user_id = q.context.get("dept_head_user_id", "")
            try:
                dm = _call("conversations.open", bot_token_ws, users=dept_head_user_id)
                dm_channel_id = dm.get("channel", {}).get("id")
                if dm_channel_id:
                    _call("chat.postMessage", bot_token_ws, channel=dm_channel_id, **build_approval_card(q, for_dept_head=True))
            except SlackApiError:
                logger.exception("Couldn't DM BIA approval card to dept head %s", dept_head_user_id)
            waiting_on.append(dept_head_user_id)

        if approver:
            # The approver was DM'd their own copy -- show a status card in place.
            _push_update(bot_token_ws, channel_id, message_ts, build_bia_status_card("Submitted", waiting_on=waiting_on))
        else:
            # No other admin -- the person who attested approves right here.
            _push_update(bot_token_ws, channel_id, message_ts, build_approval_status_card(q))


def build_bia_status_card(headline: str, done: bool = False, waiting_on: list | None = None, lead_blocks: list | None = None) -> dict:
    """Template-image version of the short status messages this flow
    posts in place ("Submitted", "Approved by you", "Approved and
    published") -- waiting_on user ids stay a real Slack section below
    the image (a live <@user> mention only renders in real Slack text,
    never inside a baked-in image), same reasoning as "Submitted by"
    on the Approval card itself."""
    from django.conf import settings

    from .bia_status_card_image import get_bia_status_card_image_url

    image_url = get_bia_status_card_image_url(settings.BACKEND_URL, headline, done)
    blocks = list(lead_blocks or [])
    blocks.append({"type": "image", "image_url": image_url, "alt_text": headline})
    if waiting_on:
        names = " and ".join(f"<@{u}>" for u in waiting_on)
        blocks.append({"type": "section", "text": {"type": "mrkdwn", "text": f"Waiting on {names} to approve."}})
    return {"blocks": blocks}


def build_approval_status_card(q) -> dict:
    """The in-channel Approval screen -- reachable from the BCP subnav's
    "Approval" tab, not just right after submitting (sir's catch: the
    subnav had no way to get back to this screen once you clicked off
    it). Three states: not submitted yet, awaiting approval(s) (with a
    "waiting on" note if a dept head also still needs to sign off), or
    already approved and published."""
    if q.step not in ("approval", "approved") or not q.approver_user_id:
        return {
            "blocks": [
                build_bcp_subnav_v2("approval"),
                {"type": "section", "text": {"type": "mrkdwn", "text": "Not submitted for approval yet -- use *Finish & attest* on the Review tab first."}},
            ]
        }
    if q.step == "approved":
        return build_bia_status_card("Approved and published", done=True, lead_blocks=[build_bcp_subnav_v2("approval")])
    card = build_approval_card(q, show_subnav=True)
    if _dept_head_needs_approval(q) and not q.dept_head_approved_by_user_id:
        card["blocks"].append({"type": "context", "elements": [{"type": "mrkdwn", "text": f"Also waiting on <@{q.context.get('dept_head_user_id', '')}> to approve as Department head."}]})
    return card


def _approver_for(team_id: str, exclude_user_id: str) -> str:
    """The approver is modeled as the workspace's first admin (same
    `get_first_admin` every other escalation in this app already routes
    to) -- a different admin if one exists, otherwise the person who
    attested approves their own submission (see module docstring: one
    respondent per workspace, no separate reviewer role to model)."""
    from workspaces.models import get_first_admin

    admin = get_first_admin(team_id)
    return admin if admin and admin != exclude_user_id else ""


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
    import io

    import docx

    doc = docx.Document()
    doc.add_paragraph("Business Impact Analysis -- guided questionnaire")
    for a in q.activities:
        doc.add_paragraph(f"{a.get('name', '')}: {a.get('description', '')} (Tier {a.get('tier')}, MTPD {_time_label(a.get('mtpd_minutes'))})")
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def approve_and_publish(q, approved_by_user_id: str) -> None:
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

    q.approved_by_user_id = approved_by_user_id
    q.approved_at = datetime.datetime.utcnow()
    q.step = "approved"
    q.save()
