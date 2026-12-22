"""
Shared data + card-building for the new-design preview's "Module admins"
step (Step 2, cards/interactivity_v2.py). No database yet for the
assignment itself (still read back out of the message on every click,
same as before) -- but "who" is now a real workspace member
(cards/slack_members_v2.py), not a mock name.
"""

MODULE_ADMINS = [
    # "bc" (Business Continuity) removed for now -- going to market with
    # just Cybersecurity and Privacy first; BC caused real BCP-upload
    # issues and will come back in a later stage (sir's call). The old
    # code is kept in git history to re-add from later -- see the
    # removal commit for exactly what this entry and its tuples looked
    # like beforehand.
    {"id": "cyber", "m": "Cybersecurity", "note": "Owns the threat map, IR drills and containment scoring"},
    {"id": "ot_ics", "m": "OT and ICS", "note": "Owns safety-first plant/OT response and containment"},
    {"id": "privacy", "m": "Privacy", "note": "Owns the 72-hour clock and regulator evidence"},
    # "plans_bia" (Plans & BIA owner) removed along with the BIA/BCP
    # upload feature it existed to own -- see the removal commit for
    # what this entry looked like before.
    # A13-A17 -- no separate module/owner for this: sir's call. Teams &
    # Roles coverage alerts (no backup, decline with no coverage, 24h/48h
    # silence, a leaver) go straight to the workspace's first admin
    # (workspaces.models.get_first_admin) instead of a 4th assignable role.
]

TOGGLEABLE_MODULES = ["cyber", "ot_ics", "privacy"]

# Display names (threats_v2_data.MODULES / threat_map_v2_data's module
# list use these exact strings) for each toggleable module id.
MODULE_ID_TO_NAME = {m["id"]: m["m"] for m in MODULE_ADMINS if m["id"] in TOGGLEABLE_MODULES}


def entitled_module_names(team_id: str) -> list | None:
    """Which modules (by display name, e.g. "Cybersecurity") this
    workspace is actually entitled to show Threat Mapping / Threat
    Profile / Teams / drill content for -- the same restriction
    build_admins_card's entitled_modules param already applies to the
    module TOGGLES, now applied everywhere else too (confirmed this was
    missing: those screens always showed all 4 modules regardless of
    plan). None means unrestricted -- unpaid, or onboarded before the
    paywall existed (entitled_modules defaults to []), same reasoning
    as build_admins_card's own docstring."""
    if not team_id:
        return None
    from workspaces.models import Workspace

    ws = Workspace.objects(team_id=team_id).first()
    if not ws or not ws.paid or not ws.entitled_modules:
        return None
    names = [MODULE_ID_TO_NAME[mid] for mid in ws.entitled_modules if mid in MODULE_ID_TO_NAME]
    return names or None


def _select_option(value: str, label: str) -> dict:
    return {"text": {"type": "plain_text", "text": label}, "value": value}


def read_current_state(message_blocks: list) -> dict:
    """
    Reconstructs {"assigned": {module_id: slack_user_id}, "expanded": module_id|None,
    "selected_modules": [module_id, ...]} from the message Slack just sent us.
    """
    assigned = {}
    expanded = None
    selected_modules = []

    for block in message_blocks or []:
        block_id = block.get("block_id", "")
        if block_id.startswith("admin_") and "__" in block_id:
            prefix, code = block_id.split("__", 1)
            mod_id = prefix.removeprefix("admin_")
            if code != "unset":
                assigned[mod_id] = code
        elif block_id.startswith("adminexpand_"):
            expanded = block_id.removeprefix("adminexpand_")
        elif block_id == "admin_module_toggle":
            accessory = block.get("accessory") or {}
            if accessory.get("type") == "checkboxes":
                selected_modules = [opt["value"] for opt in accessory.get("initial_options", [])]

    return {"assigned": assigned, "expanded": expanded, "selected_modules": selected_modules}


