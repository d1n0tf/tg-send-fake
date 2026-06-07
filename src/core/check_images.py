from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

ASSETS_DIR = Path(__file__).resolve().parent / "currency_images"
DEFAULT_BACKGROUND_NAME = "usdt.png"
DEFAULT_ICON_NAME = "usdt_icon.png"
FONT_NAME = "font.ttf"
MAIN_TEXT_COLOR = (248, 251, 252, 255)
SUBTEXT_COLOR = (244, 248, 249, 255)
SHADOW_COLOR = (8, 90, 84, 120)
GLOW_COLOR = (255, 255, 255, 26)
MAIN_STROKE_WIDTH = 2
SUBTEXT_STROKE_WIDTH = 1


def _format_decimal(value: Decimal) -> str:
    if value == 0:
        return "0"
    return f"{value.normalize():f}"


def _format_usd(value: Decimal) -> str:
    quantized = value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return f"{quantized:f}"


def _asset_path(code: str, *, icon: bool) -> Path:
    normalized = code.strip().lower()
    candidates = (
        f"{normalized}_icon.png",
        "curr_icon.png",
        DEFAULT_ICON_NAME,
    ) if icon else (
        f"{normalized}.png",
        "curr.png",
        DEFAULT_BACKGROUND_NAME,
    )
    for name in candidates:
        path = ASSETS_DIR / name
        if path.exists():
            return path
    missing_name = DEFAULT_ICON_NAME if icon else DEFAULT_BACKGROUND_NAME
    raise FileNotFoundError(f"Missing currency image asset: {missing_name}")


@lru_cache(maxsize=32)
def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    try:
        return ImageFont.truetype(str(ASSETS_DIR / FONT_NAME), size=max(1, size))
    except OSError:
        return ImageFont.load_default()


@lru_cache(maxsize=8)
def _load_background(path: str) -> Image.Image:
    return Image.open(path).convert("RGBA")


@lru_cache(maxsize=8)
def _load_icon(path: str) -> Image.Image:
    return Image.open(path).convert("RGBA")


def _text_bbox(
    text: str,
    *,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    stroke_width: int = 0,
) -> tuple[int, int]:
    left, top, right, bottom = _text_bounds(
        text,
        font=font,
        stroke_width=stroke_width,
    )
    return int(right - left), int(bottom - top)


def _text_bounds(
    text: str,
    *,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    stroke_width: int = 0,
) -> tuple[int, int, int, int]:
    probe = Image.new("RGBA", (1, 1), (0, 0, 0, 0))
    draw = ImageDraw.Draw(probe)
    left, top, right, bottom = draw.textbbox(
        (0, 0),
        text,
        font=font,
        stroke_width=stroke_width,
    )
    return int(left), int(top), int(right), int(bottom)


def _fit_font(
    text: str,
    *,
    max_width: int,
    preferred_size: int,
    min_size: int,
    stroke_width: int = 0,
) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for size in range(preferred_size, min_size - 1, -4):
        font = _load_font(size)
        width, _ = _text_bbox(text, font=font, stroke_width=stroke_width)
        if width <= max_width:
            return font
    return _load_font(min_size)


def _draw_shadowed_text(
    image: Image.Image,
    *,
    text: str,
    position: tuple[int, int],
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    fill: tuple[int, int, int, int],
    shadow_offset: tuple[int, int],
    shadow_fill: tuple[int, int, int, int],
    stroke_width: int,
    shadow_blur_radius: int,
) -> None:
    shadow_layer = Image.new("RGBA", image.size, (0, 0, 0, 0))
    shadow_draw = ImageDraw.Draw(shadow_layer)
    shadow_draw.text(
        (position[0] + shadow_offset[0], position[1] + shadow_offset[1]),
        text,
        font=font,
        fill=shadow_fill,
        stroke_width=stroke_width,
        stroke_fill=shadow_fill,
    )
    shadow = shadow_layer.filter(ImageFilter.GaussianBlur(max(1, shadow_blur_radius)))
    image.alpha_composite(shadow)

    draw = ImageDraw.Draw(image)
    draw.text(
        position,
        text,
        font=font,
        fill=fill,
        stroke_width=stroke_width,
        stroke_fill=fill,
    )


