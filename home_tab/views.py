import json
import logging

import mongoengine
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from cards.intro_card_v2 import send_intro_dm
from cards.slack_client import SlackApiError, publish_home_card
from commands.slack_signature import SlackSignatureError, verify_slack_signature
from workspaces.models import Workspace, get_bot_token

from .models import ProcessedSlackEvent

logger = logging.getLogger(__name__)


@csrf_exempt
@require_POST
def slack_events(request):
    """
    Request URL for Slack's Events API, set in the Slack app under Event
    Subscriptions. Slack only allows one Request URL per app, so every
    subscribed event type (app_home_opened, message.im, ...) is routed
    from here rather than one endpoint per feature.
    """
    try:
        verify_slack_signature(request)
    except SlackSignatureError:
        return JsonResponse({"error": "invalid_signature"}, status=401)

    try:
        payload = json.loads(request.body or b"{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "invalid_json"}, status=400)

    # Slack's one-time handshake when you first save the Request URL.
    if payload.get("type") == "url_verification":
        return JsonResponse({"challenge": payload.get("challenge", "")})

    if payload.get("type") == "event_callback":
        event_id = payload.get("event_id", "")
        if event_id and not _claim_event(event_id):
            # Already handled this one -- Slack retried because our first
            # response was too slow, not because anything is actually new.
            return JsonResponse({"ok": True})

        event = payload.get("event", {})
        # Which client workspace this event belongs to -- top-level on the
        # envelope, not inside "event". Everything downstream must use
        # THIS workspace's bot token, never a different client's.
        team_id = payload.get("team_id", "")
        bot_token = get_bot_token(team_id)

        if event.get("type") == "app_home_opened" and event.get("tab") == "home":
            _handle_app_home_opened(event, team_id, bot_token)

        elif event.get("type") == "team_join":
            _handle_team_join(event, team_id, bot_token)

    # Slack only cares that we returned 200 quickly; the real work above
    # is fire-and-forget from its point of view.
    return JsonResponse({"ok": True})


def _claim_event(event_id: str) -> bool:
    """
    Atomically records that we're handling this event_id. Returns True the
    first time (go ahead and process it), False on any later attempt
    (already claimed -- a Slack retry, skip it).
    """
    try:
        ProcessedSlackEvent(event_id=event_id).save(force_insert=True)
        return True
    except mongoengine.errors.NotUniqueError:
        return False


def _handle_team_join(event, team_id, bot_token):
    """
    Fires the moment someone accepts the workspace invite link -- before
    any admin has assigned them a role. Sends the general orientation
    card (intro_card_v2); the real role card comes later, separately,
    once an admin actually staffs them in Configure Teams.
    """
    user = event.get("user", {})
    slack_user_id = user.get("id", "")
    # Slack sometimes sends team_join for bots/deactivated placeholders --
    # skip those, there's nobody real to welcome.
    if not slack_user_id or user.get("is_bot") or user.get("deleted"):
        return

    recipient_name = user.get("real_name") or user.get("name") or "there"
    workspace = Workspace.objects(team_id=team_id).first()
    org_name = workspace.team_name if workspace else ""
    send_intro_dm(slack_user_id, recipient_name, org_name, bot_token)

    # TMP Agent's own intro -- the installer already got this
    # automatically during that app's OAuth install; everyone else who
    # simply joins the workspace afterwards gets it right here instead,
    # same moment as the main app's intro above (no-op if the chatbot
    # app isn't installed for this team yet).
    try:
        from chatbot.views import send_intro_dm as send_chatbot_intro_dm

        send_chatbot_intro_dm(team_id, slack_user_id)
    except Exception:
        logger.exception("Failed to send chatbot intro DM to %s", slack_user_id)


def _handle_app_home_opened(event, team_id, bot_token):
    """
    Was "25-app-home.json" -- a fixed mockup (31 plans, 74/100
    preparedness, Alex Morgan, etc.) with no real numbers behind any of
    it. Then briefly the real Welcome card. Both removed (sir's call) --
    every real setup screen (Welcome, Admins, Threat Profile, ...) is
    still reached through the wizard's own message in its channel, not
    the Home tab.

    This is now the real drill dashboard (sir's call) -- how many drills
    have run, which one's currently live/scheduled (if any), and a
    history list of past ones, each opening its real report. The wizard
    nav (cards/nav_v2.py) is a setup flow, not a place for this to live
    permanently.
    """
    from cards.models_v2 import RUN_STATUS_COMPLETED, RUN_STATUS_RUNNING, RUN_STATUS_SCHEDULED, AIExerciseRun

    slack_user_id = event.get("user", "")

    runs = list(AIExerciseRun.objects(team_id=team_id).order_by("-id"))
    total_count = len(runs)
    completed_count = sum(1 for r in runs if r.status == RUN_STATUS_COMPLETED)
    current = next((r for r in runs if r.status in (RUN_STATUS_RUNNING, RUN_STATUS_SCHEDULED)), None)

    blocks = [
        {"type": "header", "text": {"type": "plain_text", "text": "Your drills", "emoji": True}},
        {
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": f"*{total_count}* drill{'s' if total_count != 1 else ''} run so far · *{completed_count}* completed",
            },
        },
        {"type": "divider"},
    ]

    if current:
        status_label = "LIVE NOW" if current.status == RUN_STATUS_RUNNING else "SCHEDULED"
        scenario = current.scenario
        blocks.append(
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f":rotating_light: *{status_label}* -- {scenario.threat_label} › {scenario.incident_name}",
                },
                "accessory": {
                    "type": "button",
                    "text": {"type": "plain_text", "text": "View", "emoji": True},
                    "action_id": "v2_home_drill_detail",
                    "value": str(current.id),
                },
            }
        )
        blocks.append({"type": "divider"})

    past_runs = [r for r in runs if r.id != (current.id if current else None)][:10]
    if past_runs:
        blocks.append({"type": "section", "text": {"type": "mrkdwn", "text": "*History*"}})
        for run in past_runs:
            scenario = run.scenario
            when = run.ended_at or run.scheduled_at
            when_text = when.strftime("%d %b %Y") if when else "—"
            blocks.append(
                {
                    "type": "section",
                    "text": {
                        "type": "mrkdwn",
                        "text": f"{scenario.threat_label} › {scenario.incident_name}\n_{when_text} · {run.status}_",
                    },
                    "accessory": {
                        "type": "button",
                        "text": {"type": "plain_text", "text": "View report", "emoji": True},
                        "action_id": "v2_home_drill_detail",
                        "value": str(run.id),
                    },
                }
            )
    elif not current:
        blocks.append({"type": "context", "elements": [{"type": "mrkdwn", "text": "_No drills run yet._"}]})

    card = {"type": "home", "blocks": blocks}

    try:
        publish_home_card(slack_user_id, card, bot_token)
    except SlackApiError:
        logger.exception("Failed to publish Slack Home tab for user %s", slack_user_id)
