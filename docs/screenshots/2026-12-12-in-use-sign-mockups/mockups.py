"""Mockups of ADR-0023's options, drawn over a guest screenshot of check 6 (SVG, rendered by rsvg-convert)."""
import base64, subprocess, sys
from pathlib import Path

repo = Path(sys.argv[1])
out = repo / "docs/screenshots/2026-12-12-in-use-sign-mockups"
out.mkdir(parents=True, exist_ok=True)
shot = repo / "docs/screenshots/2026-12-12-check-6-call/04-sharing-screen.png"
data = base64.b64encode(shot.read_bytes()).decode()

CAMERA, MIC, SCREEN = "#30C65A", "#FF9F0A", "#B45AF2"
INK = "#0B1418"


def camera(x, y, c):  # 12 x 10 box at (x, y)
    return (f'<rect x="{x}" y="{y+2}" width="8" height="6" rx="1.5" fill="{c}"/>'
            f'<path d="M{x+8.5} {y+5} L{x+12} {y+2.5} L{x+12} {y+7.5} Z" fill="{c}"/>')


def mic(x, y, c):
    return (f'<rect x="{x+4}" y="{y}" width="4" height="7" rx="2" fill="{c}"/>'
            f'<path d="M{x+2.5} {y+5} a3.5 3.5 0 0 0 7 0" stroke="{c}" stroke-width="1.2" fill="none"/>'
            f'<rect x="{x+5.4}" y="{y+8.4}" width="1.2" height="1.8" fill="{c}"/>')


def screen(x, y, c):
    return (f'<rect x="{x+0.5}" y="{y+1}" width="11" height="7" rx="1" stroke="{c}" stroke-width="1.4" fill="none"/>'
            f'<rect x="{x+3.5}" y="{y+9}" width="5" height="1.2" fill="{c}"/>')


def capsule(cx, top):
    glyphs = [camera, mic, screen]
    w = 8 + len(glyphs) * 12 + (len(glyphs) - 1) * 6 + 8
    x0 = cx - w / 2
    s = (f'<rect x="{x0}" y="{top}" width="{w}" height="18" rx="9" fill="{INK}" fill-opacity="0.92" '
         f'stroke="#FFFFFF" stroke-opacity="0.55" stroke-width="1"/>')
    for i, (g, c) in enumerate(zip(glyphs, [CAMERA, MIC, SCREEN])):
        s += g(x0 + 8 + i * 18, top + 4, c)
    return s


def dot(cx, top):
    return f'<circle cx="{cx}" cy="{top+5}" r="4" fill="{SCREEN}" stroke="#FFFFFF" stroke-opacity="0.7" stroke-width="1"/>'


def pill(cx, top):
    w = 104
    x0 = cx - w / 2
    s = (f'<rect x="{x0}" y="{top}" width="{w}" height="22" rx="11" fill="{INK}" fill-opacity="0.92" '
         f'stroke="#FFFFFF" stroke-opacity="0.35" stroke-width="1"/>')
    for i, (g, c) in enumerate(zip([camera, mic, screen], [CAMERA, MIC, SCREEN])):
        s += g(x0 + 9 + i * 16, top + 6, c)
    s += (f'<text x="{x0 + w - 10}" y="{top + 15.5}" text-anchor="end" font-family="Helvetica" font-size="12" '
          f'font-weight="600" fill="#EBF1EB">14:53</text>')
    return s


OPTIONS = {
    "b-capsule": ("B: a capsule of glyphs, no clicks (about 18 × 64 px)", capsule(640, 3)),
    "b-dot": ("B, variant: one dot, the most sensitive kind's colour (8 px)", dot(640, 3)),
    "c-pill": ("C: the clock pill, turned on, takes clicks (about 22 × 104 px)", pill(640, 4)),
}
image = f'<image href="data:image/png;base64,{data}" x="0" y="0" width="1280" height="800"/>'


def render(name, svg):
    path = out / f"{name}.svg"
    path.write_text(svg)
    subprocess.run(["rsvg-convert", "-o", str(out / f"{name}.png"), str(path)], check=True)
    path.unlink()


for name, (label, overlay) in OPTIONS.items():
    render(name, f'<svg xmlns="http://www.w3.org/2000/svg" width="1280" height="800">{image}{overlay}</svg>')

# The top centre of each, 3 times as large, one above the other.
crop_x, crop_w, crop_h, z = 480, 320, 56, 3
rows = ""
for i, (name, (label, overlay)) in enumerate(OPTIONS.items()):
    y = i * (crop_h * z + 34)
    rows += (f'<text x="8" y="{y + 22}" font-family="Helvetica" font-size="16" fill="#111">{label}</text>'
             f'<svg x="0" y="{y + 30}" width="{crop_w * z}" height="{crop_h * z}" viewBox="{crop_x} 0 {crop_w} {crop_h}">'
             f'{image}{overlay}</svg>')
height = len(OPTIONS) * (crop_h * z + 34)
render("zoomed-top-centre", f'<svg xmlns="http://www.w3.org/2000/svg" width="{crop_w * z}" height="{height}">'
                            f'<rect width="100%" height="100%" fill="#FFFFFF"/>{rows}</svg>')
print(sorted(p.name for p in out.iterdir()))
