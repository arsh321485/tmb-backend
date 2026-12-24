"""
Renders the Scenario Review screen's read-only content as one real
PNG -- the chain header (Threat / Incident / Cause, one per column),
the Approved pill, the "Decision cards" title, and every inject in the
active phase as its own bordered card: a big sequence number, the
title and owner on top, then INJECT and DECISION underneath with every
option's full text and its Best/Partial/Poor score badge (best
highlighted). Matches sir's "decision-cards.html" redesign (light
cards, red left accent, teal "best" highlight) -- same template-code
approach as the other cards.

Nothing on this screen is a per-item click target BEFORE a scenario
goes live -- this is the exercise lead reviewing the AI's draft output,
not the live drill itself (cards/ai_drill_v2.py fires the real
decisions later, with real clickable letter buttons, once this has
been approved). So the whole inject list here is safe to bake into one
image. Only the Phase tabs and the Approve/Continue/regenerate buttons
stay real Slack elements underneath it.

The "Consequences" tab (a packed, paginated list of consequence-only
injects) is NOT covered by this image -- it keeps its existing plain
text blocks, since its pagination logic is a separate concern from the
phase-by-phase inject review this image covers.
"""

import hashlib
import io

from PIL import Image, ImageDraw

from .card_image_common import (
    BG, BRAND_RED, CARD_BG, CARD_BORDER, GENERATED_DIR, cache_write, INK, MUTED, TEAL,
    draw_footer_bar, font, wrap,
)

# Bump whenever render_scenario_review_image's drawing changes -- see
# get_scenario_review_image_url's cache-key comment below.
_TEMPLATE_VERSION = "v14"

_RED_DEEP = (178, 17, 26)
_SURFACE_2 = (244, 241, 240)
_LINE_STRONG = (214, 210, 209)
_AMBER = (168, 90, 18)
_APPROVED_BG = (223, 241, 238)
_APPROVED_FG = TEAL

# (badge background, badge foreground) per rating, matching the
# redesign's .s-best / .s-partial / .s-poor exactly.
_RATING_COLORS = {
    "best": (TEAL, (255, 255, 255)),
    "partial": (_AMBER, (255, 255, 255)),
    "poor": (CARD_BG, MUTED),
}


def _rating_colors(rating: str):
    r = (rating or "").lower()
    if "best" in r or "good" in r:
        return _RATING_COLORS["best"]
    if "poor" in r or "bad" in r:
        return _RATING_COLORS["poor"]
    return _RATING_COLORS["partial"]


