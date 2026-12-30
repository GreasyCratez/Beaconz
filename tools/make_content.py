"""Renders the 24 built-in loops into Content/loops.wav (32 kHz stereo 16-bit, 5 s each, end to end) from arithmetic only.
Every part has a whole number of cycles in the loop (tones) or is filtered in the frequency domain (noise), so each
loop joins itself without a seam.   python tools/make_content.py"""
import wave
from pathlib import Path

import numpy as np

SR, SEC = 32000, 5
N = SR * SEC
T = np.arange(N) / SR
root = Path(__file__).resolve().parents[1]
rng = np.random.default_rng(11)


def hz(n):
    return 440.0 * 2 ** ((n - 69) / 12)


def q(f):
    """the nearest frequency with a whole number of cycles in the loop"""
    return max(1, round(f * SEC)) / SEC


def sine(f, ph=0.0):
    return np.sin(2 * np.pi * (q(f) * T + ph))


def lfo(cycles, ph=0.0, lo=0.0, hi=1.0):
    return lo + (hi - lo) * (0.5 + 0.5 * np.sin(2 * np.pi * (cycles * T / SEC + ph)))


def noise(lo, hi, tilt=0.0):
    """circular band-passed noise, unit RMS"""
    f = np.fft.rfftfreq(N, 1 / SR)
    X = (rng.normal(size=len(f)) + 1j * rng.normal(size=len(f)))
    g = 1 / (1 + (lo / np.maximum(f, 0.1)) ** 4) / (1 + (f / hi) ** 4) * (np.maximum(f, 20) / 1000) ** tilt
    x = np.fft.irfft(X * g, N)
    return x / np.sqrt(np.mean(x * x))


def tone(f, parts, ph=0.0, vib=0.0, vrate=25):
    """additive tone; vib in cycles of phase sway (periodic)"""
    out = np.zeros(N)
    base = q(f)
    sway = vib * np.sin(2 * np.pi * (vrate * T / SEC + ph))
    for k, a in enumerate(parts, 1):
        if a and base * k < 11000:
            out += a * np.sin(2 * np.pi * (base * k * T + ph * k * 1.7) + k * sway)
    return out


def saws(f, n=20, roll=1.0, ph=0.0, vib=0.0):
    return tone(f, [1 / k ** roll for k in range(1, n + 1)], ph, vib)


def stereo(fn):
    return np.stack([fn(0), fn(1)])


def chord(notes, parts, det=0.2, vib=0.6):
    def side(s):
        out = np.zeros(N)
        for j, n in enumerate(notes):
            f = hz(n)
            out += tone(f, parts, rng.random(), vib, 20 + j) + tone(f + det * (1 if s else -1) * (1 + j % 2), parts, rng.random(), vib, 23 + j)
        return out * lfo(1, s * 0.25, 0.75, 1.0)
    return stereo(side)


def strike(at, f, ratios, decay, amp, buf, pan):
    n = int(min(SEC, decay * 6) * SR)
    t = np.arange(n) / SR
    x = sum(a * np.sin(2 * np.pi * f * r * t) * np.exp(-t / (decay / (1 + 0.4 * i))) for i, (r, a) in enumerate(ratios) if f * r < 13000)
    x *= np.minimum(1, t / 0.003)
    x[-200:] *= np.linspace(1, 0, 200)
    idx = (int(at * SR) + np.arange(n)) % N
    for s, g in enumerate((np.cos(pan * np.pi / 2), np.sin(pan * np.pi / 2))):
        np.add.at(buf[s], idx, x * amp * g)


def bells(notes, times, ratios, decay, bed=0.0):
    b = np.zeros((2, N))
    for k, (at, n) in enumerate(zip(times, notes)):
        strike(at, hz(n), ratios, decay, 0.6 + 0.4 * rng.random(), b, 0.15 + 0.7 * ((k * 0.37) % 1))
    if bed:
        b += bed * np.stack([noise(200, 1500), noise(200, 1500)])
    return b


def rain(lo, hi, drops, ring, f0, f1):
    b = 0.35 * np.stack([noise(lo, hi, -0.2) * lfo(2, 0.1, 0.7, 1), noise(lo, hi, -0.2) * lfo(3, 0.6, 0.7, 1)])
    for _ in range(drops):
        strike(rng.random() * SEC, f0 * (f1 / f0) ** rng.random(), [(1, 1), (2.3, 0.4)], ring * (0.5 + rng.random()), 0.4 * rng.random() ** 2 + 0.03, b, rng.random())
    return b


VOWELS = [(700, 1100, 2500), (400, 1700, 2500), (300, 2200, 2900), (450, 800, 2500), (325, 700, 2500)]


