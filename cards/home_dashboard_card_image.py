"""
Renders the App Home tab's drill dashboard (home_tab/views.py's
_handle_app_home_opened) as a real PNG -- same template-by-code
approach as every other card (role_assignment_card_image.py, ...)
instead of the plain Slack mrkdwn text blocks it started as.

The current/live drill (if any) and every history row still each get
their own real "View" Slack button underneath this image -- a picture
can't have its own per-row click target, same reasoning as every other
list card here.
"""

import hashlib
import io

from PIL import Image, ImageDraw

from .card_image_common import (
    BG, BRAND_RED, CARD_BG, CARD_BORDER, GENERATED_DIR, INK, MUTED, TEAL, TEAL_BG,
    cache_write, draw_footer_bar, draw_tmp_logo, font, wrap,
)

# Bump whenever render_home_dashboard_card_image's drawing changes --
# see get_home_dashboard_card_image_url's cache-key comment below.
_TEMPLATE_VERSION = "v1"


def render_home_dashboard_card_image(
    total_count: int, completed_count: int,
    current: tuple[str, str] | None,
    history_rows: list[tuple[str, str, str]],
) -> bytes:
    """
    current: (status_label, breadcrumb_text) for the live/scheduled
    drill, or None if nothing's currently live/scheduled.
    history_rows: [(breadcrumb_text, when_text, status_text), ...]
    already sorted/sliced by the caller.
    """
    width = 1200
    pad = 56
    header_h = 70
    gap = 20
    tile_h = 100
    current_h = 90
    row_h = 84
    footer_h = 10

    measure_img = Image.new("RGB", (10, 10))
    measure_draw = ImageDraw.Draw(measure_img)
    breadcrumb_font = font(True, 22)
    meta_font = font(False, 18)

    height = pad + header_h + gap + tile_h + pad + footer_h
    if current:
        height += gap + current_h
    if history_rows:
        height += gap + 36 + gap  # "HISTORY" label
        height += len(history_rows) * row_h + max(0, len(history_rows) - 1) * 12
    elif not current:
        height += gap + 40

    img = Image.new("RGB", (width, height), BG)
    draw = ImageDraw.Draw(img)

    draw_tmp_logo(img, draw, pad)
    title_font = font(True, 34)
    draw.text((pad, pad + 40), "Your drills", font=title_font, fill=INK)

    y = pad + header_h + gap

    # Stat tiles -- total run / completed.
    col_gap = 20
    col_w = (width - pad * 2 - col_gap) // 2
    label_font = font(False, 13)
    value_font = font(True, 36)
    for i, (label, value) in enumerate([("DRILLS RUN", str(total_count)), ("COMPLETED", str(completed_count))]):
        bx = pad + i * (col_w + col_gap)
        draw.rounded_rectangle([bx, y, bx + col_w, y + tile_h], radius=14, fill=CARD_BG, outline=CARD_BORDER, width=2)
        draw.text((bx + 20, y + 18), label, font=label_font, fill=MUTED)
        draw.text((bx + 20, y + 42), value, font=value_font, fill=INK)
    y += tile_h

    if current:
        y += gap
        status_label, breadcrumb = current
        draw.rounded_rectangle([pad, y, width - pad, y + current_h], radius=14, fill=TEAL_BG, outline=TEAL, width=2)
        badge_font = font(True, 14)
        badge_tw = draw.textlength(status_label, font=badge_font)
        badge_w = badge_tw + 32
        draw.rounded_rectangle([pad + 20, y + 18, pad + 20 + badge_w, y + 18 + 30], radius=15, fill=BRAND_RED)
        draw.text((pad + 36, y + 25), status_label, font=badge_font, fill=(255, 255, 255))
        crumb_lines = wrap(measure_draw, breadcrumb, breadcrumb_font, width - pad * 2 - badge_w - 60)[:1]
        draw.text((pad + 20 + badge_w + 20, y + 24), crumb_lines[0] if crumb_lines else breadcrumb, font=breadcrumb_font, fill=INK)
        y += current_h

    if history_rows:
        y += gap
        draw.text((pad, y), "HISTORY", font=font(True, 15), fill=MUTED)
        y += 36 + gap
        for breadcrumb, when_text, status_text in history_rows:
            draw.rounded_rectangle([pad, y, width - pad, y + row_h], radius=12, fill=CARD_BG, outline=CARD_BORDER, width=1)
            crumb_lines = wrap(measure_draw, breadcrumb, breadcrumb_font, width - pad * 2 - 40)[:1]
            draw.text((pad + 20, y + 14), crumb_lines[0] if crumb_lines else breadcrumb, font=breadcrumb_font, fill=INK)
            meta_text = f"{when_text}  ·  {status_text}"
            draw.text((pad + 20, y + 46), meta_text, font=meta_font, fill=MUTED)
            y += row_h + 12
    elif not current:
        draw.text((pad, y + gap), "No drills run yet.", font=font(False, 20), fill=MUTED)

    draw_footer_bar(draw, width, height, footer_h)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def get_home_dashboard_card_image_url(
    backend_url: str, total_count: int, completed_count: int,
    current: tuple[str, str] | None, history_rows: list[tuple[str, str, str]],
) -> str:
    key_source = "|".join([
        _TEMPLATE_VERSION, str(total_count), str(completed_count),
        f"{current[0]}:{current[1]}" if current else "-",
        ";".join(f"{b}:{w}:{s}" for b, w, s in history_rows),
    ])
    key = hashlib.sha1(key_source.encode("utf-8")).hexdigest()[:20]
    filename = f"homedash_{key}.png"
    path = GENERATED_DIR / filename
    if not path.exists():
        data = render_home_dashboard_card_image(total_count, completed_count, current, history_rows)
        cache_write(path, data)
    return f"{backend_url}/assets/generated/{filename}"
