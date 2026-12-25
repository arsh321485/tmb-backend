import secrets
from urllib.parse import urlencode

import requests
from django.conf import settings
from django.http import HttpResponseRedirect
from django.views.decorators.http import require_GET
from rest_framework.decorators import api_view
from rest_framework.response import Response

from .models import SlackAccount, TeamsAccount, User
from workspaces.models import Workspace


def _is_valid_website_url(value: str) -> bool:
    """Any real http(s) address, dot in the domain or not -- just needs to actually be a URL, not a bare word."""
    from urllib.parse import urlparse

    try:
        parsed = urlparse(value)
    except ValueError:
        return False
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


@api_view(["POST"])
def save_pending_org_profile(request):
    """
    Website signup form (Organization Details step, BEFORE "Sign up with
    Slack") posts here. Returns a token; the frontend carries it through
    the Slack OAuth redirect (?profile_token=...) so slack_callback can
    find it again once we know which real Slack workspace this becomes.
    """
    import secrets as _secrets

    from cards.models_v2 import PendingOrgProfile

    data = request.data
    website_url = (data.get("website_url") or "").strip()
    if website_url and not _is_valid_website_url(website_url):
        return Response({"error": "invalid_website_url"}, status=400)

    token = _secrets.token_urlsafe(24)
    PendingOrgProfile(
        token=token,
        org_name=(data.get("org_name") or "").strip(),
        industry=(data.get("industry") or "").strip(),
        sub_industry=(data.get("sub_industry") or "").strip(),
        company_size=(data.get("company_size") or "").strip(),
        website_url=website_url,
        regions=list(data.get("regions") or []),
        regulations=list(data.get("regulations") or []),
    ).save()
    return Response({"token": token})


def _get_or_create_user(email, name=""):
    """
    mongoengine's QuerySet doesn't support Django's get_or_create(), so do
    the equivalent by hand: look the user up by email, create if missing.
    """
    user = User.objects(email=email).first()
    if user is None:
        user = User(email=email, name=name)
        user.save()
    return user


def _get_or_create_slack_user(slack_user_id, team_id, email=None, name=""):
    """
    Like _get_or_create_user, but for Slack installs where the bot doesn't
    have the users:read.email scope granted (email will be None) --
    matches by Slack identity instead so the user can still be recognized.
    """
    if email:
        return _get_or_create_user(email, name)

    user = User.objects(
        slack_account__slack_user_id=slack_user_id, slack_account__team_id=team_id
    ).first()
    if user is None:
        user = User(name=name)
        user.save()
    return user


# ---------------------------------------------------------------------------
# Slack OAuth
#
# This is the real "Add to Slack" install flow (OAuth v2), not the
# identity-only "Sign in with Slack". That distinction matters: identity-only
# sign-in can't be used by a brand new client, because it never actually
# installs the bot (with real permissions) into their workspace -- someone
# would still have to separately install it via the developer dashboard,
# which a real customer can't do. This flow installs the bot AND identifies
# the installing user in one step, so any workspace can self-serve onboard.
# ---------------------------------------------------------------------------

SLACK_AUTHORIZE_URL = "https://slack.com/oauth/v2/authorize"
SLACK_TOKEN_URL = "https://slack.com/api/oauth.v2.access"
SLACK_USERINFO_URL = "https://slack.com/api/users.info"


@require_GET
def slack_login(request):
    """
    Step 1: send the browser to Slack's "Add to Slack" consent screen.
    This is what the "Signup with Slack" button should link to.
    """
    state = secrets.token_urlsafe(24)
    request.session["slack_oauth_state"] = state

    # Carries the Organization Details filled in on the website signup
    # form through to slack_callback, once we know the real team_id.
    profile_token = request.GET.get("profile_token")
    if profile_token:
        request.session["pending_profile_token"] = profile_token

    params = {
        "client_id": settings.SLACK_CLIENT_ID,
        "scope": settings.SLACK_BOT_SCOPES,
        "redirect_uri": settings.SLACK_REDIRECT_URI,
        "state": state,
    }
    return HttpResponseRedirect(f"{SLACK_AUTHORIZE_URL}?{urlencode(params)}")


