"""Drives the built native library as a host would. python tests/test.py   (prints every number; exit 1 on a failed limit)
Writes only under build/tmp."""
import ctypes as C
import os
import struct
import sys
import time
import wave
from pathlib import Path

import numpy as np

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "tools"))
import spec  # noqa: E402

TMP = root / "build/tmp"
TMP.mkdir(parents=True, exist_ok=True)
os.environ["MPC_PLUGIN_FOLDER"] = str(root)
SR, B = 44100, 128
ID = spec.ID.__getitem__

class AE(C.Structure):
    pass


DISP = C.CFUNCTYPE(C.c_ssize_t, C.POINTER(AE), C.c_int32, C.c_int32, C.c_ssize_t, C.c_void_p, C.c_float)
PROC = C.CFUNCTYPE(None, C.POINTER(AE), C.c_void_p, C.c_void_p, C.c_int32)
SETP = C.CFUNCTYPE(None, C.POINTER(AE), C.c_int32, C.c_float)
GETP = C.CFUNCTYPE(C.c_float, C.POINTER(AE), C.c_int32)
AE._fields_ = [("magic", C.c_int32), ("dispatcher", DISP), ("process", C.c_void_p), ("setParameter", SETP), ("getParameter", GETP),
               ("numPrograms", C.c_int32), ("numParams", C.c_int32), ("numInputs", C.c_int32), ("numOutputs", C.c_int32),
               ("flags", C.c_int32), ("r1", C.c_ssize_t), ("r2", C.c_ssize_t), ("initialDelay", C.c_int32), ("a", C.c_int32),
               ("b", C.c_int32), ("c", C.c_float), ("object", C.c_void_p), ("user", C.c_void_p), ("uid", C.c_int32),
               ("version", C.c_int32), ("processReplacing", PROC)]


class TimeInfo(C.Structure):
    _fields_ = [("samplePos", C.c_double), ("sampleRate", C.c_double), ("nano", C.c_double), ("ppq", C.c_double), ("tempo", C.c_double),
                ("bar", C.c_double), ("cs", C.c_double), ("ce", C.c_double), ("num", C.c_int32), ("den", C.c_int32),
                ("smpte", C.c_int32), ("rate", C.c_int32), ("clock", C.c_int32), ("flags", C.c_int32)]


class Midi(C.Structure):
    _fields_ = [("type", C.c_int32), ("size", C.c_int32), ("delta", C.c_int32), ("flags", C.c_int32), ("len", C.c_int32),
                ("off", C.c_int32), ("data", C.c_ubyte * 4), ("detune", C.c_byte), ("vel", C.c_byte), ("r1", C.c_byte), ("r2", C.c_byte)]


class Events(C.Structure):
    _fields_ = [("n", C.c_int32), ("reserved", C.c_ssize_t), ("events", C.c_void_p * 8)]


HOST = C.CFUNCTYPE(C.c_ssize_t, C.c_void_p, C.c_int32, C.c_int32, C.c_ssize_t, C.c_void_p, C.c_float)
FAILS = []


def check(ok, text):
    print(("ok   " if ok else "FAIL ") + text)
    if not ok:
        FAILS.append(text)



lib = C.CDLL(str(root / "build/native/beaconz.dll"))
lib.VSTPluginMain.restype = C.POINTER(AE)
lib.VSTPluginMain.argtypes = [HOST]


