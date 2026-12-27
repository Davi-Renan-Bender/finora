"""Gerador declarativo de icones PWA e favicons do Finora via SDF (Python puro).

Usa apenas biblioteca padrao (argparse, math, pathlib, struct, zlib) para manter
zero dependencias externas no Windows e produzir SVGs compativeis com CSP estrita.
"""

from __future__ import annotations

import argparse
import math
import struct
import zlib
from dataclasses import dataclass
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = ROOT_DIR / "app" / "static"
ICONS_DIR = STATIC_DIR / "icons"

CANVAS = 512.0
HALF_CANVAS = 256.0
ANY_CORNER_RADIUS = 112.0


@dataclass(frozen=True)
class Palette:
    """Cores hexadecimais de uma paleta de marca."""

    name: str
    bg: str
    mark: str
    accent: str
    light_mark: str
    light_accent: str


PALETTES: dict[str, Palette] = {
    "A": Palette(
        name="Ardosia e Ambar",
        bg="#141A24",
        mark="#E2A856",
        accent="#F3EDE2",
        light_mark="#B45309",
        light_accent="#141A24",
    ),
    "A2": Palette(
        name="Azul-Noite",
        bg="#0F172A",
        mark="#F8FAFC",
        accent="#4F7CFF",
        light_mark="#0F172A",
        light_accent="#2563EB",
    ),
    "B": Palette(
        name="Petroleo e Areia",
        bg="#102A2E",
        mark="#E6C7A8",
        accent="#C87D55",
        light_mark="#102A2E",
        light_accent="#9A4A38",
    ),
    "B2": Palette(
        name="Terracota e Linho",
        bg="#9A4A38",
        mark="#FBF6EF",
        accent="#F2DEC7",
        light_mark="#9A4A38",
        light_accent="#5C281E",
    ),
    "C": Palette(
        name="Obsidiana e Pedra",
        bg="#111110",
        mark="#F3EFE6",
        accent="#A8A29E",
        light_mark="#111110",
        light_accent="#57534E",
    ),
    "C2": Palette(
        name="Indigo e Lima",
        bg="#1E1B4B",
        mark="#D9F99D",
        accent="#F8FAFC",
        light_mark="#1E1B4B",
        light_accent="#4D7C0F",
    ),
}

CONCEPT_DEFAULT_PALETTE: dict[str, str] = {
    "C1": "A",
    "C2": "B",
    "C3": "C",
    "C4": "C2",
    "C5": "A2",
}

RGB = tuple[float, float, float]


def _hex_to_rgb(value: str) -> RGB:
    cleaned = value.lstrip("#")
    return (
        float(int(cleaned[0:2], 16)),
        float(int(cleaned[2:4], 16)),
        float(int(cleaned[4:6], 16)),
    )


def _clamp01(value: float) -> float:
    if value <= 0.0:
        return 0.0
    if value >= 1.0:
        return 1.0
    return value


def _sd_round_box(
    px: float,
    py: float,
    cx: float,
    cy: float,
    hx: float,
    hy: float,
    radius: float,
) -> float:
    dx = abs(px - cx) - (hx - radius)
    dy = abs(py - cy) - (hy - radius)
    ox = dx if dx > 0.0 else 0.0
    oy = dy if dy > 0.0 else 0.0
    inside = dx if dx > dy else dy
    if inside > 0.0:
        inside = 0.0
    return math.hypot(ox, oy) + inside - radius


def _sd_circle(px: float, py: float, cx: float, cy: float, radius: float) -> float:
    return math.hypot(px - cx, py - cy) - radius


def _sd_semicircle(
    px: float,
    py: float,
    cx: float,
    cy: float,
    radius: float,
    upper: bool,
) -> float:
    d_circle = _sd_circle(px, py, cx, cy, radius)
    d_plane = (py - cy) if upper else (cy - py)
    return d_circle if d_circle > d_plane else d_plane


