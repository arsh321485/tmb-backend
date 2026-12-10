import json

import stripe
from django.conf import settings
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from .plans import PLANS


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

    price_data = {
        "currency": plan["currency"],
        "unit_amount": plan["amount"],
        "product_data": {"name": plan["name"]},
    }
    if plan["mode"] == "subscription":
        price_data["recurring"] = {"interval": plan["interval"]}

    frontend_base = settings.FRONTEND_URL.rstrip("/")
    # Local testing only: BILLING_SUCCESS_URL (set in .env, never in
    # production) overrides the default pricing-page redirect so a
    # locally-running frontend's /billing/success page gets hit instead.
    success_url = settings.BILLING_SUCCESS_URL or f"{frontend_base}/home/pricing?checkout=success&plan={plan_key}"
    try:
        session = stripe.checkout.Session.create(
            mode=plan["mode"],
            line_items=[{"price_data": price_data, "quantity": 1}],
            success_url=success_url,
            cancel_url=f"{frontend_base}/home/pricing?checkout=cancel",
        )
    except stripe.error.StripeError as exc:
        return JsonResponse({"error": str(exc)}, status=502)

    return JsonResponse({"url": session.url})


def publishable_key(request):
    return JsonResponse({"publishableKey": settings.STRIPE_PUBLISHABLE_KEY})
