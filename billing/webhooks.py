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

    entitled = list(PLAN_FIXED_MODULES.get(plan_key, []))
    if module:
        entitled = sorted(set(entitled) | {module})

    was_paid = workspace.paid
    workspace.paid = True
    workspace.plan_key = plan_key
    # OT add-on stacks onto Program's existing entitlement rather than
    # replacing it.
    if plan_key == "ot_addon":
        entitled = sorted(set(workspace.entitled_modules) | set(entitled))
    workspace.entitled_modules = entitled
    workspace.stripe_customer_id = (session["customer"] if "customer" in session else None) or workspace.stripe_customer_id
    workspace.stripe_subscription_id = (session["subscription"] if "subscription" in session else None) or workspace.stripe_subscription_id
    workspace.save()

    if was_paid:
        # Already unlocked (e.g. Program -> OT add-on, or a renewal) --
        # entitlement was just updated above, no need to re-run onboarding.
        return

    from cards.onboarding_v2 import unlock_after_payment

    unlock_after_payment(team_id, workspace.installed_by_slack_user_id, workspace.bot_token)
