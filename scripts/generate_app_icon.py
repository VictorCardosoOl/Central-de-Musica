"""
Gerador determinístico de ícones do Central Studio Pro (Vinyl & Hi-Fi Archive).
Renderiza em 1024×1024 RGBA com superamostragem e exporta:
- assets/central_studio.ico (16, 24, 32, 48, 64, 128, 256 px)
- ui/assets/app_icon.png (256×256)
- ui/assets/favicon.svg (vetorial SVG para navegador/WebView2 e sidebar)
"""

from __future__ import annotations

import math
from pathlib import Path
from PIL import Image, ImageDraw

ICO_SIZES = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]


def _draw_radial_squircle(size: int = 1024) -> Image.Image:
    """Desenha squircle com gradiente radial Deep Forest Obsidian."""
    margin = int(size * 0.05)
    radius = int(size * 0.22)
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        [margin, margin, size - margin - 1, size - margin - 1],
        radius=radius,
        fill=255,
    )

    grad = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    px = grad.load()
    cx = size * 0.30
    cy = size * 0.26
    max_d = math.hypot(size - cx, size - cy)

    # #17382A -> #0F231B -> #0B1A14
    for y in range(size):
        dy = y - cy
        for x in range(size):
            if mask.getpixel((x, y)) == 0:
                continue
            d = min(1.0, math.hypot(x - cx, dy) / max_d)
            r = int(23 + (11 - 23) * d)
            g = int(56 + (26 - 56) * d)
            b = int(42 + (20 - 42) * d)
            px[x, y] = (r, g, b, 255)

    # Sutil borda interna esmeralda translúcida rgba(110, 231, 183, 0.34)
    border_layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    bd = ImageDraw.Draw(border_layer)
    bd.rounded_rectangle(
        [margin + 4, margin + 4, size - margin - 5, size - margin - 5],
        radius=max(8, radius - 4),
        outline=(110, 231, 183, 87),
        width=max(4, int(size * 0.012)),
    )
    return Image.alpha_composite(grad, border_layer)


