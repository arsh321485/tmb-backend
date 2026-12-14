"""
Renders the "Review and submit" step as a real PNG -- same red-accent
-title + bordered-card template as Department context and Activities
(cards/department_card_image.py, cards/activities_card_image.py),
instead of a plain Slack header/section.

Only the "Finish & attest" button stays a real Slack block below the
image, since it needs to be clickable.
"""

import hashlib
import io

from PIL import Image, ImageDraw

from .card_image_common import BG, BRAND_RED, CARD_BG, CARD_BORDER, GENERATED_DIR, INK, MUTED, cache_write, draw_footer_bar, font, wrap

_TEMPLATE_VERSION = "v1"

_ICON_BG = (252, 225, 213)
_ICON_FG = (166, 90, 36)


def _draw_check_icon(draw: ImageDraw.ImageDraw, x0: int, y0: int, size: int) -> None:
    cx, cy = x0 + size / 2, y0 + size / 2
    w = max(2, int(size * 0.1))
    draw.line([(cx - size * 0.22, cy), (cx - size * 0.05, cy + size * 0.2), (cx + size * 0.25, cy - size * 0.22)], fill=_ICON_FG, width=w, joint="curve")


def render_review_card_image(subtitle: str, activity_lines: list[str]) -> bytes:
    width = 1200
    pad = 56
    title_h = 56
    gap = 24
    footer_h = 10
    row_h = 44
    icon_size = 48

    sub_font = font(False, 20)
    tmp_img = Image.new("RGB", (10, 10))
    tmp_draw = ImageDraw.Draw(tmp_img)
    sub_lines = wrap(tmp_draw, subtitle, sub_font, width - pad * 2)
    sub_h = len(sub_lines) * 28

    label_font = font(True, 22)
    lines_wrapped = []
    for line in activity_lines:
        wrapped = wrap(tmp_draw, line, label_font, width - pad * 2 - icon_size - 24)
        lines_wrapped.append(wrapped or [""])
    activities_h = sum(len(w) * 30 + 14 for w in lines_wrapped) if lines_wrapped else row_h

    box_pad = 28
    box_h = box_pad + 30 + activities_h + box_pad

    height = pad + title_h + gap + sub_h + gap + box_h + pad + footer_h

    img = Image.new("RGB", (width, height), BG)
    draw = ImageDraw.Draw(img)

    y = pad
    title_font = font(True, 40)
    prefix = "Review and "
    draw.text((pad, y), prefix, font=title_font, fill=INK)
    draw.text((pad + draw.textlength(prefix, font=title_font), y), "submit", font=title_font, fill=BRAND_RED)
    y += title_h + gap

    for line in sub_lines:
        draw.text((pad, y), line, font=sub_font, fill=MUTED)
        y += 28
    y += gap - 4

    box_top = y
    draw.rounded_rectangle([pad, box_top, width - pad, box_top + box_h], radius=14, fill=CARD_BG, outline=CARD_BORDER, width=2)

    inner_y = box_top + box_pad
    heading_font = font(True, 24)
    draw.text((pad + box_pad, inner_y), "Activities", font=heading_font, fill=INK)
    inner_y += 40

    if not lines_wrapped:
        draw.text((pad + box_pad, inner_y), "No activities.", font=font(False, 20), fill=MUTED)
    else:
        for wrapped in lines_wrapped:
            icon_x, icon_y = pad + box_pad, inner_y
            draw.rounded_rectangle([icon_x, icon_y, icon_x + icon_size, icon_y + icon_size], radius=12, fill=_ICON_BG)
            _draw_check_icon(draw, icon_x, icon_y, icon_size)
            text_x = icon_x + icon_size + 24
            ty = inner_y + (icon_size - 30) // 2
            for wline in wrapped:
                draw.text((text_x, ty), wline, font=label_font, fill=INK)
                ty += 30
            inner_y += len(wrapped) * 30 + 14

    draw_footer_bar(draw, width, height, footer_h)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def get_review_card_image_url(backend_url: str, subtitle: str, activity_lines: list[str]) -> str:
    key = hashlib.sha1(f"{_TEMPLATE_VERSION}|{subtitle}|{'|'.join(activity_lines)}".encode("utf-8")).hexdigest()[:20]
    filename = f"review_{key}.png"
    path = GENERATED_DIR / filename
    if not path.exists():
        cache_write(path, render_review_card_image(subtitle, activity_lines))
    return f"{backend_url}/assets/generated/{filename}"