@require_GET
def slack_callback(request):
    """
    Step 2: Slack redirects here with ?code=...&state=...
    Exchanges the code for THIS WORKSPACE's own bot token, saves it
    (Workspace, keyed by team id -- never mixed with any other client's
    token), identifies the installing user with that new bot token, then
    bounces back to the frontend.
    """
    error = request.GET.get("error")
    if error:
        return _redirect_to_frontend(error=error)

    code = request.GET.get("code")
    state = request.GET.get("state")
    expected_state = request.session.pop("slack_oauth_state", None)
    if not code or not state or state != expected_state:
        return _redirect_to_frontend(error="invalid_state")

    token_resp = requests.post(
        SLACK_TOKEN_URL,
        data={
            "client_id": settings.SLACK_CLIENT_ID,
            "client_secret": settings.SLACK_CLIENT_SECRET,
            "code": code,
            "redirect_uri": settings.SLACK_REDIRECT_URI,
        },
        timeout=10,
    ).json()

    if not token_resp.get("ok"):
        return _redirect_to_frontend(error="slack_token_exchange_failed")

    bot_token = token_resp.get("access_token")
    bot_user_id = token_resp.get("bot_user_id", "")
    team = token_resp.get("team", {})
    team_id = team.get("id", "")
    authed_user_id = token_resp.get("authed_user", {}).get("id", "")

    if not bot_token or not team_id:
        return _redirect_to_frontend(error="slack_install_incomplete")

    existing_workspace = Workspace.objects(team_id=team_id).first()
    is_new_workspace = existing_workspace is None
    workspace = existing_workspace or Workspace(team_id=team_id)
    workspace.team_name = team.get("name", workspace.team_name)
    workspace.bot_token = bot_token
    workspace.bot_user_id = bot_user_id
    workspace.installed_by_slack_user_id = authed_user_id
    workspace.save()

    # Use the workspace's own brand-new bot token to look up who installed
    # it. `email` in the response requires the users:read.email bot scope --
    # if that scope isn't available/approved, profile.email will just be
    # absent and we identify the user by Slack identity instead (see
    # _get_or_create_slack_user).
    userinfo = requests.get(
        SLACK_USERINFO_URL,
        headers={"Authorization": f"Bearer {bot_token}"},
        params={"user": authed_user_id},
        timeout=10,
    ).json()
    profile = userinfo.get("user", {}).get("profile", {})
    display_name = profile.get("real_name") or userinfo.get("user", {}).get("name", "")

    email = profile.get("email")
    user = _get_or_create_slack_user(authed_user_id, team_id, email, display_name)
    user.name = user.name or display_name
    user.avatar_url = profile.get("image_192", user.avatar_url)
    user.slack_account = SlackAccount(
        slack_user_id=authed_user_id,
        team_id=team_id,
        team_name=team.get("name", ""),
        access_token=bot_token,
    )
    user.save()

    _log_user_in(request, user)

    if is_new_workspace:
        _attach_pending_org_profile(request, team_id)
        # Paywall (sir's call, confirmed): a brand-new workspace no longer
        # gets the real Command Center for free here -- it gets a locked
        # pricing card instead (cards/paywall_v2.py). The real onboarding
        # (cards/onboarding_v2.py::unlock_after_payment) only runs once
        # billing/webhooks.py confirms a real Stripe payment.
        _send_paywall_card(team_id, bot_token, authed_user_id)
        _send_real_welcome_card(team_id, bot_token, authed_user_id)
        # Chain straight into the second Slack app's own "Allow" screen --
        # same workspace, no form again. Slack already knows who they are,
        # so this is just one more consent click, not a repeat sign-up.
        if settings.SLACK_CHATBOT_CLIENT_ID:
            from chatbot.views import chatbot_install

            return chatbot_install(request)

    # Existing workspace: nothing new to set up, straight into Slack.
    return HttpResponseRedirect(_slack_app_redirect_url(team_id))


def _attach_pending_org_profile(request, team_id: str) -> None:
    """
    If Organization Details was filled in on the website signup form
    before this Slack install, copy it into the real OrgProfile for this
    brand-new workspace and discard the pending copy. No-op if the
    installer skipped that form or came in through an existing workspace.
    """
    token = request.session.pop("pending_profile_token", None)
    if not token:
        return

    from cards.models_v2 import OrgProfile, PendingOrgProfile

    pending = PendingOrgProfile.objects(token=token).first()
    if pending is None:
        return

    profile = OrgProfile.objects(team_id=team_id).first() or OrgProfile(team_id=team_id)
    profile.org_name = pending.org_name
    profile.industry = pending.industry
    profile.sub_industry = pending.sub_industry
    profile.company_size = pending.company_size
    profile.website_url = pending.website_url
    profile.regions = list(pending.regions)
    profile.regulations = list(pending.regulations)
    profile.save()

    pending.delete()


