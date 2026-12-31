"""The pill drawn as a picture (dictado-acm): smooth edges, real transparency, a soft shadow and
the app's own font (Hanken Grotesk, the window's font).

Each state is a function that returns an RGBA image; Windows' shell.Overlay hands it to a layered window
(UpdateLayeredWindow), so the corners are truly see-through and nothing is a colour key; Linux's shell.Overlay paints
it in a see-through Qt window (dictado-dbae.6). Shared code since then: no OS calls here. Drawn at
SS times the size and scaled down, which gives the round ends, dots and bars their anti-aliasing.
The image is the pill plus M pixels on every side for the shadow; the window is that size.
Same layout as the canvas pill A (dictado-v5g) it replaces: only how it is drawn changed.
"""
from __future__ import annotations

import time
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from . import glyphs
from . import palette as P
from .notice import Notice

SS = 3  # drawn 3x, scaled down: anti-aliased shapes
# The screen's scale (dictado-dbae.20): a 125% screen gets a picture 1.25x the logical size, drawn 5x and reduced 4x,
# so its window shows it pixel for pixel instead of stretching it. 1 (Windows, the Mac) keeps the 3x/3x pictures.
SCALE = 1.0
_K, _R = SS, SS  # drawn _K times the logical size, reduced by _R: the picture is _K / _R times the logical size


def set_scale(scale: float) -> float:
    """Draw every picture from now on for a screen at `scale` (1.25 for 125%); returns the scale used (a multiple
    of 1/4). Each picture says its scale in img.info["scale"]."""
    global SCALE, _K, _R
    k = max(4, round(4 * float(scale or 1)))
    if k == 4:
        SCALE, _K, _R = 1.0, SS, SS
    else:
        SCALE, _K, _R = k / 4, k, 4
    return SCALE
M = 14  # room around the pill for its shadow
BODY_ALPHA = 238  # the ink body lets a hint of what's behind through; text and dots are solid
SHADOW = (0, 0, 0, 92)  # the shadow's darkest, under the middle of the pill
SHADOW_BLUR, SHADOW_DY = 7, 3
FONT = Path(__file__).resolve().parent / "web" / "fonts" / "hanken-grotesk-latin-wght-normal.woff2"
FALLBACK = ("segoeui.ttf", "segoeuib.ttf")  # if the app's font can't be read: Windows' own
FALLBACK_LINUX = ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf")  # ... or the common Linux sans

RH = 40  # every capsule is 40 tall (pill A); the live line makes the dictating one taller
WAVE_N, WAVE_W = 24, 130
RW, LW, LH = 236, 440, 66
CW, CH = 92, 30
MW, MH = 380, 56


def _rgba(hex_color: str, a: int = 255) -> tuple[int, int, int, int]:
    return (*P.rgb(hex_color), a)


def font(size: float, weight: int = 400) -> ImageFont.FreeTypeFont:
    """The app's font at `size` logical px (drawn _K times larger)."""
    return _font(size, weight, _K)


@lru_cache(maxsize=32)
def _font(size: float, weight: int, k: int) -> ImageFont.FreeTypeFont:
    try:
        f = ImageFont.truetype(str(FONT), round(size * k))
        f.set_variation_by_axes([weight])
        return f
    except (OSError, ValueError):
        for name in (FALLBACK[weight >= 600], FALLBACK_LINUX[weight >= 600]):
            try:
                return ImageFont.truetype(name, round(size * k))
            except OSError:
                pass
        return ImageFont.load_default(round(size * k))


def measure(text: str, size: float, weight: int = 400) -> float:
    return font(size, weight).getlength(text) / _K


