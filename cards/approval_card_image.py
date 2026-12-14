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

_TEMPLATE_VERSION = "v6"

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


def render_approval_card_image(activity_lines: list[str], for_dept_head: bool) -> bytes:
    """One row per activity (icon + bold black text, single line) --
    name and metrics stay on the SAME line (sir's call: splitting them
    across two lines was rejected), but with wide gaps baked into the
    line itself (cards/bia_questionnaire_v2.py::build_approval_card
    joins with multiple spaces) so "Pay", "MTPD 4 hours", "RTO 1 hour"
    and "Tier 1" read as distinct chunks instead of one run-together
    sentence."""
    width = 1200
    pad = 56
    title_h = 56
    gap = 24
    row_gap = 16
    footer_h = 10
    icon_size = 44
    icon_gap = 20
    box_pad = 28

    tmp_img = Image.new("RGB", (10, 10))
    tmp_draw = ImageDraw.Draw(tmp_img)
    text_font = font(True, 28)
    text_x0 = box_pad + icon_size + icon_gap
    inner_w = width - pad * 2 - box_pad - text_x0

    lines = activity_lines or ["No activities."]
    row_wrapped = [wrap(tmp_draw, line, text_font, inner_w) or [""] for line in lines]
    row_heights = [max(icon_size, len(wrapped) * 36) for wrapped in row_wrapped]

    box_h = box_pad * 2 + sum(row_heights) + row_gap * (len(lines) - 1)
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
    for i, wrapped in enumerate(row_wrapped):
        icon_x, icon_y = pad + box_pad, fy
        draw.rounded_rectangle([icon_x, icon_y, icon_x + icon_size, icon_y + icon_size], radius=10, fill=_ICON_BG)
        _draw_checklist_icon(draw, icon_x, icon_y, icon_size)

        ty = fy
        for line in wrapped:
            draw.text((pad + text_x0, ty), line, font=text_font, fill=INK)
            ty += 36

        fy += row_heights[i] + row_gap

    y += box_h

    draw_footer_bar(draw, width, height, footer_h)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def get_approval_card_image_url(backend_url: str, activity_lines: list[str], for_dept_head: bool) -> str:
    key_source = f"{_TEMPLATE_VERSION}|{for_dept_head}|{'|'.join(activity_lines)}"
    key = hashlib.sha1(key_source.encode("utf-8")).hexdigest()[:20]
    filename = f"approval_{key}.png"
    path = GENERATED_DIR / filename
    if not path.exists():
        cache_write(path, render_approval_card_image(activity_lines, for_dept_head))
    return f"{backend_url}/assets/generated/{filename}"