def _attach_pending_org_profile_for_teams(request, tenant_id: str) -> None:
    """
    Teams equivalent of _attach_pending_org_profile above -- same
    PendingOrgProfile row, same website form, just copied into OrgProfile
    under the tenant's own prefixed key (workspaces.models.
    org_profile_key_for_tenant) instead of a Slack team_id.
    """
    token = request.session.pop("pending_profile_token", None)
    if not token:
        return

    from cards.models_v2 import OrgProfile, PendingOrgProfile
    from workspaces.models import org_profile_key_for_tenant

    pending = PendingOrgProfile.objects(token=token).first()
    if pending is None:
        return

    team_id = org_profile_key_for_tenant(tenant_id)
    profile = OrgProfile.objects(team_id=team_id).first() or OrgProfile(team_id=team_id)
    profile.org_name = pending.org_name
    profile.industry = pending.industry
    profile.sub_industry = pending.sub_industry
    profile.company_size = pending.company_size
    profile.website_url = pending.website_url
    profile.regions = list(pending.regions)
    profile.regulations = list(pending.regulations)
    profile.save()

    pending.delete()


def _send_paywall_card(team_id: str, bot_token: str, installer_slack_user_id: str | None = None) -> None:
    """
    Replaces the old straight-to-Command-Center onboarding for a
    brand-new workspace: posts the locked pricing card instead (sir's
    call, confirmed design). cards/onboarding_v2.py::unlock_after_payment
    does the actual Command Center setup once a real Stripe payment
    comes through (billing/webhooks.py).
    """
    from cards.paywall_v2 import send_paywall_card
    from cards.slack_client import SlackApiError

    try:
        send_paywall_card(team_id, bot_token, installer_slack_user_id)
    except SlackApiError:
        import logging

        logging.getLogger(__name__).exception("Failed to post paywall card for team %s", team_id)


def _send_real_welcome_card(team_id: str, bot_token: str, installer_slack_user_id: str | None = None) -> None:
    """
    Alongside the paywall card: creates #testmyplan-command-center right
    away with the real, clear Welcome card (sir's call, confirmed) --
    lets a brand-new workspace see the channel and the product
    immediately. Every OTHER screen (clicked via the nav bar) stays
    locked/blurred until payment -- see interactivity_v2.py's paywall
    gate, right at the top of handle_block_action_v2.
    """
    from cards.onboarding_v2 import send_new_design_preview

    try:
        send_new_design_preview(team_id, installer_slack_user_id, bot_token)
    except Exception:
        import logging

        logging.getLogger(__name__).exception("Failed to post Welcome card for team %s", team_id)


# ---------------------------------------------------------------------------
# Microsoft Teams (Azure AD) OAuth
# ---------------------------------------------------------------------------


def _teams_authorize_url():
    return (
        f"https://login.microsoftonline.com/{settings.TEAMS_TENANT_ID}"
        "/oauth2/v2.0/authorize"
    )


def _teams_token_url():
    return (
        f"https://login.microsoftonline.com/{settings.TEAMS_TENANT_ID}"
        "/oauth2/v2.0/token"
    )


TEAMS_USERINFO_URL = "https://graph.microsoft.com/oidc/userinfo"


@require_GET
def teams_login(request):
    """
    Step 1: send the browser to Microsoft's consent screen. This is what
    the "Sign up with Microsoft Teams" button on the website links to --
    same role as slack_login above, carrying the Organization Details
    form (profile_token) through the same way.
    """
    state = secrets.token_urlsafe(24)
    request.session["teams_oauth_state"] = state

    profile_token = request.GET.get("profile_token")
    if profile_token:
        request.session["pending_profile_token"] = profile_token

    params = {
        "client_id": settings.TEAMS_CLIENT_ID,
        "response_type": "code",
        "redirect_uri": settings.TEAMS_REDIRECT_URI,
        "response_mode": "query",
        "scope": settings.TEAMS_SCOPES,
        "state": state,
    }
    return HttpResponseRedirect(f"{_teams_authorize_url()}?{urlencode(params)}")