def _icon_shadow(icon: Image.Image) -> Image.Image:
    shadow_mask = icon.getchannel("A").filter(ImageFilter.GaussianBlur(6))
    shadow_alpha = ImageEnhance.Brightness(shadow_mask).enhance(0.7)
    shadow = Image.new("RGBA", icon.size, SHADOW_COLOR[:3] + (0,))
    shadow.putalpha(shadow_alpha)
    return shadow


def render_check_image(
    *,
    amount: Decimal,
    currency: str,
    usd_amount: Decimal,
) -> bytes:
    background = _load_background(str(_asset_path(currency, icon=False))).copy()
    icon = _load_icon(str(_asset_path(currency, icon=True))).copy()

    width, height = background.size
    main_text = f"${_format_usd(usd_amount)}"
    sub_text = f"{_format_decimal(amount)} {currency.upper()}"

    glow = Image.new("RGBA", background.size, (0, 0, 0, 0))
    glow_draw = ImageDraw.Draw(glow)
    glow_draw.ellipse(
        (
            int(width * 0.18),
            int(height * 0.27),
            int(width * 0.82),
            int(height * 0.78),
        ),
        fill=GLOW_COLOR,
    )
    background = Image.alpha_composite(
        background,
        glow.filter(ImageFilter.GaussianBlur(70)),
    )

    main_font = _fit_font(
        main_text,
        max_width=int(width * 0.82),
        preferred_size=int(height * 0.31),
        min_size=int(height * 0.18),
        stroke_width=MAIN_STROKE_WIDTH,
    )
    main_width, main_height = _text_bbox(
        main_text,
        font=main_font,
        stroke_width=MAIN_STROKE_WIDTH,
    )

    sub_font = _fit_font(
        sub_text,
        max_width=int(width * 0.56),
        preferred_size=int(height * 0.11),
        min_size=int(height * 0.07),
        stroke_width=SUBTEXT_STROKE_WIDTH,
    )
    sub_width, sub_height = _text_bbox(
        sub_text,
        font=sub_font,
        stroke_width=SUBTEXT_STROKE_WIDTH,
    )
    _, sub_top, _, sub_bottom = _text_bounds(
        sub_text,
        font=sub_font,
        stroke_width=SUBTEXT_STROKE_WIDTH,
    )

    icon_size = max(
        int(height * 0.085),
        min(int(height * 0.12), int(sub_height * 1.55)),
    )
    icon = icon.resize((icon_size, icon_size), Image.Resampling.LANCZOS)

    row_gap = max(18, int(width * 0.012))
    row_spacing = max(40, int(height * 0.045))
    total_row_width = icon_size + row_gap + sub_width
    block_height = main_height + row_spacing + max(icon_size, sub_height)
    block_top = int((height - block_height) / 2) - int(height * 0.03)

    main_x = int((width - main_width) / 2)
    main_y = max(0, block_top)
    row_y = main_y + main_height + row_spacing
    row_x = int((width - total_row_width) / 2)
    sub_x = row_x + icon_size + row_gap
    sub_y = row_y
    sub_visual_center = sub_y + int((sub_top + sub_bottom) / 2)
    icon_y = sub_visual_center - int(icon_size / 2)

    shadow = _icon_shadow(icon)
    background.paste(shadow, (row_x + 4, icon_y + 8), shadow)
    background.paste(icon, (row_x, icon_y), icon)

    _draw_shadowed_text(
        background,
        text=main_text,
        position=(main_x, main_y),
        font=main_font,
        fill=MAIN_TEXT_COLOR,
        shadow_offset=(0, 8),
        shadow_fill=SHADOW_COLOR,
        stroke_width=MAIN_STROKE_WIDTH,
        shadow_blur_radius=max(12, int(height * 0.014)),
    )
    _draw_shadowed_text(
        background,
        text=sub_text,
        position=(sub_x, sub_y),
        font=sub_font,
        fill=SUBTEXT_COLOR,
        shadow_offset=(0, 5),
        shadow_fill=SHADOW_COLOR,
        stroke_width=SUBTEXT_STROKE_WIDTH,
        shadow_blur_radius=max(6, int(height * 0.007)),
    )

    buffer = BytesIO()
    background.save(buffer, format="PNG")
    return buffer.getvalue()
