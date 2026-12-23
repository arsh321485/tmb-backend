"""
API for the website Teams-assignment page. Protected by a Slack-DM OTP
(see this app's models.py and cards/interactivity_v2.py's
v2_teams_open_portal handler) instead of email -- the launch link already
carries the real team_id + slack_user_id Slack handed us on the actual
button click, so the OTP only has to prove "the browser is the same
person who clicked", not figure out who they are.
"""

import datetime
import functools
import secrets

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.core import signing
from django.views.decorators.cache import never_cache
from rest_framework.decorators import api_view
from rest_framework.response import Response

from cards.models_v2 import Team, TeamMember
from cards.role_activities_v2 import activities_for_role
from cards.slack_client import SlackApiError, send_dm_text
from cards.slack_members_v2 import get_workspace_people
from cards.team_catalog_v2 import ALL_TEAMS, find_team, roles_for_team
from workspaces.models import get_bot_token

from .models import TeamsPortalOtp

_SIGNER_SALT = "teams_portal.launch_token"
# 24 hours -- raised from 30 minutes: the OTP step right after this is
# the real identity check (code DMed to the real Slack user), so a long
# window here just avoids the link going stale before someone gets to
# it, without actually weakening security.
_LAUNCH_TOKEN_MAX_AGE_SECONDS = 86400
# 10 minutes -- real usage showed 5 was too tight once someone actually
# has to switch to Slack, read the DM, and type 6 digits back in.
_OTP_TTL_SECONDS = 600
_OTP_MAX_ATTEMPTS = 5


def make_launch_token(team_id: str, slack_user_id: str) -> str:
    """Called from cards/interactivity_v2.py's v2_teams_open_portal handler
    (the real Slack button click) -- never constructed anywhere else, so
    the team_id/slack_user_id inside it are always what Slack itself gave
    us for that click, not something the website could forge."""
    signer = signing.TimestampSigner(salt=_SIGNER_SALT)
    return signer.sign(f"{team_id}|{slack_user_id}")


def _read_launch_token(token: str) -> tuple[str, str] | None:
    signer = signing.TimestampSigner(salt=_SIGNER_SALT)
    try:
        value = signer.unsign(token, max_age=_LAUNCH_TOKEN_MAX_AGE_SECONDS)
    except signing.BadSignature:
        return None
    team_id, _, slack_user_id = value.partition("|")
    if not team_id or not slack_user_id:
        return None
    return team_id, slack_user_id


def _session_required(view_func):
    @functools.wraps(view_func)
    def wrapper(request, *args, **kwargs):
        team_id = request.session.get("teams_portal_team_id")
        slack_user_id = request.session.get("teams_portal_slack_user_id")
        if not team_id or not slack_user_id:
            return Response({"error": "not_authenticated"}, status=401)
        return view_func(request, team_id, slack_user_id, *args, **kwargs)
    return wrapper


@never_cache
@api_view(["POST"])
def request_otp(request):
    """Step 1: website lands with ?token=... from the Slack button, posts
    it here. Verifies it, DMs a real 6-digit code to that exact Slack
    user (never an email), returns an opaque otp_id to carry into verify."""
    token = (request.data.get("token") or "").strip()
    parsed = _read_launch_token(token)
    if not parsed:
        return Response({"error": "invalid_or_expired_token"}, status=400)
    team_id, slack_user_id = parsed

    bot_token = get_bot_token(team_id)
    if not bot_token:
        return Response({"error": "workspace_not_installed"}, status=400)

    code = f"{secrets.randbelow(1_000_000):06d}"
    otp = TeamsPortalOtp(
        team_id=team_id,
        slack_user_id=slack_user_id,
        code_hash=make_password(code),
        expires_at=datetime.datetime.utcnow() + datetime.timedelta(seconds=_OTP_TTL_SECONDS),
    )
    otp.save()

    try:
        send_dm_text(slack_user_id, f"Your TestMyPlan Teams code is *{code}* -- expires in 10 minutes.", bot_token)
    except SlackApiError:
        otp.delete()
        return Response({"error": "could_not_send_dm"}, status=502)

    return Response({"otp_id": str(otp.id)})


