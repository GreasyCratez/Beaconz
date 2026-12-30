// bc_fx.h - the small processors of Beaconz: filter, frequency shifter, shimmer room, tape echo, cloud, swirl.
// All buffers are made in prepare(); everything else is real-time safe.
//
// SPDX-License-Identifier: MIT
// Copyright (c) 2026 GreasyCratez
#pragma once

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <vector>

#include "bc_loops.h"

namespace bc {

constexpr float kTau = 6.28318530718f;

inline float clampf(float x, float lo, float hi) { return x < lo ? lo : x > hi ? hi : x; }
// gentle knee: straight up to 0.6, never past 1.2
inline float soft(float x)
{
    const float a = std::fabs(x);
    if (a <= 0.6f) return x;
    const float b = std::min(a - 0.6f, 1.2f);
    return std::copysign(0.6f + b - b * b / 2.4f, x);
}

struct Rng {
    uint32_t s = 0x9E3779B9u;
    float uni() { s ^= s << 13; s ^= s >> 17; s ^= s << 5; return (float)(s >> 8) * (1.0f / 16777216.0f); }
    float bi() { return 2.0f * uni() - 1.0f; }
};

// a delay line of a power of two
struct Line {
    std::vector<float> b;
    uint32_t mask = 0, w = 0;
    void make(int samples)
    {
        uint32_t n = 16;
        while ((int)n < samples + 4) n <<= 1;
        b.assign(n, 0.0f);
        mask = n - 1;
        w = 0;
    }
    void clear() { std::fill(b.begin(), b.end(), 0.0f); }
    void push(float x) { b[w & mask] = x; ++w; }
    float at(int d) const { return b[(w - (uint32_t)d) & mask]; }        // d >= 1
    float frac(float d) const
    {
        const int i = (int)d;
        const float f = d - i, a = at(i);
        return a + (at(i + 1) - a) * f;
    }
};

// state variable filter (Zavalishin)
struct Svf {
    float a1 = 0, a2 = 0, a3 = 0, k = 1, s1 = 0, s2 = 0;
    void set(float hz, float q, float sr)
    {
        const float g = std::tan(3.14159265f * clampf(hz, 15.0f, sr * 0.45f) / sr);
        k = 1.0f / q;
        a1 = 1.0f / (1.0f + g * (g + k));
        a2 = g * a1;
        a3 = g * a2;
    }
    inline void run(float x, float& lp, float& bp, float& hp)
    {
        const float v3 = x - s2, v1 = a1 * s1 + a2 * v3, v2 = s2 + a2 * s1 + a3 * v3;
        s1 = 2 * v1 - s1;
        s2 = 2 * v2 - s2;
        lp = v2;
        bp = v1;
        hp = x - k * v1 - v2;
    }
    float low(float x) { float l, b, h; run(x, l, b, h); return l; }
    float band(float x) { float l, b, h; run(x, l, b, h); return b * k; }
    float high(float x) { float l, b, h; run(x, l, b, h); return h; }
    void clear() { s1 = s2 = 0; }
};

struct OnePole {
    float s = 0;
    float lp(float x, float c) { s += c * (x - s); return s; }
};

// single side band frequency shifter: two all-pass chains 90 degrees apart (O. Niemitalo's published coefficients)
struct Shifter {                       // both channels at once: lanes are left a, left b, right a, right b
    struct Ap { F4 x1 = {}, x2 = {}, y1 = {}, y2 = {}; };
    Ap s[4];
    float zl = 0, zr = 0;
    void run(float l, float r, float& il, float& ql, float& ir, float& qr)
    {
        static const float co[4][2] = { { 0.479400865589f, 0.161758498368f }, { 0.876218493539f, 0.733028932341f },
                                        { 0.976597589508f, 0.945349700329f }, { 0.997499255936f, 0.990599156685f } };
        F4 u = { l, l, r, r };
        for (int k = 0; k < 4; ++k) {
            const F4 c = { co[k][0], co[k][1], co[k][0], co[k][1] };
            Ap& a = s[k];
            const F4 y = c * (u + a.y2) - a.x2;
            a.x2 = a.x1; a.x1 = u; a.y2 = a.y1; a.y1 = y;
            u = y;
        }
        il = zl; ir = zr;
        zl = u[0]; zr = u[2];
        ql = u[1]; qr = u[3];
    }
    void clear() { *this = Shifter(); }
};

// ---- shimmer room: eight delay lines mixed by a Hadamard matrix, an octave-up path fed back ---------------------------
struct Room {
    Line line[8], diff[4], pitch;
    float damp[8] = {}, g[8] = {}, hpS = 0, hpX = 0, shimLp = 0, shimLp2 = 0, win = 0, shimBack = 0;
    int len[8] = {}, dlen[4] = {};
    float sr = 44100, dampC = 0.5f, shim = 0;
    bool freeze = false;