class Plug:
    def __init__(self, program=None, tempo=120.0, **kw):
        self.reports = []
        self.ti = TimeInfo(sampleRate=SR, tempo=tempo, num=4, den=4, flags=(1 << 9) | (1 << 10))

        def host(e, op, index, value, ptr, opt):
            if op == 1:
                return 2400
            if op == 0:
                self.reports.append(index)
            if op == 7:
                return C.addressof(self.ti)
            return 0

        self.cb = HOST(host)
        self.e = lib.VSTPluginMain(self.cb)
        self.a = self.e.contents
        self.d(0)
        self.d(10, opt=SR)
        self.d(11, value=B)
        self.d(12, value=1)
        if program is not None:
            self.d(2, value=[n for n, _ in spec.PROGRAMS].index(program))
        self.set(**kw)

    def close(self):
        self.d(12, value=0)
        self.d(1)

    def d(self, op, index=0, value=0, ptr=None, opt=0.0):
        return self.a.dispatcher(self.e, op, index, value, ptr, opt)

    def set(self, **kw):
        for k, plain in kw.items():
            p = spec.P[ID(k)]
            lo, hi = p["min"], p["max"]
            if isinstance(plain, str):
                plain = p["choices"].index(plain)
            v = np.log(plain / lo) / np.log(hi / lo) if p["kind"] == "log" else (plain - lo) / (hi - lo)
            self.a.setParameter(self.e, ID(k), float(v))

    def get(self, k):
        p = spec.P[ID(k)]
        v = self.a.getParameter(self.e, ID(k))
        return p["min"] * (p["max"] / p["min"]) ** v if p["kind"] == "log" else p["min"] + v * (p["max"] - p["min"])

    def text(self, k):
        b = C.create_string_buffer(256)
        self.d(7, index=ID(k), ptr=C.cast(b, C.c_void_p))
        return b.value.decode()

    def midi(self, *msgs):
        self.ms = [Midi(type=1, size=C.sizeof(Midi), data=(C.c_ubyte * 4)(*m, 0)) for m in msgs]
        ev = Events(n=len(msgs))
        for i, m in enumerate(self.ms):
            ev.events[i] = C.addressof(m)
        self.ev = ev
        self.d(25, ptr=C.addressof(ev))

    def on(self, *n): self.midi(*[(0x90, k, 100) for k in n])
    def off(self, *n): self.midi(*[(0x80, k, 0) for k in n])

    def run(self, seconds, playing=False):
        n = max(1, int(seconds * SR / B))
        out = np.zeros((2, n * B), np.float32)
        l, r = (C.c_float * B)(), (C.c_float * B)()
        chans = (C.c_void_p * 2)(C.addressof(l), C.addressof(r))
        for i in range(n):
            self.ti.flags = (1 << 9) | (1 << 10) | (2 if playing else 0)
            self.a.processReplacing(self.e, chans, chans, B)
            out[0, i * B:(i + 1) * B] = l
            out[1, i * B:(i + 1) * B] = r
            if playing:
                self.ti.ppq += B / SR * self.ti.tempo / 60
                self.ti.samplePos += B
        return out.astype(float)

    def state(self):
        ptr = C.c_void_p()
        n = self.d(23, ptr=C.cast(C.byref(ptr), C.c_void_p))
        return C.string_at(ptr, n)

    def load(self, blob):
        buf = C.create_string_buffer(blob, len(blob))
        self.d(24, value=len(blob), ptr=C.cast(buf, C.c_void_p))

    def files(self, *paths):
        """load a project that names these files, one a deck"""
        paths = list(paths) + [""] * (4 - len(paths))
        blob = self.state()
        at = blob.rindex(b"1ZCB") - 4 if b"1ZCB" in blob else blob.rindex(struct.pack("<I", 0x315A4342)) - 4
        extra = struct.pack("<I", 0x315A4342) + b"".join(struct.pack("<I", len(p.encode())) + p.encode() for p in paths)
        self.load(blob[:at] + struct.pack("<I", len(extra)) + extra)
        time.sleep(0.6)
        self.run(0.2)


def rms(x):
    return 10 * np.log10(np.mean(np.asarray(x) ** 2) + 1e-20)


def peak_hz(x):
    w = np.hanning(len(x))
    a = np.abs(np.fft.rfft(x * w))
    k = int(np.argmax(a[1:-1])) + 1
    y0, y1, y2 = np.log(a[k - 1:k + 2] + 1e-20)
    return (k + 0.5 * (y0 - y2) / (y0 - 2 * y1 + y2)) * SR / len(x)


