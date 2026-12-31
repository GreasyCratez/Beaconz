"""Beaconz skin: a dark deep-space console: near-black blue-grey, hairline borders, monospaced small capitals, muted
cyan / amber / violet / silver, a round radar with four sources, four deck strips. Our own drawing.   python tools/make_skin.py [build/params.json] [skins]
Writes skins/ (TUI.json, Q-Links.json, PNGs), docs/skin-preview/ and build/tile_art.png. Needs Pillow and NumPy."""
import json
import math
import os
import re
import sys
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

here = Path(__file__).resolve().parent
root = here.parent
sdk = Path(os.getenv("MPC_SDK", here.parents[2]))
sys.path.insert(0, str(sdk / "tools"))
sys.path.insert(0, str(here))
from gen_ui import Obj, obj, entry, component_definition as comp, action, button_data, knob_filmstrip_data, \
    overlay_component, knob_overlay_data, menu_overlay_data, hit_button, dump_json
import gc_mark
import spec  # noqa: E402

W, H, FRAMES, SWEEP = 1280, 628, 101, 270
params_path = Path(sys.argv[1] if len(sys.argv) > 1 else root / "build/params.json")
out = Path(sys.argv[2] if len(sys.argv) > 2 else root / "skins")
preview = root / "docs/skin-preview"
out.mkdir(parents=True, exist_ok=True)
preview.mkdir(parents=True, exist_ok=True)
for old in list(out.glob("*.png")) + list(preview.glob("*.png")):
    old.unlink()
P = json.loads(params_path.read_text(encoding="utf8"))["params"]
ID = spec.ID

BG, PANEL, HEAD, LINE, GRID = (7, 9, 12), (16, 19, 24), (14, 17, 21), (52, 59, 69), (19, 23, 29)
TEXT, DIM, WHITE = (216, 221, 228), (146, 155, 167), (240, 243, 247)
CYAN, AMBER, VIOLET, SILVER, RED = (143, 209, 224), (232, 199, 134), (187, 167, 228), (226, 230, 236), (224, 92, 82)
DECK = [CYAN, AMBER, VIOLET, SILVER]
NAMES = ["Harbour Chord", "Buoy Bells", "Slow Rain", "Gull Rock"]


def font(size, weight="Bold"):
    return ImageFont.truetype(str(here / "fonts" / ("DejaVuSansMono%s.ttf" % ("" if weight == "Regular" else "-Bold"))), int(size))


def ui_font(size):
    """stands in for the MPC's live text in our own previews"""
    return ImageFont.truetype(str(here / "fonts" / "TitilliumWeb-Bold.ttf"), int(size))


def handle(i):
    return "Parameter %d" % i


def rect(*v):
    return " ".join(str(int(round(x))) for x in v)


def argb(c):
    return "ff%02x%02x%02x" % tuple(c[:3])


assets, defs, tabs, links, touch = {}, {}, [], [], []
defs["knob overlay"] = overlay_component("KnobOverlay", knob_overlay_data(False), "ff0a0c10")
defs["bipolar overlay"] = overlay_component("KnobOverlay", knob_overlay_data(True), "ff0a0c10")
defs["menu overlay"] = overlay_component("MenuOverlay", menu_overlay_data(), "ff0a0c10")
BIPOLAR = re.compile(r"(pitch|pan|_s\d+)$")


def asset(name, make):
    if name not in assets:
        assets[name] = make()
    return name


def norm(i):
    return float(P[i]["default"])


def shown(i):
    return P[i]["display"] or "-"


def frame_of(pid, n):
    return int(round(norm(ID[pid]) * (n - 1)))


# ---- artwork -----------------------------------------------------------------------------------------------------------
def space():
    """near-black blue-grey with a faint drafting grid"""
    rng = np.random.default_rng(5)
    y = np.linspace(0, 1, H)[:, None, None]
    a = np.array((11, 14, 18), float) * (1 - y) + np.array(BG, float) * y
    a = a + rng.normal(0, 0.9, (H, W, 1))
    im = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)).convert("RGBA")
    d = ImageDraw.Draw(im)
    for x in range(32, W, 64):
        d.line((x, 0, x, H), fill=GRID + (255,))
    for yy in range(59, H, 64):
        d.line((0, yy, W, yy), fill=GRID + (255,))
    return im


def knob_strip(size):
    """a thin console knob: dark face, hairline arc that fills to the value, one white pointer"""
    s = 4
    n = size * s
    c = n / 2
    base = Image.new("RGBA", (n, n))
    d = ImageDraw.Draw(base)
    d.ellipse((n * 0.14, n * 0.14, n * 0.86, n * 0.86), fill=(22, 26, 33, 255), outline=(78, 87, 100, 255), width=int(1.4 * s))
    d.arc((2 * s, 2 * s, n - 2 * s, n - 2 * s), 135, 405, fill=(62, 70, 82, 255), width=int(2.2 * s))
    strip = Image.new("RGBA", (size, size * FRAMES))
    for f in range(FRAMES):
        v = f / (FRAMES - 1)
        a = math.radians(-SWEEP / 2 + SWEEP * v)
        fr = base.copy()
        e = ImageDraw.Draw(fr)
        if f:
            e.arc((2 * s, 2 * s, n - 2 * s, n - 2 * s), 135, 135 + SWEEP * v, fill=(208, 215, 224, 255), width=int(2.8 * s))
        p0 = (c + math.sin(a) * n * 0.07, c - math.cos(a) * n * 0.07)
        p1 = (c + math.sin(a) * n * 0.45, c - math.cos(a) * n * 0.45)
        e.line(p0 + p1, fill=WHITE + (255,), width=int(n * 0.075))
        strip.paste(fr.resize((size, size), Image.LANCZOS), (0, f * size))
    return strip


def knob_name(size):
    name = "knob%d.png" % size
    asset(name, lambda: knob_strip(size))
    return name


FW, FH = 92, 260


