"""
Renders the "Department context" summary (cards/bia_questionnaire_v2.py's
build_department_card) as a real PNG -- same template-code approach and
visual language as the other cards (e.g. the "Select your modules"
screen): a red accent word in the title and a small colored icon per
field, instead of plain stacked Slack text. Varies per workspace (real
answers), so the cache key is keyed off the actual field values, not a
single static image.

The "Edit" button stays a real Slack button underneath this image --
not baked in, same reasoning as every other card with a genuine click
target.
"""

import hashlib
import io

from PIL import Image, ImageDraw

from .card_image_common import BG, BRAND_RED, CARD_BG, CARD_BORDER, GENERATED_DIR, INK, MUTED, cache_write, draw_footer_bar, font, wrap

# Bump whenever render_department_card_image's drawing changes -- the
# cache key below is keyed off real field values, not just this
# version, so an unbumped version here would keep serving an already-
# cached (and now stale) image for the same answers forever.
_TEMPLATE_VERSION = "v5"

_ICON_BG = (252, 225, 225)
_ICON_FG = BRAND_RED


def _draw_doc_icon(draw: ImageDraw.ImageDraw, x0: int, y0: int, size: int) -> None:
    cx, cy = x0 + size / 2, y0 + size / 2
    s = size
    w = max(2, int(s * 0.08))
    doc_w, doc_h = s * 0.42, s * 0.56
    dx0, dy0 = cx - doc_w / 2, cy - doc_h / 2
    fold = doc_w * 0.3
    draw.polygon(
        [(dx0, dy0), (dx0 + doc_w - fold, dy0), (dx0 + doc_w, dy0 + fold),
         (dx0 + doc_w, dy0 + doc_h), (dx0, dy0 + doc_h)],
        outline=_ICON_FG, width=w,
    )
    for i in range(3):
        ly = dy0 + doc_h * 0.45 + i * doc_h * 0.18
        draw.line([(dx0 + doc_w * 0.18, ly), (dx0 + doc_w * 0.82, ly)], fill=_ICON_FG, width=max(2, w - 1))


def _draw_person_icon(draw: ImageDraw.ImageDraw, x0: int, y0: int, size: int) -> None:
    cx, cy = x0 + size / 2, y0 + size / 2
    s = size
    head_r = s * 0.16
    draw.ellipse([cx - head_r, cy - s * 0.26, cx + head_r, cy - s * 0.26 + head_r * 2], outline=_ICON_FG, width=max(2, int(s * 0.08)))
    body_w = s * 0.46
    draw.arc([cx - body_w / 2, cy - s * 0.02, cx + body_w / 2, cy + s * 0.5], start=185, end=355, fill=_ICON_FG, width=max(2, int(s * 0.08)))


def _draw_people_icon(draw: ImageDraw.ImageDraw, x0: int, y0: int, size: int) -> None:
    cx, cy = x0 + size / 2, y0 + size / 2
    s = size
    w = max(2, int(s * 0.07))
    for dx in (-s * 0.14, s * 0.14):
        head_r = s * 0.13
        draw.ellipse([cx + dx - head_r, cy - s * 0.24, cx + dx + head_r, cy - s * 0.24 + head_r * 2], outline=_ICON_FG, width=w)
        body_w = s * 0.3
        draw.arc([cx + dx - body_w / 2, cy, cx + dx + body_w / 2, cy + s * 0.44], start=185, end=355, fill=_ICON_FG, width=w)


def _draw_pin_icon(draw: ImageDraw.ImageDraw, x0: int, y0: int, size: int) -> None:
    cx, cy = x0 + size / 2, y0 + size / 2
    s = size
    r = s * 0.22
    top = cy - s * 0.26
    draw.ellipse([cx - r, top - r, cx + r, top + r], outline=_ICON_FG, width=max(2, int(s * 0.08)))
    tip_y = cy + s * 0.32
    draw.line([(cx - r * 0.55, top + r * 0.5), (cx, tip_y)], fill=_ICON_FG, width=max(2, int(s * 0.08)))
    draw.line([(cx + r * 0.55, top + r * 0.5), (cx, tip_y)], fill=_ICON_FG, width=max(2, int(s * 0.08)))


def _draw_clock_icon(draw: ImageDraw.ImageDraw, x0: int, y0: int, size: int) -> None:
    cx, cy = x0 + size / 2, y0 + size / 2
    s = size
    r = s * 0.3
    w = max(2, int(s * 0.08))
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=_ICON_FG, width=w)
    draw.line([(cx, cy), (cx, cy - r * 0.6)], fill=_ICON_FG, width=w)
    draw.line([(cx, cy), (cx + r * 0.45, cy + r * 0.2)], fill=_ICON_FG, width=w)


_FIELD_ICONS = [_draw_doc_icon, _draw_person_icon, _draw_people_icon, _draw_pin_icon, _draw_clock_icon]


