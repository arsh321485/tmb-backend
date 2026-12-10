import datetime

import mongoengine as me

STATUS_UPLOADED = "uploaded"
STATUS_PARSED = "parsed"
STATUS_FAILED = "failed"

STATUS_CHOICES = (STATUS_UPLOADED, STATUS_PARSED, STATUS_FAILED)

ALLOWED_EXTENSIONS = {"docx", "pdf", "xlsx"}


class Plan(me.Document):
    """
    An uploaded continuity/incident plan document (B1: drag-and-drop plan
    intake). The raw file is stored in GridFS via FileField; parsing it
    into a structured model (B2: roles, triggers, RTO/RPO, escalation
    paths...) is separate, not-yet-built work -- `status`/`parsed_summary`
    are placeholders for that to fill in later.
    """

    filename = me.StringField(required=True)
    file_extension = me.StringField(required=True, choices=tuple(ALLOWED_EXTENSIONS))
    file_data = me.FileField(required=True)

    uploaded_by_slack_user_id = me.StringField(required=False)
    slack_team_id = me.StringField(required=False)
    slack_channel_id = me.StringField(required=False)

    # B8: plan versioning. Re-uploading a file with the same name in the
    # same channel is treated as a new version of the same plan, not an
    # unrelated document -- see plans/versioning.py.
    version = me.IntField(default=1)
    is_latest = me.BooleanField(default=True)
    superseded_at = me.DateTimeField(required=False)

    status = me.StringField(choices=STATUS_CHOICES, default=STATUS_UPLOADED)
    # Raw text pulled out of the file (plans/parsing.py). Structured
    # extraction (roles, RTO/RPO, escalation paths...) is still TODO --
    # this is just the text for that future step to run against.
    extracted_text = me.StringField(required=False)
    parse_error = me.StringField(required=False)
    # {"rto": [...], "rpo": [...], "emails": [...], "phones": [...], "sections": {...}}
    # -- see plans/structured_extraction.py. Roles/triggers/escalation paths
    # as real structured data are still open; this is pattern-matching, not NLP.
    structured_data = me.DictField(required=False)
    # [{"code": ..., "message": ...}, ...] -- see plans/gap_review.py (B4).
    gaps = me.ListField(me.DictField(), default=list)
    # [{"email": ..., "status": ..., "display_name": ...}, ...] -- see
    # plans/contact_freshness.py (B5). status: active/deactivated/not_found/unknown.
    contact_checks = me.ListField(me.DictField(), default=list)
    # {"mentioned": [...], "not_mentioned": [...]} -- see plans/control_mapping.py (B9).
    control_mapping = me.DictField(required=False)

    # Phase 1 (Read) -- real resilience map + recovery-objectives register
    # from the NVIDIA model: {"services": [{"name", "rto", "rpo",
    # "dependencies": [...], "source": "<quoted sentence>"}]}. "approved"
    # once the Plans & BIA owner confirms it (A10-A12); "proposed" until
    # then. See plans/resilience_map.py.
    resilience_map = me.DictField(required=False)
    resilience_map_status = me.StringField(required=False, default="")

    # "upload" (default -- a real client document) or "ai_draft" (the
    # "No BCP, don't want GRC" path -- plans/draft_generation.py). An
    # ai_draft plan must go through the confirmation questions
    # (cards/draft_confirmation_modal_v2.py) before it counts as approved,
    # since nothing in it has been confirmed by the client yet.
    generation_source = me.StringField(required=False, default="upload", choices=("upload", "ai_draft", "bia_questionnaire"))
    # The ir_onboarding_crew's draft_context_profile.json items, kept
    # for the confirmation modal's "research summary" section -- only
    # set when generation_source == "ai_draft".
    draft_research_items = me.ListField(me.DictField(), default=list)

    # A11 -- which flagged gaps (plans/resilience_gaps.py) the Plans &
    # BIA owner has accepted/acknowledged. Stored as the gap's own
    # "<service>|<issue>" text so it's stable even if the map is
    # re-extracted later.
    accepted_gaps = me.ListField(me.StringField(), default=list)

    # A12 -- final lock on the recovery-objectives register, separate
    # from resilience_map_status (A10): the map can be "approved" while
    # gaps are still outstanding, but the objectives register can't lock
    # until every gap found in A11 has been accepted.
    objectives_register_status = me.StringField(required=False, default="")

    created_at = me.DateTimeField(default=datetime.datetime.utcnow)

    meta = {"collection": "plans", "ordering": ["-created_at"]}
