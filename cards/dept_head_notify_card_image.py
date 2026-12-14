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

_TEMPLATE_VERSION = "v1"

_ICON_BG = (252, 225, 225)
_ICON_FG = BRAND_RED


def _draw_person_icon(draw: ImageDraw.ImageDraw, x0: int, y0: int, size: int) -> None:
    cx, cy = x0 + size / 2, y0 + size / 2
    s = size
    head_r = s * 0.18
    draw.ellipse([cx - head_r, cy - s * 0.28, cx + head_r, cy - s * 0.28 + head_r * 2], outline=_ICON_FG, width=max(2, int(s * 0.09)))
    body_w = s * 0.5
    draw.arc([cx - body_w / 2, cy - s * 0.02, cx + body_w / 2, cy + s * 0.54], start=185, end=355, fill=_ICON_FG, width=max(2, int(s * 0.09)))


def render_dept_head_notify_card_image(org_name: str) -> bytes:
    width = 1200
    pad = 56
    title_h = 56
    gap = 24
    footer_h = 10
    icon_size = 56
    box_pad = 28

    message = f"You've been set as the Department head for {org_name}'s Business Continuity Plan (BIA)."

    measure_img = Image.new("RGB", (10, 10))
    measure_draw = ImageDraw.Draw(measure_img)
    msg_font = font(False, 26)
    text_x0 = box_pad + icon_size + 24
    inner_w = width - pad * 2 - box_pad - text_x0
    msg_lines = wrap(measure_draw, message, msg_font, inner_w)
    msg_h = len(msg_lines) * 34

    box_h = box_pad * 2 + max(icon_size, msg_h)
    height = pad + title_h + gap + box_h + pad + footer_h

    img = Image.new("RGB", (width, height), BG)
    draw = ImageDraw.Draw(img)

    y = pad
    title_font = font(True, 40)
    prefix = "Department "
    draw.text((pad, y), prefix, font=title_font, fill=INK)
    draw.text((pad + draw.textlength(prefix, font=title_font), y), "head", font=title_font, fill=BRAND_RED)
    y += title_h + gap

    draw.rounded_rectangle([pad, y, width - pad, y + box_h], radius=14, fill=CARD_BG, outline=CARD_BORDER, width=2)
    icon_x, icon_y = pad + box_pad, y + box_pad
    draw.rounded_rectangle([icon_x, icon_y, icon_x + icon_size, icon_y + icon_size], radius=12, fill=_ICON_BG)
    _draw_person_icon(draw, icon_x, icon_y, icon_size)

    ty = y + box_pad + (max(icon_size, msg_h) - msg_h) // 2
    for line in msg_lines:
        draw.text((pad + text_x0, ty), line, font=msg_font, fill=INK)
        ty += 34

    y += box_h

    draw_footer_bar(draw, width, height, footer_h)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def get_dept_head_notify_card_image_url(backend_url: str, org_name: str) -> str:
    key = hashlib.sha1(f"{_TEMPLATE_VERSION}|{org_name}".encode("utf-8")).hexdigest()[:20]
    filename = f"depthead_{key}.png"
    path = GENERATED_DIR / filename
    if not path.exists():
        cache_write(path, render_dept_head_notify_card_image(org_name))
    return f"{backend_url}/assets/generated/{filename}"