@never_cache
@api_view(["POST"])
def verify_otp(request):
    """Step 2: website posts {otp_id, code}. On a real match, starts a
    Django session scoped to that one team_id -- every other endpoint in
    this app requires this session and only ever reads/writes that
    team_id, never one the client names."""
    otp_id = (request.data.get("otp_id") or "").strip()
    code = (request.data.get("code") or "").strip()

    otp = TeamsPortalOtp.objects(id=otp_id).first() if otp_id else None
    if not otp or otp.verified:
        return Response({"error": "invalid_otp"}, status=400)
    if datetime.datetime.utcnow() > otp.expires_at:
        return Response({"error": "expired_otp"}, status=400)
    if otp.attempts >= _OTP_MAX_ATTEMPTS:
        return Response({"error": "too_many_attempts"}, status=429)

    if not check_password(code, otp.code_hash):
        otp.update(inc__attempts=1)
        return Response({"error": "incorrect_code"}, status=400)

    otp.update(set__verified=True)
    request.session["teams_portal_team_id"] = otp.team_id
    request.session["teams_portal_slack_user_id"] = otp.slack_user_id
    return Response({"ok": True, "team_id": otp.team_id})


@never_cache
@api_view(["GET"])
@_session_required
def get_members(request, team_id, slack_user_id):
    """Real workspace people for the assignment picker -- same real list
    (not a mock) the Slack Teams card itself already uses."""
    bot_token = get_bot_token(team_id)
    people = get_workspace_people(bot_token)
    return Response({"members": people})


@never_cache
@api_view(["GET"])
@_session_required
def get_teams(request, team_id, slack_user_id):
    """Every real team from the catalog (ALL_TEAMS, same 35 teams/4 tiers
    the Slack Teams card itself lists) + its TeamMember rows for this
    workspace -- a Team document only exists once that team's row has
    actually been touched/saved (persistence_v2.save_teams_state), so
    iterating ALL_TEAMS rather than only Team.objects() here means a
    team nobody has opened in Slack yet still shows up on the website,
    same fix as roles_for_team already needed below."""
    existing_teams_by_slug = {t.slug: t for t in Team.objects(team_id=team_id)}

    teams = []
    for catalog_team in ALL_TEAMS:
        slug = catalog_team["id"]
        team_doc = existing_teams_by_slug.get(slug)
        existing_by_role = {m.role: m for m in TeamMember.objects(team=team_doc)} if team_doc else {}
        # priority included so the website can split roles into the
        # same Mandatory/Recommended/Optional sub-tabs the Slack Teams
        # card itself shows (cards/teams_v2_data.py's _team_block) --
        # without it, a role Slack tucks under a "Recommended roles"
        # tab (not shown by default) looked "missing" on the website.
        members = []
        for role in roles_for_team(slug):
            role_name = role["role"]
            tm = existing_by_role.get(role_name)
            activities = activities_for_role(slug, role_name)
            primary_ids = list(tm.primary_slack_user_ids) if tm else []
            backup_ids = list(tm.backup_slack_user_ids) if tm else []
            dm_status = dict(tm.dm_status) if tm and tm.dm_status else {}
            acknowledged = set((tm.acknowledged_by or {}).keys()) if tm else set()
            declined = set((tm.declined_by or {}).keys()) if tm else set()

            def _status_for(uid: str | None) -> str | None:
                # "declined" (real -- they tapped "I can't cover this
                # role") always wins over "acknowledged"/"sent": if
                # someone was later reassigned over a decline, a new
                # uid replaces the old one in primary/backup_ids so the
                # stale decline wouldn't match anyway.
                if not uid:
                    return None
                if uid in declined:
                    return "declined"
                if uid in acknowledged:
                    return "acknowledged"
                return dm_status.get(uid)

            primary_status = _status_for(primary_ids[0] if primary_ids else None)
            backup_status = _status_for(backup_ids[0] if backup_ids else None)
            members.append({
                "role": role_name,
                "priority": role["priority"],
                "primary_slack_user_ids": primary_ids,
                "backup_slack_user_ids": backup_ids,
                # Same real delivery/ack/decline status the Slack Teams
                # card's own _dm_tag shows.
                "primary_status": primary_status,
                "backup_status": backup_status,
                # Real: true only when BOTH primary and backup have an
                # actual declined_by entry on this role right now -- not
                # inferred, read straight from the same dict Slack's own
                # decline handler writes to.
                "both_declined": primary_status == "declined" and backup_status == "declined",
                "responsibility": activities[0]["responsibility"] if activities else "",
                "activities": [{"activity": a["activity"], "phase": a["phase"]} for a in activities],
            })
        teams.append({
            "id": str(team_doc.id) if team_doc else "",
            "slug": slug,
            "tier": catalog_team["tier"],
            "name": catalog_team["name"],
            "is_mandatory": catalog_team["tier"] == "Mandatory",
            # Same real catalog fields the Slack Teams card's own
            # _info_fields_block shows (purpose/phases/type/outsource) --
            # nothing invented, straight from ALL_TEAMS.
            "purpose": catalog_team.get("purpose", ""),
            "phases": catalog_team.get("phases", ""),
            "type": catalog_team.get("type", ""),
            "outsource": catalog_team.get("outsource", ""),
            "members": members,
        })
    return Response({"teams": teams})