def fader_strip():
    """deck volume: a thin slot with a cap, and two meter bars that rise with it"""
    strip = Image.new("RGBA", (FW, FH * FRAMES))
    base = Image.new("RGBA", (FW, FH))
    d = ImageDraw.Draw(base)
    d.line((28, 10, 28, FH - 10), fill=(72, 80, 92, 255), width=3)
    for x in (62, 76):
        d.rectangle((x, 10, x + 8, FH - 10), fill=(28, 33, 40, 255))
    for k in range(11):
        y = 16 + k * (FH - 32) / 10
        d.line((8, y, 14, y), fill=(84, 92, 104, 255), width=1)
    for f in range(FRAMES):
        v = f / (FRAMES - 1)
        fr = base.copy()
        e = ImageDraw.Draw(fr)
        y = FH - 18 - (FH - 36) * v
        if f:
            for x, m in ((62, 1.0), (76, 0.93)):
                e.rectangle((x, FH - 10 - (FH - 20) * v * m, x + 8, FH - 10), fill=(166, 176, 189, 255))
        e.rounded_rectangle((10, y - 15, 46, y + 15), 4, fill=(34, 40, 49, 255), outline=(216, 221, 228, 255), width=2)
        e.line((15, y, 41, y), fill=WHITE + (255,), width=3)
        strip.paste(fr, (0, f * FH))
    return strip


SW, SH = 264, 56


def step_strip():
    """one sequencer step: a bipolar bar from the middle"""
    strip = Image.new("RGBA", (SW, SH * FRAMES))
    for f in range(FRAMES):
        v = f / (FRAMES - 1)
        fr = Image.new("RGBA", (SW, SH))
        e = ImageDraw.Draw(fr)
        e.rounded_rectangle((0, 2, SW - 1, SH - 3), 4, fill=(10, 13, 17, 255), outline=LINE + (255,))
        m, x = SW / 2, 14 + (SW - 28) * v
        e.line((14, SH / 2, SW - 14, SH / 2), fill=(62, 70, 82, 255), width=2)
        e.rectangle((min(m, x), 15, max(m, x), SH - 16), fill=CYAN + (255,))
        e.line((m, 8, m, SH - 9), fill=DIM + (255,), width=2)
        e.rectangle((x - 4, 8, x + 4, SH - 9), fill=WHITE + (255,))
        strip.paste(fr, (0, f * SH))
    return strip


def button_image(w, h, text, on, size=24, col=None):
    """a hairline key; on = a lifted (deck-tinted) fill, bright edge and a lamp dot, as a console pill lights"""
    s = 3
    im = Image.new("RGBA", (w * s, h * s))
    d = ImageDraw.Draw(im)
    fill = (tuple(int(c * 0.3) + 10 for c in col) if col else (60, 70, 85)) if on else (19, 23, 29)
    edge = (col or WHITE) if on else (col or (92, 102, 116))
    d.rounded_rectangle((2, 2, w * s - 3, h * s - 3), 9 * s, fill=fill + (255,), outline=edge + (255,), width=(3 if on else 2) * s)
    d.text((w * s / 2, h * s / 2), text, font=font(size * s), fill=WHITE if on else (col or TEXT), anchor="mm")
    if on:
        d.ellipse((5 * s, 5 * s, 11 * s, 11 * s), fill=(col or CYAN) + (255,))
    return im.resize((w, h), Image.LANCZOS)


# the sources' own pictures, drawn from the loops the plugin really plays
with wave.open(str(root / "Content/loops.wav"), "rb") as wf:
    RATE, total = wf.getframerate(), wf.getnframes()
    LOOPS = np.abs(np.frombuffer(wf.readframes(total), dtype="<i2").reshape(-1, 2).astype(np.float32)).max(axis=1)
NSRC = len(spec.SOURCES)


