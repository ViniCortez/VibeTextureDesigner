"""Writes the Vibe brand SVGs (mark, product mark, lockups, README banners)."""
from pathlib import Path

OUT = Path(__file__).parent
FONT = "Inter"
VIBE = ("#8B5CF6", "#06B6D4")      # violet -> cyan: the Vibe series
TEXTURE = ("#F97316", "#EC4899")   # amber -> pink: Texture Designer


def glyph(dx=0.0, dy=0.0, s=1.0, color="#FFFFFF"):
    """The V + wave glyph inside a 512 box."""
    t = f'transform="translate({dx} {dy}) scale({s})"'
    return (f'<g {t}><path d="M115 140 L213 370 L311 140" fill="none" stroke="{color}" stroke-width="62" '
            f'stroke-linecap="round" stroke-linejoin="round"/>'
            f'<path d="M290 374 C312 346 334 346 356 374 C378 402 400 402 422 374" fill="none" stroke="{color}" '
            f'stroke-opacity="0.85" stroke-width="30" stroke-linecap="round"/></g>')


def tile(colors, gid, x=0, y=0, size=512, pattern=False):
    s = size / 512
    grad = (f'<linearGradient id="{gid}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{colors[0]}"/>'
            f'<stop offset="1" stop-color="{colors[1]}"/></linearGradient>')
    body = f'<rect width="512" height="512" rx="116" fill="url(#{gid})"/>'
    if pattern:  # texture swatch grid: the product's own touch
        cells = "".join(f'<rect x="{40 + i * 72}" y="{40 + j * 72}" width="72" height="72" fill="#FFFFFF" '
                        f'fill-opacity="0.07"/>' for i in range(6) for j in range(6) if (i + j) % 2 == 0)
        body += f'<g clip-path="url(#c{gid})">{cells}</g>'
        grad += f'<clipPath id="c{gid}"><rect width="512" height="512" rx="116"/></clipPath>'
    return grad, f'<g transform="translate({x} {y}) scale({s})">{body}{glyph()}</g>'


def svg(w, h, defs, body, bg=None):
    back = f'<rect width="{w}" height="{h}" fill="{bg}"/>' if bg else ""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">'
            f'<defs>{defs}</defs>{back}{body}</svg>')


def text(x, y, value, size, color, weight=600, spacing=0, anchor="start"):
    return (f'<text x="{x}" y="{y}" font-family="{FONT}" font-weight="{weight}" font-size="{size}" '
            f'letter-spacing="{spacing}" fill="{color}" text-anchor="{anchor}">{value}</text>')


def write(name, content):
    (OUT / name).write_text(content, encoding="utf-8")


# Series mark and product mark
d, b = tile(VIBE, "v"); write("vibe_mark.svg", svg(512, 512, d, b))
d, b = tile(TEXTURE, "t", pattern=True); write("texture_designer_mark.svg", svg(512, 512, d, b))

# Series wordmark lockup (light text, for dark backgrounds)
for theme, fg in (("dark", "#FFFFFF"), ("light", "#0F0F14")):
    d, b = tile(VIBE, "v", 0, 0, 200)
    write(f"vibe_lockup_{theme}.svg", svg(640, 200, d, b + text(236, 150, "vibe", 156, fg, 600, -6)))
    d, b = tile(TEXTURE, "t", 0, 0, 200, pattern=True)
    sub = "#A1A1AA" if theme == "dark" else "#52525B"
    write(f"texture_designer_lockup_{theme}.svg",
          svg(1000, 200, d, b + text(238, 74, "VIBE", 40, sub, 600, 10) + text(232, 162, "Texture Designer", 86, fg, 600, -2)))

# README banner: dark card with corner marks
W, H = 1280, 520
corners = "".join(f'<path d="{p}" fill="none" stroke="#3F3F46" stroke-width="4"/>' for p in (
    "M96 150 V96 H150", f"M{W-150} 96 H{W-96} V150", f"M96 {H-150} V{H-96} H150", f"M{W-150} {H-96} H{W-96} V{H-150}"))
glow = ('<radialGradient id="glow" cx="0.5" cy="0.5" r="0.6"><stop offset="0" stop-color="#EC4899" stop-opacity="0.18"/>'
        '<stop offset="1" stop-color="#0B0B10" stop-opacity="0"/></radialGradient>')
d, b = tile(TEXTURE, "t", 206, 165, 170, pattern=True)
body = (f'<rect width="{W}" height="{H}" rx="28" fill="#0B0B10"/><rect width="{W}" height="{H}" fill="url(#glow)"/>' + corners + b
        + text(408, 228, "VIBE", 34, "#A1A1AA", 600, 10) + text(402, 308, "Texture Designer", 84, "#FFFFFF", 600, -2)
        + text(W / 2, 412, "Agent-first PBR texturing: describe the wear, get game-ready maps.", 28, "#A1A1AA", 400, 0, "middle"))
write("banner.svg", svg(W, H, glow + d, body))