@require_GET
def teams_callback(request):
    """
    Step 2: Microsoft redirects here with ?code=...&state=...

    Mirrors slack_callback's real shape as closely as Microsoft's own
    sign-in flow allows: exchanges the code, identifies the signing-in
    user AND their organization (Azure AD tenant), creates a real
    TeamsWorkspace for a brand-new tenant the same instant Slack creates
    a Workspace, and attaches the Organization Details form the same way.

    One real difference from Slack, by necessity, not by choice: this is
    Microsoft identity sign-in (OIDC), not an "Add to Teams" bot install
    -- there is no Microsoft Teams bot registered yet (needs a real Azure
    Bot resource + Teams app manifest, which only a human can set up in
    Microsoft's own portals). So unlike slack_callback, nothing gets
    posted into Teams here yet -- there is nowhere to post it. This still
    does everything on OUR side that can be done for real today (saving
    the org's real profile, creating its real record) so that work isn't
    repeated once the bot itself exists.
    """
    error = request.GET.get("error")
    if error:
        return _redirect_to_frontend(error=error)

    code = request.GET.get("code")
    state = request.GET.get("state")
    expected_state = request.session.pop("teams_oauth_state", None)
    if not code or not state or state != expected_state:
        return _redirect_to_frontend(error="invalid_state")

    token_resp = requests.post(
        _teams_token_url(),
        data={
            "client_id": settings.TEAMS_CLIENT_ID,
            "client_secret": settings.TEAMS_CLIENT_SECRET,
            "code": code,
            "redirect_uri": settings.TEAMS_REDIRECT_URI,
            "grant_type": "authorization_code",
            "scope": settings.TEAMS_SCOPES,
        },
        timeout=10,
    ).json()

    access_token = token_resp.get("access_token")
    if not access_token:
        return _redirect_to_frontend(error="teams_token_exchange_failed")

    userinfo = requests.get(
        TEAMS_USERINFO_URL,
        headers={"Authorization": f"Bearer {access_token}"},
        timeout=10,
    ).json()

    email = userinfo.get("email") or userinfo.get("preferred_username")
    if not email:
        return _redirect_to_frontend(error="teams_email_missing")

    tenant_id = userinfo.get("tid") or settings.TEAMS_TENANT_ID
    display_name = userinfo.get("name", "")

    user = _get_or_create_user(email, display_name)
    user.name = user.name or display_name
    user.teams_account = TeamsAccount(
        aad_object_id=userinfo.get("sub", ""),
        tenant_id=tenant_id,
        access_token=access_token,
        refresh_token=token_resp.get("refresh_token"),
    )
    user.save()

    from workspaces.models import TeamsWorkspace

    existing_org = TeamsWorkspace.objects(tenant_id=tenant_id).first()
    is_new_org = existing_org is None
    org = existing_org or TeamsWorkspace(tenant_id=tenant_id)
    org.tenant_name = org.tenant_name or email.split("@")[-1]
    org.installed_by_email = email
    org.installed_by_name = display_name
    org.save()

    _log_user_in(request, user)

    if is_new_org:
        _attach_pending_org_profile_for_teams(request, tenant_id)

    return _redirect_to_frontend()


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


def _log_user_in(request, user: User):
    # mongoengine users aren't Django auth users, so we can't use
    # django.contrib.auth.login(). A plain session flag is enough here;
    # swap for a JWT/DRF token scheme later if the frontend needs one.
    request.session["user_id"] = str(user.id)
    request.session["user_email"] = user.email


def _slack_app_redirect_url(team_id: str) -> str:
    """
    Opens this specific workspace straight in Slack's web client, no
    bounce/spinner screen in between. Deliberately NOT slack.com/
    app_redirect -- that's Slack's own "detect desktop app, else fall
    back" handoff page, and it always shows a transient "Redirecting
    to..." screen first (sir's call: that screen should never show,
    go straight in instead), at the cost of no longer attempting to
    auto-launch the desktop app even if it's installed.
    """
    return f"https://app.slack.com/client/{team_id}"


def _redirect_to_frontend(error: str | None = None):
    path = settings.FRONTEND_LOGIN_ERROR_PATH if error else settings.FRONTEND_LOGIN_SUCCESS_PATH
    url = f"{settings.FRONTEND_URL}{path}"
    if error:
        url += f"?error={error}"
    return HttpResponseRedirect(url)


@api_view(["GET"])
def me(request):
    """Simple endpoint the frontend can call to check who's logged in."""
    user_id = request.session.get("user_id")
    if not user_id:
        return Response({"authenticated": False}, status=200)

    user = User.objects(id=user_id).first()
    if not user:
        return Response({"authenticated": False}, status=200)

    return Response(
        {
            "authenticated": True,
            "email": user.email,
            "name": user.name,
            "avatar_url": user.avatar_url,
            "has_slack": bool(user.slack_account),
            "has_teams": bool(user.teams_account),
        }
    )
