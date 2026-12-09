"""
Renders the Slack Home tab's "Welcome to TestMyPlan" screen as a real
PNG, matching the same template-code approach and visual language as
every other card image (welcome_card_image.py, intro_card_image.py,
...) instead of plain Block Kit text. Fixed content -- no per-person
data -- so this is rendered once and reused for every viewer.
"""

import hashlib
import io

from PIL import Image, ImageDraw

from .card_image_common import (
    BG, BRAND_BLACK, BRAND_RED, CARD_BG, CARD_BORDER, GENERATED_DIR, MUTED, TEAL, TEAL_BG,
    draw_footer_bar, font, wrap,
)

# Bump this whenever render_home_tab_welcome_card_image's drawing
# changes -- see get_home_tab_welcome_card_image_url's cache-key
# comment below.
_TEMPLATE_VERSION = "v1"

_ROWS = [
    (
        "clip",
        "To upload your BIA/BCP, open Messages (the next tab) and send the file there",
        "I'll read it automatically.",
    ),
    (
        "compass",
        "Admins, Threat Profile, Teams and Trigger are all waiting for you",
        "in that same conversation.",
    ),
]


def _draw_row_icon(draw: ImageDraw.ImageDraw, x0: int, y0: int, size: int, icon_key: str) -> None:
    cx, cy = x0 + size / 2, y0 + size / 2
    s = size
    color = BRAND_BLACK
    w = max(2, int(s * 0.1))

    if icon_key == "clip":
        draw.rounded_rectangle(
            [cx - s * 0.12, cy - s * 0.3, cx + s * 0.12, cy + s * 0.22],
            radius=int(s * 0.12), outline=color, width=w,
        )
        draw.arc([cx - s * 0.22, cy - s * 0.12, cx + s * 0.02, cy + s * 0.32], 90, 270, fill=color, width=w)
    else:  # compass
        draw.ellipse([cx - s * 0.32, cy - s * 0.32, cx + s * 0.32, cy + s * 0.32], outline=color, width=w)
        draw.polygon(
            [(cx, cy - s * 0.2), (cx + s * 0.1, cy + s * 0.08), (cx, cy + s * 0.2), (cx - s * 0.1, cy + s * 0.08)],
            fill=color,
        )


def render_home_tab_welcome_card_image() -> bytes:
    width = 1200
    pad = 56
    header_h = 56
    title_h = 64
    gap = 28
    row_gap = 16
    footer_h = 10

    measure_img = Image.new("RGB", (10, 10))
    measure_draw = ImageDraw.Draw(measure_img)
    title_font_bold = font(True, 22)
    sub_font = font(False, 20)

    icon_box = 56
    text_x_offset = icon_box + 24
    text_max_w = width - pad * 2 - 48 - text_x_offset

    row_heights = []
    for _, line1, line2 in _ROWS:
        lines1 = wrap(measure_draw, line1, title_font_bold, text_max_w)
        lines2 = wrap(measure_draw, line2, sub_font, text_max_w)
        h = 24 + len(lines1) * 30 + 6 + len(lines2) * 27 + 24
        row_heights.append(max(h, icon_box + 40))

    height = pad + header_h + title_h + gap + sum(row_heights) + row_gap * (len(_ROWS) - 1) + gap + footer_h

    img = Image.new("RGB", (width, height), BG)
    draw = ImageDraw.Draw(img)

    badge_text = "WELCOME"
    badge_font = font(True, 16)
    badge_tw = draw.textlength(badge_text, font=badge_font)
    badge_w = badge_tw + 56
    badge_x0, badge_y0 = width - pad - badge_w, pad
    draw.rounded_rectangle([badge_x0, badge_y0, width - pad, badge_y0 + 40], radius=20, fill=TEAL_BG)
    dot_cy = badge_y0 + 20
    draw.ellipse([badge_x0 + 20, dot_cy - 4, badge_x0 + 28, dot_cy + 4], fill=TEAL)
    draw.text((badge_x0 + 36, badge_y0 + 11), badge_text, font=badge_font, fill=TEAL)

    y = pad + header_h
    title_font = font(True, 48)
    prefix = "Welcome to "
    x = pad
    draw.text((x, y), prefix, font=title_font, fill=BRAND_BLACK)
    x += draw.textlength(prefix, font=title_font)
    draw.text((x, y), "TestMyPlan", font=title_font, fill=BRAND_RED)
    y += title_h + gap

    for (icon_key, line1, line2), row_h in zip(_ROWS, row_heights):
        draw.rounded_rectangle([pad, y, width - pad, y + row_h], radius=14, fill=CARD_BG, outline=CARD_BORDER, width=1)
        icon_y = y + (row_h - icon_box) // 2
        draw.rounded_rectangle([pad + 20, icon_y, pad + 20 + icon_box, icon_y + icon_box], radius=14, fill=TEAL_BG)
        _draw_row_icon(draw, pad + 20, icon_y, icon_box, icon_key)

        tx = pad + text_x_offset
        ty = y + 24
        for line in wrap(draw, line1, title_font_bold, text_max_w):
            draw.text((tx, ty), line, font=title_font_bold, fill=BRAND_BLACK)
            ty += 30
        ty += 6
        for line in wrap(draw, line2, sub_font, text_max_w):
            draw.text((tx, ty), line, font=sub_font, fill=MUTED)
            ty += 27

        y += row_h + row_gap

    draw_footer_bar(draw, width, height, footer_h)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def get_home_tab_welcome_card_image_url(backend_url: str) -> str:
    # Fixed content -- no per-viewer data -- so the cache key is just
    # the template version, same as upload_intro_card_image.py.
    key = hashlib.sha1(_TEMPLATE_VERSION.encode("utf-8")).hexdigest()[:20]
    filename = f"home_tab_welcome_{key}.png"
    path = GENERATED_DIR / filename
    if not path.exists():
        data = render_home_tab_welcome_card_image()
        path.write_bytes(data)
    return f"{backend_url}/assets/generated/{filename}"
