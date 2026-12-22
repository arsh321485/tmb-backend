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

PLAN_CARDS = [
    {
        "key": "essentials",
        "name": "Essentials",
        "price": "$399 one payment",
        "title": "Essentials -- $399 one payment",
        "body": "Prove one plan works, in three months. Any one module. One threat, one incident, one scenario.",
        "needs_module_pick": True,
        "plan_type": "ONE-TIME PAYMENT",
    },
    {
        "key": "program",
        "name": "Program",
        "price": "$2,499 / year",
        "title": "Program -- $2,499 / year",
        "body": "A year-round preparedness programme. Cybersecurity and Data Protection included.",
        "needs_module_pick": False,
        "plan_type": "YEARLY SUBSCRIPTION",
    },
    {
        "key": "ot_addon",
        "name": "OT and ICS add-on",
        "price": "$1,499 / year",
        "title": "OT and ICS add-on -- $1,499 / year",
        "body": "Adds the OT and ICS module to an existing Program subscription.",
        "needs_module_pick": False,
        "plan_type": "ADD-ON -- REQUIRES PROGRAM",
        # Rendered smaller/indented and without its own divider above it
        # (see build_paywall_card) so it visually reads as "attached to
        # Program", not a 5th standalone plan -- testing-team feedback:
        # all 4 cards looked identical/independent, which was confusing
        # since this one can't actually be bought on its own.
        "indent": True,
    },
    {
        "key": "single_drill",
        "name": "Single drill",
        "price": "$149 one payment",
        "title": "Single drill -- $149 one payment",
        "body": "Run one live drill, no subscription. Pick the module for this drill.",
        "needs_module_pick": True,
        "plan_type": "ONE-TIME PAYMENT",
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


def _plan_blocks(team_id: str, plan: dict, selected_module: str | None) -> list:
    from django.conf import settings

    from .paywall_card_image import get_plan_card_image_url
    from .signed_links import sign_checkout_params

    image_url = get_plan_card_image_url(
        settings.BACKEND_URL,
        plan["key"],
        plan["name"],
        plan["price"],
        plan["body"],
        plan.get("plan_type", ""),
        plan.get("indent", False),
    )
    blocks = []
    if plan.get("indent"):
        # Ties this card to the plan right above it instead of reading
        # as a 5th independent option (see PLAN_CARDS comment on
        # ot_addon).
        blocks.append({"type": "context", "elements": [{"type": "mrkdwn", "text": ":heavy_plus_sign: *Add to your Program plan above*"}]})
    blocks.append({"type": "image", "image_url": image_url, "alt_text": f"{plan['name']} -- {plan['price']}"})

    if plan["needs_module_pick"]:
        options = [
            {"text": {"type": "plain_text", "text": _MODULE_LABELS[mid], "emoji": True}, "value": mid}
            for mid in ("cyber", "ot_ics", "privacy")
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


def build_paywall_card(team_id: str, selected_modules: dict | None = None) -> dict:
    """selected_modules: {plan_key: module_id} for plans that need a pick,
    carried in the message so re-rendering after a select doesn't lose
    the other plans' state."""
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
        blocks.extend(_plan_blocks(team_id, plan, selected_modules.get(plan["key"])))
        is_last = i == len(PLAN_CARDS) - 1
        # No divider between Program and the OT add-on right after it --
        # a divider would cut the visual tie the "+ Add to your Program
        # plan above" note and the indent are meant to create.
        next_is_addon = not is_last and PLAN_CARDS[i + 1].get("indent")
        if not is_last and not next_is_addon:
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
