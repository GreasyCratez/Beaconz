// bc_loops.h - a loop in memory (16-bit stereo, with half-rate copies) and the band-limited reader for it.
// make() allocates and runs on the worker thread or in the constructor; read() is real-time safe.
//
// SPDX-License-Identifier: MIT
// Copyright (c) 2026 GreasyCratez
#pragma once

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <string>
#include <vector>

namespace bc {

constexpr double kPi = 3.14159265358979323846;
constexpr int kLevels = 4, kPad = 40;       // full, 1/2, 1/4, 1/8 rate
constexpr int kTaps = 16, kPhases = 128, kSets = 3;

struct Loop {
    std::vector<int16_t> d[kLevels];       // interleaved stereo, kPad frames of wrap-around either side
    int frames = 0, len[kLevels] = {};
    float rate = 32000, gain = 1;          // gain evens the player's own files
    std::string name, path;
    size_t bytes() const { size_t n = 0; for (auto& x : d) n += x.size() * 2; return n; }
};

// three windowed-sinc kernels: read ratios up to 1, 1.25 and 1.5 (above that the half-rate copies take over)
struct Kernels {
    float t[kSets][kPhases + 1][kTaps];
    Kernels()
    {
        const double cut[kSets] = { 0.44, 0.35, 0.29 };
        for (int s = 0; s < kSets; ++s)
            for (int p = 0; p <= kPhases; ++p) {
                double sum = 0;
                for (int i = 0; i < kTaps; ++i) {
                    const double x = (i - (kTaps / 2 - 1)) - (double)p / kPhases, u = x / (kTaps / 2);
                    const double v = (std::fabs(x) < 1e-9 ? 2 * cut[s] : std::sin(2 * kPi * cut[s] * x) / (kPi * x))
                                     * (std::fabs(u) >= 1 ? 0 : 0.42 + 0.5 * std::cos(kPi * u) + 0.08 * std::cos(2 * kPi * u));
                    t[s][p][i] = (float)v;
                    sum += v;
                }
                for (int i = 0; i < kTaps; ++i) t[s][p][i] = (float)(t[s][p][i] / sum);
            }
    }
};
inline const Kernels& kernels() { static const Kernels k; return k; }

struct ReadPlan {
    int level = 0, set = 0;
    double scale = 1;
    void make(double ratio)
    {
        double r = std::fabs(ratio);
        level = 0;
        while (r > 1.5 && level < kLevels - 1) { r *= 0.5; ++level; }
        set = r <= 1.02 ? 0 : r <= 1.26 ? 1 : 2;
        scale = 1.0 / (double)(1 << level);
    }
};

// four at a time (NEON on the MPC): the reader is the biggest cost, sixteen taps a sample for every head
typedef float F4 __attribute__((vector_size(16)));
typedef int32_t I4 __attribute__((vector_size(16)));
typedef uint32_t U4 __attribute__((vector_size(16)));

// stereo sample at position pos (in full-rate frames, 0 .. frames)
inline void readLoop(const Loop& s, const ReadPlan& plan, double pos, float& l, float& r)
{
    const double p = pos * plan.scale;
    int i = (int)p;
    if (p < i) --i;
    const float frac = (float)(p - i) * kPhases;
    const int n = s.len[plan.level];
    if (i < -16) i = -16;
    if (i > n + 16) i = n + 16;
    const int ph = std::min(kPhases - 1, (int)frac);
    const float m = frac - ph;
    const float* a = kernels().t[plan.set][ph];
    const float* b = kernels().t[plan.set][ph + 1];
    const int16_t* x = s.d[plan.level].data() + 2 * (i - (kTaps / 2 - 1) + kPad);
    F4 sl = { 0, 0, 0, 0 }, sr = { 0, 0, 0, 0 };
    for (int k = 0; k < kTaps; k += 4) {
        F4 ca, cb;
        U4 w;                                   // four frames: left in the low half of each word, right in the high
        std::memcpy(&ca, a + k, sizeof ca);
        std::memcpy(&cb, b + k, sizeof cb);
        std::memcpy(&w, x + 2 * k, sizeof w);
        const F4 c = ca + (cb - ca) * m;
        sl += c * __builtin_convertvector((I4)(w << 16) >> 16, F4);
        sr += c * __builtin_convertvector((I4)w >> 16, F4);
    }
    l = (sl[0] + sl[1] + sl[2] + sl[3]) * (1.0f / 32768.0f);
    r = (sr[0] + sr[1] + sr[2] + sr[3]) * (1.0f / 32768.0f);
}

// interleaved stereo 16-bit in, a finished Loop out
inline Loop* makeLoop(const int16_t* pcm, int frames, float rate, float gain)
{
    Loop* s = new Loop();
    s->frames = frames;
    s->rate = rate;
    s->gain = gain;
    float h[31];
    double sum = 0;
    for (int i = 0; i < 31; ++i) {
        const double x = i - 15, u = x / 16.0;
        const double v = (std::fabs(x) < 1e-9 ? 0.46 : std::sin(2 * kPi * 0.23 * x) / (kPi * x)) * (0.42 + 0.5 * std::cos(kPi * u) + 0.08 * std::cos(2 * kPi * u));
        h[i] = (float)v;
        sum += v;
    }
    for (float& v : h) v = (float)(v / sum);
    const int16_t* from = pcm;
    int n = frames;
    for (int L = 0; L < kLevels; ++L) {
        const int m = L == 0 ? n : (n + 1) / 2;
        std::vector<int16_t>& out = s->d[L];
        out.assign((size_t)(2 * (m + 2 * kPad)), 0);
        for (int i = 0; i < m; ++i)
            for (int c = 0; c < 2; ++c) {
                int v;
                if (L == 0) v = from[2 * i + c];
                else {
                    float a = 0;
                    for (int k = 0; k < 31; ++k) a += h[k] * from[2 * ((2 * i + k - 15 + n) % n) + c];
                    v = (int)std::lrintf(std::max(-32768.0f, std::min(32767.0f, a)));
                }
                out[(size_t)(2 * (i + kPad) + c)] = (int16_t)v;
            }
        for (int i = 0; i < kPad; ++i)
            for (int c = 0; c < 2; ++c) {
                out[(size_t)(2 * i + c)] = out[(size_t)(2 * (kPad + ((i - kPad) % m + m) % m) + c)];
                out[(size_t)(2 * (kPad + m + i) + c)] = out[(size_t)(2 * (kPad + i % m) + c)];
            }
        s->len[L] = m;
        from = out.data() + 2 * kPad;
        n = m;
    }
    return s;
}

}  // namespace bc
