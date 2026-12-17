"""
Renders the "Pause between phases?" trigger screen as a real PNG --
breadcrumb, title, subtitle. Same template-code approach as the other
Trigger-flow cards (trigger_training_card_image.py, ...).

The No gap / 5 / 10 / 15 / 30 minute buttons stay real Slack buttons
underneath this image -- not baked into it, same reasoning as every
other card with a genuine click target.
"""

import hashlib
import io

from PIL import Image, ImageDraw

from .card_image_common import BG, BRAND_RED, INK, MUTED, GENERATED_DIR, cache_write, draw_footer_bar, font, wrap

# Bump this whenever render_phase_gap_card_image's drawing changes --
# see get_phase_gap_card_image_url's cache-key comment below.
_TEMPLATE_VERSION = "v1"


def render_phase_gap_card_image(breadcrumb_text: str) -> bytes:
    width = 1200
    pad = 56
    header_h = 56
    crumb_h = 28
    title_h = 56
    gap = 20
    footer_h = 10

    measure_img = Image.new("RGB", (10, 10))
    measure_draw = ImageDraw.Draw(measure_img)
    crumb_font = font(False, 20)
    crumb_lines = wrap(measure_draw, breadcrumb_text, crumb_font, width - pad * 2)

    subtitle = "How long should people get between one phase ending and the next one's first card arriving?"
    subtitle_font = font(False, 22)
    subtitle_lines = wrap(measure_draw, subtitle, subtitle_font, width - pad * 2)

    height = pad + header_h + len(crumb_lines) * crumb_h + gap + title_h + len(subtitle_lines) * 30 + pad + footer_h

    img = Image.new("RGB", (width, height), BG)
    draw = ImageDraw.Draw(img)

    badge_text = "STEP 7 · TRIGGER"
    badge_font = font(True, 16)
    badge_tw = draw.textlength(badge_text, font=badge_font)
    badge_w = badge_tw + 56
    badge_x0, badge_y0 = width - pad - badge_w, pad
    draw.rounded_rectangle([badge_x0, badge_y0, width - pad, badge_y0 + 40], radius=20, fill=(252, 225, 225))
    dot_cy = badge_y0 + 20
    draw.ellipse([badge_x0 + 20, dot_cy - 4, badge_x0 + 28, dot_cy + 4], fill=(150, 30, 40))
    draw.text((badge_x0 + 36, badge_y0 + 11), badge_text, font=badge_font, fill=(150, 30, 40))

    y = pad + header_h
    for line in crumb_lines:
        draw.text((pad, y), line, font=crumb_font, fill=MUTED)
        y += crumb_h
    y += gap

    title_font = font(True, 48)
    prefix = "Pause between "
    suffix = "phases?"
    x = pad
    draw.text((x, y), prefix, font=title_font, fill=INK)
    x += draw.textlength(prefix, font=title_font)
    draw.text((x, y), suffix, font=title_font, fill=BRAND_RED)
    y += title_h

    for line in subtitle_lines:
        draw.text((pad, y), line, font=subtitle_font, fill=MUTED)
        y += 30

    draw_footer_bar(draw, width, height, footer_h)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def get_phase_gap_card_image_url(backend_url: str, breadcrumb_text: str) -> str:
    # _TEMPLATE_VERSION + the breadcrumb folded into the cache key so a
    # changed drawing or a different scenario both bust the cache
    # instead of silently reusing a stale image.
    key = hashlib.sha1(f"{_TEMPLATE_VERSION}|{breadcrumb_text}".encode("utf-8")).hexdigest()[:20]
    filename = f"phasegap_{key}.png"
    path = GENERATED_DIR / filename
    if not path.exists():
        cache_write(path, render_phase_gap_card_image(breadcrumb_text))
    return f"{backend_url}/assets/generated/{filename}"