def _sd_triangle(
    px: float,
    py: float,
    ax: float,
    ay: float,
    bx: float,
    by: float,
    cx: float,
    cy: float,
) -> float:
    e0x, e0y = bx - ax, by - ay
    e1x, e1y = cx - bx, cy - by
    e2x, e2y = ax - cx, ay - cy
    v0x, v0y = px - ax, py - ay
    v1x, v1y = px - bx, py - by
    v2x, v2y = px - cx, py - cy

    t0 = _clamp01((v0x * e0x + v0y * e0y) / (e0x * e0x + e0y * e0y))
    t1 = _clamp01((v1x * e1x + v1y * e1y) / (e1x * e1x + e1y * e1y))
    t2 = _clamp01((v2x * e2x + v2y * e2y) / (e2x * e2x + e2y * e2y))

    pq0x, pq0y = v0x - e0x * t0, v0y - e0y * t0
    pq1x, pq1y = v1x - e1x * t1, v1y - e1y * t1
    pq2x, pq2y = v2x - e2x * t2, v2y - e2y * t2

    s = 1.0 if (e0x * e2y - e0y * e2x) >= 0.0 else -1.0
    d0 = pq0x * pq0x + pq0y * pq0y
    d1 = pq1x * pq1x + pq1y * pq1y
    d2 = pq2x * pq2x + pq2y * pq2y

    c0 = s * (v0x * e0y - v0y * e0x)
    c1 = s * (v1x * e1y - v1y * e1x)
    c2 = s * (v2x * e2y - v2y * e2x)

    dist = math.sqrt(min(d0, d1, d2))
    inside = min(c0, c1, c2)
    return -dist if inside > 0.0 else dist


def _concept_layers(concept: str, px: float, py: float) -> tuple[float, float]:
    """Retorna (dist_mark, dist_accent) em coordenadas de 512x512."""
    if concept == "C1":
        # Estrato: dois semicirculos separados por horizonte de 36 px.
        d_mark = _sd_semicircle(px, py, 256.0, 238.0, 146.0, upper=True)
        d_accent = _sd_semicircle(px, py, 256.0, 274.0, 146.0, upper=False)
        return d_mark, d_accent

    if concept == "C2":
        # Duplo Plano: dois quadrados arredondados deslocados (pessoal e familia).
        d_mark = _sd_round_box(px, py, 218.0, 218.0, 88.0, 88.0, 40.0)
        d_accent = _sd_round_box(px, py, 294.0, 294.0, 88.0, 88.0, 40.0)
        return d_mark, d_accent

    if concept == "C3":
        # Portico: arco superior aberto sobre base retangular (cofre/contabil).
        d_arch = _sd_semicircle(px, py, 256.0, 260.0, 124.0, upper=True)
        d_pillars = _sd_round_box(px, py, 256.0, 299.0, 124.0, 39.0, 0.0)
        d_outer = d_arch if d_arch < d_pillars else d_pillars
        d_hole_top = _sd_circle(px, py, 256.0, 260.0, 62.0)
        d_hole_bot = _sd_round_box(px, py, 256.0, 304.0, 62.0, 56.0, 0.0)
        d_hole = d_hole_top if d_hole_top < d_hole_bot else d_hole_bot
        d_mark = d_outer if d_outer > -d_hole else -d_hole
        d_accent = _sd_round_box(px, py, 256.0, 368.0, 124.0, 22.0, 11.0)
        return d_mark, d_accent

    if concept == "C4":
        # Fulcro: barra de equilibrio horizontal sobre triangulo central.
        d_beam = _sd_round_box(px, py, 256.0, 212.0, 134.0, 19.0, 19.0)
        d_dot_l = _sd_circle(px, py, 160.0, 156.0, 22.0)
        d_mark = d_beam if d_beam < d_dot_l else d_dot_l
        d_tri = _sd_triangle(px, py, 256.0, 248.0, 186.0, 354.0, 326.0, 354.0)
        d_dot_r = _sd_circle(px, py, 352.0, 156.0, 22.0)
        d_accent = d_tri if d_tri < d_dot_r else d_dot_r
        return d_mark, d_accent

    # C5: Monograma geometrico F.
    d_stem = _sd_round_box(px, py, 184.0, 256.0, 30.0, 140.0, 20.0)
    d_top = _sd_round_box(px, py, 272.0, 146.0, 96.0, 30.0, 20.0)
    d_mark = d_stem if d_stem < d_top else d_top
    d_accent = _sd_round_box(px, py, 258.0, 252.0, 74.0, 28.0, 18.0)
    return d_mark, d_accent


def _svg_shapes(concept: str, mark: str, accent: str) -> str:
    if concept == "C1":
        return (
            f'<path d="M110 238a146 146 0 0 1 292 0Z" fill="{mark}"/>'
            f'<path d="M110 274a146 146 0 0 0 292 0Z" fill="{accent}"/>'
        )
    if concept == "C2":
        return (
            f'<rect x="206" y="206" width="176" height="176" rx="40"'
            f' fill="{accent}"/>'
            f'<rect x="130" y="130" width="176" height="176" rx="40"'
            f' fill="{mark}"/>'
        )
    if concept == "C3":
        return (
            f'<path d="M132 338V260a124 124 0 0 1 248 0v78h-62v-78'
            f'a62 62 0 0 0-124 0v78Z" fill="{mark}"/>'
            f'<rect x="132" y="346" width="248" height="44" rx="11"'
            f' fill="{accent}"/>'
        )
    if concept == "C4":
        return (
            f'<circle cx="160" cy="156" r="22" fill="{mark}"/>'
            f'<circle cx="352" cy="156" r="22" fill="{accent}"/>'
            f'<rect x="122" y="193" width="268" height="38" rx="19"'
            f' fill="{mark}"/>'
            f'<polygon points="256,248 186,354 326,354" fill="{accent}"/>'
        )
    return (
        f'<rect x="154" y="116" width="60" height="280" rx="20" fill="{mark}"/>'
        f'<rect x="176" y="116" width="192" height="60" rx="20" fill="{mark}"/>'
        f'<rect x="184" y="224" width="148" height="56" rx="18" fill="{accent}"/>'
    )


