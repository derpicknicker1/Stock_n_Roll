"""Generiert die Stock'n'Roll-Markengrafiken als SVG (Vektor, transparent)."""
import math
import sys
from pathlib import Path

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / "svg")
OUT.mkdir(parents=True, exist_ok=True)

CYAN = "#22D3EE"
CYAN_HI = "#5EEBFF"
TEAL = "#2EE6C5"
BG = "#171C20"
GREY = "#9AA7B4"

C30, S30 = math.cos(math.radians(30)), 0.5


def iso(x, y, z, ox=256, oy=300, s=1.0):
    """x nach rechts-vorne, y nach links-vorne, z nach oben."""
    return (ox + (x - y) * C30 * s, oy + (x + y) * S30 * s - z * s)


def pts(ps):
    return " ".join(f"{x:.1f},{y:.1f}" for x, y in ps)


# --------------------------------------------------------------- Geometrie
W, H = 150, 120          # Kantenlänge Grundfläche, Höhe
OX, OY = 256, 250        # Lage der hinteren oberen Ecke
P = lambda x, y, z: iso(x, y, z, OX, OY)

T_back, T_right, T_front, T_left = P(0, 0, 0), P(W, 0, 0), P(W, W, 0), P(0, W, 0)
B_right, B_front, B_left = P(W, 0, -H), P(W, W, -H), P(0, W, -H)
FL = 62  # Klappenlänge

# Klappen: vordere klappen nach außen/unten, hintere nach außen/oben
flap_front_r = [T_right, T_front, P(W + FL * .62, W, -FL * .55), P(W + FL * .62, 0, -FL * .55)]
flap_front_l = [T_front, T_left, P(0, W + FL * .62, -FL * .55), P(W, W + FL * .62, -FL * .55)]
flap_back_r = [T_back, T_right, P(W, -FL * .78, FL * .32), P(0, -FL * .78, FL * .32)]
flap_back_l = [T_left, T_back, P(-FL * .78, 0, FL * .32), P(-FL * .78, W, FL * .32)]

# Barcode auf der Öffnungsfläche (iso-Ebene z=0): Matrix für (u,v) -> Bild
def top_matrix(u0, v0):
    a = (C30, S30)    # +x
    b = (-C30, S30)   # +y
    o = P(u0, v0, 0)
    return f"matrix({a[0]:.4f},{a[1]:.4f},{b[0]:.4f},{b[1]:.4f},{o[0]:.1f},{o[1]:.1f})"


BARS = [3, 1, 2, 1, 1, 3, 1, 2, 2, 1, 3, 1, 1, 2, 1, 3, 2, 1]


