import json
import logging

import stripe
from django.conf import settings
from django.http import HttpResponse, HttpResponseRedirect, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from .plans import PLANS, PLANS_REQUIRING_MODULE_PICK

logger = logging.getLogger(__name__)


def _price_data(plan: dict) -> dict:
    price_data = {
        "currency": plan["currency"],
        "unit_amount": plan["amount"],
        "product_data": {"name": plan["name"]},
    }
    if plan["mode"] == "subscription":
        price_data["recurring"] = {"interval": plan["interval"]}
    return price_data


@csrf_exempt
@require_POST
def create_checkout_session(request):
    try:
        body = json.loads(request.body or b"{}")
    except ValueError:
        return JsonResponse({"error": "invalid JSON body"}, status=400)

    plan_key = body.get("plan")
    plan = PLANS.get(plan_key)
    if not plan:
        return JsonResponse({"error": f"unknown plan '{plan_key}'"}, status=400)

    stripe.api_key = settings.STRIPE_SECRET_KEY
    if not stripe.api_key:
        return JsonResponse({"error": "payments are not configured yet"}, status=503)

    frontend_base = settings.FRONTEND_URL.rstrip("/")
    # The frontend sends its own origin here (works for both localhost and
    # the live site, no backend-side env var needed) -- fall back to the
    # configured FRONTEND_URL only if a caller doesn't send one.
    success_url = body.get("success_url") or f"{frontend_base}/billing/success?session_id={{CHECKOUT_SESSION_ID}}"
    cancel_url = body.get("cancel_url") or f"{frontend_base}/home/pricing"
    try:
        session = stripe.checkout.Session.create(
            mode=plan["mode"],
            line_items=[{"price_data": _price_data(plan), "quantity": 1}],
            success_url=success_url,
            cancel_url=cancel_url,
        )
    except stripe.error.StripeError as exc:
        return JsonResponse({"error": str(exc)}, status=502)

    return JsonResponse({"url": session.url})


@require_GET
def slack_checkout_redirect(request):
    """
    What a paywall card's "Continue to payment" button (cards/paywall_v2.py)
    actually links to -- a Slack `url` button can only point at a fixed
    URL, it can't call an API and follow a dynamic redirect per click, so
    this endpoint does that: verify the signed team_id/plan/module,
    build the Stripe Checkout session server-side (with that trio in
    `metadata` so billing/webhooks.py can read it back), and 302 the
    browser straight to Stripe.
    """
    from cards.signed_links import verify_checkout_params

    params = verify_checkout_params(request.GET)
    if not params:
        return HttpResponse("This link has expired or is invalid. Go back to Slack and try again.", status=400)

    team_id = params.get("team_id", "")
    plan_key = params.get("plan", "")
    module = params.get("module", "")
    modules = params.get("modules", "")
    plan = PLANS.get(plan_key)
    if not team_id or not plan:
        return HttpResponse("Unknown plan.", status=400)

    if plan_key in PLANS_REQUIRING_MODULE_PICK and module not in ("bc", "cyber", "ot_ics", "privacy"):
        return HttpResponse("Pick a module in Slack first, then click Continue to payment again.", status=400)

    if plan_key == "program" and not modules:
        return HttpResponse("Check at least one module in Slack first, then click Continue to payment again.", status=400)

    if plan_key == "ot_addon":
        from workspaces.models import Workspace

        workspace = Workspace.objects(team_id=team_id).first()
        if not workspace or workspace.plan_key != "program" or not workspace.paid:
            return HttpResponse("The OT and ICS add-on needs an existing paid Program subscription first.", status=400)

    stripe.api_key = settings.STRIPE_SECRET_KEY
    if not stripe.api_key:
        return HttpResponse("Payments are not configured yet.", status=503)

    frontend_base = settings.FRONTEND_URL.rstrip("/")
    metadata = {"team_id": team_id, "plan": plan_key}
    if module:
        metadata["module"] = module
    if modules:
        metadata["modules"] = modules

    try:
        session = stripe.checkout.Session.create(
            mode=plan["mode"],
            line_items=[{"price_data": _price_data(plan), "quantity": 1}],
            success_url=f"{frontend_base}/billing/success?session_id={{CHECKOUT_SESSION_ID}}",
            cancel_url=f"{frontend_base}/home/pricing",
            metadata=metadata,
        )
    except stripe.error.StripeError as exc:
        logger.exception("Stripe session create failed for team %s plan %s", team_id, plan_key)
        return HttpResponse(f"Couldn't start checkout: {exc}", status=502)

    return HttpResponseRedirect(session.url)


def publishable_key(request):
    return JsonResponse({"publishableKey": settings.STRIPE_PUBLISHABLE_KEY})


@require_GET
def checkout_session_info(request):
    """
    Lets the success page deep-link "Open Slack" straight at the
    workspace that just paid, instead of the generic app.slack.com --
    the team_id was already stashed in the session's metadata when it
    was created (slack_checkout_redirect above), so this just reads it
    back given the session_id the success page already has in its URL.
    """
    session_id = request.GET.get("session_id", "")
    if not session_id.startswith(("cs_test_", "cs_live_")):
        return JsonResponse({"error": "invalid session_id"}, status=400)

    stripe.api_key = settings.STRIPE_SECRET_KEY
    if not stripe.api_key:
        return JsonResponse({"error": "payments are not configured yet"}, status=503)

    try:
        session = stripe.checkout.Session.retrieve(session_id)
    except stripe.error.StripeError:
        return JsonResponse({"error": "session not found"}, status=404)

    # StripeObject's .get is interpreted as a dict-key lookup via
    # __getattr__ (it isn't a real dict), so use item access instead --
    # confirmed live: session.metadata.get(...) raises AttributeError.
    team_id = session.metadata["team_id"] if session.metadata and "team_id" in session.metadata else ""

    # Without this, "Open Slack" only opens the workspace generally --
    # Slack then shows whatever channel the user had open last (e.g. the
    # private #testmyplan-pricing paywall channel they were just looking
    # at), not the real #testmyplan-command-center (sir's catch: paying
    # looked like it dropped them back on pricing). Point the deep link
    # at the command-center channel directly once it exists.
    channel_id = ""
    if team_id:
        from workspaces.models import Workspace

        workspace = Workspace.objects(team_id=team_id).first()
        channel_id = (workspace.new_design_preview_channel_id if workspace else "") or ""

    return JsonResponse({"team_id": team_id, "channel_id": channel_id, "paid": session.payment_status == "paid"})
