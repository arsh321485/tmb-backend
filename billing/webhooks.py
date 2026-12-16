"""
Stripe webhook -- the only reliable signal that a payment actually went
through. The browser-side success_url redirect alone isn't enough: a
user could just visit that URL without paying, so unlocking the real
Command Center must wait for Stripe itself to confirm, here.

Register this endpoint in the Stripe Dashboard (Developers -> Webhooks
-> Add endpoint) as:
    https://<your-render-backend>/api/billing/webhook
listening for the `checkout.session.completed` event. Copy the
endpoint's "Signing secret" into STRIPE_WEBHOOK_SECRET on Render.
"""

import logging

import stripe
from django.conf import settings
from django.http import HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from .plans import PLAN_FIXED_MODULES

logger = logging.getLogger(__name__)


@csrf_exempt
@require_POST
def stripe_webhook(request):
    payload = request.body
    sig_header = request.META.get("HTTP_STRIPE_SIGNATURE", "")

    if not settings.STRIPE_WEBHOOK_SECRET:
        logger.error("STRIPE_WEBHOOK_SECRET is not set -- refusing to process webhook")
        return HttpResponse(status=503)

    try:
        event = stripe.Webhook.construct_event(payload, sig_header, settings.STRIPE_WEBHOOK_SECRET)
    except (ValueError, stripe.error.SignatureVerificationError):
        logger.exception("Stripe webhook signature verification failed")
        return HttpResponse(status=400)

    if event["type"] == "checkout.session.completed":
        _handle_checkout_completed(event["data"]["object"])

    return HttpResponse(status=200)


def _handle_checkout_completed(session) -> None:
    # session and session.metadata are StripeObjects, not real dicts --
    # .get() is routed through __getattr__ as a dict-key lookup and
    # raises AttributeError (confirmed live). Use item access instead.
    metadata = session["metadata"] if "metadata" in session and session["metadata"] else {}
    team_id = metadata["team_id"] if "team_id" in metadata else ""
    plan_key = metadata["plan"] if "plan" in metadata else ""
    module = metadata["module"] if "module" in metadata else ""
    modules = metadata["modules"] if "modules" in metadata else ""

    if not team_id or not plan_key:
        # Not one of our Slack-initiated paywall sessions (e.g. a test
        # event from the Stripe dashboard, or the plain website checkout
        # which doesn't carry this metadata) -- nothing to unlock.
        logger.info("checkout.session.completed with no team_id/plan metadata, ignoring")
        return

    from workspaces.models import Workspace

    workspace = Workspace.objects(team_id=team_id).first()
    if not workspace:
        logger.error("checkout.session.completed for unknown team_id %s", team_id)
        return

    if plan_key == "program" and modules:
        # Buyer may have unchecked some of Program's 3 included modules
        # at signup (cards/paywall_v2.py's checkboxes) -- only activate
        # the ones they actually kept checked, not the full fixed set.
        entitled = [m for m in modules.split(",") if m]
    else:
        entitled = list(PLAN_FIXED_MODULES.get(plan_key, []))
    if module:
        entitled = sorted(set(entitled) | {module})

    was_paid = workspace.paid
    workspace.paid = True
    # OT add-on stacks onto Program's existing entitlement rather than
    # replacing it -- and isn't a base plan of its own, so plan_key must
    # stay "program" (confirmed live: this used to overwrite it to
    # "ot_addon", losing the record that they're still on Program --
    # e.g. the Admins upgrade button's own "plan_key == program" check
    # would otherwise stop recognizing them as a Program customer).
    if plan_key == "ot_addon":
        entitled = sorted(set(workspace.entitled_modules) | set(entitled))
    else:
        workspace.plan_key = plan_key
    workspace.entitled_modules = entitled
    workspace.stripe_customer_id = (session["customer"] if "customer" in session else None) or workspace.stripe_customer_id
    workspace.stripe_subscription_id = (session["subscription"] if "subscription" in session else None) or workspace.stripe_subscription_id
    workspace.save()

    if was_paid:
        # Already unlocked (e.g. Program -> OT add-on, or a renewal) --
        # entitlement was just updated above, no need to re-run
        # onboarding. Still post a fresh Admins card though: confirmed
        # live that without this, "Open Slack" after paying for the
        # add-on landed back on the SAME old Admins message, still
        # showing the pre-upgrade module list until manually refreshed
        # (clicking a nav tab again) -- same "stale card" problem the
        # first-time unlock already had to solve.
        if plan_key == "ot_addon":
            _post_fresh_admins_card(team_id, workspace)
        return

    from cards.onboarding_v2 import unlock_after_payment

    unlock_after_payment(team_id, workspace.installed_by_slack_user_id, workspace.bot_token)


def _post_fresh_admins_card(team_id: str, workspace) -> None:
    if not workspace.new_design_preview_channel_id:
        return
    try:
        from cards import persistence_v2
        from cards.admins_v2_data import build_admins_card
        from cards.nav_v2 import with_nav_bar_v2
        from cards.slack_client import post_card_to_channel
        from cards.slack_members_v2 import get_workspace_people

        state = persistence_v2.load_admins_state(team_id)
        people = get_workspace_people(workspace.bot_token)
        card = with_nav_bar_v2(
            build_admins_card(state, people, workspace.installed_by_slack_user_id, workspace.entitled_modules, team_id),
            "admins",
        )
        post_card_to_channel(workspace.new_design_preview_channel_id, card, workspace.bot_token)
    except Exception:
        logger.exception("Failed to post fresh Admins card after add-on purchase for team %s", team_id)