def render_department_card_image(fields: list[tuple[str, str]]) -> bytes:
    """fields: [(label, value), ...] in display order."""
    width = 1200
    pad = 56
    title_h = 56
    gap = 24
    row_gap = 28
    footer_h = 10
    icon_size = 40
    icon_gap = 20

    measure_img = Image.new("RGB", (10, 10))
    measure_draw = ImageDraw.Draw(measure_img)
    label_font = font(True, 26)
    value_font = font(False, 28)
    label_h = 36
    value_line_h = 36

    box_pad = 28
    text_x0 = box_pad + icon_size + icon_gap
    inner_w = width - pad * 2 - box_pad - text_x0

    row_heights = []
    value_lines_per_row = []
    for _label, value in fields:
        # Wrapped per original line (not the whole blob) so a
        # newline-separated value (e.g. one location per line) keeps
        # its own line breaks instead of being joined into one line.
        raw_lines = (value or "not set").split("\n")
        lines = [wrapped for raw in raw_lines for wrapped in (wrap(measure_draw, raw, value_font, inner_w) or [""])]
        value_lines_per_row.append(lines)
        row_heights.append(max(icon_size, label_h + len(lines) * value_line_h))

    box_h = box_pad * 2 + sum(row_heights) + row_gap * (len(fields) - 1)
    height = pad + title_h + gap + box_h + pad + footer_h

    img = Image.new("RGB", (width, height), BG)
    draw = ImageDraw.Draw(img)

    # No separate badge here -- the title itself already says
    # "Department context", so a badge repeating the same words was
    # pure duplication, not a real step indicator like the other cards'
    # "STEP 3 · UPLOAD" badges. The red accent word instead matches the
    # "Select your modules" template's title styling.
    y = pad
    title_font = font(True, 40)
    prefix = "Department "
    draw.text((pad, y), prefix, font=title_font, fill=INK)
    draw.text((pad + draw.textlength(prefix, font=title_font), y), "context", font=title_font, fill=BRAND_RED)
    y += title_h + gap

    draw.rounded_rectangle([pad, y, width - pad, y + box_h], radius=14, fill=CARD_BG, outline=CARD_BORDER, width=2)
    fy = y + box_pad
    for i, (label, _value) in enumerate(fields):
        icon_x, icon_y = pad + box_pad, fy
        draw.rounded_rectangle([icon_x, icon_y, icon_x + icon_size, icon_y + icon_size], radius=10, fill=_ICON_BG)
        _FIELD_ICONS[i % len(_FIELD_ICONS)](draw, icon_x, icon_y, icon_size)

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


def get_department_card_image_url(backend_url: str, fields: list[tuple[str, str]]) -> str:
    flat = ";".join(f"{label}:{value}" for label, value in fields)
    key = hashlib.sha1(f"{_TEMPLATE_VERSION}|{flat}".encode("utf-8")).hexdigest()[:20]
    filename = f"deptcontext_{key}.png"
    path = GENERATED_DIR / filename
    if not path.exists():
        cache_write(path, render_department_card_image(fields))
    return f"{backend_url}/assets/generated/{filename}"


def render_department_empty_card_image() -> bytes:
    """Shown before Department context has ever been filled in --
    same red-accent-title + bordered-card template as the filled-in
    version, instead of a plain Slack header+text message."""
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
    prefix = "Department "
    draw.text((pad, y), prefix, font=title_font, fill=INK)
    draw.text((pad + draw.textlength(prefix, font=title_font), y), "context", font=title_font, fill=BRAND_RED)
    y += title_h + gap

    draw.rounded_rectangle([pad, y, width - pad, y + box_h], radius=14, fill=CARD_BG, outline=CARD_BORDER, width=2)
    icon_x, icon_y = pad + (width - pad * 2) // 2 - icon_size // 2, y + 36
    draw.rounded_rectangle([icon_x, icon_y, icon_x + icon_size, icon_y + icon_size], radius=12, fill=_ICON_BG)
    _draw_doc_icon(draw, icon_x, icon_y, icon_size)

    msg = "Not filled in yet"
    msg_font = font(True, 24)
    msg_tw = draw.textlength(msg, font=msg_font)
    draw.text((pad + (width - pad * 2) // 2 - msg_tw / 2, icon_y + icon_size + 20), msg, font=msg_font, fill=MUTED)

    y += box_h

    draw_footer_bar(draw, width, height, footer_h)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def get_department_empty_card_image_url(backend_url: str) -> str:
    key = hashlib.sha1(_TEMPLATE_VERSION.encode("utf-8")).hexdigest()[:20]
    filename = f"deptcontextempty_{key}.png"
    path = GENERATED_DIR / filename
    if not path.exists():
        cache_write(path, render_department_empty_card_image())
    return f"{backend_url}/assets/generated/{filename}"
