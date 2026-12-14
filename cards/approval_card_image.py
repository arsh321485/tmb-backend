"""
Renders the "BIA ready for approval" card as a real PNG -- same red-
accent-title + bordered-card template as Department context/
Activities/Review (cards/department_card_image.py and friends),
instead of plain Slack header/section blocks.

Data-only (just Activities) -- Early policy checks moved to the Review
card instead (cards/bia_questionnaire_v2.py::build_review_card), shown
before Finish & attest while it's still easy to go fix the underlying
activity and resubmit, instead of after submission when it's too late
to act on (sir's call).

"Submitted by" stays a real Slack section above the image (it's a live
<@user> mention, which only renders inside real Slack text, not a
baked-in image) -- same reasoning as every other card here that keeps
a real Slack element for anything that needs to stay "live". The
Approve button and the "waiting on" note stay real Slack blocks below
it too.
"""

import hashlib
import io

from PIL import Image, ImageDraw

from .card_image_common import BG, BRAND_RED, CARD_BG, CARD_BORDER, GENERATED_DIR, INK, MUTED, cache_write, draw_footer_bar, font, wrap

_TEMPLATE_VERSION = "v5"

_ICON_BG = (252, 225, 213)
_ICON_FG = (166, 90, 36)


def _draw_checklist_icon(draw: ImageDraw.ImageDraw, x0: int, y0: int, size: int) -> None:
    cx, cy = x0 + size / 2, y0 + size / 2
    s = size
    w = max(2, int(s * 0.08))
    list_w = s * 0.5
    lx0 = cx - list_w / 2
    for i in range(3):
        ly = cy - s * 0.2 + i * s * 0.2
        draw.ellipse([lx0, ly - 3, lx0 + 6, ly + 3], fill=_ICON_FG)
        draw.line([(lx0 + 14, ly), (lx0 + list_w, ly)], fill=_ICON_FG, width=w)


def render_approval_card_image(activities: list[tuple[str, str]], for_dept_head: bool) -> bytes:
    """One row per activity (icon + bold black name on its own line,
    then the MTPD/RTO/Tier metrics on a separate, muted line below it)
    -- previously the name and metrics ran together as one long bold
    sentence with no visual break between them (sir's catch)."""
    width = 1200
    pad = 56
    title_h = 56
    gap = 24
    row_gap = 20
    name_metrics_gap = 6
    footer_h = 10
    icon_size = 44
    icon_gap = 20
    box_pad = 28

    tmp_img = Image.new("RGB", (10, 10))
    tmp_draw = ImageDraw.Draw(tmp_img)
    name_font = font(True, 28)
    metrics_font = font(False, 24)
    text_x0 = box_pad + icon_size + icon_gap
    inner_w = width - pad * 2 - box_pad - text_x0

    items = activities or [("No activities.", "")]
    rows = []
    for name, metrics in items:
        name_lines = wrap(tmp_draw, name, name_font, inner_w) or [""]
        metrics_lines = wrap(tmp_draw, metrics, metrics_font, inner_w) if metrics else []
        h = len(name_lines) * 36 + (name_metrics_gap + len(metrics_lines) * 30 if metrics_lines else 0)
        rows.append((name_lines, metrics_lines, h))

    box_h = box_pad * 2 + sum(r[2] for r in rows) + row_gap * (len(rows) - 1)
    height = pad + title_h + gap + box_h + pad + footer_h

    img = Image.new("RGB", (width, height), BG)
    draw = ImageDraw.Draw(img)

    y = pad
    title_font = font(True, 38)
    prefix = "BIA ready for your " if for_dept_head else "BIA ready for "
    draw.text((pad, y), prefix, font=title_font, fill=INK)
    draw.text((pad + draw.textlength(prefix, font=title_font), y), "approval", font=title_font, fill=BRAND_RED)
    y += title_h + gap

    draw.rounded_rectangle([pad, y, width - pad, y + box_h], radius=14, fill=CARD_BG, outline=CARD_BORDER, width=2)
    fy = y + box_pad
    for name_lines, metrics_lines, h in rows:
        icon_x, icon_y = pad + box_pad, fy
        draw.rounded_rectangle([icon_x, icon_y, icon_x + icon_size, icon_y + icon_size], radius=10, fill=_ICON_BG)
        _draw_checklist_icon(draw, icon_x, icon_y, icon_size)

        ty = fy
        for line in name_lines:
            draw.text((pad + text_x0, ty), line, font=name_font, fill=INK)
            ty += 36
        if metrics_lines:
            ty += name_metrics_gap
            for line in metrics_lines:
                draw.text((pad + text_x0, ty), line, font=metrics_font, fill=MUTED)
                ty += 30

        fy += h + row_gap

    y += box_h

    draw_footer_bar(draw, width, height, footer_h)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def get_approval_card_image_url(backend_url: str, activities: list[tuple[str, str]], for_dept_head: bool) -> str:
    flat = ";".join(f"{name}|{metrics}" for name, metrics in activities)
    key = hashlib.sha1(f"{_TEMPLATE_VERSION}|{for_dept_head}|{flat}".encode("utf-8")).hexdigest()[:20]
    filename = f"approval_{key}.png"
    path = GENERATED_DIR / filename
    if not path.exists():
        cache_write(path, render_approval_card_image(activities, for_dept_head))
    return f"{backend_url}/assets/generated/{filename}"