def wave_frame(k, w, h, col):
    im = Image.new("RGBA", (w, h), (10, 13, 17, 255))
    d = ImageDraw.Draw(im)
    mid = h / 2
    d.line((4, mid, w - 4, mid), fill=LINE + (255,))
    cols = (w - 10) // 3
    if k == 0:                                               # own file: not known to the skin, a neutral trace
        rng = np.random.default_rng(1)
        vals = np.abs(np.sin(np.arange(cols) * 0.19)) * rng.uniform(0.15, 0.6, cols)
    else:
        seg = LOOPS[(k - 1) * RATE * 5: k * RATE * 5]
        vals = np.array([c[:: max(1, len(c) // 7)][:7].mean() * 0.7 + np.sqrt(np.mean(c ** 2)) * 0.3 for c in np.array_split(seg, cols)])
        vals = (vals / max(float(np.percentile(vals, 98)), 1.0)).clip(0, 1) ** 1.9
    for i, v in enumerate(vals):
        a = max(1.0, float(v) * (mid - 3))
        d.line((5 + i * 3, mid - a, 5 + i * 3, mid + a), fill=col + (255,), width=2)
    return im


def radio_frame(w, h, col, seed):
    """a shortwave spectrum, for a deck in Radio mode"""
    rng = np.random.default_rng(seed)
    im = Image.new("RGBA", (w, h), (10, 13, 17, 255))
    d = ImageDraw.Draw(im)
    pts = []
    peaks = rng.uniform(10, w - 10, 5)
    for x in range(5, w - 4, 3):
        v = rng.uniform(0.04, 0.2) + sum(math.exp(-((x - p) / 4.0) ** 2) * rng.uniform(0.45, 0.8) for p in peaks)
        pts.append((x, h - 5 - min(v, 1.0) * (h - 10)))
    d.line(pts, fill=col + (255,), width=1)
    return im


def stack(frames):
    w, h = frames[0].size
    im = Image.new("RGBA", (w, h * len(frames)))
    for k, f in enumerate(frames):
        im.paste(f, (0, k * h))
    return im


# ---- page building -----------------------------------------------------------------------------------------------------
class Page:
    def __init__(self, name):
        self.name = name
        self.bg = space()
        self.fg = Image.new("RGBA", (W, H))
        self.kids, self.groups, self.boxes = [], [], []

    def panel(self, x, y, w, h, fill=PANEL, edge=LINE, r=8, alpha=240):
        lay = Image.new("RGBA", (W, H))
        ImageDraw.Draw(lay).rounded_rectangle((x, y, x + w, y + h), r, fill=fill + (alpha,), outline=edge + (255,), width=2)
        self.bg.alpha_composite(lay)

    def text(self, x, y, s, size, col=TEXT, anchor="mm", weight="Bold"):
        ImageDraw.Draw(self.bg).text((x, y), s, font=font(size, weight), fill=col, anchor=anchor)

    def rule(self, x0, y0, x1, y1, col=LINE, width=1):
        ImageDraw.Draw(self.bg).line((x0, y0, x1, y1), fill=col, width=width)

    def dot(self, x, y, r, col):
        ImageDraw.Draw(self.bg).ellipse((x - r, y - r, x + r, y + r), fill=col)

    def focus(self, w, h):
        return entry("focus", "Focus", obj(("version", 1), ("backgroundColour", "14ffffff"), ("outlineColour", "ff8fd1e0"),
                     ("backgroundInset", 1.), ("outlineThickness", 2.)), rect(0, 0, w, h), "No", "Show", "WhenFocussed")

    def place(self, name, key, pid, x, y, w, h, accepts="Yes", invalid="Hide"):
        self.kids.append(entry(name, key, obj(("version", 1), ("handleName", "Data")), rect(x, y, w, h), accepts, invalid, "Always",
                               remap=[("Data", handle(ID[pid]))]))

    def label_entry(self, bounds, size=33.0, colour=TEXT, just="horizontallyCentred"):
        return entry("value", "Label", obj(("version", 1), ("textStyle", obj(("version", 1), ("font", obj(("version", 1), ("name", "Titillium Web"),
                     ("style", "SemiBold"), ("height", float(size)))), ("colour", argb(colour)), ("justification", just + " verticallyCentred"),
                     ("case", "Original"))), ("type", "Value"), ("handleName", "Data")), bounds, "No", "Show", "Always")

    def actions(self, over):
        return [action("Mouse Down", "Q-Link", "Data", ""), action("Double Click", "Show Overlay", "Data", over),
                action("Enter Pressed", "Show Overlay", "Data", over)]

    def knob(self, pid, label, x, y, w, h, size=60):
        """a cell: name, knob, live value"""
        i = ID[pid]
        over = "menu overlay" if P[i]["kind"] == "choice" else ("bipolar overlay" if BIPOLAR.search(pid) else "knob overlay")
        key = "knob %d %d %d %s" % (w, h, size, over)
        img = knob_name(size)
        block = 26 + size - 4 + 26
        assert block <= h - 4, (pid, block, h)
        top = (h - block) // 2
        ky, vy = top + 26, top + 26 + size - 4
        if key not in defs:
            defs[key] = comp(self.actions(over), [self.focus(w, h),
                entry("knob", "Knob", knob_filmstrip_data(img, FRAMES), rect((w - size) // 2, ky, size, size), "No", "Show", "Always"),
                self.label_entry(rect(0, vy, w, 26), 33)], "00000000")
        self.place(P[i]["name"], key, pid, x, y, w, h)
        touch.append((self.name, pid, x, y, w, h))
        self.text(x + w / 2, y + top + 11, label, 20, DIM)
        f = frame_of(pid, FRAMES)
        self.fg.alpha_composite(assets[img].crop((0, f * size, size, (f + 1) * size)), (x + (w - size) // 2, y + ky))
        ImageDraw.Draw(self.fg).text((x + w / 2, y + vy + 13), shown(i), font=ui_font(22), fill=TEXT, anchor="mm")

    def module(self, x, y, w, h, title, col=LINE):
        """a titled console panel"""
        self.panel(x, y, w, h)
        self.panel(x, y, w, 34, HEAD, LINE, 8)
        self.text(x + w / 2, y + 17, title, 20, TEXT)
        if col != LINE:
            ImageDraw.Draw(self.bg).rectangle((x + 6, y, x + w - 6, y + 3), fill=col)

    def column(self, items, x, y, pitch, w, title, size=60, col=LINE, extra=0):
        """one Q-Link column, top to bottom: [(param, label), ...]"""
        self.module(x, y, w, 34 + pitch * len(items) + 4 + extra, title, col)
        for r, (pid, label) in enumerate(items):
            self.knob(pid, label, x + 2, y + 36 + r * pitch, w - 4, pitch - 2, size)
        self.groups.append([ID[p] for p, _ in items])
        self.boxes.append(rect(x, y + 34, w, pitch * len(items) + 4))

    def button(self, pid, text, x, y, w, h, size=22, on_text=None, latch=True, col=None):
        i = ID[pid]
        key = re.sub(r"\W+", "_", text + (on_text or "")) + "_%dx%d_%d_%s" % (w, h, latch, argb(col) if col else "w")
        off = asset("b_%s_off.png" % key, lambda: button_image(w, h, text, False, size, col))
        on = asset("b_%s_on.png" % key, lambda: button_image(w, h, on_text or text, True, size, col)) if latch else off
        self.kids.append(entry(pid, "Button", button_data(on, off, 1, 1), rect(x, y, w, h), "Yes", "Hide", "Always", remap=[("Data", handle(i))]))
        touch.append((self.name, pid, x, y, w, h))
        self.fg.alpha_composite(assets[on if norm(i) >= 0.5 else off], (x, y))

    def radio(self, pid, texts, x, y, w, h, gap=4, size=22, cols=None):
        i = ID[pid]
        n = len(texts)
        now = int(round(norm(i) * (n - 1)))
        for k, text in enumerate(texts):
            col = cols[k] if cols else None
            key = re.sub(r"\W+", "_", text) + "_%dx%d_%s" % (w, h, argb(col) if col else "w")
            off = asset("r_%s_off.png" % key, lambda: button_image(w, h, text, False, size, col))
            on = asset("r_%s_on.png" % key, lambda: button_image(w, h, text, True, size, col))
            bx = x + k * (w + gap)
            self.kids.append(entry("%s %d" % (pid, k), "Button", button_data(on, off, k, n), rect(bx, y, w, h), "No", "Show", "Always",
                                   remap=[("Data", handle(i))]))
            touch.append((self.name, "%s%d" % (pid, k), bx, y, w, h))
            self.fg.alpha_composite(assets[on if k == now else off], (bx, y))

    def value_text(self, pid, x, y, w, h, size=33, colour=TEXT, just="horizontallyCentred", sample=None):
        key = "text %d %d %d %s %s" % (size, w, h, argb(colour), just)
        if key not in defs:
            defs[key] = comp([], [self.label_entry(rect(0, 0, w, h), size, colour, just)], "00000000", ignore_mouse=True)
        self.place(pid + " text", key, pid, x, y, w, h, "No", "Show")
        left = just == "left"
        ImageDraw.Draw(self.fg).text((x + (4 if left else w / 2), y + h / 2), sample if sample is not None else shown(ID[pid]),
                                     font=ui_font(size / 1.5), fill=colour, anchor="lm" if left else "mm")

    def picture(self, name, pid, image, n, x, y, w, h, frame=None):
        """a film strip that follows a parameter"""
        self.kids.append(entry(name, "Image", Obj([("version", 2), ("imageType", "FilmStrip"), ("colour", "0"), ("image", image),
                         ("numFrames", n), ("handleName", "Data")]), rect(x, y, w, h), "No", "Show", "Always", remap=[("Data", handle(ID[pid]))]))
        f = frame_of(pid, n) if frame is None else frame
        self.fg.alpha_composite(assets[image].crop((0, f * h, w, (f + 1) * h)), (x, y))

    def fader(self, pid, x, y):
        i = ID[pid]
        asset("fader.png", fader_strip)
        key = "fader"
        if key not in defs:
            defs[key] = comp(self.actions("knob overlay"), [self.focus(FW, FH),
                entry("fader", "Knob", knob_filmstrip_data("fader.png", FRAMES, "Vertical"), rect(0, 0, FW, FH), "No", "Show", "Always")], "00000000")
        self.place(P[i]["name"], key, pid, x, y, FW, FH)
        touch.append((self.name, pid, x, y, FW, FH))
        f = frame_of(pid, FRAMES)
        self.fg.alpha_composite(assets["fader.png"].crop((0, f * FH, FW, (f + 1) * FH)), (x, y))

    def step(self, pid, number, x, y):
        """number and live value over one bipolar bar"""
        i = ID[pid]
        asset("step.png", step_strip)
        key = "step"
        if key not in defs:
            defs[key] = comp(self.actions("bipolar overlay"), [self.focus(SW, 96),
                entry("bar", "Knob", knob_filmstrip_data("step.png", FRAMES, "Horizontal"), rect(0, 36, SW, SH), "No", "Show", "Always"),
                self.label_entry(rect(SW - 120, 4, 116, 28), 33, TEXT, "right")], "00000000")
        self.place(P[i]["name"], key, pid, x, y, SW, 96)
        touch.append((self.name, pid, x, y, SW, 96))
        self.text(x + 4, y + 18, "STEP %02d" % number, 20, DIM, "lm")
        f = frame_of(pid, FRAMES)
        self.fg.alpha_composite(assets["step.png"].crop((0, f * SH, SW, (f + 1) * SH)), (x, y + 36))
        ImageDraw.Draw(self.fg).text((x + SW - 4, y + 18), shown(i), font=ui_font(22), fill=TEXT, anchor="rm")

    def line(self, k, x, y, w, h, sample):
        pid = "pick%d" % (k + 1)
        sel = k == 2
        plate = "line_%d.png" % sel

        def make():
            im = Image.new("RGBA", (w, h), ((42, 48, 58) if sel else (15, 18, 23)) + (255,))
            d = ImageDraw.Draw(im)
            d.line((0, h - 1, w, h - 1), fill=LINE + (255,), width=2)
            if sel:
                d.rectangle((0, 0, 5, h), fill=CYAN + (255,))
            return im
        asset(plate, make)
        self.kids.append(entry("plate %d" % k, "Button", button_data(plate, plate, 1, 1), rect(x, y, w, h), "No", "Show", "Always",
                               remap=[("Data", handle(ID[pid]))]))
        self.fg.alpha_composite(assets[plate], (x, y))
        self.value_text("t_line%d" % (k + 1), x + 20, y, w - 24, h, 33, TEXT, "left", sample)
        self.kids.append(hit_button("tap %d" % k, 1, 1, rect(x, y, w, h), remap=[("Data", handle(ID[pid]))]))
        touch.append((self.name, pid, x, y, w, h))

    def header(self, sub, transport=False, readouts=True):
        d = ImageDraw.Draw(self.bg)
        d.rectangle((0, 0, W, 57), fill=HEAD + (255,))
        d.line((0, 58, W, 58), fill=LINE + (255,), width=2)
        x = 16
        for ch in "BEACONZ":
            d.text((x, 19), ch, font=font(30), fill=WHITE, anchor="lm")
            x += 23
        d.ellipse((17, 41, 26, 50), fill=TEXT)
        d.text((34, 46), sub, font=font(20, "Regular"), fill=DIM, anchor="lm")
        if transport:
            d.line((368, 10, 368, 48), fill=LINE, width=1)
            self.button("latch", "LATCH", 380, 5, 108, 48)
            self.button("stop", "STOP", 496, 5, 94, 48, latch=False, col=RED)
            self.button("randomise", "RANDOMISE", 598, 5, 154, 48, 20, latch=False)
        if readouts:
            d.line((768, 10, 768, 48), fill=LINE, width=1)
            for pid, title, rx, rw in (("scale", "SCALE", 782, 170), ("root", "ROOT", 960, 66), ("keys", "KEYS", 1034, 130)):
                self.text(rx, 14, title, 20, DIM, "lm", "Regular")
                self.value_text(pid, rx, 27, rw, 29, 33, TEXT, "left")
        gc_mark.stamp(self.bg, 1172, 4, 98, TEXT + (255,))

    def finish(self, fn, subtab):
        num = len(tabs)
        file = "page_%d.png" % num
        assets[file] = self.bg.convert("RGB")
        tabs.append(obj(("version", 1), ("tabName", self.name), ("fnKeyIndex", fn), ("fnKeySubIndex", subtab),
                        ("componentDefinition", comp([], self.kids, "ff07090c", bg_image=file)), ("qlinkBoundsData", self.boxes)))
        q = {13 + c - 4 * r: v for c, col in enumerate(self.groups) for r, v in enumerate(col)}
        qm = Obj(("Q-Link %d" % n, q.get(n, -1)) for n in range(1, 17))
        links.append((obj(("Tab", fn + 1), ("SubTab", subtab + 1), ("Bank Direction", "Column"), ("Q-Links", qm)), qm))
        im = self.bg.copy()
        im.alpha_composite(self.fg)
        safe = self.name.replace(" ", "-")
        im.convert("RGB").save(preview / ("%02d-%s.png" % (num + 1, safe)))
        d = ImageDraw.Draw(im)
        for b in self.boxes:
            x, y, w, h = map(int, b.split())
            d.rounded_rectangle((x, y, x + w, y + h), 6, outline=(255, 70, 200), width=2)
        im.convert("RGB").save(preview / ("%02d-%s (Q-Link frames).png" % (num + 1, safe)))


def rows(pg, x, y, w, items, step=34, size=20):
    """library-style rows: a term in capitals, its meaning beside it"""
    keyw = max(len(k) for k, _ in items) * size * 0.61 + 20
    for n, (key, text) in enumerate(items):
        yy = y + n * step
        if key:
            pg.text(x, yy, key, size, CYAN, "lm")
        pg.text(x + (keyw if key else keyw), yy, text, size, TEXT, "lm", "Regular")
        assert x + keyw + len(text) * size * 0.603 <= x + w, ("note too long", text)
        pg.rule(x, yy + step // 2, x + w, yy + step // 2, (33, 38, 46))


D = range(1, 5)


# ---- PLAY: the radar ---------------------------------------------------------------------------------------------------
CX, CY, R = 640, 343, 228


def radar(pg):
    s = 3
    lay = Image.new("RGBA", (W * s, H * s))
    d = ImageDraw.Draw(lay)
    rng = np.random.default_rng(11)

    def ell(r, col, width=1, fill=None):
        d.ellipse(((CX - r) * s, (CY - r) * s, (CX + r) * s, (CY + r) * s), outline=col, width=int(width * s), fill=fill)

    def pt(a, r):
        return ((CX + math.cos(math.radians(a)) * r) * s, (CY + math.sin(math.radians(a)) * r) * s)

    ell(R, (110, 120, 134, 255), 1.5, (9, 12, 16, 235))
    ell(R + 34, (70, 78, 90, 90), 1)
    for k in range(120):
        a = k * 3
        major = k % 10 == 0
        heavy = -90 <= (a if a < 180 else a - 360) <= 90
        r1 = R + (15 if major else 10 if heavy else 5)
        d.line(pt(a, R) + pt(a, r1), fill=(170, 180, 194, 255) if major else (110, 120, 134, 220), width=int(1.6 * s))
    for k in range(12):
        d.line(pt(k * 30, 206) + pt(k * 30, R), fill=(70, 78, 90, 200), width=s)
    for r, col in ((202, CYAN), (164, VIOLET), (122, AMBER), (80, SILVER)):
        ell(r, col + (235,), 1.8)
    d.arc(((CX - 202) * s, (CY - 202) * s, (CX + 202) * s, (CY + 202) * s), -30, 130, fill=SILVER + (255,), width=int(1.8 * s))
    ell(40, (90, 100, 114, 255), 1)
    d.line((CX * s, (CY - R - 34) * s, CX * s, (CY + R + 34) * s), fill=(80, 89, 102, 150), width=s)
    d.line(((CX - R - 34) * s, CY * s, (CX + R + 34) * s, CY * s), fill=(80, 89, 102, 150), width=s)
    # spectral bursts around the outer ring
    for a0, col, n, reach in ((-113, CYAN, 46, 96), (-61, SILVER, 60, 120), (-37, SILVER, 24, 66), (164, VIOLET, 46, 112), (58, SILVER, 54, 112), (99, SILVER, 24, 64)):
        for _ in range(n):
            a = a0 + rng.normal(0, 3.6)
            ln = reach * rng.uniform(0.2, 1.0) * math.exp(-((a - a0) / 6.5) ** 2)
            mid = 204 + rng.uniform(-7, 7)
            for part, al in ((1.0, 55), (0.55, 80), (0.22, 130)):
                d.line(pt(a, mid - ln * part / 2) + pt(a, mid + ln * part / 2), fill=col + (al,), width=int(0.9 * s))
    # the interference curves sweeping across the receiver, upper left to lower right
    for k, (amp, lift, wob, al) in enumerate(((108, -8, 15, 190), (96, 5, 20, 140), (116, 0, 9, 110), (84, 14, 24, 90))):
        pts = []
        for x in range(178, 1103, 3):
            t = (x - CX) / 250.0
            y = CY + lift + amp * math.tanh(t * 1.25) + wob * math.sin(t * 3.4 + k * 1.1) * math.exp(-t * t * 0.25)
            pts.append((x * s, y * s))
        d.line(pts, fill=(196, 204, 216, al), width=int(1.3 * s))
    pg.bg.alpha_composite(lay.resize((W, H), Image.LANCZOS))


BOXW, BOXH = 232, 92
CALL = [(176, 92, 224), (176, 299, 181), (176, 508, 136), (872, 232, -14)]   # box x, box y, angle of its dot


def lamp_strip(col):
    """a source point; lit (frame k) while the beam (Beam At = k) is on it"""
    def one(on):
        s = 4
        im = Image.new("RGBA", (44 * s, 44 * s))
        d = ImageDraw.Draw(im)
        c = 22 * s
        if on:
            d.ellipse((2 * s, 2 * s, 42 * s, 42 * s), fill=col + (80,), outline=col + (255,), width=2 * s)
        else:
            d.ellipse((10 * s, 10 * s, 34 * s, 34 * s), fill=col + (50,))
        r = (10 if on else 7) * s
        d.ellipse((c - r, c - r, c + r, c + r), fill=(WHITE if on else col) + (255,))
        return im.resize((44, 44), Image.LANCZOS)
    return one


def callouts(pg):
    for k, (bx, by, ang) in enumerate(CALL):
        col = DECK[k]
        dx, dy = CX + math.cos(math.radians(ang)) * 202, CY + math.sin(math.radians(ang)) * 202
        ex = bx + BOXW if bx < CX else bx
        elbow = ex + (16 if bx < CX else -16)
        ImageDraw.Draw(pg.bg).line([(ex, by + BOXH / 2), (elbow, by + BOXH / 2), (dx, dy)], fill=(150, 160, 174), width=2)
        pg.panel(bx, by, BOXW, BOXH, (17, 21, 27), (66, 74, 86), 6)
        pg.dot(bx + 16, by + 17, 6, col)
        pg.text(bx + 30, by + 17, "D%d" % (k + 1), 20, col, "lm")
        name = asset("mode%d.png" % k, lambda: stack([mode_word("TAPE", col), mode_word("RADIO", col)]))
        pg.picture("mode %d" % k, "d%d_mode" % (k + 1), name, 2, bx + 84, by + 5, 90, 26)
        pg.value_text("t_d%d" % (k + 1), bx + 8, by + 32, BOXW - 14, 34, 33, TEXT, "left", NAMES[k])
        tr = wave_frame(spec.P[ID["d%d_source" % (k + 1)]]["default"], BOXW - 16, 22, tuple(int(c * 0.75) for c in col))
        src = asset("call%d.png" % k, lambda: stack([wave_frame(j, BOXW - 16, 22, tuple(int(c * 0.75) for c in col)) for j in range(NSRC)]))
        pg.picture("trace %d" % k, "d%d_source" % (k + 1), src, NSRC, bx + 8, by + 66, BOXW - 16, 22)
        dotn = asset("lamp%d.png" % k, lambda: stack([lamp_strip(col)(j == k + 1) for j in range(5)]))
        pg.picture("point %d" % k, "beam_at", dotn, 5, int(dx) - 22, int(dy) - 22, 44, 44)


def mode_word(text, col):
    im = Image.new("RGBA", (90, 26))
    ImageDraw.Draw(im).text((0, 12), text, font=font(20), fill=col, anchor="lm")
    return im


pg = Page("PLAY")
pg.header("FOUR TAPES, FOUR STATIONS", transport=True)
radar(pg)
callouts(pg)
pg.column([("entropy", "ENTROPY"), ("space", "SPACE"), ("wear", "TAPE WEAR"), ("signal", "SIGNAL")], 8, 64, 130, 160, "MACROS", 56)
pg.column([("beam_mode", "MODE"), ("beam_amt", "AMOUNT"), ("burst", "BURST"), ("coherency", "COHERENCE")], 1112, 64, 130, 160, "BEAM", 56)
pg.finish(0, 0)

# ---- DECKS: four strips --------------------------------------------------------------------------------------------------
pg = Page("DECKS")
pg.header("THE FOUR DECKS", transport=True)
for k in D:
    x, col = 8 + (k - 1) * 318, DECK[k - 1]
    pg.panel(x, 64, 310, 560, PANEL)
    ImageDraw.Draw(pg.bg).rectangle((x + 4, 64, x + 306, 68), fill=col)
    pg.text(x + 14, 98, "DECK %02d" % k, 24, col, "lm")
    pg.button("d%d_mode" % k, "TAPE", x + 180, 74, 120, 48, 22, on_text="RADIO")
    pg.panel(x + 8, 128, 294, 44, (10, 13, 17), LINE, 5)
    pg.value_text("t_d%d" % k, x + 14, 132, 282, 36, 34, TEXT, "horizontallyCentred", NAMES[k - 1])
    src = asset("wave%d.png" % k, lambda: stack([wave_frame(j, 294, 52, col) for j in range(NSRC)]))
    pg.picture("wave %d" % k, "d%d_source" % k, src, NSRC, x + 8, 178, 294, 52)
    over = asset("radio%d.png" % k, lambda: stack([Image.new("RGBA", (294, 52)), radio_frame(294, 52, col, 20 + k)]))
    pg.picture("radio %d" % k, "d%d_mode" % k, over, 2, x + 8, 178, 294, 52)
    for r, (pid, label) in enumerate((("pitch", "PITCH"), ("tune", "DIAL"), ("cutoff", "FILTER"))):
        pg.knob("d%d_%s" % (k, pid), label, x + 8, 232 + r * 108, 176, 108, 48)
    pg.fader("d%d_level" % k, x + 202, 238)
    pg.value_text("d%d_level" % k, x + 190, 500, 116, 28, 33, TEXT)
    pg.text(x + 248, 537, "LEVEL", 20, DIM)
    pg.button("d%d_solo" % k, "S", x + 10, 562, 62, 52, 24)
    pg.button("d%d_mute" % k, "M", x + 80, 562, 62, 52, 24)
    pg.button("d%d_plock" % k, "PITCH LOCK", x + 150, 562, 150, 52, 20)
    pg.groups.append([ID["d%d_%s" % (k, f)] for f in ("pitch", "tune", "cutoff", "level")])
    pg.boxes.append(rect(x + 2, 232, 306, 324))
pg.finish(1, 0)

# ---- BEAM --------------------------------------------------------------------------------------------------------------
pg = Page("BEAM")
pg.header("ONE KNOB BENDS ALL FOUR")
pg.column([("beam_mode", "MODE"), ("beam_amt", "AMOUNT"), ("burst", "BURST"), ("coherency", "COHERENCE")], 8, 64, 130, 164, "BEAM", 56)
pg.column([("entropy", "ENTROPY"), ("space", "SPACE"), ("wear", "TAPE WEAR"), ("signal", "SIGNAL")], 180, 64, 130, 164, "MACROS", 56)
pg.column([("scale", "SCALE"), ("root", "ROOT"), ("keys", "KEYS"), ("glide", "KEY GLIDE")], 352, 64, 130, 164, "KEYS", 56)
pg.module(526, 64, 746, 560, "BEAM NOTES")
rows(pg, 540, 122, 718, [("REARRANGE", "eighth notes of the loop swap places"), ("RHYTHM", "each deck gates in its own pattern"),
                         ("UNSTABLE", "pitch wanders, flutters and dips"), ("DECAY", "top end goes; fewer bits, dust"),
                         ("FALL", "once a bar the reel drags and stops"), ("SPLICE", "bursts repeat or jump elsewhere"),
                         ("AMOUNT 0", "the sound is exactly as it was"), ("BURST", "for SPLICE: the burst length"),
                         ("COHERENCE", "for SPLICE: high repeats, low jumps"), ("ENTROPY", "drift, wow, restless stations"),
                         ("SPACE", "all sends; 50 is as set"), ("TAPE WEAR", "age and tape drive"), ("SIGNAL", "how clear the radio is"),
                         ("SCALE", "with ROOT, steers pitch lanes and dice")], 34)
pg.finish(0, 1)


# ---- DECK and SENDS ------------------------------------------------------------------------------------------------------
def deck_head(pg):
    pg.radio("deck_sel", ["DECK 01", "DECK 02", "DECK 03", "DECK 04"], 8, 64, 312, 48, 6, 22, DECK)
    for k in D:
        pg.value_text("t_d%d" % k, 8 + (k - 1) * 318, 116, 312, 34, 33, DECK[k - 1], "horizontallyCentred", NAMES[k - 1])


pg = Page("DECK EDIT")
pg.header("ONE DECK AT A TIME")
deck_head(pg)
for x, title, items in ((8, "SOURCE", [("e_mode", "MODE"), ("e_source", "LOOP"), ("e_start", "START"), ("e_end", "END")]),
                        (180, "TAPE", [("e_pitch", "PITCH"), ("e_wow", "WOW"), ("e_age", "AGE"), ("e_formula", "FORMULA")]),
                        (352, "RADIO", [("e_tune", "DIAL"), ("e_lock", "LOCK"), ("e_static", "STATIC"), ("e_drop", "DROPOUT")]),
                        (524, "TONE", [("e_ftype", "FILTER"), ("e_cutoff", "CUTOFF"), ("e_reso", "RESONANCE"), ("e_level", "LEVEL")])):
    pg.column(items, x, 154, 108, 164, title, 48)
pg.module(704, 154, 568, 470, "DECK KEYS")
for k, (pid, text) in enumerate([("e_half", "HALF SPEED"), ("e_rev", "REVERSE"), ("e_mute", "MUTE"), ("e_solo", "SOLO"),
                                 ("e_plock", "PITCH LOCK"), ("e_rlock", "RANDOM LOCK")]):
    pg.button(pid, text, 718 + (k % 2) * 274, 202 + (k // 2) * 82, 266, 70, 24)
rows(pg, 718, 468, 540, [("PITCH LOCK", "keys leave this deck"), ("RANDOM LOCK", "dice leave it alone"),
                         ("RADIO", "ignores Start and End"), ("OWN WAV", "see the FILES page")], 40)
pg.finish(1, 1)

pg = Page("SENDS")
pg.header("WHERE THE DECK GOES")
deck_head(pg)
pg.column([("e_svoid", "TO ROOM"), ("e_secho", "TO ECHO"), ("e_scloud", "TO CLOUD"), ("e_smod", "TO SWIRL")], 8, 154, 108, 200, "SENDS", 50)
pg.column([("e_drift", "DRIFT"), ("e_shift", "SHIFT"), ("e_hop", "HOPPER"), ("e_pan", "PAN")], 216, 154, 108, 200, "MOTION", 50)
pg.module(424, 154, 848, 470, "SEND NOTES")
rows(pg, 440, 212, 816, [("DRIFT", "the pitch wanders slowly"), ("SHIFT", "moves every partial by the same Hz,"),
                         ("", "up on the left, down on the right; 0 is off"), ("HOPPER", "a radio deck retunes by itself; the"),
                         ("", "DIAL stays put, the station name moves"), ("ROOM", "a long room with an octave shimmer"),
                         ("ECHO", "a wobbling tape echo"), ("CLOUD", "ten grains from the last three seconds"),
                         ("SWIRL", "chorus or phaser"), ("SPACE", "page: the four effects' own settings")], 40, 20)
pg.finish(1, 2)

# ---- LANES -------------------------------------------------------------------------------------------------------------
LC = [CYAN, AMBER, VIOLET, SILVER, CYAN, AMBER]


def lane_head(pg):
    pg.radio("lane_sel", ["LANE 1", "LANE 2", "LANE 3", "LANE 4", "LANE 5", "LANE 6"], 8, 64, 164, 48, 6, 22, LC)
    pg.button("f_on", "LANE OFF", 1032, 64, 240, 48, 22, on_text="LANE ON")


pg = Page("LANES")
pg.header("SIXTEEN STEPS")
lane_head(pg)
for c in range(4):
    x = 8 + c * 318
    pg.module(x, 118, 310, 506, "STEPS %02d - %02d" % (c * 4 + 1, c * 4 + 4), DECK[c])
    for r in range(4):
        n = c * 4 + r + 1
        pg.step("f_s%d" % n, n, x + 23, 164 + r * 110)
    pg.groups.append([ID["f_s%d" % (c * 4 + r + 1)] for r in range(4)])
    pg.boxes.append(rect(x + 4, 156, 302, 452))
pg.finish(2, 0)

pg = Page("LANE SETUP")
pg.header("WHAT THE LANE MOVES")
lane_head(pg)
pg.column([("f_deck", "DECK"), ("f_target", "TARGET"), ("f_depth", "DEPTH"), ("f_rate", "STEP TIME")], 8, 120, 116, 200, "ROUTE", 56)
pg.column([("f_len", "LENGTH"), ("scale", "SCALE"), ("root", "ROOT")], 216, 120, 116, 200, "STEPS & SCALE", 56, extra=116)
pg.module(424, 120, 848, 504, "LANE NOTES")
rows(pg, 440, 184, 816, [("DECK", "one deck, or all four"), ("TARGET", "what the sixteen steps push"),
                         ("DEPTH", "how far they push it"), ("STEP TIME", "one step, in time with the MPC"),
                         ("LENGTH", "steps before the lane starts over"), ("SCALE", "with ROOT: pitch lanes stay in key"),
                         ("LANE ON", "the key at top right")], 56, 22)
pg.finish(2, 1)

# ---- SPACE and MASTER ----------------------------------------------------------------------------------------------------
pg = Page("SPACE")
pg.header("THE FOUR EFFECTS")
for x, title, items in ((8, "ROOM", [("v_size", "SIZE"), ("v_shim", "SHIMMER"), ("v_damp", "DAMP"), ("v_level", "LEVEL")]),
                        (326, "ECHO", [("echo_time", "TIME"), ("echo_fb", "REPEAT"), ("echo_wow", "WOW"), ("echo_level", "LEVEL")]),
                        (644, "CLOUD", [("c_dens", "DENSITY"), ("c_size", "GRAIN"), ("c_spread", "SPREAD"), ("c_level", "LEVEL")]),
                        (962, "SWIRL", [("m_rate", "RATE"), ("m_depth", "DEPTH"), ("m_mode", "MODE"), ("m_level", "LEVEL")])):
    pg.column(items, x, 64, 112, 310, title, 52, extra=74)
pg.button("v_freeze", "FREEZE", 73, 560, 180, 54, 22)
pg.button("echo_ping", "PING-PONG", 391, 560, 180, 54, 22)
pg.button("c_freeze", "FREEZE", 709, 560, 180, 54, 22)
pg.finish(3, 0)

pg = Page("MASTER")
pg.header("END OF THE CHAIN")
pg.column([("sat", "TAPE DRIVE"), ("degrade", "DEGRADE"), ("width", "WIDTH"), ("volume", "VOLUME")], 8, 64, 130, 200, "BUS", 56)
pg.column([("glide", "KEY GLIDE"), ("keys", "KEYS"), ("echo_ms", "FREE ECHO")], 216, 64, 130, 200, "KEYS & ECHO", 56, extra=130)
pg.module(424, 64, 848, 560, "BUS NOTES")
pg.button("keeper", "LEVEL KEEPER", 440, 112, 300, 64, 24)
rows(pg, 440, 216, 816, [("LEVEL KEEPER", "slowly evens out the whole level"), ("LIMITER", "always guards the output"),
                         ("MOVE PITCH", "note 60 as recorded; keys move decks"), ("RUN ONLY", "keys start it and nothing else"),
                         ("FREE ECHO", "used when Echo TIME is Free"), ("SILENT", "until a key is held or LATCH is on"),
                         ("STOP", "all-notes-off and MPC Stop end it too")], 52, 22)
pg.finish(3, 1)

# ---- FILES ---------------------------------------------------------------------------------------------------------------
pg = Page("FILES")
pg.header("YOUR OWN WAV")
pg.module(8, 64, 704, 560, "FILES")
pg.text(22, 130, "LOAD TO:", 22, DIM, "lm")
pg.radio("load_to", ["D1", "D2", "D3", "D4"], 140, 105, 100, 50, 10, 22, DECK)
pg.value_text("t_path", 22, 160, 676, 30, 30, DIM, "left", "Drives and places   1/3")
for k, sample in enumerate(["", "", "[Beaconz Samples]", "[Drive]", ""]):
    pg.line(k, 14, 194 + k * 66, 692, 62, sample)
for k, (pid, text) in enumerate([("brup", "UP"), ("brdown", "DOWN"), ("brback", "BACK"), ("brload", "LOAD")]):
    pg.button(pid, text, 14 + k * 175, 528, 167, 50, 22, latch=False)
pg.value_text("t_status", 22, 584, 676, 34, 30, TEXT, "left", "")
pg.module(720, 64, 552, 560, "ON THE DECKS")
for k in D:
    pg.panel(734, 106 + (k - 1) * 56, 524, 50, (10, 13, 17), LINE, 5)
    pg.text(748, 131 + (k - 1) * 56, "D%d" % k, 22, DECK[k - 1], "lm")
    pg.value_text("t_d%d" % k, 796, 113 + (k - 1) * 56, 454, 36, 33, TEXT, "left", NAMES[k - 1])
pg.button("clearfile", "CLEAR THIS DECK'S FILE", 734, 334, 524, 56, 22, latch=False)
pg.knob("keep", "PRESETS KEEP", 734, 398, 220, 114, 56)
pg.groups.append([ID["bank"], ID["load_to"], ID["keep"]])      # Bank and Load To: Q-Links only for Bank, load without a touch
pg.boxes.append(rect(734, 398, 220, 114))
pg.text(970, 438, "My Files: a preset", 20, DIM, "lm", "Regular")
pg.text(970, 470, "keeps your decks", 20, DIM, "lm", "Regular")
rows(pg, 734, 536, 524, [("", "Tap a line twice: folder"), ("", "WAV only, first 20 s"), ("", "The path is saved, not the sound")], 30)
pg.finish(4, 0)

# ---- checks and files --------------------------------------------------------------------------------------------------
for a in range(len(touch)):
    pa, na, ax, ay, aw, ah = touch[a]
    assert aw >= 48 and ah >= 48 and ax >= 4 and ay >= 4 and ax + aw <= W - 4 and ay + ah <= H - 3, ("small or at the edge", touch[a])
    for b in range(a + 1, len(touch)):
        pb, nb, bx, by, bw, bh = touch[b]
        if pa == pb and ax < bx + bw and bx < ax + aw and ay < by + bh and by < ay + ah:
            sys.exit("touch areas overlap on %s: %s / %s" % (pa, na, nb))
placed = {n for _, n, *_ in touch}
views = set(spec.IDS[spec.EDIT:spec.EDIT + len(spec.FIELDS)] + spec.IDS[spec.FEDIT:spec.FEDIT + len(spec.LF)])
missing = [n for n in views | set(spec.IDS[:spec.DECK0]) if n not in placed and n not in ("deck_sel", "lane_sel", "load_to")]
assert not missing, "not on any page: %s" % missing
for name, im in assets.items():
    im.save(out / name, optimize=True)
Image.new("RGBA", (8, 8)).save(out / "hit_area.png")
strings = [obj(("key", handle(p["index"])), ("value", p["choices"])) for p in P if p["kind"] == "choice" and p["choices"]]
info = obj(("version", 1), ("type", "CompleteDescription"))
tui = obj(("version", 1), ("componentDefinitions", obj(("version", 2), ("importFiles", []), ("localComponentDefinitions",
          [obj(("key", k), ("value", v)) for k, v in defs.items()]))), ("replacementStrings", strings), ("info", info), ("tabs", tabs))
q = obj(("version", 4), ("info", info), ("Screen Mode Q-Links", obj(("version", 4), ("map", [a for a, _ in links]))),
        ("Program Mode Q-Links", links[0][1]))
for fn, data in (("TUI", obj(("pageData", tui))), ("Q-Links", q)):
    (out / (fn + ".json")).write_text(dump_json(data) + "\n", encoding="utf8")

# the tile's picture: the receiver with its four sources
pg = Page("tile")
radar(pg)
for k, (bx, by, ang) in enumerate(CALL):
    pg.dot(CX + math.cos(math.radians(ang)) * 202, CY + math.sin(math.radians(ang)) * 202, 17, DECK[k])
art = pg.bg.crop((CX - 320, CY - 130, CX + 320, CY + 130)).resize((540, 220), Image.LANCZOS)
# a sea-blue wash, so the tile and the round icon keep their own colour beside the MPC's grey panel
art = Image.fromarray(np.clip(np.asarray(art.convert("RGB"), float) * 1.25 + (6, 40, 60), 0, 255).astype(np.uint8))
(root / "build").mkdir(exist_ok=True)
art.convert("RGB").save(root / "build/tile_art.png")
print("skin: %d pages, %d images" % (len(tabs), len(assets)))
