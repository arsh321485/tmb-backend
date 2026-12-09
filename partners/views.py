import hmac
import json
import re

from django.conf import settings
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from .models import PartnerApplication

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_MAX_LEN = 4000


@csrf_exempt
@require_POST
def apply(request):
    try:
        body = json.loads(request.body or b"{}")
    except ValueError:
        return JsonResponse({"error": "invalid JSON body"}, status=400)

    full_name = str(body.get("fullName", "")).strip()[:200]
    work_email = str(body.get("workEmail", "")).strip()[:200]
    company = str(body.get("company", "")).strip()[:200]
    country = str(body.get("country", "")).strip()[:200]
    partner_type = str(body.get("partnerType", "")).strip()[:200]
    notes = str(body.get("notes", "")).strip()[:_MAX_LEN]

    if not full_name or not company or not country or not partner_type:
        return JsonResponse({"error": "missing required fields"}, status=400)
    if not _EMAIL_RE.match(work_email):
        return JsonResponse({"error": "invalid work email"}, status=400)

    PartnerApplication(
        full_name=full_name, work_email=work_email, company=company,
        country=country, partner_type=partner_type, notes=notes,
    ).save()
    return JsonResponse({"ok": True})


@require_GET
def applications(request):
    token = getattr(settings, "TMP_ADMIN_TOKEN", "")
    auth = request.META.get("HTTP_AUTHORIZATION", "")
    expected = f"Bearer {token}"
    if not token or not hmac.compare_digest(auth, expected):
        return JsonResponse({"error": "unauthorized"}, status=401)
    rows = PartnerApplication.objects().order_by("-created_at")
    return JsonResponse({"items": [
        {
            "fullName": r.full_name, "workEmail": r.work_email, "company": r.company,
            "country": r.country, "partnerType": r.partner_type, "notes": r.notes,
            "createdAt": r.created_at.strftime("%Y-%m-%dT%H:%M:%S.") + f"{r.created_at.microsecond // 1000:03d}Z",
        }
        for r in rows
    ]})