def _render_svg(
    concept: str,
    mark: str,
    accent: str,
    bg: str | None = None,
    rounded: bool = False,
) -> str:
    rect = ""
    if bg is not None:
        rx_attr = f' rx="{int(ANY_CORNER_RADIUS)}"' if rounded else ""
        rect = f'<rect width="512" height="512"{rx_attr} fill="{bg}"/>'
    shapes = _svg_shapes(concept, mark, accent)
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">'
        f"{rect}{shapes}</svg>"
    )


def _png_chunk(chunk_type: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(chunk_type + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + chunk_type + data + struct.pack(">I", crc)


def _encode_png(width: int, height: int, rows: bytearray, color_type: int) -> bytes:
    ihdr = struct.pack(">IIBBBBB", width, height, 8, color_type, 0, 0, 0)
    compressed = zlib.compress(bytes(rows), level=9)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", compressed)
        + _png_chunk(b"IEND", b"")
    )


def _render_png(
    size: int,
    concept: str,
    mark_hex: str,
    accent_hex: str,
    bg_hex: str | None,
    rounded: bool,
    scale_factor: float = 1.0,
) -> bytes:
    mark = _hex_to_rgb(mark_hex)
    accent = _hex_to_rgb(accent_hex)
    has_bg = bg_hex is not None
    bg = _hex_to_rgb(bg_hex) if bg_hex is not None else (0.0, 0.0, 0.0)
    opaque = has_bg and not rounded
    color_type = 2 if opaque else 6

    step = CANVAS / float(size)
    aa = max(step * 0.9, 1.0)
    inv_aa = 1.0 / aa
    inv_scale = 1.0 / scale_factor
    rows = bytearray()

    for iy in range(size):
        rows.append(0)
        py = (iy + 0.5) * step
        my = HALF_CANVAS + (py - HALF_CANVAS) * inv_scale
        for ix in range(size):
            px = (ix + 0.5) * step
            mx = HALF_CANVAS + (px - HALF_CANVAS) * inv_scale

            d_mark, d_accent = _concept_layers(concept, mx, my)
            a_accent = _clamp01(0.5 - (d_accent * scale_factor) * inv_aa)
            a_mark = _clamp01(0.5 - (d_mark * scale_factor) * inv_aa)

            if opaque:
                r, g, b = bg
                if a_accent > 0.0:
                    inv = 1.0 - a_accent
                    r = r * inv + accent[0] * a_accent
                    g = g * inv + accent[1] * a_accent
                    b = b * inv + accent[2] * a_accent
                if a_mark > 0.0:
                    inv = 1.0 - a_mark
                    r = r * inv + mark[0] * a_mark
                    g = g * inv + mark[1] * a_mark
                    b = b * inv + mark[2] * a_mark
                rows.append(int(r + 0.5))
                rows.append(int(g + 0.5))
                rows.append(int(b + 0.5))
                continue

            if has_bg:
                d_bg = (
                    _sd_round_box(
                        px,
                        py,
                        HALF_CANVAS,
                        HALF_CANVAS,
                        HALF_CANVAS,
                        HALF_CANVAS,
                        ANY_CORNER_RADIUS,
                    )
                    if rounded
                    else -100.0
                )
                dst_a = _clamp01(0.5 - d_bg * inv_aa)
                dst_r = bg[0] * dst_a
                dst_g = bg[1] * dst_a
                dst_b = bg[2] * dst_a
            else:
                dst_a = 0.0
                dst_r = 0.0
                dst_g = 0.0
                dst_b = 0.0

            if a_accent > 0.0:
                inv = 1.0 - a_accent
                dst_r = accent[0] * a_accent + dst_r * inv
                dst_g = accent[1] * a_accent + dst_g * inv
                dst_b = accent[2] * a_accent + dst_b * inv
                dst_a = a_accent + dst_a * inv

            if a_mark > 0.0:
                inv = 1.0 - a_mark
                dst_r = mark[0] * a_mark + dst_r * inv
                dst_g = mark[1] * a_mark + dst_g * inv
                dst_b = mark[2] * a_mark + dst_b * inv
                dst_a = a_mark + dst_a * inv

            if dst_a > 0.0:
                out_r = int(min(255.0, dst_r / dst_a + 0.5))
                out_g = int(min(255.0, dst_g / dst_a + 0.5))
                out_b = int(min(255.0, dst_b / dst_a + 0.5))
                out_a = int(min(255.0, dst_a * 255.0 + 0.5))
            else:
                out_r = out_g = out_b = out_a = 0

            rows.append(out_r)
            rows.append(out_g)
            rows.append(out_b)
            rows.append(out_a)

    return _encode_png(size, size, rows, color_type)


def _build_ico(images: list[tuple[int, bytes]]) -> bytes:
    """Empacota PNGs (16x16, 32x32) no container ICO moderno."""
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    entries = bytearray()
    payload = bytearray()
    for size, png_data in images:
        dim = 0 if size >= 256 else size
        entries.extend(
            struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(png_data), offset)
        )
        payload.extend(png_data)
        offset += len(png_data)
    return header + bytes(entries) + bytes(payload)