class Art:
    """A pill being drawn: logical coordinates (0, 0 is the pill's top left), a canvas k times larger."""

    def __init__(self, w: int, h: int, r: float | None = None, body: bool = True):
        self.w, self.h, self.r = w, h, RH / 2 if r is None else r
        self.k, self.reduce_by, self.scale = _K, _R, SCALE
        self.img = Image.new("RGBA", (w * _K, h * _K), (0, 0, 0, 0))
        self.d = ImageDraw.Draw(self.img)
        if not body:  # a bare sheet: an icon on its own
            return
        self.d.rounded_rectangle(self._box(0, 0, w, h), radius=self.r * self.k, fill=_rgba(P.INK, BODY_ALPHA))
        # a hairline of light along the top edge: the pill sits above the page, not on it
        self.d.rounded_rectangle(self._box(0, 0, w, h), radius=self.r * self.k, outline=(255, 255, 255, 22), width=self.k)

    def _box(self, x0, y0, x1, y1):
        k = self.k
        return [x0 * k, y0 * k, x1 * k - 1, y1 * k - 1]

    def rrect(self, x0, y0, x1, y1, r, fill=None, outline=None, width=1.0):
        self.d.rounded_rectangle(self._box(x0, y0, x1, y1), radius=r * self.k, fill=fill and _rgba(fill),
                                 outline=outline and _rgba(outline), width=max(1, round(width * self.k)))

    def dot(self, cx, cy, r, fill):
        self.d.ellipse(self._box(cx - r, cy - r, cx + r, cy + r), fill=_rgba(fill))

    def ring(self, cx, cy, r, color, width=2.0):
        self.d.ellipse(self._box(cx - r, cy - r, cx + r, cy + r), outline=_rgba(color), width=round(width * self.k))

    def arc(self, cx, cy, r, start, extent, color, width=2.0):
        self.d.arc(self._box(cx - r, cy - r, cx + r, cy + r), start, start + extent, fill=_rgba(color), width=round(width * self.k))

    def line(self, x0, y0, x1, y1, color, width=2.0):
        """A line with round ends."""
        self.poly([(x0, y0), (x1, y1)], color, width)

    def glyph(self, name, cx, cy, size, color, width=1.6):
        """One of the window's icons (glyphs.py), `size` px, centred on (cx, cy)."""
        for part in glyphs.placed(name, cx, cy, size):
            kind = part[0]
            if kind == "rrect":
                self.rrect(*part[1:5], part[5], outline=color, width=width)
            elif kind == "circle":
                self.ring(*part[1:4], color, width)
            elif kind == "dot":
                self.dot(*part[1:4], color)
            elif kind == "arc":
                self.arc(*part[1:4], part[4], part[5] - part[4], color, width)
            else:
                self.poly(part[2], color, width, part[1])

    def poly(self, pts, color, width=2.0, closed=False):
        """A line through the points with round ends and joins."""
        c, w_ = _rgba(color), width * self.k
        pts = list(pts) + ([pts[0]] if closed else [])
        self.d.line([(x * self.k, y * self.k) for x, y in pts], fill=c, width=round(w_), joint="curve")
        for x, y in pts:
            self.d.ellipse([x * self.k - w_ / 2, y * self.k - w_ / 2, x * self.k + w_ / 2, y * self.k + w_ / 2], fill=c)

    def text(self, x, y, s, color, size=13.5, weight=400, anchor="lm"):
        self.d.text((x * self.k, y * self.k), s, fill=_rgba(color), font=font(size, weight), anchor=anchor)

    def done(self) -> Image.Image:
        """The pill at its real size on a transparent sheet M px larger all round, over its shadow."""
        pill = self.small()
        sheet = _shadow(self.w, self.h, self.r)
        if self.scale == 1:
            sheet = sheet.copy()
        else:
            sheet = sheet.resize((round(sheet.width * self.scale), round(sheet.height * self.scale)), Image.BICUBIC)
        sheet.alpha_composite(pill, (round(M * self.scale),) * 2)
        sheet.info["scale"] = self.scale
        return sheet

    def small(self) -> Image.Image:
        """The canvas at its shown size (logical size times the scale), without the shadow."""
        img = self.img.convert("RGBa").reduce(self.reduce_by).convert("RGBA")
        img.info["scale"] = self.scale
        return img


@lru_cache(maxsize=16)
def _shadow(w: int, h: int, r: float) -> Image.Image:
    """The soft shadow under a pill this size, on its transparent sheet (the same every frame)."""
    shade = Image.new("L", (w + 2 * M, h + 2 * M), 0)
    ImageDraw.Draw(shade).rounded_rectangle([M, M + SHADOW_DY, M + w - 1, M + h - 1 + SHADOW_DY], radius=r, fill=SHADOW[3])
    sheet = Image.new("RGBA", shade.size, SHADOW[:3] + (0,))
    sheet.putalpha(shade.filter(ImageFilter.GaussianBlur(SHADOW_BLUR)))
    return sheet


