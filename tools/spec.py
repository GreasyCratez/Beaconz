"""The one list of parameters and programs. `python tools/spec.py` writes src/bc_params.h.
Order and ids are permanent once released: append only."""
import json
import math
from pathlib import Path

P = []   # dicts: id name kind min max def dec unit choices auto


def add(i, n, kind, lo, hi, d, dec=0, unit="", choices=(), auto=True):
    P.append(dict(id=i, name=n, kind=kind, min=lo, max=hi, default=d, dec=dec, unit=unit, choices=list(choices), auto=auto))


def pc(i, n, d=0, **k): add(i, n, "float", 0, 100, d, 0, "%", **k)
def bo(i, n, d=0, **k): add(i, n, "bool", 0, 1, d, **k)
def ch(i, n, c, d=0, **k): add(i, n, "choice", 0, len(c) - 1, d, choices=c, **k)
def it(i, n, lo, hi, d, unit="", **k): add(i, n, "int", lo, hi, d, 0, unit, **k)


SOURCES = ["My File", "Harbour Chord", "Low Tide Chord", "Glass Chord", "Organ Swell",
           "Engine Room", "Deep Drone", "Wire Drone", "Bowed Rail",
           "Slow Rain", "Tin Roof Rain", "Wind Gap", "Shingle Wash",
           "Engine Hum", "Generator", "Clock Works", "Relay Room",
           "Far Choir", "Low Choir", "Babble Hall", "Night Murmur",
           "Buoy Bells", "Lamp Chimes", "Music Tin", "Deck Harp"]
STATIONS = ["Gull Rock", "Low Ebb", "Salt Stair", "Pale Reach", "Amber Head", "Cold Quay", "Kelp Bank", "Grey Sister",
            "Mist Gate", "Long Shoal", "Ninth Buoy", "Black Skerry", "Drift Post", "Echo Cove", "Far Mole", "Last Light"]
FORMULAS = ["Ferro", "Chrome", "Metal", "Clean"]
FILTERS = ["LP 12", "BP 12", "HP 12", "LP 24", "HP 24", "Notch", "Peak", "Comb", "Formant"]
BEAMS = ["Rearrange", "Rhythm", "Unstable", "Decay", "Fall", "Splice"]
BURSTS = ["1/32", "1/16", "1/8", "1/4", "1/2", "1 Bar"]
SCALES = ["Major", "Minor", "Minor Pent", "Dorian", "Phrygian", "Lydian", "Whole Tone", "Chromatic"]
NOTES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
TARGETS = ["Pitch", "Filter", "Pan", "Gain", "Drift", "Dial", "Room", "Echo", "Cloud", "Swirl"]
LRATES = ["1/16", "1/8", "1/4", "1/2", "1 Bar", "2 Bars"]
ETIMES = ["Free", "1/16", "1/8", "1/8 D", "1/4", "1/4 D", "1/2", "1 Bar"]
DECKS = ["Deck 1", "Deck 2", "Deck 3", "Deck 4"]

