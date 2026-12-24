"""
The second, separate Slack app: a plain-English DM you can ask "how's the
drill going?", get a real status reply, and optionally drop one extra
AI-suggested inject into the live run. Kept entirely apart from the main
TestMyPlan app's cards/OTPs/reminders -- own Slack app, own bot token, own
DM thread -- so the two never mix in the same conversation.

First version only: a yes/no "want to inject something?" follow-up and an
A/B/C pick. No open-ended free text beyond that.
"""

import json
import logging
import re
import secrets
import threading
from urllib.parse import urlencode

import mongoengine
import requests
from django.conf import settings
from django.http import HttpResponseRedirect, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from cards.slack_client import SlackApiError, _call
from commands.slack_signature import SlackSignatureError, verify_slack_signature
from home_tab.models import ProcessedSlackEvent
from plans.nvidia_client import generate as _nvidia_generate
from plans.openai_client import generate as _openai_generate
from workspaces.models import Workspace, get_bot_token

from .models import ChatbotInstall, get_chatbot_bot_token, get_or_create_state

logger = logging.getLogger(__name__)


def generate(prompt: str, *, system: str = "", max_tokens: int = 4096, temperature: float = 0.6) -> str | None:
    """OpenAI primary, NVIDIA the one secondary backup (sir's call,
    same discipline as plans/scenario_generator.py and friends) --
    this chatbot had no fallback at all before, NVIDIA-only."""
    text = _openai_generate(prompt, system=system, max_tokens=max_tokens, temperature=temperature)
    if text is None:
        logger.warning("OpenAI chatbot generation failed -- falling back to NVIDIA")
        text = _nvidia_generate(prompt, system=system, max_tokens=max_tokens, temperature=temperature)
    return text

SLACK_AUTHORIZE_URL = "https://slack.com/oauth/v2/authorize"
SLACK_TOKEN_URL = "https://slack.com/api/oauth.v2.access"

_INTRO_TEXT = (
    "\U0001F44B Hello, I'm TMP Agent -- your assistant for live "
    "drill status and queries.\n\n"
    "You may ask questions such as:\n"
    "• \"What is the current status of the drill?\"\n"
    "• \"Why is this phase delayed?\"\n"
    "• \"What is expected next?\"\n\n"
    "All responses are based on real-time drill data. Please feel free "
    "to reach out with any questions."
)


def send_intro_dm(team_id: str, slack_user_id: str) -> bool:
    """
    DMs the "Hello, I'm TMP Agent" intro to one person on this
    team, if this app is installed there and that person hasn't already
    gotten it (installer gets it from chatbot_callback; everyone added
    to a team/role afterwards gets it from here instead, since only the
    installer ever goes through the OAuth screen). No-op if the chatbot
    app isn't installed for this team yet, or this person already has it.
    """
    if not (team_id and slack_user_id):
        return False
    install = ChatbotInstall.objects(team_id=team_id).first()
    if not install or slack_user_id in (install.intro_sent_to or []):
        return False
    _post_dm(slack_user_id, _INTRO_TEXT, install.bot_token)
    install.update(add_to_set__intro_sent_to=slack_user_id)
    return True

# This app only ever DMs -- no channel posting, no reading of general
# conversation (per the handover doc's "read responses to our messages
# only" principle).
_CHATBOT_SCOPES = "chat:write,im:write,im:history,im:read"


# ---------------------------------------------------------------------------
# Install (OAuth) -- chained right after the main app's install, same
# workspace, no form: the frontend/redirect flow sends the browser here
# immediately after accounts.views.slack_callback succeeds.
# ---------------------------------------------------------------------------


@require_GET
def chatbot_install(request):
    state = secrets.token_urlsafe(24)
    request.session["chatbot_oauth_state"] = state
    params = {
        "client_id": settings.SLACK_CHATBOT_CLIENT_ID,
        "scope": _CHATBOT_SCOPES,
        "redirect_uri": settings.SLACK_CHATBOT_REDIRECT_URI,
        "state": state,
    }
    return HttpResponseRedirect(f"{SLACK_AUTHORIZE_URL}?{urlencode(params)}")