@never_cache
@api_view(["POST"])
@_session_required
def set_role_assignment(request, team_id, slack_user_id):
    """Writes real Primary/Backup picks for one role -- the exact
    TeamMember fields the Slack Teams card reads, so a submission here
    shows up there the very next time that card renders, no sync step.

    Looked up by team_slug (the catalog id, e.g. "T07"), not a Team
    document id -- get_teams now lists every catalog team even ones
    that have no Team document yet, so this creates it on first save
    here, same lazy-creation persistence_v2.save_teams_state already
    does for the Slack side."""
    slug = (request.data.get("team_slug") or "").strip()
    role = (request.data.get("role") or "").strip()
    primary_slack_user_ids = list(request.data.get("primary_slack_user_ids") or [])
    backup_slack_user_ids = list(request.data.get("backup_slack_user_ids") or [])

    catalog_team = find_team(slug)
    if not catalog_team:
        return Response({"error": "team_not_found"}, status=404)

    if role not in {r["role"] for r in roles_for_team(slug)}:
        return Response({"error": "role_not_found"}, status=404)

    team = Team.objects(team_id=team_id, slug=slug).first()
    if not team:
        team = Team(
            team_id=team_id, module=catalog_team["tier"], slug=slug,
            name=catalog_team["name"], is_mandatory=catalog_team["tier"] == "Mandatory",
        )
        team.save()

    # First real assignment for this role creates its TeamMember row --
    # it only exists once someone's actually been picked (same lazy
    # creation persistence_v2.save_teams_state already does for the
    # Slack side), not pre-seeded for every catalog role up front.
    member = TeamMember.objects(team=team, role=role).first()
    if not member:
        member = TeamMember(team=team, role=role)

    previous_pair = (list(member.primary_slack_user_ids or []), list(member.backup_slack_user_ids or []))
    member.primary_slack_user_ids = primary_slack_user_ids
    member.backup_slack_user_ids = backup_slack_user_ids
    member.save()

    # Same real Welcome -> Role -> Acknowledge DM flow a Slack-side save
    # already sends (team_assignment_notify_v2.send_team_assignment_dm)
    # -- without this, someone assigned from the website would be
    # staffed in the data but never actually told, unlike Slack.
    #
    # Only once BOTH Primary and Backup are actually picked, and only
    # when something about that pair really changed -- the website's
    # Primary and Backup pickers each save independently (one request
    # per dropdown), so without this, picking Primary (save #1, backup
    # still empty) then picking Backup (save #2) used to send the same
    # person this DM twice for one real assignment.
    current_pair = (primary_slack_user_ids, backup_slack_user_ids)
    if primary_slack_user_ids and backup_slack_user_ids and current_pair != previous_pair:
        from cards.team_assignment_notify_v2 import send_team_assignment_dm
        from cards.team_catalog_v2 import default_responsibility_for

        bot_token = get_bot_token(team_id)
        if bot_token:
            people = get_workspace_people(bot_token)
            by_code = {p["i"]: p for p in people}
            responsibility = default_responsibility_for(slug, role)
            send_team_assignment_dm(
                team_id, catalog_team["name"], role,
                primary_slack_user_ids[0], backup_slack_user_ids[0] if backup_slack_user_ids else "",
                responsibility, by_code, bot_token, catalog_team_id=slug,
            )

    return Response({"ok": True})