# ---- global --------------------------------------------------------------------------------------------------------------
pc("volume", "Volume", 75)
add("glide", "Key Glide", "float", 0, 2000, 60, 0, "ms")
ch("keys", "Keys", ["Move Pitch", "Run Only"])
bo("latch", "Latch", 0)
bo("stop", "Stop", 0, auto=False)
pc("entropy", "Entropy", 15)
pc("space", "Space", 50)
pc("wear", "Wear", 20)
pc("signal", "Signal", 60)
ch("beam_mode", "Beam Mode", BEAMS)
pc("beam_amt", "Beam", 0)
ch("burst", "Burst", BURSTS, 2)
pc("coherency", "Coherency", 60)
ch("scale", "Scale", SCALES, 2)
ch("root", "Root", NOTES, 0)
bo("randomise", "Randomise", 0, auto=False)
ch("keep", "Presets Keep", ["My Files", "Nothing"])
pc("v_size", "Room Size", 60)
pc("v_shim", "Shimmer", 25)
pc("v_damp", "Room Damp", 45)
bo("v_freeze", "Room Freeze", 0)
pc("v_level", "Room Level", 70)
ch("echo_time", "Echo Time", ETIMES, 5)
add("echo_ms", "Echo Free", "float", 20, 2000, 420, 0, "ms")
pc("echo_fb", "Echo Repeat", 45)
pc("echo_wow", "Echo Wow", 25)
bo("echo_ping", "Ping Pong", 1)
pc("echo_level", "Echo Level", 60)
pc("c_dens", "Cloud Density", 50)
add("c_size", "Grain Size", "float", 40, 500, 180, 0, "ms")
pc("c_spread", "Cloud Spread", 60)
bo("c_freeze", "Cloud Freeze", 0)
pc("c_level", "Cloud Level", 60)
add("m_rate", "Swirl Rate", "float", 0.05, 6, 0.4, 2, "Hz")
pc("m_depth", "Swirl Depth", 50)
ch("m_mode", "Swirl Mode", ["Chorus", "Phaser"])
pc("m_level", "Swirl Level", 60)
pc("sat", "Tape Drive", 20)
pc("degrade", "Degrade", 0)
add("width", "Width", "float", 0, 200, 110, 0, "%")
bo("keeper", "Level Keeper", 1)

# ---- four decks ------------------------------------------------------------------------------------------------------------
DF = []   # field list: (field, label, adder, default per deck)


def deck(field, label, fn, d, *a, **k):
    DF.append((field, label, fn, d if isinstance(d, list) else [d] * 4, a, k))


def _ch(i, n, d, c): ch(i, n, c, d)
def _bo(i, n, d): bo(i, n, d)
def _pc(i, n, d): pc(i, n, d)
def _fl(i, n, d, lo, hi, dec, unit): add(i, n, "float", lo, hi, d, dec, unit)
def _it(i, n, d, lo, hi, unit): it(i, n, lo, hi, d, unit)
def _lg(i, n, d, lo, hi, unit): add(i, n, "log", lo, hi, d, 0, unit)


deck("mode", "Mode", _ch, [0, 0, 0, 1], ["Tape", "Radio"])
deck("source", "Source", _ch, [1, 22, 9, 17], SOURCES)
deck("start", "Start", _pc, 0)
deck("end", "End", _pc, 100)
deck("pitch", "Pitch", _it, [0, 0, 0, 0], -24, 24, "st")
deck("half", "Half Speed", _bo, 0)
deck("rev", "Reverse", _bo, 0)
deck("wow", "Wow", _pc, [20, 25, 10, 20])
deck("age", "Age", _pc, [30, 25, 15, 30])
deck("formula", "Formula", _ch, [0, 1, 3, 0], FORMULAS)
deck("tune", "Dial", _fl, [15.6, 40.6, 65.6, 28.1], 0, 100, 1, "")
deck("lock", "Lock", _pc, 75)
deck("static", "Static", _pc, 30)
deck("drop", "Dropout", _pc, 15)
deck("hop", "Hopper", _pc, 0)
deck("ftype", "Filter", _ch, 0, FILTERS)
deck("cutoff", "Cutoff", _lg, 18000, 40, 18000, "Hz")
deck("reso", "Resonance", _pc, 10)
deck("drift", "Drift", _pc, [10, 20, 5, 15])
deck("shift", "Shift", _pc, 0)
deck("svoid", "To Room", _pc, [35, 50, 20, 40])
deck("secho", "To Echo", _pc, [0, 35, 0, 20])
deck("scloud", "To Cloud", _pc, [25, 0, 0, 0])
deck("smod", "To Swirl", _pc, [20, 0, 0, 0])
deck("level", "Level", _pc, [75, 60, 55, 55])
deck("pan", "Pan", _it, [0, 30, -30, -10], -100, 100, "")
deck("mute", "Mute", _bo, 0)
deck("solo", "Solo", _bo, 0)
deck("plock", "Pitch Lock", _bo, [0, 0, 1, 1])
deck("rlock", "Random Lock", _bo, 0)
DECK0 = len(P)
for d in range(4):
    for field, label, fn, defs, a, k in DF:
        fn("d%d_%s" % (d + 1, field), "%d %s" % (d + 1, label), defs[d], *a, **k)
