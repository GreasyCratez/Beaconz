"""Renders a few programs to build/demos/ and a spectrogram sheet, and prints level, peak and band balance.
    python tests/demos.py"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

src = Path(__file__).with_name("test.py").read_text().split("# ---- silence and run")[0]
exec(compile(src, str(Path(__file__).with_name("test.py")), "exec"))
out = root / "build/demos"
out.mkdir(parents=True, exist_ok=True)
names = ["Init", "Lighthouse Watch", "Night Crossing", "Shipping Forecast", "Engine Room Below", "Fog Choir", "Splice Machine", "Lamp Melody"]
sheet = Image.new("L", (1000, 260 * len(names)))
for n, name in enumerate(names):
    p = Plug(name)
    p.on(60)
    x = p.run(8.0)
    p.off(60)
    x = np.concatenate([x, p.run(4.0)], axis=1)
    p.close()
    write_wav(out / (name.replace(" ", "_") + ".wav"), x)
    m = x.mean(axis=0)
    a = np.abs(np.fft.rfft(m[SR:8 * SR])) ** 2
    f = np.fft.rfftfreq(7 * SR, 1 / SR)
    band = lambda lo, hi: 10 * np.log10(a[(f >= lo) & (f < hi)].sum() / a.sum() + 1e-12)
    corr = np.corrcoef(x[0, SR:8 * SR], x[1, SR:8 * SR])[0, 1]
    print("%-18s rms %.1f peak %.2f  <120 Hz %.0f, 120-1k %.0f, 1-5k %.0f, >5k %.0f dB  L/R %.2f" % (
        name, rms(x[:, SR:8 * SR]), np.abs(x).max(), band(0, 120), band(120, 1000), band(1000, 5000), band(5000, 23000), corr))
    size, hop = 2048, len(m) // 1000
    cols = []
    for k in range(1000):
        s = m[k * hop:k * hop + size]
        s = np.pad(s, (0, size - len(s))) * np.hanning(size)
        cols.append(np.abs(np.fft.rfft(s))[1:])
    g = 20 * np.log10(np.array(cols).T / 500 + 1e-6)
    rows = (1023 * (np.geomspace(40, 20000, 256) / (SR / 2))).astype(int).clip(0, 1023)
    im = Image.fromarray((np.clip((g[rows][::-1] + 90) / 90, 0, 1) * 255).astype(np.uint8))
    ImageDraw.Draw(im).text((4, 2), name, fill=255)
    sheet.paste(im, (0, n * 260))
sheet.save(out / "spectrograms.png")
