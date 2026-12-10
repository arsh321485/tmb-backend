"""
Lightweight signed query-string links for Slack `url` buttons that must
trigger a server-side action (here: billing/views.py::slack_checkout_redirect).
A Slack button can only link to a fixed URL -- it can't make an API call
and follow a dynamic redirect -- so the backend endpoint it points at
does that work and 302s to Stripe. Signed so a team_id/plan/module can't
be tampered with in the URL (not a secrets risk either way, but a
workspace shouldn't be able to buy a plan "for" another team_id's
account by editing the query string).
"""

import hashlib
import hmac
import urllib.parse

from django.conf import settings


def _signature(params: dict) -> str:
    ordered = "&".join(f"{k}={params[k]}" for k in sorted(params))
    return hmac.new(settings.SECRET_KEY.encode(), ordered.encode(), hashlib.sha256).hexdigest()[:32]


def sign_checkout_params(params: dict) -> str:
    """Returns a ready-to-append query string, e.g. "team_id=T0..&plan=essentials&sig=...". """
    sig = _signature(params)
    full = {**params, "sig": sig}
    return urllib.parse.urlencode(full)


def verify_checkout_params(query_params) -> dict | None:
    """query_params: a QueryDict/dict-like (request.GET). Returns the
    validated params (without `sig`) or None if the signature doesn't match."""
    params = {k: v for k, v in query_params.items() if k != "sig"}
    sig = query_params.get("sig", "")
    if not sig or not hmac.compare_digest(_signature(params), sig):
        return None
    return params