def render_app_icon_image(size: int = 1024) -> Image.Image:
    """Renderiza o ícone Central Studio em resolução alta RGBA."""
    canvas = _draw_radial_squircle(size)
    overlay = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    cx = cy = size // 2
    vinyl_r = int(size * 0.355)

    # Sombra externa do vinil
    shadow_r = vinyl_r + int(size * 0.016)
    draw.ellipse(
        [cx - shadow_r, cy - shadow_r + int(size * 0.012), cx + shadow_r, cy + shadow_r + int(size * 0.012)],
        fill=(3, 10, 7, 160),
    )

    # Disco de vinil escuro (#08120E) com borda externa fina
    draw.ellipse(
        [cx - vinyl_r, cy - vinyl_r, cx + vinyl_r, cy + vinyl_r],
        fill=(8, 18, 14, 255),
        outline=(52, 211, 153, 55),
        width=max(2, int(size * 0.005)),
    )

    # Brilho especular diagonal suave nos quadrantes superior-esquerdo e inferior-direito
    for offset_r, w, alpha in (
        (0.32, 0.022, 26),
        (0.275, 0.014, 18),
        (0.225, 0.012, 22),
    ):
        rr = int(size * offset_r)
        stroke_w = max(2, int(size * w))
        draw.arc([cx - rr, cy - rr, cx + rr, cy + rr], start=205, end=255, fill=(167, 243, 208, alpha), width=stroke_w)
        draw.arc([cx - rr, cy - rr, cx + rr, cy + rr], start=25, end=75, fill=(167, 243, 208, alpha), width=stroke_w)

    # Sulcos concêntricos sutis
    for idx, ratio in enumerate((0.325, 0.292, 0.258, 0.226, 0.196)):
        rr = int(size * ratio)
        color = (52, 211, 153, 42) if idx % 2 == 0 else (255, 255, 255, 22)
        draw.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], outline=color, width=max(2, int(size * 0.004)))

    # Halo esmeralda suave atrás do selo central
    halo_r = int(size * 0.165)
    draw.ellipse([cx - halo_r, cy - halo_r, cx + halo_r, cy + halo_r], fill=(16, 185, 129, 44))

    # Selo central Esmeralda Hi-Fi (#34D399 -> #0D9668)
    label_r = int(size * 0.138)
    for y in range(cy - label_r, cy + label_r + 1):
        for x in range(cx - label_r, cx + label_r + 1):
            dx = x - cx
            dy = y - cy
            if dx * dx + dy * dy <= label_r * label_r:
                t = ((dx + label_r) + (dy + label_r)) / (4.0 * label_r)
                r = int(52 + (13 - 52) * t)
                g = int(211 + (150 - 211) * t)
                b = int(153 + (104 - 153) * t)
                overlay.putpixel((x, y), (r, g, b, 255))

    # Anel interno claro (#A7F3D0)
    inner_ring_r = int(size * 0.104)
    draw.ellipse(
        [cx - inner_ring_r, cy - inner_ring_r, cx + inner_ring_r, cy + inner_ring_r],
        outline=(167, 243, 208, 220),
        width=max(2, int(size * 0.008)),
    )

    # Pino central escuro (#0B1913) com contorno sutil claro
    spindle_r = int(size * 0.038)
    draw.ellipse(
        [cx - spindle_r, cy - spindle_r, cx + spindle_r, cy + spindle_r],
        fill=(11, 25, 19, 255),
        outline=(236, 253, 245, 165),
        width=max(1, int(size * 0.004)),
    )

    # Braço/Agulha minimalista (Tonearm) no canto superior direito
    pivot_x = int(size * 0.775)
    pivot_y = int(size * 0.245)
    elbow_x = int(size * 0.728)
    elbow_y = int(size * 0.455)
    tip_x = int(size * 0.628)
    tip_y = int(size * 0.575)

    # Sombra do braço
    arm_w = max(4, int(size * 0.026))
    draw.line(
        [(pivot_x + 4, pivot_y + 8), (elbow_x + 4, elbow_y + 8), (tip_x + 4, tip_y + 8)],
        fill=(3, 10, 7, 130),
        width=arm_w + 4,
        joint="curve",
    )
    # Haste em marfim-menta (#ECFDF5)
    draw.line(
        [(pivot_x, pivot_y), (elbow_x, elbow_y), (tip_x, tip_y)],
        fill=(236, 253, 245, 245),
        width=arm_w,
        joint="curve",
    )

    # Pivô metálico superior direito
    piv_outer = int(size * 0.056)
    piv_inner = int(size * 0.026)
    draw.ellipse(
        [pivot_x - piv_outer, pivot_y - piv_outer, pivot_x + piv_outer, pivot_y + piv_outer],
        fill=(20, 48, 37, 255),
        outline=(110, 231, 183, 220),
        width=max(2, int(size * 0.008)),
    )
    draw.ellipse(
        [pivot_x - piv_inner, pivot_y - piv_inner, pivot_x + piv_inner, pivot_y + piv_inner],
        fill=(236, 253, 245, 245),
    )

    # Cápsula/Agulha esmeralda (#6EE7B7)
    head_len = size * 0.052
    head_dx = tip_x - elbow_x
    head_dy = tip_y - elbow_y
    norm = math.hypot(head_dx, head_dy) or 1.0
    ux, uy = head_dx / norm, head_dy / norm
    hx = tip_x - ux * head_len * 0.35
    hy = tip_y - uy * head_len * 0.35
    draw.line(
        [(hx, hy), (tip_x + ux * head_len * 0.45, tip_y + uy * head_len * 0.45)],
        fill=(110, 231, 183, 255),
        width=max(6, int(size * 0.036)),
    )
    dot_r = int(size * 0.013)
    draw.ellipse(
        [tip_x + ux * head_len * 0.45 - dot_r, tip_y + uy * head_len * 0.45 - dot_r,
         tip_x + ux * head_len * 0.45 + dot_r, tip_y + uy * head_len * 0.45 + dot_r],
        fill=(236, 253, 245, 255),
    )

    return Image.alpha_composite(canvas, overlay)


FAVICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" role="img" aria-label="Central Studio">
  <defs>
    <radialGradient id="cs-bg" cx="30%" cy="26%" r="78%">
      <stop offset="0%" stop-color="#17382A" />
      <stop offset="55%" stop-color="#0F231B" />
      <stop offset="100%" stop-color="#0B1A14" />
    </radialGradient>
    <linearGradient id="cs-em" x1="25%" y1="20%" x2="80%" y2="85%">
      <stop offset="0%" stop-color="#34D399" />
      <stop offset="100%" stop-color="#0D9668" />
    </linearGradient>
  </defs>
  <rect x="3" y="3" width="58" height="58" rx="14" fill="url(#cs-bg)" stroke="#6EE7B7" stroke-opacity="0.34" stroke-width="1.5" />
  <circle cx="32" cy="32" r="22" fill="#08120E" stroke="#34D399" stroke-opacity="0.28" stroke-width="1" />
  <circle cx="32" cy="32" r="19" fill="none" stroke="#34D399" stroke-opacity="0.18" stroke-width="0.9" />
  <circle cx="32" cy="32" r="15.5" fill="none" stroke="#FFFFFF" stroke-opacity="0.10" stroke-width="0.8" />
  <path d="M18 19 A18 18 0 0 1 28 14.5" fill="none" stroke="#A7F3D0" stroke-opacity="0.24" stroke-width="1.8" stroke-linecap="round" />
  <path d="M46 45 A18 18 0 0 1 36 49.5" fill="none" stroke="#A7F3D0" stroke-opacity="0.22" stroke-width="1.8" stroke-linecap="round" />
  <circle cx="32" cy="32" r="10.8" fill="#10B981" fill-opacity="0.18" />
  <circle cx="32" cy="32" r="8.8" fill="url(#cs-em)" />
  <circle cx="32" cy="32" r="6.4" fill="none" stroke="#A7F3D0" stroke-opacity="0.86" stroke-width="0.9" />
  <circle cx="32" cy="32" r="2.5" fill="#0B1913" stroke="#ECFDF5" stroke-opacity="0.7" stroke-width="0.7" />
  <path d="M49.5 16 L46.5 29 L40 36.8" fill="none" stroke="#ECFDF5" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" />
  <line x1="41.4" y1="35.1" x2="39.2" y2="37.8" stroke="#6EE7B7" stroke-width="2.8" stroke-linecap="round" />
  <circle cx="49.5" cy="16" r="3.6" fill="#143025" stroke="#6EE7B7" stroke-width="1.1" />
  <circle cx="49.5" cy="16" r="1.5" fill="#ECFDF5" />
</svg>
"""


def generate_all_icons(project_root: Path | None = None) -> dict[str, Path]:
    root = (project_root or Path(__file__).resolve().parent.parent).resolve()
    assets_dir = root / "assets"
    ui_assets_dir = root / "packages" / "studio-ui" / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)
    ui_assets_dir.mkdir(parents=True, exist_ok=True)

    master = render_app_icon_image(1024)

    ico_path = assets_dir / "central_studio.ico"
    largest = master.resize((256, 256), Image.Resampling.LANCZOS)
    largest.save(ico_path, format="ICO", sizes=ICO_SIZES)

    png_path = ui_assets_dir / "app_icon.png"
    largest.save(png_path, format="PNG")

    svg_path = ui_assets_dir / "favicon.svg"
    svg_path.write_text(FAVICON_SVG, encoding="utf-8")

    return {"ico": ico_path, "png": png_path, "svg": svg_path}


if __name__ == "__main__":
    out = generate_all_icons()
    for key, path in out.items():
        print(f"Generated {key}: {path}")