@never_cache
@api_view(["POST"])
@_session_required
def apply_same_user(request, team_id, slack_user_id):
    """"Apply same user to other teams" -- moved here from the Slack
    Teams card per sir's call. Reuses the exact same real mutation +
    notification logic that button used to run
    (cards/team_copy_modal_v2.py), just invoked from the website
    instead of a Slack modal submission."""
    from cards.team_copy_modal_v2 import apply_to_other_teams, send_notify_dms

    source_slug = (request.data.get("source_team_slug") or "").strip()
    source_role = (request.data.get("source_role") or "").strip()
    target_slugs = list(request.data.get("target_team_slugs") or [])

    if not (source_slug and source_role and target_slugs):
        return Response({"error": "missing_fields"}, status=400)
    if not find_team(source_slug):
        return Response({"error": "team_not_found"}, status=404)

    bot_token = get_bot_token(team_id)
    if not bot_token:
        return Response({"error": "workspace_not_installed"}, status=400)

    newly_filled = apply_to_other_teams(team_id, source_slug, source_role, target_slugs, bot_token)
    if newly_filled:
        import threading

        threading.Thread(target=send_notify_dms, args=(team_id, newly_filled, bot_token), daemon=True).start()

    return Response({
        "ok": True,
        "filled": [{"team_slug": t, "role": r} for t, r, *_ in newly_filled],
    })


@never_cache
@api_view(["POST"])
@_session_required
def remove_role_assignment(request, team_id, slack_user_id):
    """"Remove" (clears Primary + Backup for one role) -- moved here
    from the Slack Teams card per sir's call. Same real effect as
    v2_team_role_remove: the TeamMember row for this role is deleted
    outright, not just emptied, so the next GET (and the Slack card,
    reading the same data) shows it as never-assigned again."""
    slug = (request.data.get("team_slug") or "").strip()
    role = (request.data.get("role") or "").strip()

    team = Team.objects(team_id=team_id, slug=slug).first()
    if not team:
        return Response({"error": "team_not_found"}, status=404)

    TeamMember.objects(team=team, role=role).delete()
    return Response({"ok": True})


@never_cache
@api_view(["POST"])
@_session_required
def submit(request, team_id, slack_user_id):
    """"Submit" -- every Save on this page already persists instantly
    (same real TeamMember documents Slack reads), so this button's real
    job is pushing a live refresh of the actual Slack Teams card to
    match, instead of leaving it showing whatever it last had drawn
    until someone happens to reopen/redraw it in Slack. Reuses the
    exact same real card (cards/teams_v2_data.build_teams_card) and
    chat.update path _redraw_teams itself uses."""
    import requests

    from cards import persistence_v2
    from cards.nav_v2 import with_nav_bar_v2
    from cards.teams_v2_data import build_teams_card

    location = persistence_v2.load_teams_card_location(team_id)
    if not (location.get("channel_id") and location.get("message_ts")):
        # Nothing to refresh yet (e.g. Configure Teams has never been
        # opened in this workspace) -- the real data is still saved,
        # there's just no live Slack message to push it into.
        return Response({"ok": True, "updated_in_slack": False})

    bot_token = get_bot_token(team_id)
    if not bot_token:
        return Response({"ok": True, "updated_in_slack": False})

    state = persistence_v2.load_teams_state(team_id)
    people = get_workspace_people(bot_token)
    card = with_nav_bar_v2(build_teams_card(state, people, slack_team_id=team_id), "teams")
    resp = requests.post(
        "https://slack.com/api/chat.update",
        headers={"Authorization": f"Bearer {bot_token}"},
        json={"channel": location["channel_id"], "ts": location["message_ts"], **card},
        timeout=10,
    ).json()
    return Response({"ok": True, "updated_in_slack": bool(resp.get("ok"))})
