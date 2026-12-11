"""
Renders the "Department context" summary (cards/bia_questionnaire_v2.py's
build_department_card) as a real PNG -- same template-code approach as
the other BIA/BCP cards (badge, bordered field box), instead of plain
stacked Slack text. Varies per workspace (real answers), so the cache
key is keyed off the actual field values, not a single static image.

The "Edit" button stays a real Slack button underneath this image --
not baked in, same reasoning as every other card with a genuine click
target.
"""

import hashlib
import io

from PIL import Image, ImageDraw

from .card_image_common import BG, CARD_BG, CARD_BORDER, GENERATED_DIR, INK, MUTED, cache_write, draw_footer_bar, font, wrap


# Bump whenever render_department_card_image's drawing changes -- the
# cache key below is keyed off real field values, not just this
# version, so an unbumped version here would keep serving an already-
# cached (and now stale) image for the same answers forever.
_TEMPLATE_VERSION = "v3"


def render_department_card_image(fields: list[tuple[str, str]]) -> bytes:
    """fields: [(label, value), ...] in display order."""
    width = 1200
    pad = 56
    header_h = 56
    title_h = 56
    gap = 24
    row_gap = 28
    footer_h = 10

    measure_img = Image.new("RGB", (10, 10))
    measure_draw = ImageDraw.Draw(measure_img)
    label_font = font(True, 20)
    value_font = font(False, 22)
    label_h = 30
    value_line_h = 28

    box_pad = 28
    inner_w = width - pad * 2 - box_pad * 2

    row_heights = []
    value_lines_per_row = []
    for _label, value in fields:
        # Wrapped per original line (not the whole blob) so a
        # newline-separated value (e.g. one location per line) keeps
        # its own line breaks instead of being joined into one line.
        raw_lines = (value or "not set").split("\n")
        lines = [wrapped for raw in raw_lines for wrapped in (wrap(measure_draw, raw, value_font, inner_w) or [""])]
        value_lines_per_row.append(lines)
        row_heights.append(label_h + len(lines) * value_line_h)

    box_h = box_pad * 2 + sum(row_heights) + row_gap * (len(fields) - 1)
    height = pad + header_h + title_h + gap + box_h + pad + footer_h

    img = Image.new("RGB", (width, height), BG)
    draw = ImageDraw.Draw(img)

    # Left-aligned, above the title -- not the top-right corner, which
    # is where Slack draws its own expand/overflow icons over every
    # image block (confirmed live: they visibly collided with a
    # top-right badge here).
    badge_text = "DEPARTMENT CONTEXT"
    badge_font = font(True, 16)
    badge_tw = draw.textlength(badge_text, font=badge_font)
    badge_w = badge_tw + 56
    badge_x0, badge_y0 = pad, pad
    draw.rounded_rectangle([badge_x0, badge_y0, badge_x0 + badge_w, badge_y0 + 40], radius=20, outline=CARD_BORDER, width=2)
    dot_cy = badge_y0 + 20
    draw.ellipse([badge_x0 + 20, dot_cy - 4, badge_x0 + 28, dot_cy + 4], fill=INK)
    draw.text((badge_x0 + 36, badge_y0 + 11), badge_text, font=badge_font, fill=INK)

    y = pad + header_h
    draw.text((pad, y), "Department context", font=font(True, 40), fill=INK)
    y += title_h + gap

    draw.rounded_rectangle([pad, y, width - pad, y + box_h], radius=14, fill=CARD_BG, outline=CARD_BORDER, width=2)
    fy = y + box_pad
    for i, (label, _value) in enumerate(fields):
        draw.text((pad + box_pad, fy), label, font=label_font, fill=INK)
        fy += label_h
        for line in value_lines_per_row[i]:
            draw.text((pad + box_pad, fy), line, font=value_font, fill=MUTED)
            fy += value_line_h
        if i < len(fields) - 1:
            fy += row_gap

    y += box_h

    draw_footer_bar(draw, width, height, footer_h)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def get_department_card_image_url(backend_url: str, fields: list[tuple[str, str]]) -> str:
    flat = ";".join(f"{label}:{value}" for label, value in fields)
    key = hashlib.sha1(f"{_TEMPLATE_VERSION}|{flat}".encode("utf-8")).hexdigest()[:20]
    filename = f"deptcontext_{key}.png"
    path = GENERATED_DIR / filename
    if not path.exists():
        cache_write(path, render_department_card_image(fields))
    return f"{backend_url}/assets/generated/{filename}"