def formant(f, v):
    return sum(g * np.exp(-((f - c) / w) ** 2) for c, w, g in zip(VOWELS[v], (110, 140, 220), (1.0, 0.5, 0.25))) + 0.02 * np.exp(-f / 900)


def voice(f0, v, ph):
    out = np.zeros(N)
    base = q(f0)
    sway = 0.012 * np.sin(2 * np.pi * (27 * T / SEC + ph))
    for k in range(1, int(4000 / base) + 1):
        a = formant(base * k, v) / k ** 0.3
        if a > 0.01:
            out += a * np.sin(2 * np.pi * (base * k * T + ph * k * k * 0.31) + k * sway * 6.28 * 0.3)
    return out


def choir(notes, v):
    return stereo(lambda s: sum(voice(hz(n) + (0.4 if s else -0.4), v, rng.random()) + voice(hz(n), v, rng.random()) for n in notes) * lfo(2, s * 0.3, 0.7, 1))


def babble(count, lo, hi):
    b = np.zeros((2, N))
    for i in range(count):
        at, pan = rng.random() * SEC, rng.random()
        f0 = lo * (hi / lo) ** rng.random()
        for syl in range(rng.integers(2, 6)):
            n = int(SR * (0.07 + 0.12 * rng.random()))
            t = np.arange(n) / SR
            v = int(rng.integers(0, 5))
            fr = f0 * (1 + 0.15 * (rng.random() - 0.5) - 0.1 * t / t[-1])
            ph = 2 * np.pi * np.cumsum(fr) / SR
            x = sum(formant(fr[0] * k, v) * np.sin(k * ph) for k in range(1, int(3500 / fr[0])))
            x = x * np.hanning(n) * (0.4 + 0.6 * rng.random())
            idx = (int(at * SR) + np.arange(n)) % N
            b[0][idx] += x * (1 - pan)
            b[1][idx] += x * pan
            at += n / SR * (0.85 + 0.3 * rng.random())
    return b + 0.02 * np.stack([noise(200, 2000), noise(200, 2000)])


def pulses(rate_hz, width, f, jit=0.0):
    b = np.zeros((2, N))
    step = 1 / rate_hz
    for k in range(int(SEC * rate_hz)):
        strike(k * step + jit * rng.random(), f * (1 + 0.5 * (k % 3 == 0)), [(1, 1), (2.76, 0.6), (5.4, 0.3)], width, 0.5 + 0.5 * (k % 4 == 0), b, 0.3 + 0.4 * (k % 2))
    return b


BELL = [(0.5, 0.3), (1, 1), (1.19, 0.4), (1.5, 0.3), (2.0, 0.35), (2.74, 0.2), (3.76, 0.1)]
CHIME = [(1, 1), (2.76, 0.35), (5.4, 0.12)]
TIN = [(1, 1), (3.0, 0.2), (6.3, 0.08)]
HARP = [(1, 1), (2, 0.5), (3, 0.3), (4, 0.15), (5, 0.08)]