def _admin_row(mod: dict, assigned_code: str | None, expanded: str | None, people: list, by_code: dict, current_user_id: str) -> list:
    mod_id = mod["id"]
    blocks = []

    if assigned_code:
        if assigned_code.startswith("invited:"):
            # Recorded via "Invite by email" -- not a real Slack member
            # yet, so there's no one to DM. Honest label: the admin still
            # has to invite them into Slack themselves (a bot can't send
            # workspace invites -- confirmed live, "not_allowed_token_type").
            name, _, email = assigned_code.removeprefix("invited:").partition("|")
            person_label = name + (f" ({email})" if email else "")
            note = "Invited by email · add them to Slack, then Change to assign for real"
        else:
            person = by_code.get(assigned_code)
            person_label = person["n"] if person else f"<@{assigned_code}>"
            note = "You" if assigned_code == current_user_id else "Notified via DM"
        blocks.append(
            {
                "type": "section",
                "block_id": f"admin_{mod_id}__{assigned_code}",
                "text": {"type": "mrkdwn", "text": f":white_check_mark: *{mod['m']}*\n{person_label} · _{note}_"},
                "accessory": {
                    "type": "overflow",
                    "action_id": "v2_admin_overflow",
                    "options": [
                        {"text": {"type": "plain_text", "text": "Change"}, "value": f"{mod_id}:change"},
                        {"text": {"type": "plain_text", "text": "Remove"}, "value": f"{mod_id}:remove"},
                    ],
                },
            }
        )
        return blocks

    blocks.append(
        {
            "type": "section",
            "block_id": f"admin_{mod_id}__unset",
            "text": {"type": "mrkdwn", "text": f"*{mod['m']}*\n{mod['note']}"},
            "accessory": {
                "type": "button",
                "text": {"type": "plain_text", "text": "Assign", "emoji": True},
                "action_id": "v2_admin_assign_open",
                "value": mod_id,
            },
        }
    )

    if expanded == mod_id:
        blocks.append(
            {
                "type": "context",
                "elements": [{"type": "mrkdwn", "text": f"*Who runs {mod['m']}?*"}],
            }
        )
        blocks.append(
            {
                "type": "actions",
                "elements": [
                    {
                        "type": "button",
                        "text": {"type": "plain_text", "text": ":bust_in_silhouette: Myself", "emoji": True},
                        "action_id": "v2_admin_pick_self",
                        "value": mod_id,
                    }
                ],
            }
        )
        # Clicking a person directly assigns them -- no separate confirm
        # step. Mistakes are fixed via the "..." Change option on the
        # confirmed row, which reopens this same picker.
        others = [p for p in people if p["i"] != current_user_id]
        if others:
            blocks.append(
                {
                    "type": "actions",
                    "block_id": f"adminexpand_{mod_id}",
                    "elements": [
                        {
                            "type": "button",
                            "text": {"type": "plain_text", "text": p["n"].split()[0], "emoji": True},
                            # Unique per button -- Slack rejects multiple
                            # elements in the same block sharing one action_id
                            # (confirmed live: this exact bug just froze the
                            # picker instead of opening).
                            "action_id": f"v2_admin_pick_person__{p['i']}",
                            "value": f"{mod_id}:{p['i']}",
                        }
                        for p in others
                    ],
                }
            )
        else:
            blocks.append(
                {"type": "context", "elements": [{"type": "mrkdwn", "text": "_No one else in this workspace yet to delegate to._"}]}
            )
        blocks.append(
            {
                "type": "actions",
                "elements": [
                    {
                        "type": "button",
                        "text": {"type": "plain_text", "text": ":email: Invite by email", "emoji": True},
                        "action_id": "v2_admin_invite_email",
                        "value": mod_id,
                    },
                    {
                        "type": "button",
                        "text": {"type": "plain_text", "text": "Cancel", "emoji": True},
                        "action_id": "v2_admin_cancel",
                        "value": mod_id,
                    },
                ],
            }
        )

    return blocks


_MODULE_ICON = {"cyber": ":shield:", "ot_ics": ":gear:", "privacy": ":lock:"}
_MODULE_BLURB = {
    "cyber": "Threat drills, containment and cyber-resilient recovery",
    "ot_ics": "Safety-first plant response, OT/ICS containment",
    "privacy": "72-hour regulator clock, breach evidence and data rights",
}


_MODULE_IMAGE_ICON = {"cyber": "shield", "ot_ics": "gear", "privacy": "lock"}

