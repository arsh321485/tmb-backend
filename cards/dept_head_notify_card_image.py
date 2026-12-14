"""
Renders the "you've been set as Department head" DM as a real PNG --
same red-accent-title + bordered-card template as the rest of the BIA
questionnaire (cards/department_card_image.py), instead of a single
plain Slack text line.
"""

import hashlib
import io

from PIL import Image, ImageDraw

from .card_image_common import BG, BRAND_RED, CARD_BG, CARD_BORDER, GENERATED_DIR, INK, MUTED, cache_write, draw_footer_bar, font, wrap

_TEMPLATE_VERSION = "v2"

_ICON_BG = (252, 225, 225)
_ICON_FG = BRAND_RED

RESPONSIBILITY_TEXT = (
    "Your BCM admin will fill in your department's activities and recovery targets. "
    "At the end, you'll be asked to give the final approval before the plan is published."
)


def _draw_person_icon(draw: ImageDraw.ImageDraw, x0: int, y0: int, size: int) -> None:
    cx, cy = x0 + size / 2, y0 + size / 2
    s = size
    head_r = s * 0.16
    draw.ellipse([cx - head_r, cy - s * 0.26, cx + head_r, cy - s * 0.26 + head_r * 2], outline=_ICON_FG, width=max(2, int(s * 0.08)))
    body_w = s * 0.46
    draw.arc([cx - body_w / 2, cy - s * 0.02, cx + body_w / 2, cy + s * 0.5], start=185, end=355, fill=_ICON_FG, width=max(2, int(s * 0.08)))


def _draw_check_icon(draw: ImageDraw.ImageDraw, x0: int, y0: int, size: int) -> None:
    cx, cy = x0 + size / 2, y0 + size / 2
    w = max(2, int(size * 0.1))
    draw.line([(cx - size * 0.22, cy), (cx - size * 0.05, cy + size * 0.2), (cx + size * 0.25, cy - size * 0.22)], fill=_ICON_FG, width=w, joint="curve")


def render_dept_head_notify_card_image(recipient_name: str, org_name: str) -> bytes:
    """Same "fields" row pattern as department_card_image.py -- one
    intro row (who set them, for what org) and one Responsibility row
    (what the final-approval step will ask of them), instead of a
    single bare sentence under a generic "Department head" heading."""
    width = 1200
    pad = 56
    title_h = 56
    gap = 24
    row_gap = 28
    footer_h = 10
    icon_size = 48
    icon_gap = 20
    box_pad = 28

    intro = f"{org_name}'s Business Continuity Plan (BIA)."
    fields = [
        ("You've been set as the Department head", intro),
        ("Responsibility", RESPONSIBILITY_TEXT),
    ]

    measure_img = Image.new("RGB", (10, 10))
    measure_draw = ImageDraw.Draw(measure_img)
    label_font = font(True, 24)
    value_font = font(False, 24)
    label_h = 32
    value_line_h = 32

    text_x0 = box_pad + icon_size + icon_gap
    inner_w = width - pad * 2 - box_pad - text_x0

    row_heights = []
    value_lines_per_row = []
    for _label, value in fields:
        lines = wrap(measure_draw, value, value_font, inner_w) or [""]
        value_lines_per_row.append(lines)
        row_heights.append(max(icon_size, label_h + len(lines) * value_line_h))

    box_h = box_pad * 2 + sum(row_heights) + row_gap * (len(fields) - 1)
    height = pad + title_h + gap + box_h + pad + footer_h

    img = Image.new("RGB", (width, height), BG)
    draw = ImageDraw.Draw(img)

    y = pad
    title_font = font(True, 40)
    prefix = "Welcome, "
    draw.text((pad, y), prefix, font=title_font, fill=INK)
    draw.text((pad + draw.textlength(prefix, font=title_font), y), recipient_name, font=title_font, fill=BRAND_RED)
    y += title_h + gap

    draw.rounded_rectangle([pad, y, width - pad, y + box_h], radius=14, fill=CARD_BG, outline=CARD_BORDER, width=2)
    fy = y + box_pad
    icons = [_draw_person_icon, _draw_check_icon]
    for i, (label, _value) in enumerate(fields):
        icon_x, icon_y = pad + box_pad, fy
        draw.rounded_rectangle([icon_x, icon_y, icon_x + icon_size, icon_y + icon_size], radius=10, fill=_ICON_BG)
        icons[i % len(icons)](draw, icon_x, icon_y, icon_size)

        ty = fy
        draw.text((pad + text_x0, ty), label, font=label_font, fill=INK)
        ty += label_h
        for line in value_lines_per_row[i]:
            draw.text((pad + text_x0, ty), line, font=value_font, fill=MUTED)
            ty += value_line_h

        fy += row_heights[i]
        if i < len(fields) - 1:
            fy += row_gap

    y += box_h

    draw_footer_bar(draw, width, height, footer_h)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def get_dept_head_notify_card_image_url(backend_url: str, recipient_name: str, org_name: str) -> str:
    key = hashlib.sha1(f"{_TEMPLATE_VERSION}|{recipient_name}|{org_name}".encode("utf-8")).hexdigest()[:20]
    filename = f"depthead_{key}.png"
    path = GENERATED_DIR / filename
    if not path.exists():
        cache_write(path, render_dept_head_notify_card_image(recipient_name, org_name))
    return f"{backend_url}/assets/generated/{filename}"
