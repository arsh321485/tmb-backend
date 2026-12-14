"""
Renders the "Activities" step's title + empty-state as one real PNG --
same red-accent-title + bordered-card template as Department context
(cards/department_card_image.py), instead of plain Slack header/text.
One combined image, not split -- sir's call: two separate images each
drew their own card border and footer bar, visibly disconnecting the
title from the box underneath it.

Each activity row itself stays real Slack section blocks (not baked
into the image) since each needs its own real "Remove" button -- only
the title and the "no activities yet" empty state are static enough
to render as a template image.
"""

import hashlib
import io

from PIL import Image, ImageDraw

from .card_image_common import BG, BRAND_RED, CARD_BG, CARD_BORDER, GENERATED_DIR, INK, MUTED, cache_write, draw_footer_bar, font

_TEMPLATE_VERSION = "v2"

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


def render_activities_title_image() -> bytes:
    """Used once activities already exist -- just the title, since each
    activity row is its own real Slack block right below it."""
    width = 1200
    pad = 56
    title_h = 56
    footer_h = 10
    height = pad + title_h + pad // 2 + footer_h

    img = Image.new("RGB", (width, height), BG)
    draw = ImageDraw.Draw(img)

    title_font = font(True, 40)
    prefix = "Your "
    draw.text((pad, pad), prefix, font=title_font, fill=INK)
    draw.text((pad + draw.textlength(prefix, font=title_font), pad), "Activities", font=title_font, fill=BRAND_RED)

    draw_footer_bar(draw, width, height, footer_h)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def get_activities_title_image_url(backend_url: str) -> str:
    key = hashlib.sha1(_TEMPLATE_VERSION.encode("utf-8")).hexdigest()[:20]
    filename = f"activitiestitle_{key}.png"
    path = GENERATED_DIR / filename
    if not path.exists():
        cache_write(path, render_activities_title_image())
    return f"{backend_url}/assets/generated/{filename}"


def render_activities_empty_card_image(max_activities: int) -> bytes:
    """Title + empty-state box combined into one image -- used only
    when there are no activities yet (so there's no real Slack block
    below it that the title would otherwise sit awkwardly apart from)."""
    width = 1200
    pad = 56
    title_h = 56
    gap = 24
    footer_h = 10
    box_h = 170
    icon_size = 48

    height = pad + title_h + gap + box_h + pad + footer_h

    img = Image.new("RGB", (width, height), BG)
    draw = ImageDraw.Draw(img)

    y = pad
    title_font = font(True, 40)
    prefix = "Your "
    draw.text((pad, y), prefix, font=title_font, fill=INK)
    draw.text((pad + draw.textlength(prefix, font=title_font), y), "Activities", font=title_font, fill=BRAND_RED)
    y += title_h + gap

    draw.rounded_rectangle([pad, y, width - pad, y + box_h], radius=14, fill=CARD_BG, outline=CARD_BORDER, width=2)
    icon_x, icon_y = pad + (width - pad * 2) // 2 - icon_size // 2, y + 30
    draw.rounded_rectangle([icon_x, icon_y, icon_x + icon_size, icon_y + icon_size], radius=12, fill=_ICON_BG)
    _draw_checklist_icon(draw, icon_x, icon_y, icon_size)

    msg = "No activities added yet"
    msg_font = font(True, 24)
    msg_tw = draw.textlength(msg, font=msg_font)
    msg_y = icon_y + icon_size + 18
    draw.text((pad + (width - pad * 2) // 2 - msg_tw / 2, msg_y), msg, font=msg_font, fill=INK)

    sub = f"Add the activities your department performs that deliver its products or services (up to {max_activities})."
    sub_font = font(False, 18)
    sub_tw = draw.textlength(sub, font=sub_font)
    draw.text((pad + (width - pad * 2) // 2 - sub_tw / 2, msg_y + 32), sub, font=sub_font, fill=MUTED)

    y += box_h

    draw_footer_bar(draw, width, height, footer_h)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def get_activities_empty_card_image_url(backend_url: str, max_activities: int) -> str:
    key = hashlib.sha1(f"{_TEMPLATE_VERSION}|{max_activities}".encode("utf-8")).hexdigest()[:20]
    filename = f"activitiesempty_{key}.png"
    path = GENERATED_DIR / filename
    if not path.exists():
        cache_write(path, render_activities_empty_card_image(max_activities))
    return f"{backend_url}/assets/generated/{filename}"