# "SCORED ON" tags shown under each module box -- (text, emphasized).
# Emphasized tags are the ones that currently drive real scoring logic
# (RTO/RPO/MTPOD and the containment/detection clocks); the rest are
# shown as plain, less prominent tags.
_MODULE_TAGS = {
    "cyber": [("Detect → contain", True), ("Clean rebuild time", True), ("Immutable backup check", False), ("RTO · RPO", False)],
    "ot_ics": [("Safety interlock", True), ("Plant downtime", True), ("OT segmentation", False)],
    "privacy": [("Notification clock", True), ("Detect → contain", True), ("Forensic preservation", False), ("Data-subject impact", False)],
}

# Testing-team feedback: the module boxes weren't informative enough --
# an abstract one-line blurb plus bare "SCORED ON" tags with no context
# didn't tell a first-time admin what a drill in this module actually
# looks like. A concrete illustrative example (clearly marked "e.g." --
# not a promise of the exact content generated, since that's real AI
# output specific to each org's threat profile) and a plain-English
# "covers" line make the abstract blurb concrete.
_MODULE_EXAMPLE = {
    "cyber": "e.g. Ransomware encrypts your finance servers overnight",
    "ot_ics": "e.g. A plant control system is remotely tampered with",
    "privacy": "e.g. A vendor exposes customer records in a breach",
}

_MODULE_COVERS = {
    "cyber": "Covers: ransomware, data breach, DDoS, insider threat",
    "ot_ics": "Covers: plant/grid tampering, safety-system failure, OT isolation",
    "privacy": "Covers: breach notification, data-subject rights, regulator reporting",
}

# Shown once, under the subtitle -- explains what "SCORED ON" means in
# plain words instead of leaving the admin to guess from short tag
# labels alone.
MODULE_SCORED_ON_NOTE = (
    "\"SCORED ON\" is what we actually measure in a drill -- how fast you detect and "
    "contain an incident and how cleanly you recover, not just whether someone noticed."
)


def _ot_addon_upgrade_block(team_id: str) -> dict | None:
    """Shown only to an already-paid Program workspace that hasn't
    bought the OT and ICS add-on yet -- the add-on's "Continue to
    payment" button otherwise only ever existed on the paywall card
    (cards/paywall_v2.py), which a workspace never sees again once
    Program unlocks the real Command Center. Confirmed this was a real
    gap: there was no way at all to start that purchase after the
    initial payment."""
    if not team_id:
        return None
    from workspaces.models import Workspace

    ws = Workspace.objects(team_id=team_id).first()
    if not ws or not ws.paid or ws.plan_key != "program" or "ot_ics" in (ws.entitled_modules or []):
        return None

    from django.conf import settings

    from .signed_links import sign_checkout_params

    signed = sign_checkout_params({"team_id": team_id, "plan": "ot_addon"})
    url = f"{settings.BACKEND_URL}/api/billing/slack-checkout?{signed}"
    return {
        "type": "section",
        "text": {
            "type": "mrkdwn",
            "text": ":gear: *Want OT and ICS too?* Add it to your Program plan -- $1,499/year.",
        },
        "accessory": {
            "type": "button",
            "text": {"type": "plain_text", "text": "Add OT and ICS", "emoji": True},
            "action_id": "v2_admin_ot_addon_upgrade",
            "url": url,
            "style": "primary",
        },
    }


