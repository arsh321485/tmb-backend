import datetime

import mongoengine as me


class Workspace(me.Document):
    """
    One client's Slack workspace that has installed the TestMyPlan bot.
    Each workspace gets its own bot token -- Securitlab's actions must
    never use another client's token, and vice versa. Keyed by Slack's
    team id, which is unique per workspace.
    """

    team_id = me.StringField(required=True, unique=True)
    team_name = me.StringField(required=False)

    bot_token = me.StringField(required=True)  # xoxb-... for this workspace
    bot_user_id = me.StringField(required=False)

    installed_by_slack_user_id = me.StringField(required=False)
    installed_at = me.DateTimeField(default=datetime.datetime.utcnow)

    # Cached so re-posting an update to this channel never needs
    # conversations.list -- several already-installed workspaces predate
    # the channels:read scope and can't call that API at all (confirmed
    # live: "missing_scope" on every one of them). Remembering the ID the
    # moment we create it sidesteps needing that permission ever again.
    new_design_preview_channel_id = me.StringField(required=False)

    # The 3 participant-side exercise channels (user_screen design):
    # war-room (the live drill), privacy-bridge (legal/privacy side
    # channel), and general (workspace-wide announcements). Cached the
    # same way as new_design_preview_channel_id, same reason.
    ir_war_room_channel_id = me.StringField(required=False)
    privacy_bridge_channel_id = me.StringField(required=False)
    general_channel_id = me.StringField(required=False)

    # Guards against posting the Welcome card (and creating channels)
    # more than once for the same workspace -- confirmed live: a slow
    # request (several sequential Slack API calls) plus a retried
    # browser/Slack request caused the same onboarding to run 2-3 times,
    # posting duplicate Welcome cards. Claimed atomically (see
    # workspaces.models.claim_onboarding) so even two near-simultaneous
    # calls only let one through.
    onboarding_completed = me.BooleanField(default=False)

    # Paywall (sir's call, confirmed): a brand-new workspace no longer
    # gets the real Command Center for free -- it gets a locked
    # #testmyplan-pricing channel with pricing instead (see
    # cards/paywall_v2.py), and only unlocks once Stripe confirms payment
    # (billing/webhooks.py). An already-onboarded workspace from before
    # this existed has `paid` left False with `entitled_modules` empty,
    # which cards/admins_v2_data.py treats as "unrestricted" so old
    # workspaces aren't retroactively locked out of modules they already
    # had.
    paid = me.BooleanField(default=False)
    plan_key = me.StringField(required=False)  # "essentials" | "program" | "ot_addon" | "single_drill"
    entitled_modules = me.ListField(me.StringField(), default=list)  # subset of cards.admins_v2_data.TOGGLEABLE_MODULES
    stripe_customer_id = me.StringField(required=False)
    stripe_subscription_id = me.StringField(required=False)

    # Cached the same way as new_design_preview_channel_id -- the locked
    # pricing channel shown before payment.
    paywall_channel_id = me.StringField(required=False)

    meta = {"collection": "workspaces"}


class TeamsWorkspace(me.Document):
    """
    One client's Microsoft Teams organization that has signed up for
    TestMyPlan -- the Teams equivalent of Workspace above. Keyed by the
    Azure AD tenant id (unique per organization, same role team_id plays
    for Slack). There is no bot token to store yet (no real Teams bot
    exists -- see accounts/views.py::teams_callback's docstring); this
    only tracks that the organization itself has signed up, the same way
    Workspace is created the instant Slack install succeeds, before any
    Command Center setup happens.
    """

    tenant_id = me.StringField(required=True, unique=True)
    tenant_name = me.StringField(required=False)

    installed_by_email = me.StringField(required=False)
    installed_by_name = me.StringField(required=False)
    installed_at = me.DateTimeField(default=datetime.datetime.utcnow)

    # Same paywall shape as Workspace, kept ready for when the real bot
    # (and its own Command Center) exists -- not acted on anywhere yet.
    paid = me.BooleanField(default=False)
    plan_key = me.StringField(required=False)
    entitled_modules = me.ListField(me.StringField(), default=list)
    stripe_customer_id = me.StringField(required=False)
    stripe_subscription_id = me.StringField(required=False)

    meta = {"collection": "teams_workspaces"}


def org_profile_key_for_tenant(tenant_id: str) -> str:
    """
    OrgProfile/PendingOrgProfile are keyed by a plain "team_id" string,
    unique across the whole collection -- originally always a real Slack
    team id. Prefixing a Teams tenant id before using it as that same key
    keeps the two namespaces from ever colliding (a Slack team_id and an
    Azure AD tenant id are both opaque strings with no guaranteed format
    apart from each other), while still reusing the exact same model/
    collection instead of a parallel one.
    """
    return f"msteams:{tenant_id}"


def claim_onboarding(team_id: str) -> bool:
    """
    Atomically marks this workspace's onboarding as done, returning True
    only the FIRST time this is ever called for a given team_id. Any
    later or concurrent call (a retried request, a slow duplicate) gets
    False and must not post the Welcome card or create channels again.
    """
    updated = Workspace.objects(team_id=team_id, onboarding_completed__ne=True).modify(
        set__onboarding_completed=True
    )
    return updated is not None


def get_bot_token(team_id: str) -> str | None:
    """Returns the bot token for a given Slack team, or None if not installed."""
    if not team_id:
        return None
    workspace = Workspace.objects(team_id=team_id).first()
    return workspace.bot_token if workspace else None


def get_first_admin(team_id: str) -> str:
    """
    The person who originally connected the app for this workspace (A4/A5)
    -- sir's call: there's no separate People & Roles owner role to assign;
    every Teams & Roles escalation (no backup, decline with no coverage,
    24h/48h silence, a leaver) goes straight to this person instead.
    """
    if not team_id:
        return ""
    workspace = Workspace.objects(team_id=team_id).first()
    return (workspace.installed_by_slack_user_id if workspace else "") or ""