FIELDS = [f[0] for f in DF]

# ---- six lanes -------------------------------------------------------------------------------------------------------------
LF = ["on", "deck", "target", "depth", "rate", "len"] + ["s%d" % k for k in range(1, 17)]
LANE_D = [(1, 1, 1, 40, 3, 16), (0, 2, 0, 50, 2, 8), (0, 0, 2, 60, 1, 16), (0, 3, 3, 50, 0, 16), (0, 4, 6, 60, 3, 8), (0, 3, 5, 30, 4, 12)]
LANE0 = len(P)
for n, (on, dk, tg, dp, rt, ln) in enumerate(LANE_D):
    p, m = "l%d_" % (n + 1), "L%d " % (n + 1)
    bo(p + "on", m + "On", on)
    ch(p + "deck", m + "Deck", DECKS + ["All"], dk)
    ch(p + "target", m + "Target", TARGETS, tg)
    pc(p + "depth", m + "Depth", dp)
    ch(p + "rate", m + "Step", LRATES, rt)
    it(p + "len", m + "Length", 2, 16, ln)
    for s in range(16):
        v = int(round(100 * math.sin(2 * math.pi * (s * (n + 1) / 16.0 + n * 0.13)) * (0.9 if s % 3 else 0.6)))
        it(p + "s%d" % (s + 1), m + "Step %d" % (s + 1), -100, 100, v)
SOUND = len(P)          # programs write the parameters below this index

# ---- views on the chosen deck and lane, buttons, display --------------------------------------------------------------------
ch("deck_sel", "Edit Deck", ["D1", "D2", "D3", "D4"], 0, auto=False)
ch("lane_sel", "Edit Lane", ["L1", "L2", "L3", "L4", "L5", "L6"], 0, auto=False)
EDIT = len(P)
for field in FIELDS:
    s = dict(P[[q["id"] for q in P].index("d1_" + field)])
    s.update(id="e_" + field, name="Edit " + s["name"][2:], auto=False)
    P.append(s)
FEDIT = len(P)
for field in LF:
    s = dict(P[[q["id"] for q in P].index("l1_" + field)])
    s.update(id="f_" + field, name="Edit " + s["name"][3:], auto=False)
    P.append(s)
it("beam_at", "Beam At", 0, 4, 0, auto=False)
for k in range(1, 5):
    bo("t_d%d" % k, "Deck %d Text" % k, 0, auto=False)
ch("load_to", "Load To", DECKS, 0, auto=False)
BR = ["brup", "brdown", "brback"] + ["pick%d" % k for k in range(1, 6)] + ["brload"]
for i, n in zip(BR, ["Up", "Down", "Back"] + ["Line %d" % k for k in range(1, 6)] + ["Load"]):
    bo(i, n, 0, auto=False)
bo("clearfile", "Clear File", 0, auto=False)
for i in ["line1", "line2", "line3", "line4", "line5", "path", "status"]:
    bo("t_" + i, "Text " + i, 0, auto=False)
# (0.1.2) a file of the Banks folder on a knob, for hosts without a touch screen: it goes to the Load To deck. 0 = none
it("bank", "Bank", 0, 99, 0)

IDS = [p["id"] for p in P]
ID = {k: i for i, k in enumerate(IDS)}
assert len(set(IDS)) == len(IDS)
PROGRAMS = []


def val(key, x):
    p = P[ID[key]]
    return p["choices"].index(x) if isinstance(x, str) else x


def prog(name, decks=(), lanes=(), **g):
    v = {k: P[ID[k]]["default"] for k in IDS[:SOUND]}
    for d, kw in enumerate(decks):
        for k, x in kw.items():
            key = "d%d_%s" % (d + 1, k)
            v[key] = val(key, x)
    for n, kw in enumerate(lanes):
        for k, x in kw.items():
            if k == "steps":
                for s, y in enumerate(x):
                    v["l%d_s%d" % (n + 1, s + 1)] = y
            else:
                key = "l%d_%s" % (n + 1, k)
                v[key] = val(key, x)
    for k, x in g.items():
        assert ID[k] < SOUND and k not in ("latch", "stop", "randomise"), k
        v[k] = val(k, x)
    PROGRAMS.append((name, v))