    void prepare(float rate)
    {
        sr = rate;
        static const float ms[8] = { 29.7f, 37.1f, 41.9f, 47.3f, 53.9f, 59.3f, 67.1f, 73.7f }, dms[4] = { 4.3f, 7.9f, 5.1f, 9.7f };
        for (int k = 0; k < 8; ++k) { len[k] = (int)(ms[k] * 1.3f * 0.001f * sr) | 1; line[k].make(len[k] + 4); }
        for (int k = 0; k < 4; ++k) { dlen[k] = (int)(dms[k] * 0.001f * sr) | 1; diff[k].make(dlen[k] + 4); }
        pitch.make((int)(0.13f * sr));
        clear();
    }
    void clear()
    {
        for (auto& l : line) l.clear();
        for (auto& l : diff) l.clear();
        pitch.clear();
        std::memset(damp, 0, sizeof damp);
        hpS = hpX = shimLp = shimLp2 = shimBack = 0;
    }
    void set(float size, float shimmer, float damping, bool hold)
    {
        freeze = hold;
        const float t60 = 0.7f * std::pow(28.0f, size);              // 0.7 .. 20 s
        for (int k = 0; k < 8; ++k) g[k] = hold ? 1.0f : std::min(0.985f, std::pow(10.0f, -3.0f * len[k] / (t60 * sr)));
        dampC = hold ? 1.0f : 1.0f - 0.85f * damping;
        shim = hold ? 0.0f : shimmer;
    }
    void run(float inL, float inR, float& outL, float& outR)
    {
        float x[2] = { inL + shimBack, inR + shimBack };
        for (int k = 0; k < 4; ++k) {                                 // two all-passes a side
            const int c = k >> 1;
            const float d = diff[k].at(dlen[k]), v = x[c] - 0.6f * d;
            diff[k].push(v);
            x[c] = d + 0.6f * v;
        }
        if (freeze) x[0] = x[1] = 0;
        float s[8];
        for (int k = 0; k < 8; ++k) s[k] = line[k].at(len[k]);
        outL = (s[0] + s[2] - s[4] + s[6]) * 0.6f;
        outR = (s[1] - s[3] + s[5] + s[7]) * 0.6f;
        for (int k = 0; k < 8; ++k) { damp[k] += dampC * (s[k] - damp[k]); s[k] = damp[k] * g[k]; }
        for (int h = 1; h < 8; h <<= 1)
            for (int i = 0; i < 8; i += h << 1)
                for (int j = i; j < i + h; ++j) { const float a = s[j], b = s[j + h]; s[j] = a + b; s[j + h] = a - b; }
        for (int k = 0; k < 8; ++k) line[k].push(s[k] * 0.353553391f + x[k & 1] * 0.25f);
        // octave up: two read heads half a window apart, faded by a triangle
        shimLp += 0.5f * ((outL + outR) * 0.5f - shimLp);
        shimLp2 += 0.5f * (shimLp - shimLp2);
        pitch.push(shimLp2);
        const float w = 0.06f * sr;
        win += 1.0f / w;
        if (win >= 1.0f) win -= 1.0f;
        float up = 0;
        for (int h = 0; h < 2; ++h) {
            float ph = win + 0.5f * h;
            if (ph >= 1.0f) ph -= 1.0f;
            up += pitch.frac(2.0f + (1.0f - ph) * w) * (1.0f - std::fabs(2.0f * ph - 1.0f));
        }
        // a high pass keeps the loop free of offset, the knee keeps it bounded
        hpS = 0.995f * (hpS + up - hpX);
        hpX = up;
        shimBack = soft(hpS * shim * 0.55f);
    }
};

// ---- tape echo ------------------------------------------------------------------------------------------------------
struct Echo {
    Line l[2];
    float sr = 44100, now = 0, next = 0, xf = 1, wowPh = 0, tone[2] = {}, hp[2] = {}, fb = 0.4f, wow = 0, want = 0;
    bool ping = true;
    static constexpr float kMax = 2.6f;
    void prepare(float rate) { sr = rate; for (auto& x : l) x.make((int)(kMax * sr) + 64); now = next = want = 0.4f * sr; xf = 1; clear(); }
    void clear() { for (auto& x : l) x.clear(); tone[0] = tone[1] = hp[0] = hp[1] = 0; tick = 0; }
    float lfo = 0, dlfo = 0;               // the wow's sine, worked out every 16th sample and drawn between
    int tick = 0;
    void set(float seconds, float repeat, float wowing, bool pong)
    {
        want = clampf(seconds, 0.02f, 2.5f) * sr;
        fb = repeat * 0.97f;
        wow = wowing;
        ping = pong;
    }
    void run(float inL, float inR, float& outL, float& outR)
    {
        if (xf >= 1.0f && std::fabs(want - now) > 1.0f) { next = want; xf = 0; }
        wowPh += 0.9f / sr;
        if (wowPh >= 1) wowPh -= 1;
        if ((tick++ & 15) == 0) {
            if (tick == 1) lfo = std::sin(kTau * wowPh);
            dlfo = (std::sin(kTau * (wowPh + 16.0f * 0.9f / sr)) - lfo) / 16.0f;
        }
        lfo += dlfo;
        const float m = wow * 0.003f * sr * (1.0f + lfo);
        float o[2];
        for (int c = 0; c < 2; ++c) {
            float v = l[c].frac(now + m + 1);
            if (xf < 1.0f) v += (l[c].frac(next + m + 1) - v) * xf;
            tone[c] += 0.45f * (v - tone[c]);
            hp[c] += 0.012f * (tone[c] - hp[c]);
            o[c] = tone[c] - hp[c];
        }
        if (xf < 1.0f) { xf += 1.0f / (0.05f * sr); if (xf >= 1.0f) { xf = 1; now = next; } }
        outL = o[0];
        outR = o[1];
        if (ping) { l[0].push(soft((inL + inR) * 0.5f + o[1] * fb)); l[1].push(soft(o[0] * fb)); }
        else { l[0].push(soft(inL + o[0] * fb)); l[1].push(soft(inR + o[1] * fb)); }
    }
};

// ---- cloud: at most ten grains over the last three seconds ------------------------------------------------------------
struct Cloud {
    static constexpr int kGrains = 10;
    struct G { float pos, step, age, len, gl, gr; bool on; };
    Line b[2];
    G g[kGrains] = {};
    float sr = 44100, wait = 0, dens = 0.5f, size = 0.18f, spread = 0.6f;
    bool freeze = false;
    Rng rng;
    void prepare(float rate) { sr = rate; rng.s = 0x1234567u; for (auto& x : b) x.make((int)(3.0f * sr)); clear(); }
    void clear() { for (auto& x : b) x.clear(); std::memset(g, 0, sizeof g); wait = 0; }
    void run(float inL, float inR, float& outL, float& outR)
    {
        if (!freeze) { b[0].push(inL); b[1].push(inR); }
        if ((wait -= 1.0f) <= 0) {
            const float len = size * sr, rate = 3.0f + 37.0f * dens * dens;         // grains a second
            wait = sr / rate * (0.6f + 0.8f * rng.uni());
            for (G& x : g)
                if (!x.on) {
                    x.on = true;
                    x.len = len;
                    x.age = 0;
                    x.step = rng.uni() < 0.18f ? 0.5f : 1.0f;                        // never faster than recorded
                    x.pos = 8.0f + len + rng.uni() * spread * (2.4f * sr - len);    // samples behind the writer
                    const float p = 0.5f + 0.5f * rng.bi() * spread;
                    const float level = 1.0f / std::sqrt(std::max(1.0f, std::min(10.0f, rate * size)));
                    x.gl = level * std::sqrt(1.0f - p) * 1.6f;
                    x.gr = level * std::sqrt(p) * 1.6f;
                    break;
                }
        }
        outL = outR = 0;
        for (G& x : g) {
            if (!x.on) continue;
            const float t = x.age / x.len, w = 16.0f * t * t * (1 - t) * (1 - t);
            outL += b[0].frac(x.pos) * w * x.gl;
            outR += b[1].frac(x.pos) * w * x.gr;
            x.pos += (freeze ? 0.0f : 1.0f) - x.step;
            if (x.pos < 2.0f) x.pos = 2.0f;
            if ((x.age += 1.0f) >= x.len) x.on = false;
        }
    }
};

// ---- swirl: two-voice chorus or six-stage phaser --------------------------------------------------------------------
struct Swirl {
    Line l[2];
    float sr = 44100, ph = 0, inc = 0, depth = 0.5f, ap[2][6] = {}, coef[2] = {}, fbk[2] = {};
    int mode = 0, tick = 0;
    void prepare(float rate) { sr = rate; for (auto& x : l) x.make((int)(0.05f * sr)); clear(); }
    void clear() { for (auto& x : l) x.clear(); std::memset(ap, 0, sizeof ap); fbk[0] = fbk[1] = 0; tick = 0; }
    float lfo[2] = {}, dlfo[2] = {};       // the chorus' sines, worked out every 16th sample and drawn between
    void run(float inL, float inR, float& outL, float& outR)
    {
        ph += inc;
        if (ph >= 1) ph -= 1;
        const float in[2] = { inL, inR };
        float out[2];
        if ((tick++ & 15) == 0)
            for (int c = 0; c < 2; ++c) {
                const float s = std::sin(kTau * (ph + 0.25f * c));
                if (tick == 1) lfo[c] = s;
                dlfo[c] = (std::sin(kTau * (ph + 16.0f * inc + 0.25f * c)) - lfo[c]) / 16.0f;
                const float hz = 700.0f * std::pow(2.0f, 2.2f * depth * s);
                const float t = std::tan(3.14159265f * std::min(hz, sr * 0.4f) / sr);
                coef[c] = (t - 1) / (t + 1);
            }
        for (int c = 0; c < 2; ++c) {
            lfo[c] += dlfo[c];
            if (mode == 0) {
                const float s = lfo[c];                     // the second voice is half a turn away: -s
                l[c].push(in[c]);
                out[c] = 0.7f * (l[c].frac((0.012f + 0.005f * depth * s) * sr) + l[c].frac((0.018f - 0.006f * depth * s) * sr));
            } else {
                float x = in[c] + fbk[c] * 0.5f;
                for (int k = 0; k < 6; ++k) {
                    const float y = coef[c] * x + ap[c][k];
                    ap[c][k] = x - coef[c] * y;
                    x = y;
                }
                fbk[c] = soft(x);
                out[c] = 0.6f * (x + in[c]);
            }
        }
        outL = out[0];
        outR = out[1];
    }
};

}  // namespace bc
