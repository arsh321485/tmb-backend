"""
Renders each pricing-screen plan (cards/paywall_v2.py's PLAN_CARDS) as a
real branded PNG -- title + price + description, matching the same
visual language as every other card image (admin_welcome_card_image.py,
intro_card_image.py, ...) instead of plain Block Kit text. The actual
"Pick a module" dropdown and "Continue to payment" button stay real
Slack interactive elements underneath the image -- Slack can't make a
clickable control out of a picture, so only the display part moves
into the image.

Fixed content per plan (no per-workspace data), so each plan's image is
rendered once and reused for every workspace.
"""

import hashlib
import io

from PIL import Image, ImageDraw

from .card_image_common import (
    BG, BRAND_RED, CARD_BG, CARD_BORDER, GENERATED_DIR, cache_write, impact_font, INK, MUTED,
    draw_footer_bar, font, wrap,
)

# Bump this whenever render_plan_card_image's drawing changes -- see
# get_plan_card_image_url's cache-key comment below.
_TEMPLATE_VERSION = "v2"


def render_plan_card_image(title: str, price: str, body: str) -> bytes:
    width = 1000
    pad = 40
    header_h = 8
    title_h = 52

    measure_img = Image.new("RGB", (10, 10))
    measure_draw = ImageDraw.Draw(measure_img)
    body_font = font(False, 22)
    body_lines = wrap(measure_draw, body, body_font, width - pad * 2)

    height = pad + header_h + title_h + len(body_lines) * 30 + pad

    img = Image.new("RGB", (width, height), CARD_BG)
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, 0, 10, height], fill=BRAND_RED)

    y = pad
    title_font = impact_font(38)
    price_font = font(True, 30)
    x = pad
    draw.text((x, y), title, font=title_font, fill=INK)
    x += draw.textlength(title, font=title_font)
    price_text = f"  {price}"
    draw.text((x, y + 5), price_text, font=price_font, fill=BRAND_RED)
    y += title_h

    for line in body_lines:
        draw.text((pad, y), line, font=body_font, fill=MUTED)
        y += 30

    draw.rectangle([0, height - 4, width, height], outline=CARD_BORDER)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def render_paywall_header_image() -> bytes:
    width = 1000
    pad = 40

    img = Image.new("RGB", (width, 70), BG)
    draw = ImageDraw.Draw(img)

    # Simple padlock icon, drawn with shapes -- LiberationSans has no
    # emoji glyphs, so a literal lock emoji character would render as
    # a missing-glyph box instead of the padlock sir's design calls for.
    lx, ly = pad, 20
    draw.rounded_rectangle([lx, ly + 10, lx + 24, ly + 28], radius=4, fill=INK)
    draw.arc([lx + 4, ly, lx + 20, ly + 20], start=180, end=360, fill=INK, width=4)

    prefix_font = font(True, 30)
    brand_font = impact_font(30)
    prefix = "  One more step -- choose a plan to unlock "
    x = pad + 32
    y = 14
    draw.text((x, y), prefix, font=prefix_font, fill=INK)
    x += draw.textlength(prefix, font=prefix_font)
    draw.text((x, y - 2), "TestMyPlan", font=brand_font, fill=BRAND_RED)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def get_paywall_header_image_url(backend_url: str) -> str:
    key = hashlib.sha1(_TEMPLATE_VERSION.encode("utf-8")).hexdigest()[:20]
    filename = f"paywallheader_{key}.png"
    path = GENERATED_DIR / filename
    if not path.exists():
        data = render_paywall_header_image()
        cache_write(path, data)
    return f"{backend_url}/assets/generated/{filename}"


def get_plan_card_image_url(backend_url: str, plan_key: str, title: str, price: str, body: str) -> str:
    # _TEMPLATE_VERSION folded into the cache key so a future design
    # change regenerates every image instead of keeping an
    # already-cached file from before the change.
    key_source = "|".join([_TEMPLATE_VERSION, plan_key, title, price, body])
    key = hashlib.sha1(key_source.encode("utf-8")).hexdigest()[:20]
    filename = f"plancard_{key}.png"
    path = GENERATED_DIR / filename
    if not path.exists():
        data = render_plan_card_image(title, price, body)
        cache_write(path, data)
    return f"{backend_url}/assets/generated/{filename}"