def T(source, **k):
    return dict(mode="Tape", source=source, **k)


def R(station, **k):
    return dict(mode="Radio", tune=(STATIONS.index(station) + 0.5) * 6.25, **k)


OFF = dict(mute=1)
prog("Init")
prog("Lighthouse Watch", [T("Low Tide Chord"), T("Buoy Bells", level=50), T("Slow Rain", level=40), R("Gull Rock", level=45)], v_size=75)
prog("Night Crossing", [T("Deep Drone"), T("Far Choir", svoid=60, level=65), T("Shingle Wash", level=40), R("Low Ebb")], beam_mode="Unstable", beam_amt=25)
prog("Rain On The Gallery", [T("Glass Chord", pitch=0), T("Tin Roof Rain", level=60), T("Slow Rain", level=50), T("Lamp Chimes", secho=50)], v_shim=35)
prog("Shipping Forecast", [R("Ninth Buoy", level=70), R("Black Skerry", level=55, pan=-50), T("Harbour Chord", level=55), R("Far Mole", level=45, pan=50)], signal=45)
prog("Lost Signal", [R("Salt Stair", hop=45, static=60), R("Amber Head", hop=30, pan=50), R("Cold Quay", drop=50), T("Deep Drone", level=45)], signal=25, entropy=45)
prog("Engine Room Below", [T("Engine Room"), T("Generator", level=55, cutoff=1800), T("Relay Room", level=45, secho=40), T("Engine Hum", level=50)], sat=45, space=35)
prog("Fog Choir", [T("Far Choir", level=75), T("Low Choir", level=70), T("Wind Gap", level=45), T("Night Murmur", level=45)], v_size=80, v_shim=40, m_depth=65)
prog("Bell Buoys", [T("Buoy Bells", secho=45), T("Lamp Chimes", level=55, pitch=12), T("Music Tin", level=40, pitch=-12), T("Shingle Wash", level=45)], echo_time="1/4 D", echo_fb=60)
prog("Frozen Harbour", [T("Glass Chord", scloud=70, level=60), T("Deck Harp", scloud=50), T("Wire Drone", level=45), T("Wind Gap", level=35)], c_dens=75, c_size=320, v_shim=50)
prog("Slow Tape", [T("Organ Swell", half=1, age=65, wow=50), T("Harbour Chord", pitch=-12, age=55), T("Clock Works", half=1, level=40), R("Grey Sister", level=35)], wear=60, degrade=10)
prog("Backwards Tide", [T("Low Tide Chord", rev=1), T("Buoy Bells", rev=1, level=55), T("Shingle Wash", rev=1), T("Far Choir", rev=1, pitch=-5)], v_size=70)
prog("Rearranged", [T("Deck Harp"), T("Music Tin", level=55), T("Clock Works", level=50), T("Low Choir", level=60)], beam_mode="Rearrange", beam_amt=70)
prog("Pulse Of The Lamp", [T("Harbour Chord"), T("Engine Hum", level=55), T("Relay Room", level=50), T("Organ Swell", level=50)], beam_mode="Rhythm", beam_amt=80)
prog("Loose Spool", [T("Organ Swell", wow=70), T("Lamp Chimes", level=50), T("Wire Drone", level=45), R("Kelp Bank", level=40)], beam_mode="Unstable", beam_amt=65, entropy=55)
prog("Salt Damage", [T("Harbour Chord", age=80), T("Deck Harp", age=75, level=60), T("Babble Hall", level=40), R("Mist Gate", level=40)], beam_mode="Decay", beam_amt=60, wear=65)
prog("Falling Stations", [T("Glass Chord"), T("Buoy Bells", level=55), R("Long Shoal"), R("Drift Post")], beam_mode="Fall", beam_amt=60)
prog("Spliced Murmur", [T("Night Murmur", level=65), T("Babble Hall", level=60), T("Music Tin", level=50), T("Deep Drone", level=55)], beam_mode="Splice", beam_amt=75, coherency=40, burst="1/8")
prog("Splice Machine", [T("Deck Harp", level=70), T("Clock Works", level=55), T("Organ Swell", level=55), OFF], beam_mode="Splice", beam_amt=90, coherency=85, burst="1/16")
prog("Swept Lanes", [T("Wire Drone"), T("Low Choir"), T("Lamp Chimes", level=55), T("Engine Room", level=50)],
     [dict(on=1, deck="All", target="Filter", depth=60, rate="1/4"), dict(on=1, deck="Deck 3", target="Pan", depth=90, rate="1/8"), dict(on=1, deck="Deck 2", target="Room", depth=80, rate="1/2")])
