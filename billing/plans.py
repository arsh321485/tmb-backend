PLANS = {
    "essentials": {
        "name": "Essentials",
        "amount": 39900,
        "currency": "usd",
        "mode": "payment",
    },
    "program": {
        "name": "Program",
        "amount": 249900,
        "currency": "usd",
        "mode": "subscription",
        "interval": "year",
    },
    "ot_addon": {
        "name": "OT and ICS add-on",
        "amount": 149900,
        "currency": "usd",
        "mode": "subscription",
        "interval": "year",
    },
    "single_drill": {
        "name": "Single drill",
        "amount": 14900,
        "currency": "usd",
        "mode": "payment",
    },
}

# Which cards.admins_v2_data.MODULE_ADMINS ids each plan entitles a
# workspace to, straight from pricing.html's own copy:
# - Essentials: "Any one module: Cybersecurity or Data Protection" --
#   buyer picks exactly 1 (see PLANS_REQUIRING_MODULE_PICK). Business
#   Continuity removed from the module lineup for now (BCP-upload
#   issues; sir's call to re-add it in a later stage).
# - Program: "Cybersecurity and Data Protection" -- fixed set, does NOT
#   include OT and ICS.
# - OT and ICS add-on: "Add plant, grid and pipeline drills to Program"
#   -- only makes sense stacked on an existing paid Program; adds just
#   ot_ics (requires Program already purchased, enforced in
#   billing/views.py::slack_checkout_redirect).
# - Single drill: same "one module" shape as Essentials -- buyer picks 1.
PLAN_FIXED_MODULES = {
    "program": ["cyber", "privacy"],
    "ot_addon": ["ot_ics"],
}

# Plans where the buyer must pick exactly one module at purchase time
# (passed through as Stripe Checkout metadata, read back in the webhook).
PLANS_REQUIRING_MODULE_PICK = ["essentials", "single_drill"]