def render_scenario_review_image(
    breadcrumb_parts: list[tuple[str, str]], approved: bool, injects: list[dict]
) -> bytes:
    """
    breadcrumb_parts: [(label, value), ...] e.g. [("Threat", "SaaS API
    Misconfiguration/Exposure"), ("Incident", "..."), ("Cause", "...")] --
    drawn as the "chain" header: one column per part, not a single
    wrapped breadcrumb line. injects: [{"seq", "title", "phase", "role",
    "team_label", "message", "decision_question",
    "options": [{"rating","score","option_text"}]}].
    """
    width = 1200
    pad = 28
    gap = 20
    footer_h = 10

    measure_img = Image.new("RGB", (10, 10))
    measure_draw = ImageDraw.Draw(measure_img)

    label_font = font(True, 12)
    chain_val_font = font(True, 17)
    title_font = font(True, 44)
    count_font = font(True, 15)
    pill_font = font(True, 14)

    # ---- chain header: one bordered box, one column per breadcrumb part ----
    n_cols = max(1, len(breadcrumb_parts))
    chain_pad_x, chain_pad_y = 20, 16
    col_w = (width - pad * 2) / n_cols

    def _chain_col_lines(value: str) -> list[str]:
        return wrap(measure_draw, value, chain_val_font, col_w - chain_pad_x * 2)

    chain_cols_lines = [_chain_col_lines(v) for _, v in breadcrumb_parts]
    chain_val_lines_max = max((len(lines) for lines in chain_cols_lines), default=1)
    chain_h = chain_pad_y + 16 + 6 + chain_val_lines_max * 22 + chain_pad_y

    # ---- top title row ----
    title_h = 48
    count_text = f"{len(injects)} decision{'s' if len(injects) != 1 else ''} · scores shown for facilitators"
    count_h = 20

    row_pad_x, row_pad_y = 24, 20
    num_font = font(True, 40)
    card_title_font = font(True, 22)
    owner_who_font = font(True, 15)
    owner_team_font = font(True, 13)
    msg_font = font(False, 17)
    prompt_font = font(True, 18)
    opt_font = font(False, 16)
    badge_font = font(True, 12)

    inject_col_w = 360
    decide_col_w = width - pad * 2 - row_pad_x * 2 - inject_col_w - 36

    def _inject_height(inj: dict) -> int:
        title_lines = wrap(measure_draw, inj.get("title", "Untitled"), card_title_font, width - pad * 2 - row_pad_x * 2 - 170)
        msg_lines = wrap(measure_draw, inj.get("message", ""), msg_font, inject_col_w)
        q_lines = wrap(measure_draw, inj.get("decision_question", ""), prompt_font, decide_col_w)
        head_h = row_pad_y + max(len(title_lines) * 26, 44) + 16  # header block + border
        body_top = 16
        inject_h = 14 + len(msg_lines) * 24
        decide_h = 14 + len(q_lines) * 24 + 10
        for opt in inj.get("options", []):
            opt_lines = wrap(measure_draw, opt.get("option_text", ""), opt_font, decide_col_w - 118)
            decide_h += max(len(opt_lines), 1) * 21 + 10
        body_h = body_top + max(inject_h, decide_h)
        return head_h + body_h + row_pad_y

    inject_heights = [_inject_height(inj) for inj in injects]

    height = (
        pad + title_h + count_h + gap + chain_h + gap
        + sum(inject_heights) + gap * max(0, len(injects) - 1) + gap + footer_h
    )

    img = Image.new("RGB", (width, height), BG)
    draw = ImageDraw.Draw(img)

    # ---- top row: "Decision cards" + count, Approved pill at right ----
    y = pad
    prefix = "Decision "
    tx = pad
    draw.text((tx, y), prefix, font=title_font, fill=INK)
    tx += draw.textlength(prefix, font=title_font)
    draw.text((tx, y), "cards", font=title_font, fill=BRAND_RED)

    if approved:
        pill_text = "Approved"
        pill_tw = draw.textlength(pill_text, font=pill_font)
        pill_w = pill_tw + 44
        pill_h = 32
        pill_x0, pill_y0 = width - pad - pill_w, y + 6
        draw.rounded_rectangle([pill_x0, pill_y0, pill_x0 + pill_w, pill_y0 + pill_h], radius=pill_h // 2, fill=_APPROVED_BG)
        ccx, ccy = pill_x0 + 20, pill_y0 + pill_h // 2
        draw.line([(ccx - 6, ccy), (ccx - 1, ccy + 5), (ccx + 7, ccy - 7)], fill=_APPROVED_FG, width=2)
        draw.text((pill_x0 + 32, pill_y0 + (pill_h - 14) / 2), pill_text, font=pill_font, fill=_APPROVED_FG)

    y += title_h
    draw.text((pad, y), count_text, font=count_font, fill=MUTED)
    y += count_h + gap

    # ---- chain header box ----
    draw.rounded_rectangle([pad, y, width - pad, y + chain_h], radius=14, fill=CARD_BG, outline=CARD_BORDER, width=2)
    for i, (label, _value) in enumerate(breadcrumb_parts):
        col_x = pad + i * col_w
        if i > 0:
            draw.line([(col_x, y), (col_x, y + chain_h)], fill=CARD_BORDER, width=1)
        lx = col_x + chain_pad_x
        ly = y + chain_pad_y
        label_fill = _RED_DEEP if i == 0 else MUTED
        draw.text((lx, ly), (label or "").upper(), font=label_font, fill=label_fill)
        ly += 16 + 6
        for line in chain_cols_lines[i]:
            draw.text((lx, ly), line, font=chain_val_font, fill=INK)
            ly += 22
    y += chain_h + gap

    for inj, inj_h in zip(injects, inject_heights):
        card_y0 = y
        draw.rounded_rectangle([pad, card_y0, width - pad, card_y0 + inj_h], radius=14, fill=CARD_BG, outline=CARD_BORDER, width=2)
        draw.rectangle([pad, card_y0, pad + 4, card_y0 + inj_h], fill=BRAND_RED)
        cx = pad + row_pad_x
        cy = card_y0 + row_pad_y

        num_text = f"{int(inj.get('seq', 0)):02d}" if str(inj.get("seq", "")).isdigit() else str(inj.get("seq", "?"))
        draw.text((cx, cy), num_text, font=num_font, fill=BRAND_RED)
        num_w = 76

        owner_who = inj.get("role", "?")
        owner_team = inj.get("team_label", "")
        who_w = draw.textlength(owner_who, font=owner_who_font)
        team_w = draw.textlength(owner_team, font=owner_team_font) if owner_team else 0
        owner_w = max(who_w, team_w) + 10
        title_w = width - pad * 2 - row_pad_x * 2 - num_w - owner_w - 20

        meta_text = f"Decision {inj.get('seq', '?')} of {len(injects)}"
        draw.text((cx + num_w, cy), meta_text.upper(), font=label_font, fill=MUTED)
        ty = cy + 20
        title_lines = wrap(draw, inj.get("title", "Untitled"), card_title_font, title_w)
        for line in title_lines:
            draw.text((cx + num_w, ty), line, font=card_title_font, fill=INK)
            ty += 26
        head_bottom = max(ty, cy + 44)

        draw.text((width - pad - row_pad_x - owner_w, cy), "OWNER", font=label_font, fill=MUTED)
        draw.text((width - pad - row_pad_x - who_w, cy + 20), owner_who, font=owner_who_font, fill=INK)
        if owner_team:
            draw.text((width - pad - row_pad_x - team_w, cy + 20 + 20), owner_team, font=owner_team_font, fill=MUTED)
            head_bottom = max(head_bottom, cy + 20 + 20 + 18)

        line_y = head_bottom + 10
        draw.line([(cx, line_y), (width - pad - row_pad_x, line_y)], fill=CARD_BORDER, width=1)

        body_y = line_y + 16
        ix, dx = cx, cx + inject_col_w + 36

        draw.text((ix, body_y), "INJECT", font=label_font, fill=MUTED)
        iy = body_y + 20
        for line in wrap(draw, inj.get("message", ""), msg_font, inject_col_w):
            draw.text((ix, iy), line, font=msg_font, fill=INK)
            iy += 24

        draw.text((dx, body_y), "DECISION", font=label_font, fill=MUTED)
        dy = body_y + 20
        for line in wrap(draw, inj.get("decision_question", ""), prompt_font, decide_col_w):
            draw.text((dx, dy), line, font=prompt_font, fill=INK)
            dy += 24
        dy += 6

        for opt in inj.get("options", []):
            rating = opt.get("rating", "")
            score = opt.get("score", "")
            badge_bg, badge_fg = _rating_colors(rating)
            is_best = "best" in rating.lower() or "good" in rating.lower()
            opt_lines = wrap(draw, opt.get("option_text", ""), opt_font, decide_col_w - 118)
            row_h = max(len(opt_lines), 1) * 21 + 10

            if is_best:
                draw.rounded_rectangle([dx - 8, dy - 4, dx + decide_col_w + 8, dy + row_h + 4], radius=8, fill=_APPROVED_BG)

            badge_text = f"{rating.upper()} · {score}"
            badge_tw = draw.textlength(badge_text, font=badge_font)
            badge_w = max(badge_tw + 16, 98)
            badge_h = 20
            if "poor" in rating.lower() or "bad" in rating.lower():
                draw.rounded_rectangle([dx, dy, dx + badge_w, dy + badge_h], radius=5, outline=_LINE_STRONG, width=1)
            else:
                draw.rounded_rectangle([dx, dy, dx + badge_w, dy + badge_h], radius=5, fill=badge_bg)
            draw.text((dx + 8, dy + 3), badge_text, font=badge_font, fill=badge_fg)

            oy = dy
            opt_fill = INK if is_best else MUTED
            opt_font_use = font(True, 16) if is_best else opt_font
            for line in opt_lines or [""]:
                draw.text((dx + 110, oy), line, font=opt_font_use, fill=opt_fill)
                oy += 21
            dy += row_h + 4

        y = card_y0 + inj_h + gap

    draw_footer_bar(draw, width, height, footer_h)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def get_scenario_review_image_url(backend_url: str, breadcrumb_parts: list[tuple[str, str]], approved: bool, injects: list[dict]) -> str:
    # _TEMPLATE_VERSION + every piece of real data folded into the
    # cache key so a changed drawing or a changed scenario both bust
    # the cache instead of silently reusing a stale image.
    crumb_flat = ";".join(f"{l}:{v}" for l, v in breadcrumb_parts)
    inj_flat = ";".join(
        f"{i.get('seq')}:{i.get('title')}:{i.get('message')}:{i.get('decision_question')}:"
        + ",".join(f"{o.get('rating')}-{o.get('score')}-{o.get('option_text')}" for o in i.get("options", []))
        for i in injects
    )
    raw = f"{_TEMPLATE_VERSION}|{crumb_flat}|{int(approved)}|{inj_flat}"
    key = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:20]
    filename = f"scenarioreview_{key}.png"
    path = GENERATED_DIR / filename
    if not path.exists():
        cache_write(path, render_scenario_review_image(breadcrumb_parts, approved, injects))
    return f"{backend_url}/assets/generated/{filename}"
