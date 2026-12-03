"""Baut Logos, App-Icons und Favicons aus den Original-PNGs in branding/quelle/.

Die Bildzeichen werden NICHT nachgezeichnet, sondern unverändert verwendet
(nur zugeschnitten, skaliert und – für die weiße Variante – umgefärbt).

    python branding/tools/build_branding.py

Benötigt: Pillow, Schrift Inter (Bold/Medium) – Pfad unten anpassbar.
"""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "quelle"
OUT = ROOT / "png"
OUT.mkdir(exist_ok=True)

FONT_DIRS = [Path("/usr/share/fonts/opentype/inter"), ROOT / "tools" / "fonts"]
CYAN = (31, 213, 242)
BG = (17, 24, 30)          # dunkler Icon-Hintergrund, passend zum Logo
TEXT_DARK = (17, 24, 39)
GREY_ON_DARK = (154, 167, 180)
GREY_ON_LIGHT = (91, 102, 115)


def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    for d in FONT_DIRS:
        f = d / name
        if f.exists():
            return ImageFont.truetype(str(f), size)
    sys.exit(f"Schrift {name} nicht gefunden – nach branding/tools/fonts/ legen")


def resize(im: Image.Image, size: tuple[int, int]) -> Image.Image:
    """Skalieren mit vormultipliziertem Alpha (keine hellen/dunklen Säume)."""
    return im.convert("RGBa").resize(size, Image.LANCZOS).convert("RGBA")


def crop(im: Image.Image, pad: float = 0.0) -> Image.Image:
    bbox = im.getchannel("A").point(lambda v: 255 if v > 40 else 0).getbbox()
    im = im.crop(bbox)
    if pad:
        p = int(max(im.size) * pad)
        canvas = Image.new("RGBA", (im.width + 2 * p, im.height + 2 * p), (0, 0, 0, 0))
        canvas.paste(im, (p, p))
        im = canvas
    return im


def recolor(im: Image.Image, rgb: tuple[int, int, int]) -> Image.Image:
    """Einfarbig umfärben, Alpha (Form) bleibt exakt erhalten."""
    solid = Image.new("RGBA", im.size, rgb + (255,))
    solid.putalpha(im.getchannel("A"))
    return solid


def save(im: Image.Image, name: str) -> None:
    im.save(OUT / name, optimize=True)
    print(f"  {name:32s} {im.width}x{im.height}")


def fit(im: Image.Image, box: int) -> Image.Image:
    s = box / max(im.size)
    return resize(im, (max(1, round(im.width * s)), max(1, round(im.height * s))))


# ------------------------------------------------------------------ Bildzeichen
color = crop(Image.open(SRC / "logo-farbig.png").convert("RGBA"))
mono = crop(Image.open(SRC / "logo-monochrom.png").convert("RGBA"))
mono_black = recolor(mono, (0, 0, 0))
mono_white = recolor(mono, (255, 255, 255))

for name, im in [("mark-farbig", color), ("mark-schwarz", mono_black), ("mark-weiss", mono_white)]:
    save(im, f"{name}.png")
    save(fit(im, 256), f"{name}-256.png")


# ------------------------------------------------------------------ Logo quer
def draw_tracked(draw, xy, text, fnt, fill, tracking):
    x, y = xy
    for ch in text:
        draw.text((x, y), ch, font=fnt, fill=fill, anchor="ls")
        x += fnt.getlength(ch) + tracking
    return x


