"""
Renders the "Do you want to apply BIA/BCP analysis to this module?"
prompt (cards/bia_upload_v2_data.py's build_bia_optional_card) as a real
PNG, matching the same template style as the mandatory
"Upload & analyze your BIA / BCP" screen (upload_intro_card_image.py).
Entirely static content (same for every workspace), so this is a
single cached file reused forever.

The "Yes, apply it" / "No, skip this" buttons stay real Slack buttons
underneath this image -- not baked into it, same reasoning as every
other card with a genuine click target.
"""

import hashlib
import io

from PIL import Image, ImageDraw

from .card_image_common import BG, BRAND_RED, CARD_BG, CARD_BORDER, GENERATED_DIR, INK, MUTED, cache_write, draw_footer_bar, font, wrap
from .upload_intro_card_image import _DOC_ICON_BG, _draw_doc_icon

_TEMPLATE_VERSION = "v1"

_SKIP_ICON_BG = (26, 26, 26)
_SKIP_ICON_FG = (255, 255, 255)


def _draw_skip_icon(draw: ImageDraw.ImageDraw, x0: int, y0: int, size: int) -> None:
    cx, cy = x0 + size / 2, y0 + size / 2
    s = size
    w = max(2, int(s * 0.09))
    arrow_w = s * 0.42
    draw.line([(cx - arrow_w / 2, cy), (cx + arrow_w / 2 - w, cy)], fill=_SKIP_ICON_FG, width=w)
    tip_x = cx + arrow_w / 2
    draw.polygon(
        [(tip_x - w * 1.6, cy - w * 2), (tip_x, cy), (tip_x - w * 1.6, cy + w * 2)],
        fill=_SKIP_ICON_FG,
    )


def render_bia_optional_card_image() -> bytes:
    width = 1200
    pad = 56
    header_h = 56
    title_h = 64
    gap = 24
    heading_h = 40
    option_h = 150
    footer_h = 10

    subtitle = "This isn't required for your plan — you can skip it and go straight to your Threat Profile instead."

    measure_img = Image.new("RGB", (10, 10))
    measure_draw = ImageDraw.Draw(measure_img)
    subtitle_font = font(False, 24)
    subtitle_lines = wrap(measure_draw, subtitle, subtitle_font, width - pad * 2)

    height = pad + header_h + title_h + len(subtitle_lines) * 32 + gap + heading_h + option_h + pad + footer_h

    img = Image.new("RGB", (width, height), BG)
    draw = ImageDraw.Draw(img)

    badge_text = "STEP 3 · OPTIONAL"
    badge_font = font(True, 16)
    badge_tw = draw.textlength(badge_text, font=badge_font)
    badge_w = badge_tw + 56
    badge_x0, badge_y0 = width - pad - badge_w, pad
    draw.rounded_rectangle([badge_x0, badge_y0, width - pad, badge_y0 + 40], radius=20, outline=CARD_BORDER, width=2)
    dot_cy = badge_y0 + 20
    draw.ellipse([badge_x0 + 20, dot_cy - 4, badge_x0 + 28, dot_cy + 4], fill=INK)
    draw.text((badge_x0 + 36, badge_y0 + 11), badge_text, font=badge_font, fill=INK)

    y = pad + header_h
    title_font = font(True, 48)
    prefix = "Apply "
    x = pad
    draw.text((x, y), prefix, font=title_font, fill=INK)
    x += draw.textlength(prefix, font=title_font)
    draw.text((x, y), "BIA / BCP", font=title_font, fill=BRAND_RED)
    x += draw.textlength("BIA / BCP", font=title_font)
    draw.text((x, y), " analysis?", font=title_font, fill=INK)
    y += title_h

    for line in subtitle_lines:
        draw.text((pad, y), line, font=subtitle_font, fill=MUTED)
        y += 32
    y += gap

    draw.text((pad, y), "Do you want to apply it to this module?", font=font(True, 28), fill=INK)
    y += heading_h

    col_gap = 24
    col_w = (width - pad * 2 - col_gap) // 2
    options = [
        (
            pad, _DOC_ICON_BG, _draw_doc_icon, "Yes, apply it",
            "Goes into the same upload & analysis flow", False,
        ),
        (
            pad + col_w + col_gap, _SKIP_ICON_BG, _draw_skip_icon, "No, skip this",
            "Go straight to your Threat Profile instead", False,
        ),
    ]
    for bx, icon_bg, icon_fn, label, desc, highlighted in options:
        draw.rounded_rectangle([bx, y, bx + col_w, y + option_h], radius=14, fill=CARD_BG, outline=CARD_BORDER, width=2)
        icon_size = 44
        icon_x, icon_y = bx + 20, y + 20
        draw.rounded_rectangle([icon_x, icon_y, icon_x + icon_size, icon_y + icon_size], radius=10, fill=icon_bg)
        icon_fn(draw, icon_x, icon_y, icon_size)

        label_y = icon_y + icon_size + 16
        draw.text((bx + 20, label_y), label, font=font(True, 24), fill=INK)
        desc_y = label_y + 32
        for line in wrap(draw, desc, font(False, 18), col_w - 40):
            draw.text((bx + 20, desc_y), line, font=font(False, 18), fill=MUTED)
            desc_y += 24

    y += option_h

    draw_footer_bar(draw, width, height, footer_h)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def get_bia_optional_card_image_url(backend_url: str) -> str:
    key = hashlib.sha1(_TEMPLATE_VERSION.encode("utf-8")).hexdigest()[:20]
    filename = f"biaoptional_{key}.png"
    path = GENERATED_DIR / filename
    if not path.exists():
        cache_write(path, render_bia_optional_card_image())
    return f"{backend_url}/assets/generated/{filename}"
