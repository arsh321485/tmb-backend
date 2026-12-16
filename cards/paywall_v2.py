"""
Locked pricing screen shown instead of the real Command Center, for a
brand-new workspace that hasn't paid yet (sir's call, confirmed design):
after the 2 "Allow" screens, the installer lands in a dedicated
#testmyplan-pricing channel showing the same 4 plans as the public
pricing page, picks one (and a module, for Essentials/Single drill),
and is sent to Stripe Checkout in the browser. Once billing/webhooks.py
confirms payment, cards/onboarding_v2.py's real onboarding runs for the
first time and this channel's job is done.

Module/price copy is kept in sync with tmp/public/marketing/pricing.html
by hand -- there's no shared source of truth across the two repos.
"""

import logging

from .admins_v2_data import MODULE_ADMINS
from .slack_client import SlackApiError, _call, post_card_to_channel

logger = logging.getLogger(__name__)

PAYWALL_CHANNEL_NAME = "testmyplan-pricing"

_MODULE_LABELS = {m["id"]: m["m"] for m in MODULE_ADMINS}

# Program includes these 3 by default -- sir's call: let the buyer
# deselect any of them at signup if they don't want it active right
# away (no price change either way, just which modules actually unlock
# for them -- see billing/webhooks.py's "modules" metadata override).
PROGRAM_FIXED_MODULES = ("cyber", "privacy", "bc")

PLAN_CARDS = [
    {
        "key": "essentials",
        "name": "Essentials",
        "price": "$399 one payment",
        "title": "Essentials -- $399 one payment",
        "body": "Prove one plan works, in three months. Any one module. One threat, one incident, one scenario.",
        "needs_module_pick": True,
    },
    {
        "key": "program",
        "name": "Program",
        "price": "$2,499 / year",
        "title": "Program -- $2,499 / year",
        "body": "A year-round preparedness programme. Cybersecurity, Data Protection and Business Continuity included.",
        "needs_module_pick": False,
    },
    {
        "key": "ot_addon",
        "name": "OT and ICS add-on",
        "price": "$1,499 / year",
        "title": "OT and ICS add-on -- $1,499 / year",
        "body": "Adds the OT and ICS module to an existing Program subscription.",
        "needs_module_pick": False,
    },
    {
        "key": "single_drill",
        "name": "Single drill",
        "price": "$149 one payment",
        "title": "Single drill -- $149 one payment",
        "body": "Run one live drill, no subscription. Pick the module for this drill.",
        "needs_module_pick": True,
    },
]


def ensure_paywall_channel(team_id: str, bot_token: str) -> str:
    """Same cached-channel-id pattern as onboarding_v2.ensure_preview_channel."""
    from workspaces.models import Workspace

    workspace = Workspace.objects(team_id=team_id).first()
    if workspace and workspace.paywall_channel_id:
        return workspace.paywall_channel_id

    try:
        created = _call("conversations.create", bot_token, name=PAYWALL_CHANNEL_NAME, is_private=True)
        channel_id = created["channel"]["id"]
    except SlackApiError as exc:
        if str(exc) != "name_taken":
            raise
        raise SlackApiError("paywall_channel_exists_but_unknown_id")

    if workspace:
        workspace.paywall_channel_id = channel_id
        workspace.save()

    return channel_id