def generate_all(concept: str, palette_key: str) -> list[Path]:
    palette = PALETTES[palette_key]
    ICONS_DIR.mkdir(parents=True, exist_ok=True)
    STATIC_DIR.mkdir(parents=True, exist_ok=True)

    icon_svg = _render_svg(
        concept, palette.mark, palette.accent, bg=palette.bg, rounded=True
    )
    brand_svg = _render_svg(concept, palette.mark, palette.accent)
    fav_light_svg = _render_svg(concept, palette.light_mark, palette.light_accent)
    fav_dark_svg = _render_svg(concept, palette.mark, palette.accent)

    png_192 = _render_png(192, concept, palette.mark, palette.accent, palette.bg, True)
    png_512 = _render_png(512, concept, palette.mark, palette.accent, palette.bg, True)
    png_192_mask = _render_png(
        192, concept, palette.mark, palette.accent, palette.bg, False
    )
    png_512_mask = _render_png(
        512, concept, palette.mark, palette.accent, palette.bg, False
    )
    png_apple = _render_png(
        180, concept, palette.mark, palette.accent, palette.bg, False
    )
    png_fav_16 = _render_png(
        16,
        concept,
        palette.mark,
        palette.accent,
        palette.bg,
        True,
        scale_factor=1.16,
    )
    png_fav_32 = _render_png(
        32,
        concept,
        palette.mark,
        palette.accent,
        palette.bg,
        True,
        scale_factor=1.16,
    )
    ico_bytes = _build_ico([(16, png_fav_16), (32, png_fav_32)])

    outputs: dict[Path, bytes] = {
        ICONS_DIR / "icon.svg": icon_svg.encode("utf-8"),
        ICONS_DIR / "brand-mark.svg": brand_svg.encode("utf-8"),
        ICONS_DIR / "favicon-light.svg": fav_light_svg.encode("utf-8"),
        ICONS_DIR / "favicon-dark.svg": fav_dark_svg.encode("utf-8"),
        ICONS_DIR / "icon-192.png": png_192,
        ICONS_DIR / "icon-512.png": png_512,
        ICONS_DIR / "icon-192-maskable.png": png_192_mask,
        ICONS_DIR / "icon-512-maskable.png": png_512_mask,
        ICONS_DIR / "apple-touch-icon.png": png_apple,
        ICONS_DIR / "favicon-16.png": png_fav_16,
        ICONS_DIR / "favicon-32.png": png_fav_32,
        STATIC_DIR / "apple-touch-icon.png": png_apple,
        STATIC_DIR / "favicon.ico": ico_bytes,
    }

    written: list[Path] = []
    for path, content in outputs.items():
        path.write_bytes(content)
        written.append(path)
    return written


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Gera icones PWA e favicons do Finora via SDF (Python puro)."
    )
    parser.add_argument(
        "--concept",
        choices=sorted(CONCEPT_DEFAULT_PALETTE),
        default="C1",
        help="Conceito geometrico (padrao: C1 - Estrato).",
    )
    parser.add_argument(
        "--palette",
        choices=sorted(PALETTES),
        default=None,
        help="Paleta de cores (padrao: recomendada do conceito).",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    palette_key = args.palette or CONCEPT_DEFAULT_PALETTE[args.concept]
    palette = PALETTES[palette_key]
    written = generate_all(args.concept, palette_key)
    print(f"Conceito: {args.concept} | Paleta: {palette_key} ({palette.name})")
    print(f"Arquivos gerados: {len(written)}")
    for path in written:
        rel = path.relative_to(ROOT_DIR)
        print(f"  {rel} ({path.stat().st_size} B)")


if __name__ == "__main__":
    main()