@require_GET
def chatbot_callback(request):
    error = request.GET.get("error")
    if error:
        return _redirect_to_frontend(error=error)

    code = request.GET.get("code")
    state = request.GET.get("state")
    expected_state = request.session.pop("chatbot_oauth_state", None)
    if not code or not state or state != expected_state:
        return _redirect_to_frontend(error="invalid_state")

    token_resp = requests.post(
        SLACK_TOKEN_URL,
        data={
            "client_id": settings.SLACK_CHATBOT_CLIENT_ID,
            "client_secret": settings.SLACK_CHATBOT_CLIENT_SECRET,
            "code": code,
            "redirect_uri": settings.SLACK_CHATBOT_REDIRECT_URI,
        },
        timeout=10,
    ).json()

    if not token_resp.get("ok"):
        return _redirect_to_frontend(error="slack_token_exchange_failed")

    bot_token = token_resp.get("access_token")
    bot_user_id = token_resp.get("bot_user_id", "")
    team_id = token_resp.get("team", {}).get("id", "")
    authed_user_id = token_resp.get("authed_user", {}).get("id", "")

    if not bot_token or not team_id:
        return _redirect_to_frontend(error="slack_install_incomplete")

    install = ChatbotInstall.objects(team_id=team_id).first() or ChatbotInstall(team_id=team_id)
    install.bot_token = bot_token
    install.bot_user_id = bot_user_id
    install.installed_by_slack_user_id = authed_user_id
    install.save()

    if authed_user_id:
        send_intro_dm(team_id, authed_user_id)

    # This is the LAST screen of the two-app install chain (main app's
    # "Allow" -> this app's "Allow") -- land the admin straight on the
    # real Command Center channel they actually want to be in, not on
    # this chatbot app's own (empty, first-time) DM.
    workspace = Workspace.objects(team_id=team_id).first()
    channel_id = workspace.new_design_preview_channel_id if workspace else ""
    return _slack_app_redirect(team_id, channel_id)


def _slack_app_redirect(team_id: str, channel_id: str = ""):
    """
    Opens this workspace (and, if known, this exact channel) straight in
    Slack's web client -- no bounce/spinner screen in between. Deliberately
    NOT slack.com/app_redirect -- that's Slack's own "detect desktop app,
    else fall back" handoff page, and it always shows a transient
    "Redirecting to..." screen first (sir's call: that screen should
    never show, go straight in instead), at the cost of no longer
    attempting to auto-launch the desktop app even if it's installed.
    Same fix as accounts/views.py::_slack_app_redirect_url.
    """
    url = f"https://app.slack.com/client/{team_id}"
    if channel_id:
        url += f"/{channel_id}"
    return HttpResponseRedirect(url)


def _redirect_to_frontend(error: str | None = None):
    path = settings.FRONTEND_LOGIN_ERROR_PATH if error else settings.FRONTEND_LOGIN_SUCCESS_PATH
    url = f"{settings.FRONTEND_URL}{path}"
    if error:
        url += f"?error={error}"
    return HttpResponseRedirect(url)


# ---------------------------------------------------------------------------
# Events API -- this app's own Request URL (separate from the main app's
# api/events/, different signing secret).
# ---------------------------------------------------------------------------


