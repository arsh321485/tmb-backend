"""
Shared data + card-building for the new-design preview's "Organizational
threats" step (cards/blocks_v2/02-org-threats.json). Kept as code (not
just static JSON) so the criticality dropdown, and the "+ Add a threat
we missed" inline form, can actually respond -- matches the same
taxonomy as the new design mockup (new slack design/js/data.js).

No database involved -- this is still a design-review demo, not real
backend logic. All current state (each threat's criticality, any
custom threats added, whether the add-threat form is open and what's
picked in it) is read back out of the message Slack sends us on every
click (payload["message"]["blocks"]), not stored anywhere -- good
enough for a click-through demo, and avoids building real persistence
before sir has approved the design at all.
"""

import json

THREATS = [
    {
        "key": "ext", "module": "Cybersecurity", "icon": ":shield:",
        "label": "External attacker", "incidents": 2,
        "why": "Healthcare is the most-targeted ransomware sector, and your clinical systems run on a cloud EHR with a third-party claims processor attached.",
        "default_crit": "Critical",
    },
    {
        "key": "ins", "module": "Cybersecurity", "icon": ":shield:",
        "label": "Insider", "incidents": 1,
        "why": "4,200 staff with broad access to patient records — leaver and negligent-sharing exposure scales with headcount.",
        "default_crit": "High",
    },
    {
        "key": "breach", "module": "Privacy", "icon": ":lock:",
        "label": "Personal-data breach", "incidents": 2,
        "why": "Special-category health data under GDPR: a single misconfigured export is notifiable within 72 hours.",
        "default_crit": "Critical",
    },
    {
        "key": "rights", "module": "Privacy", "icon": ":lock:",
        "label": "Data-subject rights", "incidents": 1,
        "why": "Patient-facing services at this scale attract coordinated subject-access campaigns.",
        "default_crit": "Med",
    },
]

MODULES = ["Cybersecurity", "Privacy", "OT and ICS"]

# Threats an admin can add if the generated profile missed something --
# same catalog as the mockup (new slack design/js/data.js's extraThreats).
EXTRA_THREATS = {
    "Cybersecurity": ["Supply-chain compromise", "Denial of service", "Nation-state intrusion", "OT / medical-device attack"],
    "Privacy": ["Cross-border transfer failure", "Consent & lawful-basis failure", "Retention breach"],
    "OT and ICS": ["Compromised PLC/SCADA", "Unsafe automated shutdown", "Safety-interlock failure"],
}

CRIT_OPTIONS = ["Critical", "High", "Med", "Dropped"]
CRIT_EMOJI = {"Critical": "🟫", "High": "🟥", "Med": "🟨", "Dropped": "⬜"}
ADD_CRIT_CHOICES = ["Critical", "High", "Med"]  # a newly added threat can't start "Dropped"


def _select_option(value: str, label: str | None = None) -> dict:
    return {"text": {"type": "plain_text", "text": label or value}, "value": value}


def _threat_block(block_id: str, label: str, module: str, incidents, why: str, current_crit: str) -> dict:
    emoji = CRIT_EMOJI[current_crit]
    body = "_Dropped — won't be part of this test._" if current_crit == "Dropped" else f"_{why}_"
    return {
        "type": "section",
        "block_id": block_id,
        "text": {
            "type": "mrkdwn",
            "text": f"{emoji} *{label}* — {current_crit}\n{body}",
        },
    }