prog("Lamp Melody", [T("Lamp Chimes", level=70, secho=45, plock=0), T("Low Tide Chord", level=55), T("Slow Rain", level=40), OFF],
     [dict(on=1, deck="Deck 1", target="Pitch", depth=100, rate="1/4", len=8, steps=[0, 40, 70, 20, 100, -20, 60, 30]), dict(on=1, deck="Deck 1", target="Gain", depth=50, rate="1/8", len=6)])
prog("Dial Turner", [R("Gull Rock", level=65), R("Salt Stair", level=55, pan=50), R("Cold Quay", level=55, pan=-50), T("Deep Drone", level=45)],
     [dict(on=1, deck="Deck 1", target="Dial", depth=60, rate="1 Bar"), dict(on=1, deck="Deck 2", target="Dial", depth=45, rate="1/2", len=7)], signal=55)
prog("Comb Lighthouse", [T("Engine Hum", ftype="Comb", cutoff=220, reso=75), T("Slow Rain", ftype="Comb", cutoff=330, reso=70), T("Wind Gap", ftype="Peak", cutoff=900, reso=80), T("Deep Drone", level=45)])
prog("Formant Fog", [T("Wire Drone", ftype="Formant", cutoff=400, reso=60), T("Deep Drone", ftype="Formant", cutoff=1500, reso=55), T("Low Choir", level=55), T("Shingle Wash", level=40)],
     [dict(on=1, deck="All", target="Filter", depth=35, rate="1/2")])
prog("Upper Sideband", [T("Glass Chord", shift=12), T("Far Choir", shift=25, level=65), T("Buoy Bells", shift=55, level=50), R("Echo Cove", level=40)])
prog("Cold Station", [R("Black Skerry", shift=30, level=65), R("Last Light", level=55, static=50), T("Wind Gap", level=55), T("Wire Drone", level=50, pitch=-12)], v_size=85, entropy=40)
prog("Phaser Tide", [T("Shingle Wash", smod=85), T("Organ Swell", smod=70), T("Engine Room", level=45), OFF], m_mode="Phaser", m_depth=80, m_rate=0.12)
prog("Generator Hymn", [T("Organ Swell", svoid=55), T("Generator", pitch=-12, level=60), T("Far Choir", pitch=7, level=60), T("Deck Harp", level=45)], v_shim=55, v_size=80)
prog("Long Exposure", [T("Harbour Chord", half=1, svoid=70), T("Glass Chord", pitch=-12, svoid=70, level=60), T("Slow Rain", level=30), OFF], v_size=95, v_shim=45, space=75)
prog("Dry Deck", [T("Deck Harp", svoid=0, secho=0), T("Clock Works", svoid=0, level=55), T("Relay Room", svoid=0, level=50), T("Music Tin", svoid=0, level=50)], space=0, entropy=5)
prog("Storm Glass", [T("Wind Gap", level=65), T("Tin Roof Rain", level=55), R("Far Mole", drop=60, static=65), T("Deep Drone")], entropy=85, beam_mode="Unstable", beam_amt=40, signal=30)
prog("Music Tin Memory", [T("Music Tin", secho=55, level=75, age=60), T("Music Tin", pitch=-12, half=1, level=50), T("Night Murmur", level=30), OFF], echo_time="1/8 D", wear=45)
prog("Morning Harbour", [T("Harbour Chord", age=10), T("Deck Harp", level=55), T("Shingle Wash", level=35), R("Low Ebb", static=10, level=35)], wear=5, entropy=10, signal=90)
prog("All Channels", [R("Pale Reach", hop=60), R("Grey Sister", hop=50, pan=40), R("Ninth Buoy", hop=70, pan=-40), R("Drift Post", hop=40)], entropy=50, signal=50)