def _keycaps(a: Art, x: float, mid: float, keys) -> float:
    """Keys as small outlined caps: [Right Ctrl] + [Esc]. Returns where they end."""
    for i, k in enumerate(keys):
        if i:
            a.text(x + 4, mid, "+", P.LINE, 11)
            x += 14
        w_ = measure(k, 11, 700) + 12
        a.rrect(x, mid - 9, x + w_, mid + 9, 5, outline=P.KEYCAP_LINE, width=1)
        a.text(x + w_ / 2, mid, k, P.PAPER, 11, 700, anchor="mm")
        x += w_
    return x


def dictating(secs: int, levels: list[float], hint_keys=None, live: str = "", now: float | None = None,
              lang: str = "") -> Image.Image:
    """The recording dot, a waveform of the last second of the voice, the timer. The first 2 s show
    how to cancel (the keys) in the waveform's place. With live text, the newest words under it. A language
    picked for this dictation (dictation key + L) shows as the notices' badge before the timer (dictado-eeta)."""
    now = time.monotonic() if now is None else now
    level = levels[-1] if levels else 0.0
    badge_w = round(measure(lang, 11, 700) + 16) if lang else 0
    w_, h_ = (LW, LH) if live else (RW + (badge_w + 10 if lang else 0), RH)
    a = Art(w_, h_)
    mid = RH / 2
    on = int(now * 2) % 2 == 0 or level > 0.05  # the dot breathes while it's quiet
    if on:
        a.dot(21, mid, 9, P.TILE_HALO)
    a.dot(21, mid, 5, P.CLAY_BRIGHT if on else P.TILE_DIM)
    clock = f"{secs // 60}:{secs % 60:02d}"
    a.text(w_ - 16, mid, clock, P.PAPER, 13.5, 700, anchor="rm")
    if lang:
        bx = w_ - 16 - measure(clock, 13.5, 700) - 10 - badge_w
        a.rrect(bx, mid - 11, bx + badge_w, mid + 11, 11, fill=P.AEGEAN)
        a.text(bx + badge_w / 2, mid, lang, P.PAPER, 11, 700, anchor="mm")
    x0 = 38
    if secs < 2 and hint_keys:
        x = _keycaps(a, x0, mid, hint_keys)
        a.text(x + 6, mid, "cancels", P.AEGEAN_PALE, 12)
    else:
        step = WAVE_W / WAVE_N
        pad = [0.0] * (WAVE_N - len(levels)) + list(levels[-WAVE_N:])
        for i, lv in enumerate(pad):
            hh = 2 + (lv ** 1.5) * (RH - 18)
            x = x0 + i * step + step / 2
            col = (P.AEGEAN_PALE if lv > 0.25 else P.AEGEAN_MID) if lv > 0.04 else P.PILL_OFF
            a.line(x, mid - hh / 2, x, mid + hh / 2, col, 2)
    if live:
        text, room = " ".join(live.split()), w_ - 32
        if measure(text, 12.5) > room:  # one line: the newest words, cut on the left
            while text and measure("…" + text, 12.5) > room:
                text = text.split(" ", 1)[1] if " " in text else text[1:]
            text = "…" + text
        a.text(16, RH + 5, text, P.PAPER, 12.5)
    return a.done()


def busy(now: float | None = None) -> Image.Image:
    """Transcribing: a turning arc and what it's doing."""
    now = time.monotonic() if now is None else now
    label = "Writing it down"
    a = Art(round(16 + 16 + 10 + measure(label, 13.5, 700) + 18), RH)
    mid, cx = RH / 2, 16 + 7
    a.ring(cx, mid, 7, P.PILL_OFF)
    a.arc(cx, mid, 7, (now * 360) % 360, 90, P.AEGEAN_PALE)
    a.text(16 + 16 + 10, mid, label, P.PAPER, 13.5, 700)
    return a.done()


def notice(n: Notice) -> Image.Image:
    """A flash: an icon (a struck mic, a language badge, a warning), the words, a soft detail."""
    mid = RH / 2
    badge_w = measure(n.badge, 11, 700) + 16 if n.icon == "lang" else 0
    icon_w = {"nomic": 16, "warn": 16, "lang": badge_w}.get(n.icon, 0)
    x = 8 if n.icon == "lang" else 16
    tw = measure(n.text, 13.5, 700)
    w_ = x + icon_w + (10 if icon_w else 0) + tw + (10 + measure(n.detail, 12) if n.detail else 0) + 18
    a = Art(round(max(w_, 120)), RH)
    if n.icon == "lang":
        a.rrect(x, mid - 12, x + badge_w, mid + 12, 12, fill=P.AEGEAN)
        a.text(x + badge_w / 2, mid, n.badge, P.PAPER, 11, 700, anchor="mm")
    elif n.icon in ("nomic", "warn"):  # the window's struck mic and warning (dictado-2yb)
        a.glyph(n.icon, x + 8, mid, 18, P.CLAY_BRIGHT)
    x += icon_w + (10 if icon_w else 0)
    if not n.icon:
        x = (a.w - tw) / 2
    a.text(x, mid, n.text, P.PAPER, 13.5, 700)
    if n.detail:
        a.text(x + tw + 10, mid, n.detail, P.AEGEAN_MUTED, 12)
    return a.done()