def read_current_state(message_blocks: list) -> dict:
    """
    Reconstructs {"fixed": {key: crit}, "custom": [...], "form": {...}|None}
    from the message Slack just sent us.
    """
    message_blocks = message_blocks or []
    fixed = {}
    custom = []
    form = None
    active_module = MODULES[0]
    active_crit = None
    active_threat = None
    active_incident = None
    active_cause = None
    active_phase = None
    active_scenario = None

    for block in message_blocks:
        block_id = block.get("block_id", "")

        if block_id.startswith("threatmodule|"):
            active_module = block_id.removeprefix("threatmodule|")

        elif block_id.startswith("threatcrit|"):
            active_crit = block_id.removeprefix("threatcrit|")

        elif block_id.startswith("threattab|"):
            active_threat = block_id.removeprefix("threattab|")

        elif block_id.startswith("threatinc|"):
            active_incident = block_id.removeprefix("threatinc|")

        elif block_id.startswith("threatcause|"):
            active_cause = block_id.removeprefix("threatcause|")

        elif block_id.startswith("threatphase|"):
            active_phase = block_id.removeprefix("threatphase|")

        elif block_id.startswith("threatscenario|"):
            active_scenario = block_id.removeprefix("threatscenario|")

        elif block_id.startswith("threat_"):
            key = block_id.removeprefix("threat_")
            option = block.get("accessory", {}).get("initial_option", {})
            fixed[key] = option.get("value", "")

        elif block_id.startswith("customthreat|"):
            _, module, label = block_id.split("|", 2)
            option = block.get("accessory", {}).get("initial_option", {})
            custom.append({"module": module, "label": label, "crit": option.get("value", "")})

        elif block_id == "add_form_module":
            option = block.get("accessory", {}).get("initial_option") or {}
            form = form or {}
            form["module"] = option.get("value", MODULES[0])

        elif block_id == "add_form_threat":
            option = block.get("accessory", {}).get("initial_option") or {}
            form = form or {}
            form["threat"] = option.get("value", "")

        elif block_id == "add_form_crit":
            form = form or {}
            chosen = None
            for el in block.get("elements", []):
                if el.get("style") == "primary":
                    chosen = el.get("value")
            form["crit"] = chosen

    return {
        "fixed": fixed, "custom": custom, "form": form, "active_module": active_module,
        "active_crit": active_crit, "active_threat": active_threat, "active_incident": active_incident,
        "active_cause": active_cause, "active_phase": active_phase, "active_scenario": active_scenario,
    }


def _add_form_blocks(form: dict, custom: list, modules: list | None = None) -> list:
    modules = modules or MODULES
    module = form.get("module") or modules[0]
    threat = form.get("threat")
    crit = form.get("crit")
    # Same as the mockup (flow-cards.jsx line 154): don't offer a threat
    # that's already been added for this module -- no duplicates.
    already_added = {c["label"] for c in custom if c["module"] == module}
    threat_options = [t for t in EXTRA_THREATS.get(module, []) if t not in already_added]

    blocks = [
        {"type": "divider"},
        {
            "type": "section",
            "block_id": "add_form_module",
            "text": {"type": "mrkdwn", "text": "*Module*"},
            "accessory": {
                "type": "static_select",
                "action_id": "v2_threat_add_module_select",
                "initial_option": _select_option(module),
                "options": [_select_option(m) for m in modules],
            },
        },
        {
            "type": "section",
            "block_id": "add_form_threat",
            "text": {"type": "mrkdwn", "text": "*Threat*"},
            "accessory": {
                "type": "static_select",
                "action_id": "v2_threat_add_threat_select",
                "initial_option": _select_option(threat) if threat else {
                    "text": {"type": "plain_text", "text": "Select a threat…"}, "value": "__none__"
                },
                "options": (
                    [{"text": {"type": "plain_text", "text": "Select a threat…"}, "value": "__none__"}]
                    if not threat else []
                ) + [_select_option(t) for t in threat_options],
            },
        },
        {
            "type": "actions",
            "block_id": "add_form_crit",
            "elements": [
                {
                    "type": "button",
                    "text": {"type": "plain_text", "text": c, "emoji": True},
                    "action_id": f"v2_threat_add_crit__{c}",
                    "value": c,
                    **({"style": "primary"} if c == crit else {}),
                }
                for c in ADD_CRIT_CHOICES
            ],
        },
        {
            "type": "actions",
            "elements": [
                {
                    "type": "button",
                    "text": {"type": "plain_text", "text": "+ Add threat", "emoji": True},
                    "action_id": "v2_threat_add_confirm",
                    "value": "confirm",
                    "style": "primary",
                },
                {
                    "type": "button",
                    "text": {"type": "plain_text", "text": "Cancel", "emoji": True},
                    "action_id": "v2_threat_add_cancel",
                    "value": "cancel",
                },
            ],
        },
    ]
    return blocks


