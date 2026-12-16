import logging

logger = logging.getLogger(__name__)


def handle_block_action(payload: dict) -> None:
    """
    The resilience-map/BIA-upload review flow this used to dispatch for
    (resmap_confirm/resmap_gap_*/resmap_retry/resmap_objectives_lock) was
    removed along with the BIA/BCP upload feature. Kept as a harmless
    no-op so a stray old card still sitting in a Slack channel doesn't
    error out when clicked.
    """
    action_id = (payload.get("actions") or [{}])[0].get("action_id", "")
    logger.info("Ignoring legacy (pre-v2) block action %s -- BIA upload flow removed", action_id)


def handle_view_submission(payload: dict) -> None:
    logger.info("Ignoring legacy (pre-v2) view submission -- BIA upload flow removed")