def glyph_image(name: str, box: int, size: float, color: str, width: float = 1.6) -> Image.Image:
    """One of the window's icons alone on a transparent `box` px square (the prompt box's tile)."""
    a = Art(box, box, body=False)
    a.glyph(name, box / 2, box / 2, size, color, width)
    return a.small()


def meeting_chip(view: dict) -> Image.Image:
    """The meeting as it sits: a small chip, recording dot + timer. Without a mic (dictado-swgc) a struck mic takes
    the dot's place and the words come before the timer, the chip wider by them."""
    if view.get("nomic"):
        words = measure(view["nomic"], 13, 700)
        a = Art(round(34 + words + 8 + measure(view["short"], 13) + 15), CH, CH / 2)
        a.glyph("nomic", 20, CH / 2, 16, P.CLAY_BRIGHT)
        a.text(34, CH / 2, view["nomic"], P.PAPER, 13, 700)
        a.text(34 + words + 8, CH / 2, view["short"], P.AEGEAN_MUTED, 13)
        return a.done()
    a = Art(CW, CH, CH / 2)
    a.dot(17, CH / 2, 5, P.AEGEAN_SOFT if view["busy"] else P.TILE)
    a.text(30, CH / 2, view.get("short") or view["label"], P.PAPER, 13)
    return a.done()


NEVER_SIZE, NEVER_PAD, NEVER_H, NEVER_END = 12.5, 14, 30, 10  # the open chip's Never for <App> button (dictado-p49p.5)
LINE_GAP = 8  # the live line stops this far left of the button


def never_box(view: dict | None) -> tuple[float, float, float, float] | None:
    """The open chip's "Never for <App>" button as (left, top, right, bottom) in logical px within the pill (0, 0 is
    the pill's top left, not the shadow's): what meeting_open draws and what a click is tested against. None when the
    view has no button (no app, a browser, Saving...)."""
    if not view or not view.get("never") or view.get("busy"):
        return None
    bw = measure(view["never"], NEVER_SIZE, 700) + 2 * NEVER_PAD
    w = MW + round(bw) + 12
    x1, mid = w - NEVER_END, MH / 2
    return x1 - bw, mid - NEVER_H / 2, x1, mid + NEVER_H / 2


def _fit_left(text: str, size: float, room: float) -> str:
    """The newest words of `text` that fit `room` px, cut on the left with an ellipsis."""
    if measure(text, size) <= room:
        return text
    text = text.lstrip("…")
    while text and measure("…" + text, size) > room:
        text = text.split(" ", 1)[1] if " " in text else text[1:]
    return "…" + text


def meeting_open(view: dict) -> Image.Image:
    """The chip opened by the mouse: the label and the latest live line; while a call from a known app records, a
    "Never for <App>" button on the right (dictado-p49p.5), the pill wider by the button."""
    box = never_box(view)
    r = MH / 2
    a = Art(MW if box is None else round(box[2]) + NEVER_END, MH, r)
    if view.get("nomic"):
        a.glyph("nomic", 24, r, 20, P.CLAY_BRIGHT)
    else:
        a.dot(24, r, 6, P.AEGEAN_SOFT if view["busy"] else P.TILE)
    if view["line"]:
        line = view["line"] if box is None else _fit_left(view["line"], 13, box[0] - LINE_GAP - 42)
        a.text(42, 18, view["label"], P.PAPER, 13.5, 700)
        a.text(42, 38, line, P.LINE, 13)
    else:
        a.text(42, r, view["label"], P.PAPER, 14.5)
    if box is not None:
        x0, y0, x1, y1 = box
        a.rrect(x0, y0, x1, y1, NEVER_H / 2, fill=P.PILL_OFF)  # the start box's quiet button grey
        a.text((x0 + x1) / 2, r, view["never"], P.PAPER, NEVER_SIZE, 700, anchor="mm")
    return a.done()