def wordmark(mark: Image.Image, text_rgb, accent_rgb, tag_rgb, height=600) -> Image.Image:
    m = fit(mark, height)
    title_f = font("Inter-Bold.otf", int(height * 0.36))
    tag_f = font("Inter-Medium.otf", int(height * 0.105))
    parts = [("Stock", text_rgb), ("’n’", accent_rgb), ("Roll", text_rgb)]
    title_w = sum(title_f.getlength(t) for t, _ in parts)
    tag = "SMART INVENTORY SOFTWARE"
    tracking = tag_f.size * 0.12
    tag_w = sum(tag_f.getlength(c) + tracking for c in tag) - tracking
    gap = int(height * 0.12)
    W = m.width + gap + int(max(title_w, tag_w)) + int(height * 0.04)
    canvas = Image.new("RGBA", (W, height), (0, 0, 0, 0))
    canvas.alpha_composite(m, (0, (height - m.height) // 2))
    d = ImageDraw.Draw(canvas)
    x0 = m.width + gap
    base = int(height * 0.58)
    x = x0
    for t, c in parts:
        d.text((x, base), t, font=title_f, fill=c + (255,), anchor="ls")
        x += title_f.getlength(t)
    draw_tracked(d, (x0 + int(height * 0.01), base + int(height * 0.19)), tag, tag_f, tag_rgb + (255,), tracking)
    return canvas


variants = {
    "logo-dunkler-hintergrund": wordmark(color, (255, 255, 255), CYAN, GREY_ON_DARK),
    "logo-heller-hintergrund": wordmark(color, TEXT_DARK, CYAN, GREY_ON_LIGHT),
    "logo-schwarz": wordmark(mono_black, (0, 0, 0), (0, 0, 0), (0, 0, 0)),
    "logo-weiss": wordmark(mono_white, (255, 255, 255), (255, 255, 255), (255, 255, 255)),
}
for name, im in variants.items():
    save(im, f"{name}.png")
    save(resize(im, (800, round(im.height * 800 / im.width))), f"{name}-800.png")


# ------------------------------------------------------------------ App-Icons
def rounded_square(size: int, radius: float, fill) -> Image.Image:
    S = 4
    big = Image.new("RGBA", (size * S, size * S), (0, 0, 0, 0))
    ImageDraw.Draw(big).rounded_rectangle([0, 0, size * S - 1, size * S - 1], int(radius * size * S), fill=fill + (255,))
    return big.resize((size, size), Image.LANCZOS)


def app_icon(size: int, mark=color, scale=0.80, radius=0.225, bg=BG) -> Image.Image:
    base = rounded_square(size, radius, bg) if radius else Image.new("RGBA", (size, size), bg + (255,))
    m = fit(mark, round(size * scale))
    base.alpha_composite(m, ((size - m.width) // 2, (size - m.height) // 2))
    return base


for s in (1024, 512, 192):
    save(app_icon(s), f"app-icon-{s}.png")
save(app_icon(180, radius=0), "apple-touch-icon.png")           # iOS rundet selbst ab
for s in (512, 192):                                            # Android maskable: Motiv im Schutzbereich
    save(app_icon(s, scale=0.62, radius=0), f"app-icon-maskable-{s}.png")
save(app_icon(1024, mono_white, radius=0.225), "app-icon-monochrom-1024.png")

# ------------------------------------------------------------------ Favicons
# Favicon = App-Icon mit dunklem Grund (bleibt auch bei 16 px erkennbar)
fav = {s: app_icon(s, scale=0.86, radius=0.2) for s in (16, 32, 48, 64, 256)}
for s, im in fav.items():
    save(im, f"favicon-{s}.png")
fav[256].save(OUT.parent / "favicon.ico", sizes=[(16, 16), (32, 32), (48, 48), (64, 64)])
print("  favicon.ico (16/32/48/64)")
# Variante ohne Hintergrund (transparent)
for s in (32, 64, 256):
    sq = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    m = fit(color, s)
    sq.alpha_composite(m, ((s - m.width) // 2, (s - m.height) // 2))
    save(sq, f"favicon-transparent-{s}.png")


# ------------------------------------------------------------------ InvenTree
# Dateien für die InvenTree-Weboberfläche (eingebunden über docker-compose):
#   inventree/logo.png      -> Logo in der Navigation (INVENTREE_CUSTOM_LOGO)
#   inventree/splash.jpg    -> Hintergrund der Anmeldeseite (INVENTREE_CUSTOM_SPLASH)
#   inventree/favicon/*     -> ersetzt /static/img/favicon/* (über Caddy)
import json  # noqa: E402

from PIL import ImageFilter  # noqa: E402

INV = ROOT / "inventree"
FAV = INV / "favicon"
FAV.mkdir(parents=True, exist_ok=True)


def square(mark: Image.Image, size: int, scale: float = 0.94) -> Image.Image:
    sq = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    m = fit(mark, round(size * scale))
    sq.alpha_composite(m, ((size - m.width) // 2, (size - m.height) // 2))
    return sq


square(color, 512).save(INV / "logo.png", optimize=True)
print("  inventree/logo.png")

# Anmeldeseite: dunkler Grund, Cyan-Schimmer, Schriftzug oben mittig (bleibt
# auch auf Handys sichtbar, weil InvenTree das Bild formatfüllend beschneidet)
SW, SH = 2560, 1440
splash = Image.new("RGB", (SW, SH), BG)
glow = Image.new("L", (SW, SH), 0)
gd = ImageDraw.Draw(glow)
for cx, cy, r, v in [(SW * 0.5, SH * 0.55, 900, 70), (SW * 0.12, SH * 0.95, 700, 45), (SW * 0.9, SH * 0.1, 600, 40)]:
    gd.ellipse([cx - r, cy - r, cx + r, cy + r], fill=v)
glow = glow.filter(ImageFilter.GaussianBlur(260))
splash = Image.composite(Image.new("RGB", (SW, SH), (14, 92, 112)), splash, glow)
wm = variants["logo-dunkler-hintergrund"]
wm = resize(wm, (620, round(wm.height * 620 / wm.width)))
splash_rgba = splash.convert("RGBA")
splash_rgba.alpha_composite(wm, ((SW - wm.width) // 2, int(SH * 0.07)))
# großes, sehr dezentes Bildzeichen rechts unten
big = fit(color, 1100)
faint = big.copy()
faint.putalpha(big.getchannel("A").point(lambda v: v * 0.10))
splash_rgba.alpha_composite(faint, (SW - big.width + 120, SH - big.height + 160))
splash_rgba.convert("RGB").save(INV / "splash.jpg", quality=88, optimize=True, progressive=True)
print("  inventree/splash.jpg")

# Favicon-Satz mit den Dateinamen, die InvenTree erwartet
fav_sizes = {
    "favicon-{s}x{s}.png": (16, 32, 96),
    "android-icon-{s}x{s}.png": (36, 48, 72, 96, 144, 192),
    "apple-icon-{s}x{s}.png": (57, 60, 72, 76, 114, 120, 144, 152, 180),
    "ms-icon-{s}x{s}.png": (70, 144, 150, 310),
}
for pattern, sizes in fav_sizes.items():
    for s in sizes:
        if pattern.startswith("apple") or pattern.startswith("ms"):
            im = app_icon(s, radius=0)                 # System rundet selbst ab
        else:
            im = app_icon(s, scale=0.86 if s <= 48 else 0.80, radius=0.2)
        im.save(FAV / pattern.format(s=s), optimize=True)
for name in ("apple-icon.png", "apple-icon-precomposed.png"):
    app_icon(192, radius=0).save(FAV / name, optimize=True)
app_icon(256, scale=0.86, radius=0.2).save(FAV / "favicon.ico", sizes=[(16, 16), (32, 32), (48, 48), (64, 64)])
(FAV / "manifest.json").write_text(json.dumps({
    "name": "Stock'n'Roll",
    "short_name": "Stock'n'Roll",
    "theme_color": "#11181E",
    "background_color": "#11181E",
    "icons": [{"src": f"/static/img/favicon/android-icon-{s}x{s}.png", "sizes": f"{s}x{s}", "type": "image/png"}
              for s in (36, 48, 72, 96, 144, 192)],
}, indent=1), encoding="utf-8")
(FAV / "browserconfig.xml").write_text(
    '<?xml version="1.0" encoding="utf-8"?>\n<browserconfig><msapplication><tile>'
    '<square70x70logo src="/static/img/favicon/ms-icon-70x70.png"/>'
    '<square150x150logo src="/static/img/favicon/ms-icon-150x150.png"/>'
    '<square310x310logo src="/static/img/favicon/ms-icon-310x310.png"/>'
    '<TileColor>#11181E</TileColor></tile></msapplication></browserconfig>\n', encoding="utf-8")
print(f"  inventree/favicon/ ({len(list(FAV.iterdir()))} Dateien)")


# ------------------------------------------------------------------ Foto-Upload-Seite (MCP-Server)
ASSETS = ROOT.parent / "mcp-server" / "stocknroll_mcp" / "assets"
ASSETS.mkdir(parents=True, exist_ok=True)
wm = variants["logo-dunkler-hintergrund"]
resize(wm, (720, round(wm.height * 720 / wm.width))).save(ASSETS / "logo.png", optimize=True)
app_icon(256, scale=0.86, radius=0.2).save(ASSETS / "favicon.ico", sizes=[(16, 16), (32, 32), (48, 48)])
app_icon(180, radius=0).save(ASSETS / "apple-touch-icon.png", optimize=True)
print(f"  mcp-server/stocknroll_mcp/assets/ ({len(list(ASSETS.iterdir()))} Dateien)")


# ------------------------------------------------------------------ GitHub Social Preview (1280x640)
sp = Image.new("RGB", (1280, 640), BG)
glow = Image.new("L", sp.size, 0)
gd = ImageDraw.Draw(glow)
for i in range(60):
    r = 900 - i * 12
    gd.ellipse((640 - r, -r * 0.55 - 120, 640 + r, r * 0.55 - 120), fill=int(i * 1.6))
sp.paste(Image.new("RGB", sp.size, (14, 79, 95)), (0, 0), glow)
lg = resize(wm, (860, round(wm.height * 860 / wm.width)))
y = (640 - lg.height) // 2 - 50
sp.paste(lg, ((1280 - lg.width) // 2, y), lg)
sd = ImageDraw.Draw(sp)
claim = "Maker-Inventar mit InvenTree  ·  per Claude diktieren, suchen, buchen"
cf = font("Inter-Medium.otf", 34)
sd.text(((1280 - sd.textlength(claim, font=cf)) / 2, y + lg.height + 40), claim, font=cf, fill=(147, 163, 176))
sp.save(ROOT / "social-preview.png", optimize=True)
print("  social-preview.png 1280x640")