def build():
    soft, organ = [1, 0.45, 0.2, 0.1, 0.05, 0.03], [1, 0.7, 0.35, 0.3, 0, 0.18, 0, 0.12]
    yield "Harbour Chord", chord([48, 55, 60, 64, 71], [1 / k ** 1.6 for k in range(1, 12)])
    yield "Low Tide Chord", chord([36, 43, 51, 55, 62], soft + [0.02, 0.015])
    yield "Glass Chord", chord([60, 67, 72, 74, 79], [1, 0.05, 0.3, 0.02, 0.1], 0.4, 0.3)
    yield "Organ Swell", chord([48, 52, 55, 60], organ, 0.3, 0.2) * lfo(1, 0.75, 0.3, 1.0)
    yield "Engine Room", stereo(lambda s: saws(32.8 + 0.2 * s, 40, 1.1) * lfo(19, 0, 0.6, 1) + 0.6 * noise(40, 260) * lfo(8 + s, 0.2, 0.3, 1) + 0.04 * noise(900, 2500))
    yield "Deep Drone", stereo(lambda s: saws(hz(36), 14, 1.5, 0.1 * s) + saws(hz(36) + 0.2 + 0.2 * s, 14, 1.5, 0.4) + saws(hz(43), 10, 1.8, 0.7) * lfo(1, s * 0.5) + 0.5 * np.sin(2 * np.pi * q(hz(24)) * T))
    yield "Wire Drone", stereo(lambda s: tone(hz(48), [1 / k ** 0.7 * (0.55 + 0.45 * np.cos(k * 1.3)) for k in range(1, 30)], 0.2 * s) * lfo(2, s * 0.3, 0.6, 1) + tone(hz(60) + 0.6 - 1.2 * s, [1 / k for k in range(1, 16)], 0.5))
    yield "Bowed Rail", stereo(lambda s: sum(sine(f + 0.2 * s, rng.random()) * a * lfo(c, rng.random(), 0.2, 1) for f, a, c in ((131, 1, 1), (361, 0.6, 2), (706, 0.45, 3), (1167, 0.3, 1), (1744, 0.15, 4))) + 0.08 * noise(600, 3000) * lfo(3, 0.1))
    yield "Slow Rain", rain(400, 6000, 260, 0.02, 900, 5000)
    yield "Tin Roof Rain", rain(900, 9000, 420, 0.035, 500, 3200)
    yield "Wind Gap", stereo(lambda s: noise(180, 420) * lfo(1, s * 0.2, 0.2, 1) + 0.7 * noise(520, 700) * lfo(2, 0.4 + s * 0.3, 0.0, 1) ** 2 + 0.3 * noise(1100, 1300) * lfo(3, s * 0.5) ** 3)
    yield "Shingle Wash", stereo(lambda s: noise(500, 7000, -0.3) * lfo(1, s * 0.06, 0.05, 1) ** 3 + 0.5 * noise(60, 500) * lfo(1, 0.15 + s * 0.06, 0.3, 1))
    yield "Engine Hum", stereo(lambda s: tone(50, [0.6, 1, 0.35, 0.5, 0.1, 0.25, 0, 0.12], 0.13 * s) + 0.3 * sine(100.4 + 0.4 * s) + 0.08 * noise(100, 800))
    yield "Generator", stereo(lambda s: saws(hz(33), 30, 1.0, 0.2 * s) * (0.55 + 0.45 * np.sign(sine(12, 0.1 * s)) * 0.5) + 0.25 * noise(1500, 4000) * lfo(60, 0.3 * s) ** 4)
    yield "Clock Works", pulses(4, 0.02, 1400) + 0.6 * pulses(1.6, 0.09, 523.2) + 0.015 * np.stack([noise(100, 1000), noise(100, 1000)])
    yield "Relay Room", pulses(6, 0.006, 2600, 0.04) + pulses(2.4, 0.012, 800, 0.1) + 0.12 * np.stack([tone(100, [1, 0.3, 0.5]), tone(100, [1, 0.3, 0.5], 0.2)])
    yield "Far Choir", choir([60, 64, 67, 72], 0)
    yield "Low Choir", choir([36, 43, 48, 52], 3)
    yield "Babble Hall", babble(46, 95, 230)
    yield "Night Murmur", babble(20, 75, 140)
    yield "Buoy Bells", bells([60, 67, 55, 64, 62], [0.1, 1.2, 2.3, 3.1, 4.2], BELL, 1.4, 0.004)
    yield "Lamp Chimes", bells([84, 79, 88, 86, 91, 84, 81, 88], [0, 0.6, 1.1, 1.9, 2.5, 3.0, 3.7, 4.4], CHIME, 0.8)
    yield "Music Tin", bells([72, 76, 79, 83, 79, 74, 76, 72, 67, 71, 74, 79, 76, 72, 74, 71], [k * 0.3125 for k in range(16)], TIN, 0.45)
    yield "Deck Harp", bells([48, 55, 60, 64, 67, 72, 76, 67, 45, 52, 57, 60, 64, 69, 72, 64], [k * 0.3125 for k in range(16)], HARP, 0.7)


# dB to even them out as measured through the plugin
TRIM = [0.3, -0.2, 0.3, -0.6, -0.7, -1.7, 0.0, -0.5, 1.0, 1.8, 0.0, -0.6, -0.9, -1.3, 2.3, -0.6, 0.9, 0.6, 0.9, 0.1, -0.2, 1.2, 0.7, 0.5]


def level(x, trim):
    x = x - x.mean(axis=1, keepdims=True)
    x = x / np.sqrt(np.mean(x * x))
    x = x * 10 ** ((-18 + trim) / 20)
    return np.tanh(x / 0.85) * 0.85


def main():
    (root / "Content").mkdir(exist_ok=True)
    out = []
    for name, x in build():
        y = level(x, TRIM[len(out)])
        out.append(y)
        print("%-16s rms %.1f dB  peak %.2f  join %.4f" % (name, 10 * np.log10(np.mean(y * y)), np.abs(y).max(), np.abs(y[:, 0] - y[:, -1]).max()), flush=True)
    assert len(out) == 24
    pcm = (np.concatenate(out, axis=1).T * 32767).astype("<i2")
    with wave.open(str(root / "Content/loops.wav"), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    (root / "Content/CREDITS.txt").write_text("loops.wav: 24 loops calculated by tools/make_content.py. No recordings, nothing of anyone else's.\n")


if __name__ == "__main__":
    main()
