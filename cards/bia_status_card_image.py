"""
Renders the short status messages the Approval flow posts in place
("Submitted. Waiting on X", "Approved by you. Waiting on Y", "Approved
and published.") as real PNGs -- same red-accent-title + bordered-card
template as the rest of the BIA questionnaire, instead of a single
plain Slack text line.
"""

import hashlib
import io

from PIL import Image, ImageDraw

from .card_image_common import BG, BRAND_RED, CARD_BG, CARD_BORDER, GENERATED_DIR, INK, TEAL, TEAL_BG, cache_write, draw_footer_bar, font, wrap

_TEMPLATE_VERSION = "v1"

_PENDING_BG = (253, 235, 200)
_PENDING_FG = (176, 122, 10)


def _draw_hourglass_icon(draw: ImageDraw.ImageDraw, x0: int, y0: int, size: int) -> None:
    cx, cy = x0 + size / 2, y0 + size / 2
    s = size
    w = max(2, int(s * 0.08))
    top, bottom = cy - s * 0.26, cy + s * 0.26
    half_w = s * 0.22
    draw.line([(cx - half_w, top), (cx + half_w, top)], fill=_PENDING_FG, width=w)
    draw.line([(cx - half_w, bottom), (cx + half_w, bottom)], fill=_PENDING_FG, width=w)
    draw.polygon([(cx - half_w, top), (cx + half_w, top), (cx, cy)], outline=_PENDING_FG, width=w)
    draw.polygon([(cx - half_w, bottom), (cx + half_w, bottom), (cx, cy)], outline=_PENDING_FG, width=w)


def _draw_check_icon(draw: ImageDraw.ImageDraw, x0: int, y0: int, size: int) -> None:
    cx, cy = x0 + size / 2, y0 + size / 2
    w = max(2, int(size * 0.1))
    draw.line([(cx - size * 0.22, cy), (cx - size * 0.05, cy + size * 0.2), (cx + size * 0.25, cy - size * 0.22)], fill=TEAL, width=w, joint="curve")


def render_bia_status_card_image(message: str, done: bool) -> bytes:
    width = 1200
    pad = 56
    title_h = 56
    gap = 24
    footer_h = 10
    icon_size = 52
    box_pad = 28

    measure_img = Image.new("RGB", (10, 10))
    measure_draw = ImageDraw.Draw(measure_img)
    msg_font = font(True, 28)
    text_x0 = box_pad + icon_size + 24
    inner_w = width - pad * 2 - box_pad - text_x0
    msg_lines = wrap(measure_draw, message, msg_font, inner_w)
    msg_h = len(msg_lines) * 36

    box_h = box_pad * 2 + max(icon_size, msg_h)
    height = pad + title_h + gap + box_h + pad + footer_h

    img = Image.new("RGB", (width, height), BG)
    draw = ImageDraw.Draw(img)

    y = pad
    title_font = font(True, 40)
    prefix = "BIA "
    draw.text((pad, y), prefix, font=title_font, fill=INK)
    draw.text((pad + draw.textlength(prefix, font=title_font), y), "status", font=title_font, fill=BRAND_RED)
    y += title_h + gap

    draw.rounded_rectangle([pad, y, width - pad, y + box_h], radius=14, fill=CARD_BG, outline=CARD_BORDER, width=2)
    icon_x, icon_y = pad + box_pad, y + box_pad
    icon_bg = TEAL_BG if done else _PENDING_BG
    draw.rounded_rectangle([icon_x, icon_y, icon_x + icon_size, icon_y + icon_size], radius=12, fill=icon_bg)
    if done:
        _draw_check_icon(draw, icon_x, icon_y, icon_size)
    else:
        _draw_hourglass_icon(draw, icon_x, icon_y, icon_size)

    ty = y + box_pad + (max(icon_size, msg_h) - msg_h) // 2
    for line in msg_lines:
        draw.text((pad + text_x0, ty), line, font=msg_font, fill=INK)
        ty += 36

    y += box_h

    draw_footer_bar(draw, width, height, footer_h)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def get_bia_status_card_image_url(backend_url: str, message: str, done: bool) -> str:
    key = hashlib.sha1(f"{_TEMPLATE_VERSION}|{done}|{message}".encode("utf-8")).hexdigest()[:20]
    filename = f"biastatus_{key}.png"
    path = GENERATED_DIR / filename
    if not path.exists():
        cache_write(path, render_bia_status_card_image(message, done))
    return f"{backend_url}/assets/generated/{filename}"