def write_wav(path, x, rate=SR, width=2):
    x = np.atleast_2d(x)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(x.shape[0])
        w.setsampwidth(width)
        w.setframerate(rate)
        if width == 2:
            w.writeframes((np.clip(x.T, -1, 1) * 32767).astype("<i2").tobytes())
        else:
            w.writeframes((np.clip(x.T, -1, 1) * 127 + 128).astype("u1").tobytes())
    return str(path).replace("\\", "/")


# everything off except deck 1, dry and clean
CLEAN = dict(entropy=0, wear=0, space=0, sat=0, keeper=0, width=100, d1_wow=0, d1_age=0, d1_formula="Clean", d1_drift=0, d1_level=75,
             d2_mute=1, d3_mute=1, d4_mute=1, d1_mode="Tape", d1_pan=0, glide=0)

t = np.arange(SR * 4) / SR
SINE = write_wav(TMP / "sine.wav", 0.4 * np.sin(2 * np.pi * 441 * t))
ODD = write_wav(TMP / "odd.wav", 0.4 * np.sin(2 * np.pi * 437.3 * t))


def clean(path=SINE, **kw):
    p = Plug()
    p.files(path)
    p.set(**{**CLEAN, "d1_source": "My File", **kw})
    return p


# ---- silence and run ------------------------------------------------------------------------------------------------------
p = Plug()
check(np.abs(p.run(1.0)).max() == 0, "silent after loading")
p.d(2, value=1)
check(np.abs(p.run(1.0)).max() == 0, "silent after a program pick, playing or not: %s" % np.abs(p.run(0.5, True)).max())
p.run(0.1)
p.on(60)
x = p.run(3.0)
check(rms(x[:, -SR:]) > -30, "a held key runs it: %.1f dB" % rms(x[:, -SR:]))
check(rms(x[:, :SR // 20]) < -35, "fades in: first 50 ms %.1f dB" % rms(x[:, :SR // 20]))
p.off(60)
x = p.run(2.0)
check(rms(x[:, int(.3 * SR):SR]) > -70, "tails ring on after release: %.1f dB" % rms(x[:, int(.3 * SR):SR]))
p.run(60)
check(np.abs(p.run(1.0)).max() == 0, "then exactly silent")
# latch, Stop, all-notes-off, the MPC's Stop
for name in ("Stop button", "all-notes-off", "MPC stop"):
    p = Plug()
    p.set(latch=1)
    x = p.run(2.0, name == "MPC stop")
    check(rms(x[:, -SR // 2:]) > -30, "%s: Latch runs without keys (%.1f dB)" % (name, rms(x[:, -SR // 2:])))
    if name == "Stop button":
        p.set(stop=1)
    elif name == "all-notes-off":
        p.midi((0xB0, 123, 0))
    p.run(0.3)
    check(p.get("latch") < 0.5 and p.get("stop") < 0.5, "%s: ends the latch" % name)
    p.run(45)
    check(np.abs(p.run(0.5)).max() == 0, "%s: silent after the tails" % name)

# ---- tuning -----------------------------------------------------------------------------------------------------------------
for label, kw, key, want in (("as recorded", {}, 60, 441), ("key 72", {}, 72, 882), ("key 72, pitch locked", dict(d1_plock=1), 72, 441),
                             ("key 72, Keys = Run Only", dict(keys="Run Only"), 72, 441), ("pitch +7", dict(d1_pitch=7), 60, 441 * 2 ** (7 / 12)),
                             ("pitch -24", dict(d1_pitch=-24), 60, 110.25), ("half speed", dict(d1_half=1), 60, 220.5), ("reverse", dict(d1_rev=1), 60, 441)):
    p = clean(**kw)
    p.on(key)
    x = p.run(3.0)[0]
    hz = peak_hz(x[SR:3 * SR - B])
    cents = 1200 * np.log2(hz / want)
    check(abs(cents) < 4, "%s: %.2f Hz (%+.2f cent)" % (label, hz, cents))
    p.close()

# ---- loop seams --------------------------------------------------------------------------------------------------------------
for label, kw in (("whole file", {}), ("trimmed 7..31 %", dict(d1_start=7, d1_end=31)), ("shortest", dict(d1_start=50, d1_end=50)),
                  ("reverse, trimmed", dict(d1_rev=1, d1_start=3, d1_end=22)), ("+19 st, trimmed", dict(d1_pitch=19, d1_start=7, d1_end=31))):
    p = clean(ODD, **kw)
    p.on(60)
    x = p.run(9.0)[0][SR:]
    ratio = np.abs(np.diff(x, 2)).max() / (np.abs(x).max() * (2 * np.pi * 437.3 * 2 ** (kw.get("d1_pitch", 0) / 12) / SR) ** 2)
    check(ratio < 2.0, "seam, %s: worst bend %.2f x that of the sine itself" % (label, ratio))
    p.close()

# ---- band limit ------------------------------------------------------------------------------------------------------------
hi = write_wav(TMP / "hi.wav", 0.5 * np.sin(2 * np.pi * 9000 * t))
lo = write_wav(TMP / "lo.wav", 0.5 * np.sin(2 * np.pi * 900 * t))
lv = []
for path in (lo, hi):
    p = clean(path, d1_pitch=24)
    p.on(60)
    lv.append(rms(p.run(3.0)[0][SR:]))
    p.close()
check(lv[1] < lv[0] - 40, "a 9 kHz tone pushed to 36 kHz is gone, not folded: %.1f dB below the passing tone" % (lv[0] - lv[1]))

# ---- the beam ---------------------------------------------------------------------------------------------------------------
def take(**kw):
    p = Plug("Init", entropy=20, **kw)
    p.on(60)
    x = p.run(6.0)
    p.close()
    return x


base = take(beam_amt=0, beam_mode=0)
for m, name in enumerate(spec.BEAMS):
    same = np.array_equal(base, take(beam_amt=0, beam_mode=m, coherency=10, burst=1))
    y = take(beam_amt=80, beam_mode=m)
    check(same and rms(y - base) > -45 and np.isfinite(y).all(), "beam %-9s: 0 is bit-identical %s, 80 changes by %.1f dB" % (name, same, rms(y - base)))

# ---- levels: every source and every station alone --------------------------------------------------------------------------
def solo(**kw):
    p = Plug(d1_solo=1, d1_svoid=0, d1_secho=0, d1_scloud=0, d1_smod=0, keeper=0, entropy=0, **kw)
    p.on(60)
    x = p.run(7.0)[:, SR:]
    p.close()
    return rms(x)


src = [solo(d1_source=k) for k in range(1, 25)]
check(max(src) - min(src) <= 3.0, "24 sources alone, keeper off: %.1f .. %.1f dB (span %.1f)" % (min(src), max(src), max(src) - min(src)))
stn = [solo(d1_mode="Radio", d1_tune=(k + 0.5) * 6.25, d1_static=0, d1_drop=0, d1_lock=100) for k in range(16)]
print("     stations: " + " ".join("%.0f" % v for v in stn))
check(max(stn) - min(stn) <= 3.0 and max(stn) - np.median(src) < 4, "16 stations alone: %.1f .. %.1f dB" % (min(stn), max(stn)))
print("     sources: " + " ".join("%.1f" % v for v in src))

# ---- radio -------------------------------------------------------------------------------------------------------------------
def radio(**kw):
    p = Plug(**{**CLEAN, "d1_mode": "Radio", "d1_lock": 100, "d1_drop": 0, "d1_static": 40, "signal": 60, **kw})
    p.on(60)
    x = p.run(5.0)[0][SR:]
    s = p.text("t_d1")
    p.close()
    return x, s


on, name = radio(d1_tune=15.6)
time.sleep(0.2)
off, _ = radio(d1_tune=18.75)
flat = lambda x: np.exp(np.mean(np.log(np.abs(np.fft.rfft(x))[500:30000] + 1e-12))) / np.mean(np.abs(np.fft.rfft(x))[500:30000])
check(flat(off) > flat(on) * 1.3 and rms(off) < rms(on), "off station is static: flatness %.2f against %.2f, %.1f against %.1f dB" % (flat(off), flat(on), rms(off), rms(on)))
dropped, _ = radio(d1_tune=15.6, d1_drop=100, d1_static=0)
env = lambda x: np.sqrt(np.convolve(x * x, np.ones(441) / 441, "same"))[::441]
steady, _ = radio(d1_tune=15.6, d1_static=0)
check((env(dropped) < 0.1 * np.median(env(steady))).mean() > (env(steady) < 0.1 * np.median(env(steady))).mean() + 0.03,
      "dropouts: %.0f %% of the time near silent" % (100 * (env(dropped) < 0.1 * np.median(env(steady))).mean()))
p = Plug(**{**CLEAN, "d1_mode": "Radio", "d1_hop": 100, "d1_static": 0})
p.on(60)
seen = set()
for _ in range(30):
    p.run(0.5)
    time.sleep(0.05)
    seen.add(p.text("t_d1"))
check(len(seen - {"static"}) >= 4, "Hopper visits stations: %d names" % len(seen - {"static"}))
check(p.get("d1_tune") < 16, "Hopper never writes the Dial knob")
p.close()

# ---- lanes ---------------------------------------------------------------------------------------------------------------------
p = clean(l1_on=1, l1_deck="Deck 1", l1_target="Pitch", l1_depth=100, l1_rate="1/4", l1_len=4, l1_s1=0, l1_s2=100, l1_s3=0, l1_s4=-100,
          l2_on=0, l3_on=0, l4_on=0, l5_on=0, l6_on=0, scale="Chromatic")
p.on(60)
x = p.run(4.0)[0]
got = [peak_hz(x[int(SR * (0.5 * k + 0.15)):int(SR * (0.5 * k + 0.45))]) for k in (2, 3, 5, 6, 7)]
want = [441, 220.5, 882, 441, 220.5]
check(all(abs(1200 * np.log2(a / b)) < 10 for a, b in zip(got, want)), "pitch lane at 120 bpm, 1/4 steps: %s Hz" % [round(g) for g in got])
p.close()

# ---- randomise and locks ---------------------------------------------------------------------------------------------------
p = Plug(d2_rlock=1)
p.run(2.2)
time.sleep(0.1)
before = [[p.get("d%d_%s" % (k, f)) for f in spec.FIELDS] for k in (1, 2)]
p.set(randomise=1)
p.run(0.5)
after = [[p.get("d%d_%s" % (k, f)) for f in spec.FIELDS] for k in (1, 2)]
check(before[0] != after[0] and before[1] == after[1] and p.get("randomise") == 0, "Randomise moves the open deck, not the locked one")
p.close()

# ---- edit windows -----------------------------------------------------------------------------------------------------------
p = Plug()
p.run(2.2)
p.set(deck_sel=2)
p.run(0.3)
check(p.get("e_source") == p.get("d3_source") and p.get("e_level") == p.get("d3_level"), "edit knobs show deck 3")
p.set(e_level=20)
p.run(0.2)
check(abs(p.get("d3_level") - 20) < 0.5 and abs(p.get("d1_level") - 75) < 0.5, "and write deck 3 only")
p.set(d3_level=66)
p.run(0.2)
check(abs(p.get("e_level") - 66) < 0.5, "a deck knob moves its edit knob")
p.set(lane_sel=1)
p.run(0.2)
p.set(f_s5=33)
p.run(0.2)
check(abs(p.get("l2_s5") - 33) < 0.6 and p.text("f_s5") == "+33", "lane faders write lane 2: %s" % p.text("f_s5"))
p.reports.clear()
time.sleep(2.1)
p.d(2, value=6)
p.run(1.0)
check(p.get("e_source") == p.get("d3_source") and ID("e_source") in p.reports, "after a pick the edit knobs follow and are reported")
p.close()

# ---- value texts ------------------------------------------------------------------------------------------------------------
p = Plug()
got = [p.text(k) for k in ("volume", "d1_pitch", "d2_pan", "d1_cutoff", "d1_shift", "d1_tune", "glide", "d1_source", "echo_time", "c_size", "m_rate")]
print("     texts: %s" % got)
check(all(got), "value texts are not empty")
p.close()

# ---- files --------------------------------------------------------------------------------------------------------------------
bad = {}
(TMP / "garbage.wav").write_bytes(os.urandom(4000))
bad["garbage"] = str(TMP / "garbage.wav")
(TMP / "cut.wav").write_bytes(Path(SINE).read_bytes()[:30])
bad["cut off"] = str(TMP / "cut.wav")
(TMP / "empty.wav").write_bytes(b"")
bad["empty"] = str(TMP / "empty.wav")
bad["silent"] = write_wav(TMP / "silent.wav", np.zeros(SR))
h = bytearray(Path(SINE).read_bytes()[:400])
h[22:24] = struct.pack("<H", 4000)
(TMP / "chan.wav").write_bytes(h)
bad["4000 channels"] = str(TMP / "chan.wav")
bad["gone"] = str(TMP / "not-there.wav")
for name, path in bad.items():
    p = Plug()
    p.files(path.replace("\\", "/"))
    p.set(**CLEAN, d1_source=0)
    p.on(60)
    x = p.run(1.0)
    time.sleep(0.15)
    s = p.text("t_d1")
    check(np.abs(x).max() == 0 and (s.startswith("Missing") or s.startswith("Refused")), "%s: silent, says %r" % (name, s))
    p.close()
h = bytearray(Path(SINE).read_bytes())
h[40:44] = struct.pack("<I", 0xFFFFFF00)
(TMP / "liar.wav").write_bytes(h)
for name, path in (("lying length", str(TMP / "liar.wav")), ("8 bit mono 11 kHz", write_wav(TMP / "b8.wav", 0.5 * np.sin(2 * np.pi * 441 * t[:22050] * 4), 11025, 1)),
                   ("30 s stereo 48k", write_wav(TMP / "long.wav", 0.3 * np.sin(2 * np.pi * 441 * np.arange(48000 * 30) / 48000) * np.ones((2, 1)), 48000))):
    p = clean(path.replace("\\", "/"))
    p.on(60)
    x = p.run(2.0)
    check(rms(x) > -40 and np.isfinite(x).all(), "%s plays: %.1f dB, %r" % (name, rms(x), p.text("t_d1")))
    p.close()

# ---- state -------------------------------------------------------------------------------------------------------------------
p = Plug()
p.files(SINE, "", ODD)
p.set(d1_source=0, d3_source=0, d2_pitch=5, l4_s7=44, latch=1)
p.run(0.2)
blob = p.state()
q = Plug()
q.load(blob)
time.sleep(0.6)
x = q.run(2.0)
check(np.abs(x).max() == 0, "a loaded project is silent, even saved with Latch on")
time.sleep(0.1)
check(q.text("t_d1") == "sine" and q.text("t_d3") == "odd" and abs(q.get("d2_pitch") - 5) < 0.5 and abs(q.get("l4_s7") - 44) < 0.6,
      "state round trip: files %r %r, values kept" % (q.text("t_d1"), q.text("t_d3")))
q.on(60)
q.run(0.2)
q.off(60)
check(rms(q.run(2.0)) > -30, "saved Latch works from the first key")
# the file is gone
q = Plug()
q.load(blob.replace(b"sine.wav", b"gone.wav"))
time.sleep(0.6)
q.run(0.3)
time.sleep(0.1)
check(q.text("t_d1").startswith("Missing: gone") and b"gone.wav" in q.state(), "missing file is named and its path kept: %r" % q.text("t_d1"))
# presets keep my files
p = Plug()
p.files(SINE)
p.set(d1_source=0)
p.run(2.3)
p.d(2, value=5)
p.run(0.5)
check(p.get("d1_source") < 0.5, "a preset keeps my file (Presets Keep: My Files)")
p.set(keep="Nothing")
time.sleep(2.1)
p.d(2, value=6)
p.set(keep="Nothing")
p.run(0.3)

# ---- clicks while playing ------------------------------------------------------------------------------------------------------
def jumpiness(x):
    d = np.abs(np.diff(x, 2))
    return d.max()


for label, moves in (("level", [dict(d1_level=20), dict(d1_level=90)]), ("mute", [dict(d1_mute=1), dict(d1_mute=0)]),
                     ("start and end", [dict(d1_start=20), dict(d1_end=60), dict(d1_start=0, d1_end=100)]),
                     ("source", [dict(d1_source="Deep Drone"), dict(d1_source="My File")]), ("pitch", [dict(d1_pitch=7), dict(d1_pitch=-5)]),
                     ("reverse", [dict(d1_rev=1), dict(d1_rev=0)]), ("tape / radio", [dict(d1_mode="Radio", d1_static=0), dict(d1_mode="Tape")]),
                     ("pan", [dict(d1_pan=80), dict(d1_pan=-80)]), ("send", [dict(d1_svoid=100), dict(d1_svoid=0)]), ("volume", [dict(volume=20), dict(volume=90)])):
    p = clean(ODD)
    p.on(60)
    p.run(1.5)
    ref = jumpiness(p.run(1.0)[0])
    worst, was = 0, [ref, ref]
    for m in moves:
        p.set(**m)
        now, after = p.run(0.4), p.run(1.0)                     # the change, then the steady sound it leads to
        for ch in (0, 1):
            steady = jumpiness(after[ch])
            worst = max(worst, jumpiness(now[ch]) / max(ref, was[ch], steady))
            was[ch] = steady
    check(worst < 2.5, "no click: %-13s %.1f x the steady sound around it (steady %.4f)" % (label, worst, ref))
    p.close()

# ---- everything up for ten minutes -------------------------------------------------------------------------------------------
p = Plug("All Channels", entropy=100, space=100, wear=100, v_size=100, v_shim=100, v_damp=0, echo_fb=100, beam_amt=100, sat=100, d1_reso=100,
         d2_reso=100, d1_ftype="Comb", d2_ftype="Peak", d3_shift=50)
p.on(48, 60, 72)
top, first, last, finite = 0, None, None, True
for m in range(10):
    p.set(beam_mode=m % 6, v_freeze=int(m >= 5), c_freeze=int(m >= 7))
    x = p.run(60)
    finite = finite and np.isfinite(x).all()
    top = max(top, np.abs(x).max())
    last = rms(x)
    first = first if first is not None else last
check(finite and top <= 0.9 and last < first + 6, "10 minutes with everything up: peak %.3f, first minute %.1f dB, last %.1f dB" % (top, first, last))
p.set(stop=1)
p.run(90)
check(np.abs(p.run(1.0)).max() == 0, "Stop ends it, freezes included")
p.close()

# ---- speed --------------------------------------------------------------------------------------------------------------------
def cost(**kw):
    p = Plug("Init", **kw)
    p.on(60)
    p.run(1.0)
    best = 1e9
    for _ in range(3):
        t0 = time.perf_counter()
        for _k in range(1):
            p.run(5.0)
        best = min(best, time.perf_counter() - t0)
    p.close()
    return 100 * best / 5.0


full = dict(beam_amt=80, beam_mode="Splice", c_dens=100, c_size=500, sat=50, degrade=20)
for k in range(1, 5):
    full.update({"d%d_%s" % (k, f): v for f, v in (("svoid", 50), ("secho", 50), ("scloud", 50), ("smod", 50), ("shift", 30), ("ftype", 3), ("level", 70), ("pitch", 19))})
c = cost(**full)
check(c < 6.0, "CPU, four decks with shift and 24 dB filter, four sends, ten grains, +19 st: %.2f %% of one core (includes this test's host)" % c)
# memory: built-in loops plus four longest files
loops = 24 * 160000 * 4 * 1.875
user = 20 * 48000 * 4 * 1.875
print("     memory: built-in %.0f MB, each file of 20 s at 48k %.0f MB, cap %.0f MB" % (loops / 1e6, user / 1e6, (loops + 5 * user) / 1e6))
print("FAILS: %d" % len(FAILS))
sys.exit(1 if FAILS else 0)