def _plan_blocks(team_id: str, plan: dict, selected_module: str | None, program_modules: list | None = None) -> list:
    from django.conf import settings

    from .paywall_card_image import get_plan_card_image_url
    from .signed_links import sign_checkout_params

    image_url = get_plan_card_image_url(settings.BACKEND_URL, plan["key"], plan["name"], plan["price"], plan["body"])
    blocks = [
        {"type": "image", "image_url": image_url, "alt_text": f"{plan['name']} -- {plan['price']}"},
    ]

    if plan["key"] == "program":
        active = program_modules if program_modules is not None else list(PROGRAM_FIXED_MODULES)
        options = [
            {"text": {"type": "plain_text", "text": _MODULE_LABELS[mid], "emoji": True}, "value": mid}
            for mid in PROGRAM_FIXED_MODULES
        ]
        initial = [opt for opt in options if opt["value"] in active]
        checkboxes = {
            "type": "checkboxes",
            "action_id": "v2_paywall_program_modules",
            "options": options,
        }
        if initial:
            checkboxes["initial_options"] = initial
        blocks.append(
            {
                "type": "section",
                "block_id": "paywall_program_modules",
                "text": {"type": "mrkdwn", "text": "Modules to activate now (you can leave any unchecked):"},
                "accessory": checkboxes,
            }
        )
        if not active:
            blocks.append({"type": "context", "elements": [{"type": "mrkdwn", "text": "Check at least one module above to continue to payment."}]})
            return blocks

    if plan["needs_module_pick"]:
        options = [
            {"text": {"type": "plain_text", "text": _MODULE_LABELS[mid], "emoji": True}, "value": mid}
            for mid in ("bc", "cyber", "ot_ics", "privacy")
        ]
        select = {
            "type": "static_select",
            "action_id": f"v2_paywall_module_{plan['key']}",
            "placeholder": {"type": "plain_text", "text": "Pick a module"},
            "options": options,
        }
        if selected_module:
            select["initial_option"] = {
                "text": {"type": "plain_text", "text": _MODULE_LABELS[selected_module], "emoji": True},
                "value": selected_module,
            }
        blocks.append({"type": "section", "block_id": f"paywall_module_{plan['key']}", "text": {"type": "mrkdwn", "text": "Module for this plan:"}, "accessory": select})

        if not selected_module:
            blocks.append({"type": "context", "elements": [{"type": "mrkdwn", "text": "Pick a module above to continue to payment."}]})
            return blocks

    params = {"team_id": team_id, "plan": plan["key"]}
    if selected_module:
        params["module"] = selected_module
    if plan["key"] == "program":
        params["modules"] = ",".join(active)
    signed = sign_checkout_params(params)
    url = f"{settings.BACKEND_URL}/api/billing/slack-checkout?{signed}"

    blocks.append(
        {
            "type": "actions",
            "elements": [
                {
                    "type": "button",
                    "text": {"type": "plain_text", "text": "Continue to payment", "emoji": True},
                    "url": url,
                    "style": "primary",
                    "action_id": f"v2_paywall_checkout_{plan['key']}",
                }
            ],
        }
    )
    return blocks


def build_paywall_card(team_id: str, selected_modules: dict | None = None, program_modules: list | None = None) -> dict:
    """selected_modules: {plan_key: module_id} for plans that need a pick,
    carried in the message so re-rendering after a select doesn't lose
    the other plans' state. program_modules: the currently-checked
    subset of PROGRAM_FIXED_MODULES, same reason."""
    from django.conf import settings

    from .paywall_card_image import get_paywall_header_image_url

    selected_modules = selected_modules or {}
    pricing_url = f"{settings.FRONTEND_URL.rstrip('/')}/home/pricing"
    header_image_url = get_paywall_header_image_url(settings.BACKEND_URL)
    blocks = [
        {"type": "image", "image_url": header_image_url, "alt_text": "One more step -- choose a plan to unlock TestMyPlan"},
        {"type": "context", "elements": [{"type": "mrkdwn", "text": "Nothing else in this workspace is set up until payment goes through."}]},
        {
            "type": "section",
            "text": {"type": "mrkdwn", "text": ":bar_chart: *Want the full breakdown first?*\nCompare every plan side by side before you decide."},
            "accessory": {
                "type": "button",
                "text": {"type": "plain_text", "text": "See pricing page", "emoji": True},
                "url": pricing_url,
                "action_id": "v2_paywall_view_pricing",
            },
        },
        {"type": "divider"},
    ]
    for i, plan in enumerate(PLAN_CARDS):
        blocks.extend(_plan_blocks(team_id, plan, selected_modules.get(plan["key"]), program_modules))
        if i < len(PLAN_CARDS) - 1:
            blocks.append({"type": "divider"})

    return {"blocks": blocks[:50]}


def send_paywall_card(team_id: str, bot_token: str, installer_slack_user_id: str | None = None) -> None:
    channel_id = ensure_paywall_channel(team_id, bot_token)
    if installer_slack_user_id:
        try:
            _call("conversations.invite", bot_token, channel=channel_id, users=installer_slack_user_id)
        except SlackApiError:
            pass  # already a member, or can't invite -- not fatal
    post_card_to_channel(channel_id, build_paywall_card(team_id), bot_token)


def read_selected_modules(message_blocks: list) -> dict:
    """Reconstructs {plan_key: module_id} from the message's own select
    accessories' initial_option, same read-state-back-out-of-the-message
    pattern as cards/admins_v2_data.py::read_current_state."""
    selected = {}
    for block in message_blocks or []:
        block_id = block.get("block_id", "")
        if not block_id.startswith("paywall_module_"):
            continue
        plan_key = block_id[len("paywall_module_"):]
        accessory = block.get("accessory") or {}
        initial = accessory.get("initial_option")
        if initial:
            selected[plan_key] = initial.get("value")
    return selected


def read_program_modules(message_blocks: list) -> list:
    """Reconstructs the currently-checked PROGRAM_FIXED_MODULES subset
    from the message's own checkboxes accessory, same read-state-back
    pattern as read_selected_modules above."""
    for block in message_blocks or []:
        if block.get("block_id") != "paywall_program_modules":
            continue
        accessory = block.get("accessory") or {}
        return [opt.get("value") for opt in accessory.get("initial_options", [])]
    return list(PROGRAM_FIXED_MODULES)