# per-program Volume from tools/level.py
_G = Path(__file__).resolve().parent / "gains.json"
if _G.exists():
    _g = json.loads(_G.read_text())
    for _n, _v in PROGRAMS:
        _v["volume"] = _g.get(_n, _v["volume"])


def write():
    def c(s):
        return '"%s"' % s

    def num(x):
        return "%rf" % float(x)

    kinds = {"float": "kFloat", "log": "kLog", "int": "kInt", "bool": "kBool", "choice": "kChoice"}
    L = ["// Written by tools/spec.py - edit that, not this.", "#pragma once", "",
         "enum ParamKind { kFloat, kLog, kInt, kBool, kChoice };",
         "struct ParamSpec { const char* id; const char* name; int kind; float min, max, def; int dec; const char* unit; const char* choices; int automatable; };",
         "enum ParamId {"]
    ids = ["p_%s" % i for i in IDS]
    L += ["    " + ", ".join(ids[i:i + 12]) + "," for i in range(0, len(ids), 12)]
    L += ["    kNumParams", "};",
          "constexpr int kDeck0 = %d, kDeckFields = %d, kLane0 = %d, kLaneFields = %d, kSound = %d, kEdit = %d, kLaneEdit = %d;"
          % (DECK0, len(FIELDS), LANE0, len(LF), SOUND, EDIT, FEDIT),
          "enum DeckField { " + ", ".join("f_%s_" % f for f in FIELDS) + " };",
          "static const char* const kStationNames[16] = { %s };" % ", ".join(c(n) for n in STATIONS),
          "static const char* const kSourceNames[%d] = { %s };" % (len(SOURCES), ", ".join(c(n) for n in SOURCES)),
          "static const ParamSpec kParams[kNumParams] = {"]
    for p in P:
        L.append("    { %s, %s, %s, %s, %s, %s, %d, %s, %s, %d }," % (
            c(p["id"]), c(p["name"]), kinds[p["kind"]], num(p["min"]), num(p["max"]), num(p["default"]), p["dec"], c(p["unit"]),
            c("|".join(p["choices"])), p["auto"]))
    L += ["};", "struct PV { short id; float value; };", "constexpr int kNumPrograms = %d;" % len(PROGRAMS),
          "static const char* const kProgramNames[kNumPrograms] = { %s };" % ", ".join(c(n) for n, _ in PROGRAMS)]
    rows = []
    for k, (n, v) in enumerate(PROGRAMS):
        diff = [(ID[i], x) for i, x in v.items() if float(x) != float(P[ID[i]]["default"])] or [(0, v["volume"])]
        rows.append(len(diff))
        L.append("static const PV kProg%d[] = { %s };" % (k, ", ".join("{%d,%s}" % (i, num(x)) for i, x in diff)))
    L.append("static const PV* const kPrograms[kNumPrograms] = { %s };" % ", ".join("kProg%d" % k for k in range(len(rows))))
    L.append("static const int kProgramSizes[kNumPrograms] = { %s };" % ", ".join(map(str, rows)))
    path = Path(__file__).resolve().parents[1] / "src/bc_params.h"
    text = "\n".join(L) + "\n"
    if not path.exists() or path.read_text() != text:
        path.write_text(text, newline="\n")


assert len({n for n, _ in PROGRAMS}) == len(PROGRAMS)
if __name__ == "__main__":
    write()
    print(len(P), "parameters,", len(PROGRAMS), "programs")
