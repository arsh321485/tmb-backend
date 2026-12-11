import json
import logging
import threading
from pathlib import Path

from django.http import FileResponse, HttpResponseNotFound, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from commands.slack_signature import SlackSignatureError, verify_slack_signature

from .interactivity import handle_block_action, handle_view_submission
from .interactivity_v2 import handle_block_action_v2

logger = logging.getLogger(__name__)

STATIC_ASSETS_DIR = Path(__file__).parent / "static_assets"


def serve_static_asset(request, filename: str):
    """
    Real images referenced from a Slack card's "image" block need a
    real public HTTPS URL -- Slack's servers fetch it themselves, a
    local file path won't work. No staticfiles/CDN setup exists in this
    project yet, so this is the simplest way to give one real file a
    real URL (reached through the existing ngrok tunnel, same as every
    other endpoint here), without changing/removing any other part of
    the build. Nothing beyond this folder is exposed.
    """
    path = (STATIC_ASSETS_DIR / filename).resolve()
    if STATIC_ASSETS_DIR.resolve() not in path.parents:
        return HttpResponseNotFound()
    if not path.is_file():
        # Render's local disk is ephemeral -- wiped on every deploy/
        # restart. Restore from the persistent Mongo backup (see
        # generated_asset_storage.py) if we rendered this one before a
        # restart wiped the local copy, instead of 404ing forever.
        from .generated_asset_storage import restore_generated_asset

        data = restore_generated_asset(path.name)
        if data is None:
            return HttpResponseNotFound()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return FileResponse(open(path, "rb"))


@csrf_exempt
@require_POST
def slack_interactivity(request):
    """
    Request URL for Slack's "Interactivity & Shortcuts", set in the Slack
    app dashboard. Slack POSTs here whenever someone clicks a button,
    picks a radio option, or checks a box in one of our cards -- as
    form-encoded data with a single "payload" field containing JSON.

    Slack only waits 3 seconds for this response. The actual handling
    (a MongoDB lookup, then a views.update/chat.postMessage call to
    Slack) can take longer than that, especially on a slow host -- when
    it does, Slack shows the user "We had some trouble connecting" even
    though the update still lands right after (confirmed live: the
    modal updated correctly despite the warning). Fix: acknowledge Slack
    immediately and do the real work in a background thread instead of
    before responding, so the 3-second window is never at risk.
    """
    try:
        verify_slack_signature(request)
    except SlackSignatureError:
        return JsonResponse({"error": "invalid_signature"}, status=401)

    try:
        payload = json.loads(request.POST.get("payload", "{}"))
    except json.JSONDecodeError:
        return JsonResponse({"error": "invalid_json"}, status=400)

    payload_type = payload.get("type")
    if payload_type == "block_actions":
        actions = payload.get("actions") or []
        is_v2 = actions and actions[0].get("action_id", "").startswith("v2_")
        _run_in_background(handle_block_action_v2 if is_v2 else handle_block_action, payload)
    elif payload_type == "view_submission":
        _run_in_background(handle_view_submission, payload)

    return JsonResponse({"ok": True})


def _run_in_background(fn, payload: dict) -> None:
    def _wrapped():
        try:
            fn(payload)
        except Exception:
            logger.exception("Unhandled error in background interactivity handler %s", fn.__name__)

    threading.Thread(target=_wrapped, daemon=True).start()