@csrf_exempt
@require_POST
def chatbot_events(request):
    try:
        verify_slack_signature(request, secret=settings.SLACK_CHATBOT_SIGNING_SECRET)
    except SlackSignatureError:
        return JsonResponse({"error": "invalid_signature"}, status=401)

    try:
        payload = json.loads(request.body or b"{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "invalid_json"}, status=400)

    if payload.get("type") == "url_verification":
        return JsonResponse({"challenge": payload.get("challenge", "")})

    if payload.get("type") == "event_callback":
        event_id = payload.get("event_id", "")
        if event_id and not _claim_event(event_id):
            return JsonResponse({"ok": True})

        event = payload.get("event", {})
        team_id = payload.get("team_id", "")
        bot_token = get_chatbot_bot_token(team_id)

        if (
            event.get("type") == "message"
            and event.get("channel_type") == "im"
            and "bot_id" not in event
            and event.get("subtype") != "bot_message"
            and bot_token
        ):
            threading.Thread(
                target=_handle_dm, args=(event, team_id, bot_token), daemon=True
            ).start()

    return JsonResponse({"ok": True})


def _claim_event(event_id: str) -> bool:
    try:
        ProcessedSlackEvent(event_id=event_id).save(force_insert=True)
        return True
    except mongoengine.errors.NotUniqueError:
        return False


# ---------------------------------------------------------------------------
# Interactivity -- this app's own Request URL for button clicks, set in the
# Slack app dashboard under "Interactivity & Shortcuts" (separate from the
# main app's api/interactivity/slack/, different signing secret). The real
# yes/no and A/B/C buttons below POST here; typing the same words still
# works too via chatbot_events/_handle_dm, so nothing already live breaks.
# ---------------------------------------------------------------------------


@csrf_exempt
@require_POST
def chatbot_interactivity(request):
    try:
        verify_slack_signature(request, secret=settings.SLACK_CHATBOT_SIGNING_SECRET)
    except SlackSignatureError:
        return JsonResponse({"error": "invalid_signature"}, status=401)

    try:
        payload = json.loads(request.POST.get("payload", "{}"))
    except json.JSONDecodeError:
        return JsonResponse({"error": "invalid_json"}, status=400)

    if payload.get("type") == "block_actions":
        threading.Thread(target=_handle_block_action, args=(payload,), daemon=True).start()

    return JsonResponse({"ok": True})


def _handle_block_action(payload: dict) -> None:
    actions = payload.get("actions") or []
    if not actions:
        return
    action_id = actions[0].get("action_id", "")
    user_id = payload.get("user", {}).get("id", "")
    team_id = payload.get("team", {}).get("id", "")
    response_url = payload.get("response_url", "")
    bot_token = get_chatbot_bot_token(team_id)
    if not (user_id and team_id and bot_token):
        return

    from cards.models_v2 import AIExerciseRun, RUN_STATUS_RUNNING

    state = get_or_create_state(team_id, user_id)
    run = AIExerciseRun.objects(team_id=team_id, status=RUN_STATUS_RUNNING).first()

    if action_id == "cb_inject_yes" and state.pending == "awaiting_inject_confirm":
        _ack_button_click(response_url, ":white_check_mark: Yes -- let's see some options.")
        _offer_inject_options(state, run, user_id, bot_token)
        return

    if action_id == "cb_inject_no" and state.pending == "awaiting_inject_confirm":
        state.pending = ""
        state.save()
        _ack_button_click(response_url, "No problem -- ask me anytime.")
        return

    if action_id.startswith("cb_inject_pick__") and state.pending == "awaiting_inject_choice":
        label = action_id.removeprefix("cb_inject_pick__")
        if state.run_id != str(run.id if run else ""):
            _ack_button_click(response_url, ":no_entry_sign: That drill isn't running anymore.")
            return
        _ack_button_click(response_url, f":white_check_mark: Picked *{label}*.")
        _apply_chosen_inject(state, run, label, user_id, team_id, bot_token)
        return


# ---------------------------------------------------------------------------
# Conversation handling
# ---------------------------------------------------------------------------

_YES_RE = re.compile(r"^\s*y(es)?\s*[.!]?\s*$", re.IGNORECASE)
_NO_RE = re.compile(r"^\s*no?\s*[.!]?\s*$", re.IGNORECASE)
_OPTION_RE = re.compile(r"^\s*([abc])\b", re.IGNORECASE)


def _post_dm(user_id: str, text: str, bot_token: str, blocks: list | None = None) -> None:
    try:
        opened = _call("conversations.open", bot_token, users=user_id)
        channel_id = opened["channel"]["id"]
        kwargs = {"blocks": blocks} if blocks else {}
        _call("chat.postMessage", bot_token, channel=channel_id, text=text, **kwargs)
    except SlackApiError:
        logger.exception("Chatbot: failed to DM %s", user_id)


def _yesno_blocks(text: str) -> list:
    """Real Yes/No buttons for the "want to inject something?" prompt --
    typing yes/no still works too (_handle_dm's regex match), this is
    just a real click target instead of making it mandatory to type."""
    return [
        {"type": "section", "text": {"type": "mrkdwn", "text": text}},
        {
            "type": "actions",
            "elements": [
                {"type": "button", "text": {"type": "plain_text", "text": ":white_check_mark: Yes", "emoji": True}, "action_id": "cb_inject_yes", "style": "primary", "value": "yes"},
                {"type": "button", "text": {"type": "plain_text", "text": ":no_entry_sign: No", "emoji": True}, "action_id": "cb_inject_no", "value": "no"},
            ],
        },
    ]


def _pick_blocks(options: list) -> list:
    """Real A/B/C buttons for the inject-options prompt -- same
    typed-letter fallback stays live via _handle_dm's _OPTION_RE match."""
    labels = ["A", "B", "C"]
    blocks = [{"type": "section", "text": {"type": "mrkdwn", "text": ":zap: *New inject -- pick one:*"}}]
    for label, opt in zip(labels, options):
        blocks.append(
            {
                "type": "section",
                "text": {"type": "mrkdwn", "text": f"*{label})* {opt.get('title', '')}\n{opt.get('inject_message', '')}"},
            }
        )
    blocks.append(
        {
            "type": "actions",
            "elements": [
                {"type": "button", "text": {"type": "plain_text", "text": label, "emoji": True}, "action_id": f"cb_inject_pick__{label}", "value": label, "style": "primary"}
                for label in labels[: len(options)]
            ],
        }
    )
    return blocks


def _ack_button_click(response_url: str, text: str) -> None:
    """Replaces the clicked message in place with a plain confirmation --
    removes the buttons so the same prompt can't be double-clicked, same
    reasoning as every other v2 card's _replace_message."""
    if not response_url:
        return
    try:
        requests.post(response_url, json={"text": text, "replace_original": True}, timeout=10)
    except requests.RequestException:
        logger.exception("Chatbot: failed to ack button click via response_url")


def _handle_dm(event: dict, team_id: str, bot_token: str) -> None:
    from cards.models_v2 import AIExerciseRun
    from cards.models_v2 import RUN_STATUS_RUNNING

    user_id = event.get("user", "")
    text = (event.get("text") or "").strip()
    if not user_id or not text:
        return

    state = get_or_create_state(team_id, user_id)
    run = AIExerciseRun.objects(team_id=team_id, status=RUN_STATUS_RUNNING).first()

    if state.pending == "awaiting_inject_confirm":
        if _YES_RE.match(text):
            _offer_inject_options(state, run, user_id, bot_token)
            return
        if _NO_RE.match(text):
            state.pending = ""
            state.save()
            _post_dm(user_id, "No problem -- ask me anytime.", bot_token)
            return
        # Not a yes/no -- they likely asked a real follow-up question
        # instead ("why is this happening?"). Answer it instead of nagging.
        _answer_status_question(run, user_id, team_id, text, bot_token, state)
        return

    if state.pending == "awaiting_inject_choice":
        match = _OPTION_RE.match(text)
        if match and state.run_id == str(run.id if run else ""):
            _apply_chosen_inject(state, run, match.group(1).upper(), user_id, team_id, bot_token)
        else:
            # Not an A/B/C pick -- likely a real question about the options
            # offered ("how does B affect RTO?"). Answer it, including what
            # was just offered, then remind them the pick is still open.
            knowledge = _gather_knowledge(team_id, run)
            # These are the 3 ad-hoc A/B/C options just offered for them to
            # pick from right now -- distinct from current_inject's own
            # "options" (the scripted decision choices for the ORIGINAL
            # inject), which is a different thing and must not be confused
            # with these.
            knowledge["currently_mid_inject_choice"] = True
            labels = ["A", "B", "C"]
            knowledge["options_being_chosen_from_right_now"] = [
                {
                    "label": labels[idx],
                    "what_it_is": opt.get("title", ""),
                    "effect": opt.get("inject_message", ""),
                    "who_it_goes_to": opt.get("target_role", ""),
                }
                for idx, opt in enumerate((state.offered_options or [])[:3])
            ]
            reply = _generate_answer(knowledge, text)
            if not reply:
                reply = "Not sure how to answer that -- pick A, B or C when you're ready."
            _post_dm(user_id, reply, bot_token)
            _post_dm(user_id, "Still want to pick one? Reply A, B or C.", bot_token)
        return

    # Idle: treat any message as a status question.
    _answer_status_question(run, user_id, team_id, text, bot_token, state)


def _gather_knowledge(team_id: str, run) -> dict:
    """
    Every real fact this app is allowed to know about one workspace --
    not just drills. Pulled fresh on every question so it's always
    current, never a stale copy. Nothing here is invented: each field is
    either a real stored value or left out entirely.
    """
    from cards.models_v2 import AIExerciseRun, OrgProfile, OrgThreatProfile, RUN_STATUS_COMPLETED, Team, TeamMember

    knowledge: dict = {}

    org = OrgProfile.objects(team_id=team_id).first()
    if org:
        knowledge["organisation"] = {
            "name": org.org_name,
            "industry": org.industry,
            "sub_industry": org.sub_industry,
            "company_size": org.company_size,
            "regions": org.regions,
            "regulations": org.regulations,
        }

    threat_profile = OrgThreatProfile.objects(team_id=team_id, status="approved").first()
    if threat_profile:
        knowledge["approved_threats"] = [
            {"label": t.get("label"), "module": t.get("module"), "why": t.get("why")}
            for t in threat_profile.threats
        ]

    role_assignments = [
        {
            "team_name": tm.team.name if tm.team else "",
            "role": tm.role,
            "primary_slack_user_ids": tm.primary_slack_user_ids,
            "backup_slack_user_ids": tm.backup_slack_user_ids,
        }
        for tm in TeamMember.objects(team__in=Team.objects(team_id=team_id))
    ]
    if role_assignments:
        knowledge["role_assignments"] = role_assignments

    past_runs = AIExerciseRun.objects(team_id=team_id).order_by("-id")
    knowledge["total_drills_ever_run"] = past_runs.count()
    knowledge["completed_drills"] = past_runs.filter(status=RUN_STATUS_COMPLETED).count()
    knowledge["recent_drill_history"] = [
        {
            "title": getattr(r.scenario, "incident_name", "") if r.scenario else "",
            "status": r.status,
            "started_at": str(getattr(r, "started_at", "") or ""),
            "ended_at": str(getattr(r, "ended_at", "") or ""),
        }
        for r in past_runs[:10]
    ]

    if run:
        from cards.drill_analytics import compute_overview, compute_team_breakdown

        overview = compute_overview(run)
        breakdown = compute_team_breakdown(run)
        scenario = run.scenario

        current_inject = None
        upcoming = []
        for inj in sorted(scenario.injects, key=lambda i: i.get("seq", 0)):
            seq = inj.get("seq", 0)
            if run.current_seq is not None and seq <= run.current_seq:
                current_inject = inj
            elif run.current_seq is None or seq > run.current_seq:
                upcoming.append(inj)

        # Real hierarchy for "which drill is this" questions -- module,
        # threat, incident, cause, criticality (from the approved threat
        # profile, matched by label) and a one-line description, not just
        # the headline title.
        from cards.models_v2 import OrgThreatProfile

        criticality = ""
        description = ""
        threat_profile = OrgThreatProfile.objects(team_id=team_id).first()
        if threat_profile:
            matched = next((t for t in threat_profile.threats if t.get("label") == scenario.threat_label), None)
            if matched:
                criticality = matched.get("default_crit", "")
                description = matched.get("why", "")

        knowledge["drill_currently_running"] = True
        knowledge["current_drill_details"] = {
            "module": scenario.module,
            "threat": scenario.threat_label,
            "incident": scenario.incident_name,
            "cause": scenario.cause_name,
            "criticality": criticality,
            "description": description,
        }
        knowledge["current_drill_overview"] = {k: v for k, v in overview.items() if k != "phases"}
        knowledge["current_drill_team_breakdown"] = breakdown.get("rows", [])
        knowledge["current_inject"] = current_inject
        knowledge["upcoming_injects"] = [
            {"title": i.get("title"), "phase": i.get("phase")} for i in upcoming[:3]
        ]

        from cards.models_v2 import AIDecisionResponse

        rto_hits = [
            {
                "chosen_option": r.chosen_option,
                "rating": r.rating,
                "rto_impact_hours": r.rto_impact_hours,
                "affected_service": r.affected_service,
            }
            for r in AIDecisionResponse.objects(run=run, rto_impact_hours__ne=None)
        ]
        if rto_hits:
            knowledge["simulated_rto_impacts_this_drill"] = rto_hits
            knowledge["rto_impact_note"] = (
                "These are simulated impacts for THIS drill's report only -- "
                "the organisation's real, approved resilience map/RTO values "
                "have not actually been changed."
            )
    else:
        knowledge["drill_currently_running"] = False

    return knowledge


def _generate_answer(knowledge: dict, question: str) -> str | None:
    prompt = (
        f"A person in the organisation asked: \"{question}\"\n\n"
        f"Everything real that is known about this workspace (JSON) -- this "
        f"is the complete set of facts you have, don't assume anything beyond it:\n"
        f"{json.dumps(knowledge, default=str)}\n\n"
        f"Note: people are identified by Slack user id (e.g. U0123ABC). When "
        f"naming a person, write ONLY <@U0123ABC> in place of their name, "
        f"exactly like you would write a normal person's name in a sentence "
        f"(e.g. \"The scribe is <@U0123ABC>.\") -- Slack displays their real "
        f"name there automatically. Do not use the words \"ID\", \"user ID\" "
        f"or \"details\" anywhere in your reply, and do not add any remark "
        f"about what you do or don't know about the person -- just state who "
        f"they are, as plainly as stating a fact."
    )
    system = (
        "You are TMP Agent, a plain-English assistant for TestMyPlan, "
        "an incident-response drill and business-continuity planning tool. "
        "Answer whatever the person actually asked -- about a live or past "
        "drill, their organisation's profile, threat profile, resilience map, "
        "roles/teams, plan gaps, or just a greeting -- using ONLY the facts "
        "given above. When asked which drill is running (or similar), use "
        "current_drill_details to give the real hierarchy -- module, threat, "
        "incident, cause, criticality -- plus its one-line description, laid "
        "out as separate lines (not one run-on sentence), e.g.:\n"
        "*Module:* Privacy\n*Threat:* ...\n*Incident:* ...\n*Cause:* ...\n"
        "*Criticality:* ...\n*Summary:* <the one-line description>\n"
        "Leave out any line whose value is empty rather than saying \"not "
        "available\". If currently_mid_inject_choice is true, the person is "
        "being asked to pick A, B or C from options_being_chosen_from_right_now "
        "-- if they ask about \"option A/B/C\" or what an option does, explain "
        "using THAT list's what_it_is/effect/who_it_goes_to only, never from "
        "current_inject's own \"options\" field (that is an unrelated, "
        "already-scripted part of the drill, not what they're choosing "
        "between now). Never invent a number, name, status or "
        "reason that isn't in the data. If the data doesn't cover what they "
        "asked, say plainly you don't have that detail instead of guessing "
        "or defaulting to an unrelated fact. Never say vague things like "
        "\"this tool\" -- say TestMyPlan by name. Write plain Slack text only "
        "-- never LaTeX or markdown math syntax (no \\rightarrow, no $ "
        "symbols, no \\n as literal text); use a plain arrow → or the word "
        "\"to\" instead. Keep prose answers to 2-4 "
        "sentences. But whenever the answer involves multiple items -- "
        "listing A/B/C options, multiple teams, multiple drills, multiple "
        "gaps -- NEVER write them as one run-on paragraph. Use Slack "
        "formatting instead: a short one-line intro, then each item on its "
        "own line starting with \"• \" (or \"A) \", \"B) \", \"C) \" when "
        "they're the offered options), bold the key label with *asterisks*. "
        "You are explaining this to a professional, not reading out a "
        "database to them: NEVER mention field names from the data (never "
        "say \"title\", \"ad-hoc option\", \"the data shows\", \"JSON\", "
        "\"field\" etc.) -- speak naturally, the way a knowledgeable "
        "colleague would. For each item, actually explain what it means and "
        "what it affects/impacts in plain language, using its real details "
        "-- never just repeat its label back as if that were the full "
        "explanation. Never ask \"Want to inject something?\" yourself in any "
        "form -- that is asked separately as a real Yes/No button, so adding "
        "it to your own reply would just repeat the question."
    )
    return generate(prompt, system=system, max_tokens=300, temperature=0.3)


def _answer_status_question(run, user_id: str, team_id: str, question: str, bot_token: str, state) -> None:
    knowledge = _gather_knowledge(team_id, run)
    reply = _generate_answer(knowledge, question)
    if not reply:
        if run:
            overview = knowledge.get("current_drill_overview", {})
            reply = (
                f":bar_chart: *{overview.get('title', 'Drill')}*\n"
                f"*{overview.get('responded_count', 0)}/{overview.get('notified_count', 0)}* people have responded so far."
            )
        else:
            reply = ":no_entry_sign: No drill is running right now for this team."

    _post_dm(user_id, reply, bot_token)

    # A real Yes/No click, sent as its own follow-up message -- not baked
    # into the AI's freeform reply, which can't carry a real button and
    # would otherwise have to literally spell the answer phrase out
    # (brittle: typo/rewording would silently drop the prompt entirely).
    # Skipped mid-A/B/C-choice (handled in _handle_dm's block_actions
    # case, not this path) since they're already being asked something.
    if run and state.pending != "awaiting_inject_choice":
        state.pending = "awaiting_inject_confirm"
        state.run_id = str(run.id)
        state.save()
        _post_dm(user_id, "Want to inject something?", bot_token, blocks=_yesno_blocks("Want to inject something?"))


def _offer_inject_options(state, run, user_id: str, bot_token: str) -> None:
    if not run:
        state.pending = ""
        state.save()
        _post_dm(user_id, ":no_entry_sign: That drill isn't running anymore.", bot_token)
        return

    scenario = run.scenario
    current_phase = ""
    for inj in sorted(scenario.injects, key=lambda i: i.get("seq", 0)):
        if run.current_seq is None or inj.get("seq", 0) >= (run.current_seq or 0):
            current_phase = inj.get("phase", "")
            break

    from cards.models_v2 import Team, TeamMember

    assigned_roles = sorted({
        tm.role for tm in TeamMember.objects(team__in=Team.objects(team_id=run.team_id))
        if tm.primary_slack_user_ids or tm.backup_slack_user_ids
    })
    if not assigned_roles:
        state.pending = ""
        state.save()
        _post_dm(user_id, ":no_entry_sign: No roles are assigned yet in this workspace, so I can't address an inject to anyone.", bot_token)
        return

    prompt = (
        f"The live drill \"{scenario.incident_name}\" is currently in the "
        f"\"{current_phase}\" phase. Suggest 3 short, realistic mid-drill "
        f"injects (curveball developments) that would test this team's response "
        f"right now. Return ONLY a JSON array of 3 objects, each with: "
        f"\"title\" (<= 8 words), \"inject_message\" (1-2 sentences), "
        f"\"target_role\" (must be EXACTLY one of these real assigned roles, "
        f"copied verbatim, never a role outside this list: "
        f"{json.dumps(assigned_roles)}). No other text."
    )
    system = "You design realistic, safe-to-rehearse incident-response drill injects. Output strict JSON only."
    raw = generate(prompt, system=system, max_tokens=500, temperature=0.5)

    options = _parse_option_json(raw)
    # Defensive: drop any option whose role the AI didn't actually copy
    # from the real list, since a real person has to be reachable.
    options = [o for o in options if o.get("target_role") in assigned_roles]
    if not options:
        state.pending = ""
        state.save()
        _post_dm(user_id, ":warning: Couldn't come up with inject options right now -- try again shortly.", bot_token)
        return

    state.pending = "awaiting_inject_choice"
    state.offered_options = options[:3]
    state.save()
    _post_dm(user_id, "New inject -- pick one:", bot_token, blocks=_pick_blocks(options[:3]))


def _parse_option_json(raw: str | None) -> list:
    if not raw:
        return []
    try:
        start, end = raw.index("["), raw.rindex("]") + 1
        data = json.loads(raw[start:end])
        return [d for d in data if isinstance(d, dict) and d.get("title")]
    except (ValueError, json.JSONDecodeError):
        return []


def _generate_decision_options(team_id: str, incident_name: str, inject_title: str, inject_message: str) -> tuple[str, list]:
    """
    Real scored A/B/C decision options for the recipient to choose between,
    shaped like a normal scripted inject's options (same fields
    plans/scenario_generator.py produces), plus a simulated-only RTO impact
    estimate per option -- so a bad choice shows a real "this may add N
    hours to recovery" read, without ever writing to the real resilience
    map data (which stays exactly as approved).
    """
    services_note = "No specific affected service is tracked -- set affected_service to \"\" for every option."

    prompt = (
        f"Live drill \"{incident_name}\". A new development just occurred: "
        f"\"{inject_title}\" -- {inject_message}\n\n"
        f"Write ONE decision question for the person facing this, and exactly "
        f"3 response options, best to worst. For each, estimate "
        f"rto_impact_hours: a SIMULATED (not real) extra number of hours "
        f"this choice alone would add to recovery time if it were real -- "
        f"0 for the best choice, higher for worse choices. {services_note}\n\n"
        f"Return ONLY strict JSON: "
        f"{{\"decision_question\": \"...\", \"options\": ["
        f"{{\"option\": \"A\", \"option_text\": \"...\", \"score\": 10, \"rating\": \"Best\", \"triggers_inject\": \"-\", \"rto_impact_hours\": 0, \"affected_service\": \"...\"}}, "
        f"{{\"option\": \"B\", \"option_text\": \"...\", \"score\": 5, \"rating\": \"Partial\", \"triggers_inject\": \"-\", \"rto_impact_hours\": 2, \"affected_service\": \"...\"}}, "
        f"{{\"option\": \"C\", \"option_text\": \"...\", \"score\": 0, \"rating\": \"Poor\", \"triggers_inject\": \"-\", \"rto_impact_hours\": 6, \"affected_service\": \"...\"}}"
        f"]}}. No other text."
    )
    system = "You design realistic, safe-to-rehearse incident-response decision points. Output strict JSON only."
    raw = generate(prompt, system=system, max_tokens=600, temperature=0.5)

    fallback_question = "How do you respond to this development?"
    fallback_options = [
        {"option": "A", "option_text": "Escalate immediately to the incident commander.", "score": 10, "rating": "Best", "triggers_inject": "-", "rto_impact_hours": 0, "affected_service": ""},
        {"option": "B", "option_text": "Note it and continue with the current plan.", "score": 5, "rating": "Partial", "triggers_inject": "-", "rto_impact_hours": 2, "affected_service": ""},
        {"option": "C", "option_text": "Take no action for now.", "score": 0, "rating": "Poor", "triggers_inject": "-", "rto_impact_hours": 6, "affected_service": ""},
    ]
    if not raw:
        return fallback_question, fallback_options

    try:
        start, end = raw.index("{"), raw.rindex("}") + 1
        data = json.loads(raw[start:end])
        options = data.get("options", [])
        valid = [
            o for o in options
            if isinstance(o, dict) and o.get("option") and (o.get("option_text") or "").strip() and o.get("score") is not None
        ]
        if (data.get("decision_question") or "").strip() and len(valid) >= 2:
            return data["decision_question"], valid[:3]
    except (ValueError, json.JSONDecodeError):
        pass
    return fallback_question, fallback_options


def _generate_consequence_inject(incident_name: str, trigger_title: str, trigger_message: str, poor_choice_text: str, assigned_roles: list) -> dict | None:
    """
    A real follow-up inject for the worst option of an ad-hoc inject --
    same consequence-chain mechanism real scripted drills already use
    (plans/scenario_generator.py's consequence_injects + triggers_inject),
    just generated on the spot instead of written in advance. Informational
    only (no options of its own), same shape as a real consequence inject.
    """
    prompt = (
        f"Live drill \"{incident_name}\". This development occurred: "
        f"\"{trigger_title}\" -- {trigger_message}\n\n"
        f"The person handling it chose the WORST response: \"{poor_choice_text}\"\n\n"
        f"Write ONE short, realistic consequence that follows from that poor "
        f"choice -- a new complication someone now has to deal with. Return "
        f"ONLY strict JSON: {{\"title\": \"<= 8 words\", \"inject_message\": "
        f"\"1-2 sentences\", \"target_role\": \"must be EXACTLY one of: "
        f"{json.dumps(assigned_roles)}\"}}. No other text."
    )
    system = "You design realistic, safe-to-rehearse incident-response consequences. Output strict JSON only."
    raw = generate(prompt, system=system, max_tokens=300, temperature=0.5)
    if not raw:
        return None
    try:
        start, end = raw.index("{"), raw.rindex("}") + 1
        data = json.loads(raw[start:end])
        if (data.get("title") or "").strip() and data.get("target_role") in assigned_roles:
            return data
    except (ValueError, json.JSONDecodeError):
        pass
    return None


def _apply_chosen_inject(state, run, label: str, user_id: str, team_id: str, bot_token: str) -> None:
    from cards.ai_drill_v2 import _resolve_recipient, _send_inject_dm

    index = {"A": 0, "B": 1, "C": 2}.get(label)
    options = state.offered_options or []
    if index is None or index >= len(options):
        _post_dm(user_id, "Pick A, B or C.", bot_token)
        return

    chosen = options[index]
    role = chosen.get("target_role", "")

    # Check a real person actually holds this role BEFORE touching the
    # live drill at all. _send_inject_dm silently skips delivery and
    # advances the drill to its next real question when no one holds the
    # role -- fine for a scripted inject, but we must never let an ad-hoc
    # one silently jump the real drill forward just because its AI-picked
    # role turned out to be unreachable.
    if not _resolve_recipient(team_id, role):
        state.pending = "awaiting_inject_confirm"
        state.run_id = str(run.id)
        state.offered_options = []
        state.save()
        msg = (
            f":no_entry_sign: Nobody is currently assigned the *{role}* role in this "
            f"workspace, so I can't deliver this -- the live drill hasn't been touched."
        )
        _post_dm(user_id, msg, bot_token, blocks=_yesno_blocks(f"{msg}\nWant to try again?"))
        return

    # Reuses the real inject-delivery path (cards/ai_drill_v2.py) so this
    # ad-hoc inject behaves exactly like a scenario-authored one: it DMs
    # the real role holder on the MAIN app's bot token (this chat is a
    # separate app; the actual drill lives on the main one), and records
    # a real AIDecisionResponse row.
    main_bot_token = get_bot_token(team_id)
    if not main_bot_token:
        _post_dm(user_id, "Can't reach the main TestMyPlan app for this team -- is it installed?", bot_token)
        return

    decision_question, decision_options = _generate_decision_options(
        team_id, run.scenario.incident_name, chosen.get("title", ""), chosen.get("inject_message", "")
    )

    # Give the worst-scored option a real follow-up, same mechanism your
    # scripted drills already use (triggers_inject -> consequence_injects):
    # a poor choice here genuinely leads to a second development, not a
    # dead end.
    from cards.models_v2 import Team, TeamMember

    assigned_roles = sorted({
        tm.role for tm in TeamMember.objects(team__in=Team.objects(team_id=team_id))
        if tm.primary_slack_user_ids or tm.backup_slack_user_ids
    })
    worst_option = min(decision_options, key=lambda o: o.get("score", 0))
    consequence = _generate_consequence_inject(
        run.scenario.incident_name, chosen.get("title", ""), chosen.get("inject_message", ""),
        worst_option.get("option_text", ""), assigned_roles,
    )
    if consequence:
        consequence_id = f"adhoc-{secrets.token_hex(4)}"
        worst_option["triggers_inject"] = consequence_id
        run.scenario.consequence_injects.append({
            "inject_id": consequence_id,
            "type": "consequence",
            "phase": "",
            "title": consequence.get("title", "Follow-up development"),
            "target_role": consequence.get("target_role", ""),
            "inject_message": consequence.get("inject_message", ""),
            "options": [],
        })

    inject = {
        "inject_id": f"adhoc-{secrets.token_hex(4)}",
        "seq": (run.current_seq or 0) + 0.5,
        "phase": "",
        "title": chosen.get("title", "Incident update"),
        "inject_message": chosen.get("inject_message", ""),
        "target_role": chosen.get("target_role", ""),
        "decision_question": decision_question,
        "options": decision_options,
    }
    # _send_inject_dm expects the inject to be addressable later via
    # scenario.injects/_find_inject -- append it so escalation/consequence
    # lookups still work if anything inspects the scenario afterwards.
    run.scenario.injects.append(inject)
    run.scenario.save()

    _send_inject_dm(run, inject, main_bot_token)

    state.pending = ""
    state.offered_options = []
    state.save()

    worst_impact = max((o.get("rto_impact_hours") or 0 for o in decision_options), default=0)
    impact_note = (
        f"\n:warning: If they choose poorly, this could add up to *{worst_impact:g}h* to "
        f"recovery time _(simulated for this drill only -- your real resilience map is unchanged)_."
        if worst_impact
        else ""
    )
    _post_dm(
        user_id,
        f":white_check_mark: *Sent:* \"{inject['title']}\"\n*To:* {inject['target_role'] or 'the role'} -- "
        f"with a real decision for them to answer.{impact_note}",
        bot_token,
    )