def build_org_threats_card(state: dict, profile: dict | None = None, team_id: str = "") -> dict:
    """
    state: {"fixed": {key: crit}, "custom": [{"module","label","crit"}],
    "form": {"module","threat","crit"} | None}.

    profile: the real Organization Details answers (Step "Organization
    Details") -- shown as context tags at the top so it's clear these
    threats were generated FROM what the admin just entered, not from a
    fixed mockup company. Workforce size / tech estate aren't collected
    yet (no fields for them on that step), so those tags are omitted
    until that's added rather than showing fake placeholder numbers.

    team_id: A18 -- re-ranks THREATS against the real resilience map
    (plans/threat_ranking.py) instead of the fixed sample criticality/
    "why" text, when a real plan exists for this workspace.
    """
    threats = THREATS
    using_dynamic_profile = False
    if team_id:
        from .models_v2 import OrgThreatProfile

        approved_profile = OrgThreatProfile.objects(team_id=team_id, status="approved").first()
        threats = approved_profile.threats if approved_profile else THREATS
        using_dynamic_profile = approved_profile is not None

    from .admins_v2_data import entitled_module_names

    modules = entitled_module_names(team_id) or MODULES
    # Restricts every count/tab below to the entitled modules too --
    # otherwise an Essentials/cyber-only workspace would still see
    # Privacy/BC/OT threats counted into "total kept" even with their
    # tabs hidden.
    threats = [t for t in threats if t["module"] in modules]
    active_module = state.get("active_module")
    if active_module not in modules:
        active_module = None

    fixed_state = state.get("fixed", {})
    custom = state.get("custom", [])
    form = state.get("form")

    fixed_kept = [t for t in threats if fixed_state.get(t["key"], t["default_crit"]) != "Dropped"]
    custom_kept = [c for c in custom if c["crit"] != "Dropped"]
    total_kept = len(fixed_kept) + len(custom_kept)

    counts = {"Critical": 0, "High": 0, "Med": 0, "Dropped": 0}
    for t in threats:
        counts[fixed_state.get(t["key"], t["default_crit"])] += 1
    for c in custom:
        counts[c["crit"]] += 1

    # Rendered as a real image (sir's design) -- logo+badge, title,
    # intro paragraph, severity bar+legend, and the Sector/Region/
    # Regulation/By-Module stat tiles. The module tabs, criticality
    # tabs, and every threat row below all stay real Slack elements --
    # see threat_map_header_card_image.py's own docstring.
    from django.conf import settings

    from .threat_map_header_card_image import get_threat_map_header_image_url

    _module_short = {"Cybersecurity": "Cyber", "Privacy": "Privacy", "OT and ICS": "OT/ICS"}
    module_bits = []
    for module in modules:
        mod_fixed_count = [t for t in threats if t["module"] == module]
        mod_custom_count = [c for c in custom if c["module"] == module]
        mod_kept_count = len([t for t in mod_fixed_count if fixed_state.get(t["key"], t["default_crit"]) != "Dropped"]) + \
            len([c for c in mod_custom_count if c["crit"] != "Dropped"])
        module_bits.append(f"{_module_short.get(module, module)} {mod_kept_count}")
    module_summary = " · ".join(module_bits)

    sector = profile.get("industry", "") if profile else ""
    region_text = " · ".join(profile.get("regions") or []) if profile else ""
    regulation_text = " · ".join(profile.get("regulations") or []) if profile else ""

    image_url = get_threat_map_header_image_url(
        settings.BACKEND_URL, total_kept, counts, sector, region_text, regulation_text, module_summary
    )
    blocks = [{"type": "image", "image_url": image_url, "alt_text": "Organizational threats"}]

    # Strict step-by-step disclosure (sir's call): nothing below a level
    # shows until that level has been explicitly clicked -- no
    # auto-selecting "the first one" so the card doesn't dump every level
    # on screen before the admin has actually drilled in.
    module_icon = {"Cybersecurity": ":shield:", "Privacy": ":lock:", "OT and ICS": ":gear:"}

    # Sub-tabs like the Teams card's tier tabs -- one module shown at a
    # time instead of both stacked, each tab labeled with its own kept count.
    blocks.append({"type": "divider"})
    tab_elements = []
    for module in modules:
        mod_fixed = [t for t in threats if t["module"] == module]
        mod_custom = [c for c in custom if c["module"] == module]
        mod_kept = len([t for t in mod_fixed if fixed_state.get(t["key"], t["default_crit"]) != "Dropped"]) + \
            len([c for c in mod_custom if c["crit"] != "Dropped"])
        tab_elements.append(
            {
                "type": "button",
                "text": {"type": "plain_text", "text": f"{module_icon.get(module, '')} {module} ({mod_kept})", "emoji": True},
                "action_id": f"v2_threat_module_tab__{module}",
                "value": module,
                **({"style": "primary"} if module == active_module else {}),
            }
        )
    blocks.append({"type": "actions", "block_id": f"threatmodule|{active_module or ''}", "elements": tab_elements})
    blocks.append({"type": "divider"})

    # All threats (fixed + custom) for the active module, each carrying
    # its own effective criticality -- drives both the criticality tab row
    # and the threat-name tab row below it.
    mod_fixed = [t for t in threats if t["module"] == active_module]
    # The old local "+ Add a threat we missed" mechanism (per-message
    # state, never persisted) is only for the legacy fixed-4 screen --
    # once an org has an approved dynamic profile, adding/removing a
    # threat happens on the Threat Approval tab instead, so it stays
    # the one source of truth instead of having two separate lists.
    mod_custom_list = [] if using_dynamic_profile else [c for c in custom if c["module"] == active_module]
    mod_items = [
        {
            "key": t["key"],
            "label": t["label"],
            "crit": fixed_state.get(t["key"], t["default_crit"]),
            "custom": False,
            "why": t["why"],
            "business_impact": t.get("business_impact", ""),
        }
        for t in mod_fixed
    ] + [
        {
            "key": f"custom:{c['label']}",
            "label": c["label"],
            "crit": c["crit"],
            "custom": True,
            "why": "Added by you — no scenarios generated yet.",
            "business_impact": c.get("business_impact", ""),
        }
        for c in mod_custom_list
    ]

    # Criticality tabs -- only ones that actually have a threat in them,
    # so there's never a dead empty tab to click into.
    present_crits = [c for c in CRIT_OPTIONS if any(i["crit"] == c for i in mod_items)]
    active_crit = state.get("active_crit")
    if active_crit not in present_crits:
        active_crit = None

    if present_crits:
        crit_tab_elements = [
            {
                "type": "button",
                "text": {"type": "plain_text", "text": f"{CRIT_EMOJI[c]} {c} ({sum(1 for i in mod_items if i['crit'] == c)})", "emoji": True},
                "action_id": f"v2_threat_crit_tab__{c}",
                "value": c,
                **({"style": "primary"} if c == active_crit else {}),
            }
            for c in present_crits
        ]
        blocks.append({"type": "actions", "block_id": f"threatcrit|{active_crit or ''}", "elements": crit_tab_elements})

    items_in_crit = [i for i in mod_items if i["crit"] == active_crit] if active_crit else []

    # Threat-name tabs -- "External attacker" / "Insider" etc, side by
    # side instead of stacked. Selecting one shows its details right away
    # below, no extra "Open" click.
    active_threat = state.get("active_threat")
    if not any(i["key"] == active_threat for i in items_in_crit):
        active_threat = None

    if items_in_crit:
        blocks.append({"type": "context", "elements": [{"type": "mrkdwn", "text": "`THREAT`"}]})
        threat_tab_elements = [
            {
                "type": "button",
                "text": {"type": "plain_text", "text": i["label"], "emoji": True},
                "action_id": f"v2_threat_name_tab__{i['key']}",
                "value": i["key"],
                **({"style": "primary"} if i["key"] == active_threat else {}),
            }
            for i in items_in_crit
        ]
        blocks.append({"type": "actions", "block_id": f"threattab|{active_threat or ''}", "elements": threat_tab_elements})

    active_item = next((i for i in items_in_crit if i["key"] == active_threat), None)
    if active_item:
        if active_item["crit"] == "Dropped":
            blocks.append({"type": "section", "text": {"type": "mrkdwn", "text": "_Dropped — won't be part of this test._"}})
        else:
            mapped_services = []

            # Rendered as a real image (sir's design) -- the threat's own
            # read-only detail (why it's critical, impact, mapped real
            # services). No logo/badge of its own -- it's an embedded
            # content box under the real tabs above, not a full card.
            from django.conf import settings

            from .threat_drilldown_card_image import get_threat_detail_image_url

            detail_image_url = get_threat_detail_image_url(
                settings.BACKEND_URL, active_item["label"], active_item.get("why", ""), active_item.get("business_impact", ""), mapped_services,
                crit=active_item["crit"],
            )
            blocks.append({"type": "image", "image_url": detail_image_url, "alt_text": active_item["label"]})

            # Incident tabs, reusing the same real taxonomy the later
            # Threat map step already has (same threat IDs) -- shown
            # immediately, no extra click, causes listed straight under
            # the selected incident (the deepest level, so no tab needed).
            raw_key = active_item["key"]
            incidents = []
            incident_generation_failed = False
            if using_dynamic_profile and not active_item["custom"]:
                # AI-generated (or admin-added on the Threat Approval tab)
                # threats aren't in the old fixed THREAT_MAP taxonomy --
                # generate (and cache) this one's incident/cause tree
                # instead of looking it up there.
                from .threat_profile_review_v2 import ensure_threat_map

                incidents = ensure_threat_map(team_id, raw_key)
                if incidents is None:
                    incident_generation_failed = True
                    incidents = []
            elif not active_item["custom"]:
                from .threat_map_v2_data import _find_threat

                taxonomy_threat = _find_threat(active_module, raw_key)
                incidents = taxonomy_threat["incidents"] if taxonomy_threat else []

            if incidents:
                active_incident = state.get("active_incident")
                if not any(inc["id"] == active_incident for inc in incidents):
                    active_incident = None

                blocks.append({"type": "context", "elements": [{"type": "mrkdwn", "text": "`INCIDENT`"}]})
                inc_tab_elements = [
                    {
                        "type": "button",
                        "text": {"type": "plain_text", "text": inc["name"], "emoji": True},
                        "action_id": f"v2_threat_incident_tab__{inc['id']}",
                        "value": inc["id"],
                        **({"style": "primary"} if inc["id"] == active_incident else {}),
                    }
                    for inc in incidents
                ]
                blocks.append({"type": "actions", "block_id": f"threatinc|{active_incident or ''}", "elements": inc_tab_elements})

                selected_incident = next((inc for inc in incidents if inc["id"] == active_incident), None)
                if selected_incident and selected_incident["causes"]:
                    causes = selected_incident["causes"]
                    # Cause tabs removed from here (sir's call) -- Threat
                    # Profile now stops at Incident; Cause gets picked on
                    # Step 6 · Configure Test instead, same pattern
                    # Phase/Scenario already use (auto-default here,
                    # real picker lives in Configure Test).
                    active_cause = state.get("active_cause")
                    if not any(c["id"] == active_cause for c in causes):
                        active_cause = causes[0]["id"] if causes else None

                    # Causes + "Build scenario" shown straight under the
                    # Incident (sir's call) -- no separate TestMyPlan tab
                    # to click through to any more; testing an incident
                    # happens right here on Threat Mapping. Every Cause is
                    # listed for visibility only (nothing to click on
                    # them individually), and one button runs all of them
                    # together as a single combined drill
                    # (cards/incident_test_v2.py).
                    blocks.append({"type": "divider"})
                    # Rendered as a real image (sir's design) -- the
                    # causes list is read-only here (nothing to click on
                    # any one cause individually; "Build scenario" below
                    # runs all of them together), so it's safe to bake in.
                    from django.conf import settings

                    from .threat_drilldown_card_image import get_incident_causes_image_url

                    causes_image_url = get_incident_causes_image_url(
                        settings.BACKEND_URL, selected_incident["name"], [c["name"] for c in causes]
                    )
                    blocks.append({"type": "image", "image_url": causes_image_url, "alt_text": selected_incident["name"]})

                    # Whether a combined scenario already exists for this
                    # exact Incident (same lookup incident_test_v2.py's
                    # get_or_generate_incident_scenario uses) -- if so,
                    # offer a way straight back to it instead of only
                    # "Build scenario" (which just returns the same
                    # existing one anyway, but with no indication one
                    # already exists until clicked).
                    existing_scenario = None
                    if team_id:
                        from .models_v2 import GeneratedScenario

                        scenario_qs = GeneratedScenario.objects(
                            team_id=team_id, module=active_module, threat_id=raw_key,
                            incident_id=selected_incident["id"], cause_id="",
                        )
                        # Prefer an approved/run scenario over "latest
                        # created" -- a safety net for leftover duplicate
                        # docs from before cards/incident_test_v2.py's
                        # get_or_generate_incident_scenario started
                        # claiming one doc per incident atomically; without
                        # this, an admin who approved and fully ran an
                        # EARLIER duplicate could come back here and see a
                        # newer, never-approved one instead.
                        existing_scenario = (
                            scenario_qs.filter(status="approved").order_by("-created_at").first()
                            or scenario_qs.order_by("-created_at").first()
                        )

                    scenario_action_elements = []
                    if existing_scenario:
                        scenario_action_elements.append(
                            {
                                "type": "button",
                                "text": {"type": "plain_text", "text": ":eyes: View scenario", "emoji": True},
                                "action_id": "v2_cfgtest_view_scenario",
                                "value": str(existing_scenario.id),
                                "style": "primary",
                            }
                        )
                    scenario_action_elements.append(
                        {
                            "type": "button",
                            "text": {"type": "plain_text", "text": ":sparkles: Build scenario" if not existing_scenario else "↻ Rebuild scenario", "emoji": True},
                            "action_id": "v2_cfgtest_run_incident",
                            "value": json.dumps(
                                {
                                    "module": active_module,
                                    "threat_key": raw_key,
                                    "incident_id": selected_incident["id"],
                                    "breadcrumb": {
                                        "module": active_module,
                                        "crit": active_crit,
                                        "threat": active_item["label"],
                                        "incident": selected_incident["name"],
                                    },
                                }
                            ),
                            **({"style": "danger"} if not existing_scenario else {}),
                        }
                    )
                    blocks.append({"type": "actions", "elements": scenario_action_elements})
            elif not active_item["custom"]:
                message = (
                    "_Couldn't generate incidents for this threat -- the AI provider didn't respond. Try again._"
                    if incident_generation_failed
                    else "_No incidents mapped for this threat yet._"
                )
                blocks.append({"type": "context", "elements": [{"type": "mrkdwn", "text": message}]})

    blocks.append({"type": "divider"})

    if form is not None and not using_dynamic_profile:
        blocks.extend(_add_form_blocks(form, custom, modules))

    return {"blocks": blocks}