def build_admins_card(state: dict, people: list, current_user_id: str, entitled_modules: list | None = None, team_id: str = "") -> dict:
    """Rendered with the header/heading/module-box visuals as a real
    image (sir's "Select your modules" design) -- the actual toggle
    still has to be a real Slack checkboxes element underneath it
    (same reasoning as every other card with a genuine per-item click
    target), re-rendered with the CURRENT on/off state every time.

    entitled_modules: which of TOGGLEABLE_MODULES this workspace actually
    paid for (cards/paywall_v2.py + billing/webhooks.py) -- an Essentials
    buyer who only paid for "cyber" shouldn't be able to toggle on the
    other 3. None/empty means unrestricted, so workspaces that onboarded
    before the paywall existed (Workspace.entitled_modules defaults to
    []) aren't retroactively locked out of modules they already had."""
    from django.conf import settings

    from .module_select_card_image import get_module_select_card_image_url

    selected_modules = state.get("selected_modules") or ["cyber", "ot_ics", "privacy"]
    allowed = set(entitled_modules) if entitled_modules else set(TOGGLEABLE_MODULES)
    toggleable = [mod for mod in MODULE_ADMINS if mod["id"] in TOGGLEABLE_MODULES and mod["id"] in allowed]
    picked_count = sum(1 for mod in toggleable if mod["id"] in selected_modules)

    image_modules = [
        (
            _MODULE_IMAGE_ICON.get(mod["id"], "shield"),
            mod["m"],
            _MODULE_BLURB.get(mod["id"], mod["note"]),
            mod["id"] in selected_modules,
            _MODULE_TAGS.get(mod["id"], []),
            _MODULE_EXAMPLE.get(mod["id"], ""),
            _MODULE_COVERS.get(mod["id"], ""),
        )
        for mod in toggleable
    ]
    image_url = get_module_select_card_image_url(
        settings.BACKEND_URL,
        image_modules,
        picked_count,
        len(toggleable),
        "",
        single_module=len(toggleable) <= 1,
        scored_on_note=MODULE_SCORED_ON_NOTE,
    )
    ot_addon_block = _ot_addon_upgrade_block(team_id)

    # With exactly one entitled module (Essentials/Single drill -- buyer
    # already picked their one module at checkout), there's nothing to
    # actually toggle: showing a checkbox they can't meaningfully
    # uncheck (it'd just leave them with zero modules) only looks like
    # a choice that isn't real. Only show the toggle row when there's
    # more than one to choose between (e.g. Program's 3).
    module_toggle_block = (
        {
            "type": "section",
            "block_id": "admin_module_toggle",
            "text": {"type": "mrkdwn", "text": "*Turn modules on/off:*"},
            "accessory": {
                "type": "checkboxes",
                "action_id": "v2_admin_toggle_modules",
                "options": [
                    {"text": {"type": "plain_text", "text": f"{_MODULE_ICON.get(mod['id'], '')} {mod['m']}", "emoji": True}, "value": mod["id"]}
                    for mod in toggleable
                ],
                **(
                    {
                        "initial_options": [
                            {"text": {"type": "plain_text", "text": f"{_MODULE_ICON.get(mod['id'], '')} {mod['m']}", "emoji": True}, "value": mod["id"]}
                            for mod in toggleable if mod["id"] in selected_modules
                        ]
                    }
                    if picked_count
                    else {}
                ),
            },
        }
        if len(toggleable) > 1
        else None
    )

    # Who runs each selected module (Assign/Change an admin, including
    # "Invite by email" for someone not in Slack yet) -- _admin_row was
    # built for exactly this but was never actually wired into this
    # card's blocks (confirmed: grepped the whole codebase, nothing
    # called it). That's the real reason the "Invite by email" button
    # was unreachable -- not a permissions or display issue, the
    # section itself just never rendered.
    by_code = {p["i"]: p for p in people}
    assigned = state.get("assigned") or {}
    expanded = state.get("expanded")
    admin_blocks: list = []
    active_modules = [mod for mod in toggleable if mod["id"] in selected_modules] or toggleable
    if active_modules:
        admin_blocks.append({"type": "context", "elements": [{"type": "mrkdwn", "text": "*Who runs each module:*"}]})
        for mod in active_modules:
            admin_blocks.extend(_admin_row(mod, assigned.get(mod["id"]), expanded, people, by_code, current_user_id))
        admin_blocks.append({"type": "divider"})

    blocks = [
        {"type": "image", "image_url": image_url, "alt_text": "Select your modules"},
        *([module_toggle_block, {"type": "divider"}] if module_toggle_block else []),
        *admin_blocks,
        *([ot_addon_block, {"type": "divider"}] if ot_addon_block else []),
        {
            "type": "actions",
            "elements": [
                {
                    "type": "button",
                    "text": {"type": "plain_text", "text": ":rocket: Continue", "emoji": True},
                    "action_id": "v2_admins_done",
                    "value": "next",
                    "style": "primary",
                }
            ],
        },
    ]

    return {"blocks": blocks}