def barcode(x0, y0, w, h, color, frame=True, sw=3.2):
    """Barcode mit Scan-Rahmen in flachen Koordinaten (u nach rechts, v nach unten)."""
    unit = w / (sum(BARS) + len(BARS) * 0.9)
    out, x, on = [], x0, True
    for b in BARS:
        bw = b * unit
        if on:
            out.append(f'<rect x="{x:.2f}" y="{y0:.2f}" width="{bw:.2f}" height="{h:.2f}" rx="{min(bw, 1.2) / 2:.2f}" fill="{color}"/>')
        x += bw + unit * 0.9 * (0 if on else 1)
        on = not on
    if frame:
        m, c = 9, 11  # Abstand, Eckenlänge
        x1, y1, x2, y2 = x0 - m, y0 - m, x0 + w + m, y0 + h + m
        d = (f"M{x1},{y1 + c}V{y1}H{x1 + c} M{x2 - c},{y1}H{x2}V{y1 + c} "
             f"M{x2},{y2 - c}V{y2}H{x2 - c} M{x1 + c},{y2}H{x1}V{y2 - c}")
        out.append(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{sw}" stroke-linecap="round" stroke-linejoin="round"/>')
    return "\n".join(out)


# Scanner: in lokalen Koordinaten gezeichnet (Nase links unten), dann rotiert
SCANNER = (
    # Kopf (lang, vorne breiter) + schräger Griff, eine Kontur
    "M0,-24 C0,-34 8,-40 18,-40 L112,-34 C128,-33 138,-24 138,-10 "
    "C138,2 130,10 118,11 L100,12 C94,12 91,17 93,23 L116,84 C120,95 114,104 103,106 "
    "L95,107 C86,108 80,104 77,95 L58,30 C56,24 51,21 45,21 L18,21 C8,21 0,15 0,5 Z"
)
SCANNER_DETAIL = [
    "M16,-32 L16,14",                      # Frontscheibe
]


def scanner_group(stroke, sw, fill="none", detail=True, extra=""):
    parts = [f'<path d="{SCANNER}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}" stroke-linejoin="round"/>']
    if detail:
        for d in SCANNER_DETAIL:
            parts.append(f'<path d="{d}" fill="none" stroke="{stroke}" stroke-width="{sw * .8}" stroke-linecap="round"/>')
        parts.append(f'<rect x="88" y="-28" width="24" height="9" rx="4.5" fill="none" stroke="{stroke}" stroke-width="{sw * .7}"/>')
    parts.append(extra)
    return "\n".join(parts)


SC_X, SC_Y, SC_ROT, SC_S = 304, 190, -28, 0.80
NOSE = (-4, -12)  # lokaler Punkt der Scanöffnung


def local_to_img(x, y):
    r = math.radians(SC_ROT)
    xs, ys = x * SC_S, y * SC_S
    return (SC_X + xs * math.cos(r) - ys * math.sin(r), SC_Y + xs * math.sin(r) + ys * math.cos(r))


BC_U, BC_V, BC_W, BC_H = 42, 58, 66, 30  # Barcode-Lage auf der Oberseite (flach)


def beam_polygon():
    n1, n2 = local_to_img(0, -24), local_to_img(0, 5)
    # Zielfläche: Barcode-Ecken in Bildkoordinaten
    def top(u, v):
        return P(0, 0, 0)[0] + u * C30 - v * C30, P(0, 0, 0)[1] + u * S30 + v * S30
    corners = [top(BC_U - 6, BC_V - 4), top(BC_U + BC_W + 6, BC_V - 4),
               top(BC_U + BC_W + 6, BC_V + BC_H + 4), top(BC_U - 6, BC_V + BC_H + 4)]
    xs = sorted(corners, key=lambda p: math.atan2(p[1] - n1[1], p[0] - n1[0]))
    pts_ = sorted(set([n1, n2] + corners))
    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lo, hi = [], []
    for q in pts_:
        while len(lo) >= 2 and cross(lo[-2], lo[-1], q) <= 0:
            lo.pop()
        lo.append(q)
    for q in reversed(pts_):
        while len(hi) >= 2 and cross(hi[-2], hi[-1], q) <= 0:
            hi.pop()
        hi.append(q)
    return lo[:-1] + hi[:-1]


def mark(style="neon", stroke=None, sw=7):
    """style: neon (mit Leuchten), flat (einfarbig cyan), mono (eine Farbe)."""
    col = stroke or CYAN
    bar_col = TEAL if style == "neon" else (CYAN_HI if style == "flat" else col)
    defs, glow = "", ""
    if style == "neon":
        defs = f"""
  <defs>
    <filter id="glow" x="-30%" y="-30%" width="160%" height="160%">
      <feGaussianBlur stdDeviation="6" result="b"/>
      <feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge>
    </filter>
    <linearGradient id="beam" gradientUnits="userSpaceOnUse" x1="{local_to_img(0,0)[0]:.0f}" y1="{local_to_img(0,0)[1]:.0f}" x2="{P(BC_U+BC_W/2,BC_V+BC_H/2,0)[0]:.0f}" y2="{P(BC_U+BC_W/2,BC_V+BC_H/2,0)[1]:.0f}">
      <stop offset="0" stop-color="{CYAN_HI}" stop-opacity=".85"/>
      <stop offset="1" stop-color="{CYAN}" stop-opacity=".18"/>
    </linearGradient>
    <linearGradient id="face" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="{CYAN}" stop-opacity=".20"/>
      <stop offset="1" stop-color="{CYAN}" stop-opacity=".04"/>
    </linearGradient>
  </defs>"""
        glow = ' filter="url(#glow)"'
    face_fill = "url(#face)" if style == "neon" else "none"
    beam_fill = "url(#beam)" if style == "neon" else col
    beam_op = "1" if style == "neon" else ".28"
    line = f'fill="none" stroke="{col}" stroke-width="{sw}" stroke-linejoin="round" stroke-linecap="round"'
    rot = f"translate({SC_X},{SC_Y}) rotate({SC_ROT}) scale({SC_S})"
    inner_open = [T_back, T_right, T_front, T_left]
    body = f"""{defs}
  <g{glow}>
    <!-- Innenraum / Öffnung -->
    <polygon points="{pts(inner_open)}" fill="{face_fill}" stroke="none"/>
    <!-- Barcode auf der Öffnung -->
    <g transform="{top_matrix(0, 0)}">
{barcode(BC_U, BC_V, BC_W, BC_H, bar_col, sw=sw * .55)}
    </g>
    <!-- Lichtkegel -->
    <polygon points="{pts(beam_polygon())}" fill="{beam_fill}" opacity="{beam_op}"/>
    <!-- Karton -->
    <polygon points="{pts(flap_back_l)}" {line}/>
    <polygon points="{pts(flap_back_r)}" {line}/>
    <polygon points="{pts([T_left, T_front, B_front, B_left])}" fill="{face_fill}" {line.replace('fill="none" ', '')}/>
    <polygon points="{pts([T_front, T_right, B_right, B_front])}" fill="{face_fill}" {line.replace('fill="none" ', '')}/>
    <polygon points="{pts(flap_front_l)}" {line}/>
    <polygon points="{pts(flap_front_r)}" {line}/>
    <!-- Scanner -->
    <g transform="{rot}">
{scanner_group(col, sw / SC_S, fill=(BG if style == 'neon' else 'none'))}
      <path d="M0,-22 L0,3" stroke="{CYAN_HI if style == 'neon' else col}" stroke-width="{sw * 1.6 / SC_S}" stroke-linecap="round"/>
    </g>
  </g>"""
    return body


def svg(content, w=512, h=512, vb=None):
    vb = vb or f"0 0 {w} {h}"
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="{vb}">{content}\n</svg>\n'


# --------------------------------------------------------------- Schrift als Pfade
FONT = TTFont("/usr/share/fonts/opentype/inter/Inter-Bold.otf")
FONT_M = TTFont("/usr/share/fonts/opentype/inter/Inter-Medium.otf")


def text_paths(text_parts, x, y, size, font=FONT, tracking=0.0):
    """text_parts: [(text, color)]. Gibt (svg, breite) zurück."""
    gs = font.getGlyphSet()
    cmap = font.getBestCmap()
    upm = font["head"].unitsPerEm
    sc = size / upm
    hmtx = font["hmtx"]
    out, cx = [], x
    for txt, color in text_parts:
        for ch in txt:
            gname = cmap[ord(ch)]
            pen = SVGPathPen(gs)
            tpen = TransformPen(pen, (sc, 0, 0, -sc, cx, y))
            gs[gname].draw(tpen)
            d = pen.getCommands()
            if d:
                out.append(f'<path d="{d}" fill="{color}"/>')
            cx += hmtx[gname][0] * sc + tracking * size
    return "\n".join(out), cx - x


# --------------------------------------------------------------- Dateien
def write(name, s):
    (OUT / name).write_text(s, encoding="utf-8")
    print("  ", name)


def _bbox(pad=24):
    ps = [T_back, T_right, T_front, T_left, B_right, B_front, B_left]
    for poly in (flap_front_r, flap_front_l, flap_back_r, flap_back_l):
        ps += poly
    for t in [i / 40 for i in range(41)]:  # Scanner-Kontur grob abtasten
        for x, y in [(t * 138, -40), (t * 138, 11), (0, -40 + t * 51), (138, -40 + t * 51),
                     (77 + t * 39, 23 + t * 84)]:
            ps.append(local_to_img(x, y))
    xs, ys = [p[0] for p in ps], [p[1] for p in ps]
    x0, y0, x1, y1 = min(xs) - pad, min(ys) - pad, max(xs) + pad, max(ys) + pad
    return x0, y0, x1 - x0, y1 - y0


MX, MY, MW, MH = _bbox()
VB_MARK = f"{MX:.0f} {MY:.0f} {MW:.0f} {MH:.0f}"
print("Bildzeichen-Box:", VB_MARK)
write("mark-neon.svg", svg(mark("neon"), int(MW), int(MH), VB_MARK))
write("mark-flat.svg", svg(mark("flat"), int(MW), int(MH), VB_MARK))
write("mark-black.svg", svg(mark("mono", "#111111"), int(MW), int(MH), VB_MARK))
write("mark-white.svg", svg(mark("mono", "#FFFFFF"), int(MW), int(MH), VB_MARK))

# App-Icon: abgerundetes Quadrat, Zeichen zentriert
def app_icon(rounded=True, pad=0.0):
    r = 112 if rounded else 0
    inner = mark("neon")
    # Mark-Ausschnitt (96,60)-(436,440) in 1024er Fläche zentrieren
    s = (1024 * (0.80 - pad)) / max(MW, MH)
    tx = 512 - (MX + MW / 2) * s
    ty = 512 - (MY + MH / 2) * s
    return svg(f'\n  <rect width="1024" height="1024" rx="{r * 2}" fill="{BG}"/>\n  <g transform="translate({tx:.1f},{ty:.1f}) scale({s:.4f})">{inner}\n  </g>', 1024, 1024)


write("app-icon.svg", app_icon())
write("app-icon-maskable.svg", app_icon(rounded=False, pad=0.16))

# Favicon: vereinfacht (Karton + Barcode, dicke Linien), ohne Scanner
def favicon(color=CYAN, bg=None):
    ps = [T_back, T_right, T_front, T_left, B_right, B_front, B_left]
    for poly in (flap_front_r, flap_front_l, flap_back_r, flap_back_l):
        ps += poly
    xs, ys = [q[0] for q in ps], [q[1] for q in ps]
    fcx, fcy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    fs = (512 - (90 if bg else 44)) / max(max(xs) - min(xs), max(ys) - min(ys))
    sw = 20
    line = f'fill="none" stroke="{color}" stroke-width="{sw}" stroke-linejoin="round" stroke-linecap="round"'
    bgr = f'<rect width="512" height="512" rx="96" fill="{bg}"/>' if bg else ""
    body = f"""{bgr}
  <g transform="translate(256,256) scale({fs:.4f}) translate({-fcx:.1f},{-fcy:.1f})">
    <polygon points="{pts(flap_back_l)}" {line}/>
    <polygon points="{pts(flap_back_r)}" {line}/>
    <polygon points="{pts([T_left, T_front, B_front, B_left])}" {line}/>
    <polygon points="{pts([T_front, T_right, B_right, B_front])}" {line}/>
    <polygon points="{pts(flap_front_l)}" {line}/>
    <polygon points="{pts(flap_front_r)}" {line}/>
    <g transform="{top_matrix(0, 0)}">
      {"".join(f'<rect x="{BC_U + i * 11}" y="{BC_V - 2}" width="{6 if i % 3 else 9}" height="{BC_H + 4}" rx="2" fill="{color}"/>' for i in range(6))}
    </g>
  </g>"""
    return svg(body, 512, 512)


write("favicon.svg", favicon())
write("favicon-dark-bg.svg", favicon(CYAN, BG))
write("favicon-black.svg", favicon("#111111"))

# Logo quer: Zeichen + Schriftzug
def logo(text_color, tag_color, mark_style="neon", mark_col=None, accent=CYAN):
    title, tw = text_paths([("Stock", text_color), ("’n’", accent), ("Roll", text_color)], 0, 0, 150, tracking=-0.015)
    tag, gw = text_paths([("SMART INVENTORY SOFTWARE", tag_color)], 0, 0, 44, FONT_M, tracking=0.06)
    s = 420 / MH
    tx_text = MW * s + 60
    width = tx_text + max(tw, gw) + 20
    body = f"""
  <g transform="scale({s:.4f}) translate({-MX:.1f},{-MY:.1f})">{mark(mark_style, mark_col)}
  </g>
  <g transform="translate({tx_text:.1f},245)">{title}</g>
  <g transform="translate({tx_text + 6:.1f},330)">{tag}</g>"""
    return svg(body, int(width), 420, f"0 0 {width:.0f} 420")


write("logo-dark.svg", logo("#FFFFFF", GREY))                  # für dunkle Hintergründe
write("logo-light.svg", logo("#111827", "#5B6673", "flat"))   # für helle Hintergründe
write("logo-black.svg", logo("#111111", "#111111", "mono", "#111111", "#111111"))
write("logo-white.svg", logo("#FFFFFF", "#FFFFFF", "mono", "#FFFFFF", "#FFFFFF"))
