import datetime

import mongoengine as me


class ChatbotInstall(me.Document):
    """
    One client's install of the SECOND Slack app -- the plain-English
    status chat bot. Separate from workspaces.Workspace: this is a
    different Slack app (its own client id/secret/signing secret), so it
    gets its own bot token per team, even though both apps live in the
    same Slack workspace.
    """

    team_id = me.StringField(required=True, unique=True)
    bot_token = me.StringField(required=True)  # xoxb-... for THIS app only
    bot_user_id = me.StringField(required=False)
    installed_by_slack_user_id = me.StringField(required=False)
    installed_at = me.DateTimeField(default=datetime.datetime.utcnow)
    # Every Slack user id who has already been sent the "Hello, I'm
    # TestMyPlanAssistant" intro DM -- so re-saving Configure Teams for
    # someone already welcomed doesn't DM them the intro again.
    intro_sent_to = me.ListField(me.StringField(), default=list)

    meta = {"collection": "chatbot_installs"}


def get_chatbot_bot_token(team_id: str) -> str | None:
    """Returns this (second) app's bot token for a team, or None if not installed."""
    if not team_id:
        return None
    install = ChatbotInstall.objects(team_id=team_id).first()
    return install.bot_token if install else None


class ChatbotConversationState(me.Document):
    """
    Minimal per-person conversation memory so a DM reply can be
    interpreted in context (e.g. "yes" after we asked "want to inject
    something?", or "B" after we offered options A/B/C). One row per
    Slack user; overwritten on every turn, never historical.
    """

    team_id = me.StringField(required=True)
    slack_user_id = me.StringField(required=True)
    # "awaiting_inject_confirm" | "awaiting_inject_choice" | "" (idle)
    pending = me.StringField(default="")
    run_id = me.StringField(required=False)
    # The AI-drafted options offered, so picking "A"/"B"/"C" can be
    # resolved back to a real inject dict without re-asking the AI.
    offered_options = me.ListField(me.DictField(), default=list)
    updated_at = me.DateTimeField(default=datetime.datetime.utcnow)

    meta = {"collection": "chatbot_conversation_states", "indexes": [{"fields": ["team_id", "slack_user_id"], "unique": True}]}


def get_or_create_state(team_id: str, slack_user_id: str) -> "ChatbotConversationState":
    state = ChatbotConversationState.objects(team_id=team_id, slack_user_id=slack_user_id).first()
    if state is None:
        state = ChatbotConversationState(team_id=team_id, slack_user_id=slack_user_id)
        state.save()
    return state
