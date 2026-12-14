"""
Renders the "BIA ready for approval" card as a real PNG -- same red-
accent-title + bordered-card template as Department context/
Activities/Review (cards/department_card_image.py and friends),
instead of plain Slack header/section blocks.

"Submitted by" stays a real Slack section above the image (it's a live
<@user> mention, which only renders inside real Slack text, not a
baked-in image) -- same reasoning as every other card here that keeps
a real Slack element for anything that needs to stay "live". The
Approve/Request changes buttons and the "waiting on" note stay real
Slack blocks below it too.
"""

import hashlib
import io

from PIL import Image, ImageDraw

from .card_image_common import BG, BRAND_RED, CARD_BG, CARD_BORDER, GENERATED_DIR, INK, MUTED, cache_write, draw_footer_bar, font, wrap

_TEMPLATE_VERSION = "v1"

_ICON_BG = (252, 225, 213)
_ICON_FG = (166, 90, 36)
_WARN_BG = (253, 235, 200)
_WARN_FG = (176, 122, 10)


def _draw_checklist_icon(draw: ImageDraw.ImageDraw, x0: int, y0: int, size: int, color: tuple) -> None:
    cx, cy = x0 + size / 2, y0 + size / 2
    s = size
    w = max(2, int(s * 0.08))
    list_w = s * 0.5
    lx0 = cx - list_w / 2
    for i in range(3):
        ly = cy - s * 0.2 + i * s * 0.2
        draw.ellipse([lx0, ly - 3, lx0 + 6, ly + 3], fill=color)
        draw.line([(lx0 + 14, ly), (lx0 + list_w, ly)], fill=color, width=w)


def _draw_warning_icon(draw: ImageDraw.ImageDraw, x0: int, y0: int, size: int) -> None:
    cx, cy = x0 + size / 2, y0 + size / 2
    s = size
    top = (cx, cy - s * 0.3)
    left = (cx - s * 0.32, cy + s * 0.26)
    right = (cx + s * 0.32, cy + s * 0.26)
    draw.polygon([top, left, right], outline=_WARN_FG, width=max(2, int(s * 0.07)))
    draw.line([(cx, cy - s * 0.08), (cx, cy + s * 0.08)], fill=_WARN_FG, width=max(2, int(s * 0.08)))
    draw.ellipse([cx - 2, cy + s * 0.16, cx + 2, cy + s * 0.2], fill=_WARN_FG)


def render_approval_card_image(activity_lines: list[str], finding_lines: list[str], for_dept_head: bool) -> bytes:
    width = 1200
    pad = 56
    title_h = 56
    gap = 24
    row_gap = 20
    footer_h = 10
    icon_size = 44
    icon_gap = 20
    box_pad = 28

    tmp_img = Image.new("RGB", (10, 10))
    tmp_draw = ImageDraw.Draw(tmp_img)
    text_font = font(False, 22)
    heading_font = font(True, 24)
    text_x0 = box_pad + icon_size + icon_gap
    inner_w = width - pad * 2 - box_pad - text_x0

    def row_block(heading: str, lines: list[str], icon_fn, icon_color) -> tuple[int, list[str], str, object]:
        wrapped_lines = []
        for line in lines:
            wrapped_lines.extend(wrap(tmp_draw, line, text_font, inner_w) or [""])
        h = 32 + len(wrapped_lines) * 28
        return h, wrapped_lines, heading, (icon_fn, icon_color)

    rows = [row_block("Activities", activity_lines or ["No activities."], _draw_checklist_icon, _ICON_FG)]
    if finding_lines:
        rows.append(row_block("Early policy checks", finding_lines, _draw_warning_icon, _WARN_FG))

    box_h = box_pad * 2 + sum(r[0] for r in rows) + row_gap * (len(rows) - 1)
    height = pad + title_h + gap + box_h + pad + footer_h

    img = Image.new("RGB", (width, height), BG)
    draw = ImageDraw.Draw(img)

    y = pad
    title_font = font(True, 38)
    prefix = "BIA ready for your " if for_dept_head else "BIA ready for "
    draw.text((pad, y), prefix, font=title_font, fill=INK)
    draw.text((pad + draw.textlength(prefix, font=title_font), y), "approval", font=title_font, fill=BRAND_RED)
    y += title_h + gap

    draw.rounded_rectangle([pad, y, width - pad, y + box_h], radius=14, fill=CARD_BG, outline=CARD_BORDER, width=2)
    fy = y + box_pad
    for h, wrapped_lines, heading, (icon_fn, icon_color) in rows:
        icon_bg = _WARN_BG if icon_fn is _draw_warning_icon else _ICON_BG
        icon_x, icon_y = pad + box_pad, fy
        draw.rounded_rectangle([icon_x, icon_y, icon_x + icon_size, icon_y + icon_size], radius=10, fill=icon_bg)
        if icon_fn is _draw_warning_icon:
            icon_fn(draw, icon_x, icon_y, icon_size)
        else:
            icon_fn(draw, icon_x, icon_y, icon_size, icon_color)

        ty = fy
        draw.text((pad + text_x0, ty), heading, font=heading_font, fill=INK)
        ty += 32
        for line in wrapped_lines:
            draw.text((pad + text_x0, ty), line, font=text_font, fill=MUTED)
            ty += 28

        fy += h + row_gap

    y += box_h

    draw_footer_bar(draw, width, height, footer_h)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def get_approval_card_image_url(backend_url: str, activity_lines: list[str], finding_lines: list[str], for_dept_head: bool) -> str:
    key_source = f"{_TEMPLATE_VERSION}|{for_dept_head}|{'|'.join(activity_lines)}|{'|'.join(finding_lines)}"
    key = hashlib.sha1(key_source.encode("utf-8")).hexdigest()[:20]
    filename = f"approval_{key}.png"
    path = GENERATED_DIR / filename
    if not path.exists():
        cache_write(path, render_approval_card_image(activity_lines, finding_lines, for_dept_head))
    return f"{backend_url}/assets/generated/{filename}"
