// bc_engine.h - Beaconz' sound.
//
// Signal flow: four decks (a tape loop, or a radio that tunes among sixteen made-up stations) -> frequency shift ->
// tape formula and age -> filter -> level and pan -> four sends (shimmer room, tape echo, cloud, swirl) -> tape drive
// -> degrade -> width -> slow level keeper -> volume -> limiter.
// The beam (six behaviours, one amount), six lanes of sixteen steps and the four macros only move what the decks read;
// nothing they do is written back into the parameters. Real-time safe: nothing here allocates after prepare().
//
// SPDX-License-Identifier: MIT
// Copyright (c) 2026 GreasyCratez
#pragma once

#include "bc_fx.h"
#include "bc_loops.h"
#include "bc_params.h"

#include <atomic>

namespace bc {

constexpr int kDecks = 4, kLanes = 6, kStations = 16, kChunk = 32, kBuiltIn = 24;

struct Lane { bool on; int deck, target, rate, len; float depth, step[16]; };
struct Ctl {
    float volume, glide, entropy, space, wear, signal, beamAmt, coherency;
    int keys, beamMode, burst, scale, root;
    float vSize, vShim, vDamp, vLevel, eSec, eFb, eWow, eLevel, cDens, cSize, cSpread, cLevel, mRate, mDepth, mLevel, sat, degrade, width;
    int eTime, mMode;
    bool vFreeze, ePing, cFreeze, keeper;
    float d[kDecks][kDeckFields];          // plain values of each deck's parameters
    Lane lane[kLanes];
};

static const double kBurstBeats[6] = { 0.125, 0.25, 0.5, 1, 2, 4 };
static const double kLaneBeats[6] = { 0.25, 0.5, 1, 2, 4, 8 };
static const double kEchoBeats[8] = { 0, 0.25, 0.5, 0.75, 1, 1.5, 2, 4 };
static const int kScaleMask[8] = { 0xAB5, 0x5AD, 0x4A9, 0x6AD, 0x5AB, 0xAD5, 0x555, 0xFFF };
// which loop each radio station plays; -1 a crowd of calculated voices, -2 a coded tone
static const int kStationLoop[kStations] = { 0, 2, 3, 7, 16, 18, 20, 21, 22, 23, -1, -2, -1, -2, -1, 6 };
// evens the stations (measured by tests/test.py, each alone and clean)
static const float kStationTrim[kStations] = { 1.1f, 0.89f, 1.24f, 1.37f, 0.79f, 0.89f, 1.24f, 0.79f, 0.79f, 0.97f, 1.09f, 0.97f, 1.09f, 0.97f, 1.09f, 1.09f };

// one read head over a region of a loop; the seam is cross-faded
struct Head {
    const Loop* s = nullptr;
    double a = 0, period = 1, x = 0, pos = 0;          // region start, loop length, cross-fade length, offset in [0, period)
    void place(const Loop* loop, float start, float end, double fadeFrames)
    {
        s = loop;
        double lo = start * loop->frames, hi = end * loop->frames;
        if (hi < lo) std::swap(lo, hi);
        const double len = std::min((double)loop->frames, std::max(0.1 * loop->rate, hi - lo));
        lo = std::min(lo, loop->frames - len);
        // the whole loop needs no fade when it is one of ours (they join themselves)
        x = std::min(fadeFrames, len * 0.25);
        a = lo;
        period = len - x;
    }
    void wrap() { if (pos >= period || pos < 0) { pos = std::fmod(pos, period); if (pos < 0) pos += period; } }
    inline void read(const ReadPlan& plan, float& l, float& r) const
    {
        readLoop(*s, plan, a + pos, l, r);
        if (pos < x) {
            const float f = (float)(pos / x);
            float l2, r2;
            readLoop(*s, plan, a + pos + period, l2, r2);
            // the two ends of a loop are unrelated sound: equal power
            const float in = std::sin(1.5707963f * f), out = std::cos(1.5707963f * f);
            l = l * in + l2 * out;
            r = r * in + r2 * out;
        }
    }
};

struct Deck {
    Head now, old;
    float fade = 1;                       // 0..1 from old to now
    float vol = 0, pos = 0, sendAim[4] = {};   // level, pan and sends on their way to where the knobs and lanes want them
    float ratio = 1, gl = 0, gr = 0, send[4] = {}, cut = 18000, shiftPh = 0, drift = 0, driftV = 0, wowPh = 0, flutPh = 0;
    // radio
    float dialWander = 0, hopOff = 0, hopIn = 3, strength = 0, fadeLfo = 0, dropGain = 1, dropIn = 1, whistlePh = 0;
    bool dropped = false;
    int station = -1;
    float babbleLeft = 0, babblePh = 0, f0 = 120, codeLeft = 0, codeOn = 0, codePh = 0;
    // beam
    int mode = -1;                        // tape or radio, as it sounds now
    float dip = 1;
    float beamGate = 1, beamSpeed = 1, beamWob = 0, beamHold[2] = {}, beamCount = 0, dust = 0;
    double beamNext = -1;
    Svf f1[2], f2[2], f3[2], narrowHp[2], narrowLp[2], noiseBp, vow[3], tone[2];
    OnePole shelf[2], noiseLp;
    Shifter shifter;
    std::vector<float> comb[2];
    int combAt = 0;
    float shiftC = 1, shiftS = 0;
    void clearSound()
    {
        for (int c = 0; c < 2; ++c) {
            f1[c].clear(); f2[c].clear(); f3[c].clear(); narrowHp[c].clear(); narrowLp[c].clear(); tone[c].clear();
            shelf[c].s = 0; std::fill(comb[c].begin(), comb[c].end(), 0.0f); beamHold[c] = 0;
        }
        shifter.clear(); noiseBp.clear(); noiseLp.s = 0;
        for (auto& v : vow) v.clear();
    }
};

struct Engine {
    Ctl c = {};
    const Loop* loop[kDecks] = {};          // what each tape deck plays now (nullptr: nothing)
    const Loop* built[kBuiltIn] = {};
    std::atomic<int> stationNow[kDecks] = { {-1}, {-1}, {-1}, {-1} };

    Deck deck[kDecks];
    Room room;
    Echo echo;
    Cloud cloud;
    Swirl swirl;
    float sr = 44100;
    Rng noise, drift, beamRng, radioRng;
    int held[16] = {}, nHeld = 0, sustained = 0;
    bool down[128] = {}, pedalDown = false, latch = false, running = false, asleep = true;
    float run = 0, keyShift = 0, keyTarget = 0, keep = 1, keepEnv = 0, lim = 1, quiet = 0, holdL = 0, holdR = 0, holdCount = 0, adaaX[2] = {};
    double beat = 0, bpm = 120;
    int sweep = 0;                           // which station the beam points at, 1..4; 0 dark

    void prepare(double rate)
    {
        sr = (float)rate;
        kernels();
        room.prepare(sr);
        echo.prepare(sr);
        cloud.prepare(sr);
        swirl.prepare(sr);
        for (auto& d : deck) for (auto& v : d.comb) v.assign((size_t)(sr / 30.0f) + 8, 0.0f);
        reset();
    }
    void reset()
    {
        room.clear(); echo.clear(); cloud.clear(); swirl.clear();
        for (auto& d : deck) { d.clearSound(); d.now.s = d.old.s = nullptr; d.fade = 1; d.gl = d.gr = 0; d.station = -1; d.strength = 0;
                               d.hopOff = d.dialWander = d.drift = d.driftV = 0; d.mode = -1; d.dip = 1; d.beamNext = -1; d.beamSpeed = d.beamGate = 1; d.cut = 18000; }
        noise.s = 0x51F15EEDu; drift.s = 0xD81F7u; beamRng.s = 0xBEA12u; radioRng.s = 0x4AD10u;
        nHeld = 0; pedalDown = false; std::memset(down, 0, sizeof down);
        run = 0; keep = 1; keepEnv = 0; lim = 1; quiet = 0; asleep = true; beat = 0; sweep = 0;
        keyShift = keyTarget = 0;
        holdL = holdR = holdCount = adaaX[0] = adaaX[1] = 0;
    }
    bool uses(const Loop* s) const
    {
        for (int k = 0; k < kDecks; ++k)
            if (loop[k] == s || deck[k].now.s == s || (deck[k].fade < 1 && deck[k].old.s == s)) return true;
        return false;
    }

    // ---- keys -------------------------------------------------------------------------------------------------------
    void top() { if (nHeld > 0 && c.keys == 0) keyTarget = (float)std::max(-24, std::min(24, held[nHeld - 1] - 60)); }
    void remove(int note)
    {
        int n = 0;
        for (int k = 0; k < nHeld; ++k) if (held[k] != note) held[n++] = held[k];
        nHeld = n;
    }
    void noteOn(int note)
    {
        down[note & 127] = true;
        remove(note);
        if (nHeld == 16) remove(held[0]);
        held[nHeld++] = note;
        top();
        if (run <= 0.0f) keyShift = keyTarget;
    }
    void noteOff(int note)
    {
        down[note & 127] = false;
        if (pedalDown) return;
        remove(note);
        top();
    }
    void pedal(bool on)
    {
        pedalDown = on;
        if (on) return;
        for (int k = nHeld - 1; k >= 0; --k) if (!down[held[k] & 127]) remove(held[k]);
        top();
    }
    void allOff() { nHeld = 0; pedalDown = false; latch = false; std::memset(down, 0, sizeof down); }

    // ---- one chunk --------------------------------------------------------------------------------------------------
    float laneMod[kDecks][10];
    void lanes()
    {
        std::memset(laneMod, 0, sizeof laneMod);
        for (int n = 0; n < kLanes; ++n) {
            const Lane& l = c.lane[n];
            if (!l.on || l.depth <= 0) continue;
            const long long at = (long long)std::floor(beat / kLaneBeats[l.rate]);
            const int s = (int)(((at % l.len) + l.len) % l.len);
            const float v = l.step[s] * 0.01f * l.depth * 0.01f;
            for (int d = 0; d < kDecks; ++d)
                if (l.deck == 4 || l.deck == d) laneMod[d][l.target] += v;
        }
    }
    float scaled(float semis) const                     // the nearest note of the scale
    {
        const int want = (int)std::floor(semis + 0.5f);
        for (int off = 0; off < 7; ++off)
            for (int s : { want - off, want + off })
                if (kScaleMask[c.scale] & (1 << (((s - c.root) % 12 + 12) % 12))) return (float)s;
        return (float)want;
    }

    // rhythm patterns of the beam, one per deck
    static float gateAt(int d, int step)
    {
        static const uint16_t pat[kDecks] = { 0x9249, 0x5545, 0xB6D2, 0x1111 };
        return (pat[d] >> (step & 15)) & 1 ? 1.0f : 0.0f;
    }

    void jump(Deck& d, double to)                      // cross-fade to another place in the same region
    {
        if (d.fade < 1.0f || !d.now.s) return;
        d.old = d.now;
        d.now.pos = to;
        d.now.wrap();
        d.fade = 0;
    }

    // the deck's own sound, n stereo samples into L, R
    void tape(int k, float* L, float* R, int n, float semis, float wow)
    {
        Deck& d = deck[k];
        const float* v = c.d[k];
        const Loop* want = loop[k];
        std::memset(L, 0, sizeof(float) * (size_t)n);
        std::memset(R, 0, sizeof(float) * (size_t)n);
        if (want == nullptr) { d.now.s = nullptr; d.fade = 1; return; }
        if (d.fade >= 1.0f) {
            Head h;
            h.place(want, v[f_start_] * 0.01f, v[f_end_] * 0.01f, 0.03 * want->rate);
            if (d.now.s != want || h.a != d.now.a || h.period != d.now.period) {
                const bool first = d.now.s == nullptr;
                h.pos = first || d.now.s != want ? 0.0 : d.now.a + d.now.pos - h.a;
                h.wrap();
                d.old = d.now;
                d.now = h;
                d.fade = first ? 1.0f : 0.0f;
            }
        }
        const float wowDepth = wow * wow * 0.012f;
        d.wowPh += (0.55f + 0.07f * k) * n / sr;
        d.flutPh += 7.3f * n / sr;
        d.wowPh -= std::floor(d.wowPh);
        d.flutPh -= std::floor(d.flutPh);
        const float wobble = wowDepth * (std::sin(kTau * d.wowPh) + 0.25f * std::sin(kTau * d.flutPh));
        const float dir = v[f_rev_] > 0.5f ? -1.0f : 1.0f;
        const float target = want->rate / sr * std::pow(2.0f, semis / 12.0f) * (v[f_half_] > 0.5f ? 0.5f : 1.0f) * (1.0f + wobble);
        d.ratio += (target - d.ratio) * (d.ratio <= 0 ? 1.0f : std::min(1.0f, n / (0.02f * sr)));
        const float step = d.ratio * dir * d.beamSpeed;
        ReadPlan p, q;
        p.make(std::fabs(step) * (d.now.s->rate / want->rate));
        const float stepOld = d.fade < 1.0f && d.old.s ? step * d.old.s->rate / want->rate : 0.0f;
        q.make(stepOld);
        const float inc = 1.0f / (0.012f * sr), g = d.now.s->gain;
        for (int i = 0; i < n; ++i) {
            float l, r;
            d.now.read(p, l, r);
            l *= g; r *= g;
            d.now.pos += step;
            d.now.wrap();
            if (d.fade < 1.0f && d.old.s) {
                float ol, orr;
                d.old.read(q, ol, orr);
                d.old.pos += stepOld;
                d.old.wrap();
                l = ol * d.old.s->gain * (1 - d.fade) + l * d.fade;
                r = orr * d.old.s->gain * (1 - d.fade) + r * d.fade;
                d.fade = std::min(1.0f, d.fade + inc);
            }
            L[i] = l;
            R[i] = r;
        }
    }

    void radio(int k, float* L, float* R, int n, float semis, float wow, float dialMod)
    {
        Deck& d = deck[k];
        const float* v = c.d[k];
        const float dt = n / sr, ent = c.entropy * 0.01f, sig = c.signal * 0.01f;
        const float loose = clampf((1.0f - v[f_lock_] * 0.01f) + 0.5f * ent - 0.5f * (sig - 0.5f), 0.0f, 1.0f);
        d.dialWander += radioRng.bi() * loose * 5.0f * std::sqrt(dt) - d.dialWander * dt * 0.8f;
        const float hop = v[f_hop_] * 0.01f;
        if (hop <= 0) { d.hopOff = 0; d.hopIn = 1; }
        else if ((d.hopIn -= dt) <= 0) {
            d.hopIn = (0.4f + 7.0f * (1 - hop)) * (0.5f + radioRng.uni());
            const int st = (int)(radioRng.uni() * 16) & 15;
            d.hopOff = (st + 0.5f) * 6.25f - v[f_tune_];
        }
        const float dial = clampf(v[f_tune_] + d.hopOff + d.dialWander + dialMod * 25.0f, 0.0f, 99.99f);
        const int nr = std::min(15, (int)(dial / 6.25f));
        const float off = dial - (nr + 0.5f) * 6.25f;
        float s = std::fabs(off) < 2.4f ? 0.5f + 0.5f * std::cos(3.14159265f * off / 2.4f) : 0.0f;
        s = std::min(1.0f, s * 1.25f);
        if (nr != d.station) {                          // leave the old station before the new one comes in
            s = 0;
            if (d.strength < 0.02f) d.station = nr;
        }
        d.strength += (s - d.strength) * std::min(1.0f, dt / 0.015f);
        stationNow[k].store(d.strength > 0.15f ? d.station : -1, std::memory_order_relaxed);

        // dropouts
        const float drop = v[f_drop_] * 0.01f;
        if ((d.dropIn -= dt) <= 0) {
            d.dropped = !d.dropped && radioRng.uni() < drop * 1.4f;
            d.dropIn = d.dropped ? 0.03f + 0.25f * radioRng.uni() : 0.15f + 1.2f * (1 - drop) * radioRng.uni();
        }
        if (drop <= 0) d.dropped = false;
        d.fadeLfo += dt * (0.11f + 0.03f * k);
        d.fadeLfo -= std::floor(d.fadeLfo);
        const float fading = 1.0f - (0.15f + 0.35f * (1 - sig)) * (0.5f + 0.5f * std::sin(kTau * d.fadeLfo));

        const int what = d.station >= 0 ? kStationLoop[d.station] : 0;
        float semi = semis;
        if (what >= 0) {
            const Loop* save = loop[k];
            loop[k] = built[what];
            float st = c.d[k][f_start_], en = c.d[k][f_end_];
            c.d[k][f_start_] = 0; c.d[k][f_end_] = 100;
            tape(k, L, R, n, semi, wow);
            c.d[k][f_start_] = st; c.d[k][f_end_] = en;
            loop[k] = save;
        } else {
            const float up = std::pow(2.0f, semi / 12.0f);
            for (int i = 0; i < n; ++i) {
                float x = 0;
                if (what == -1) {                          // a talking crowd: a buzz through three moving formants
                    if ((d.babbleLeft -= 1) <= 0) {
                        d.babbleLeft = (0.08f + 0.17f * radioRng.uni()) * sr;
                        d.f0 = radioRng.uni() < 0.15f ? 0.0f : 90.0f + 130.0f * radioRng.uni();
                        d.vow[0].set(280 + 550 * radioRng.uni(), 8, sr);
                        d.vow[1].set(850 + 1400 * radioRng.uni(), 10, sr);
                        d.vow[2].set(2300 + 700 * radioRng.uni(), 10, sr);
                    }
                    d.babblePh += d.f0 * up / sr;
                    if (d.babblePh >= 1) d.babblePh -= 1;
                    const float src = d.f0 > 0 ? (1 - 2 * d.babblePh) * 0.5f + 0.05f * radioRng.bi() : 0.0f;
                    x = 2.2f * d.vow[0].band(src) + 1.4f * d.vow[1].band(src) + 0.7f * d.vow[2].band(src);
                } else {                                   // a coded tone
                    if ((d.codeLeft -= 1) <= 0) {
                        const bool on = d.codeOn < 0.5f;
                        d.codeOn = on ? 1.0f : 0.0f;
                        d.codeLeft = (on ? (radioRng.uni() < 0.5f ? 0.07f : 0.21f) : (radioRng.uni() < 0.2f ? 0.3f : 0.07f)) * sr;
                    }
                    d.codePh += (d.station == 11 ? 660.0f : 880.0f) * up / sr;
                    d.codePh -= std::floor(d.codePh);
                    d.f0 += (d.codeOn - d.f0) * 0.01f;                       // click-free keying
                    x = 0.2f * d.f0 * std::sin(kTau * d.codePh);
                }
                L[i] = R[i] = x;
            }
        }
        const float stat = v[f_static_] * 0.01f * (1.6f - 1.2f * sig);
        const float sigG = d.strength * fading * (d.station >= 0 ? kStationTrim[d.station] : 1.0f), dg = d.dropped ? 0.04f : 1.0f;
        const float noiseG = stat * 0.16f * (1.0f - 0.8f * d.strength);
        const float whistleG = stat * 0.09f * d.strength * (1 - d.strength) * 4.0f;
        const float whistleHz = 250.0f + std::fabs(off) * 900.0f;
        d.noiseBp.set(1600 + 500 * std::sin(kTau * d.fadeLfo), 0.7f, sr);
        for (int ch = 0; ch < 2; ++ch) { d.narrowHp[ch].set(280, 0.7f, sr); d.narrowLp[ch].set(3300, 0.9f, sr); }
        for (int i = 0; i < n; ++i) {
            d.dropGain += (dg - d.dropGain) * 0.008f;
            float crackle = 0;
            if (noise.uni() < stat * 8.0f / sr) crackle = noise.bi() * 0.5f;
            const float hiss = d.noiseBp.band(noise.bi()) * noiseG + crackle * stat;
            d.whistlePh += whistleHz / sr;
            d.whistlePh -= std::floor(d.whistlePh);
            const float wh = whistleG > 0.0005f ? whistleG * std::sin(kTau * d.whistlePh) : 0.0f;
            float* buf[2] = { L, R };
            for (int ch = 0; ch < 2; ++ch) {
                float x = d.narrowLp[ch].low(d.narrowHp[ch].high(buf[ch][i]));
                x = soft(x * 1.7f) * sigG;
                buf[ch][i] = (x + hiss + wh) * d.dropGain;
            }
        }
    }

    void shape(int k, float* L, float* R, int n, float shift, float age, float cutoff, float reso, int type, int formula)
    {
        Deck& d = deck[k];
        float* buf[2] = { L, R };
        if (shift > 0.5f) {                                      // upper side band left, lower right
            const float hz = 12.0f * std::pow(680.0f / 12.0f, shift * 0.01f);
            const float a = kTau * hz / sr, ca = std::cos(a), sa = std::sin(a), wet = std::min(1.0f, shift / 8.0f);
            for (int i = 0; i < n; ++i) {
                const float cr = d.shiftC * ca - d.shiftS * sa;
                d.shiftS = d.shiftS * ca + d.shiftC * sa;
                d.shiftC = cr;
                float il, ql, ir, qr;
                d.shifter.run(L[i], R[i], il, ql, ir, qr);
                L[i] += (il * d.shiftC - ql * d.shiftS - L[i]) * wet;
                R[i] += (ir * d.shiftC + qr * d.shiftS - R[i]) * wet;
            }
            const float g = 1.5f - 0.5f * (d.shiftC * d.shiftC + d.shiftS * d.shiftS);
            d.shiftC *= g; d.shiftS *= g;
        }
        if (formula != 3) {                                      // Ferro, Chrome, Metal: bump or lift, loss, drive, hiss
            const float a = age * 0.01f, top = 17000.0f * std::pow(0.2f, a);
            const float shelfC = 1.0f - std::exp(-kTau * (formula == 1 ? 6000.0f : 140.0f) / sr);
            const float lift = formula == 0 ? 0.35f : formula == 1 ? 0.3f : 0.0f;
            const float drive = formula == 2 ? 0.6f + 0.6f * a : 1.0f + 1.4f * a;
            const float hiss = a * a * 0.006f;
            for (int ch = 0; ch < 2; ++ch) {
                d.tone[ch].set(top, 0.65f, sr);
                for (int i = 0; i < n; ++i) {
                    float x = buf[ch][i];
                    const float lo = d.shelf[ch].lp(x, shelfC);
                    x += lift * (formula == 1 ? x - lo : lo);
                    x = soft(x * drive) / drive;
                    buf[ch][i] = d.tone[ch].low(x + hiss * noise.bi());
                }
            }
        }
        d.cut += (cutoff - d.cut) * std::min(1.0f, n / (0.008f * sr));
        const float res = reso * 0.01f, q = 0.6f + res * res * 12.0f;
        if (type == 0 && d.cut > 17500.0f && res < 0.15f) return;
        if (type == 7) {                                          // comb
            const int size = (int)d.comb[0].size();
            const float del = clampf(sr / std::max(31.0f, d.cut), 2.0f, (float)size - 3), fb = 0.93f * res;
            int at = d.combAt;
            for (int i = 0; i < n; ++i) {
                float rp = at - del;
                if (rp < 0) rp += size;
                const int i0 = (int)rp, i1 = i0 + 1 >= size ? 0 : i0 + 1;
                const float f = rp - i0;
                for (int ch = 0; ch < 2; ++ch) {
                    const float y = d.comb[ch][(size_t)i0] + (d.comb[ch][(size_t)i1] - d.comb[ch][(size_t)i0]) * f;
                    const float x = buf[ch][i];
                    d.comb[ch][(size_t)at] = soft(x + y * fb);
                    buf[ch][i] = (x + y) * 0.6f * (1.0f - 0.4f * res);
                }
                if (++at >= size) at = 0;
            }
            d.combAt = at;
            return;
        }
        if (type == 8) {                                          // formant: the cutoff walks through five vowels
            static const float v[5][3] = { { 300, 800, 2400 }, { 400, 900, 2600 }, { 700, 1100, 2500 }, { 450, 1800, 2600 }, { 300, 2200, 2900 } };
            const float pos = clampf(std::log2(d.cut / 40.0f) / std::log2(18000.0f / 40.0f), 0.0f, 0.999f) * 4;
            const int i0 = (int)pos;
            const float f = pos - i0, qq = 5 + 10 * res;
            Svf* bank[3] = { d.f1, d.f2, d.f3 };
            for (int b = 0; b < 3; ++b) for (int ch = 0; ch < 2; ++ch) bank[b][ch].set(v[i0][b] + (v[i0 + 1][b] - v[i0][b]) * f, qq, sr);
            for (int ch = 0; ch < 2; ++ch)
                for (int i = 0; i < n; ++i) {
                    const float x = buf[ch][i];
                    buf[ch][i] = 1.8f * d.f1[ch].band(x) + 1.2f * d.f2[ch].band(x) + 0.8f * d.f3[ch].band(x);
                }
            return;
        }
        for (int ch = 0; ch < 2; ++ch) {
            Svf& a = d.f1[ch];
            Svf& b = d.f2[ch];
            a.set(d.cut, type == 3 || type == 4 ? 0.7f : type == 6 || type == 5 ? 1.0f + res * 6 : q, sr);
            b.set(d.cut, q, sr);
            const float comp = 1.0f / (1.0f + res * res * 1.6f);
            for (int i = 0; i < n; ++i) {
                float lp, bp, hp, x = buf[ch][i];
                a.run(x, lp, bp, hp);
                float y;
                switch (type) {
                    case 0: y = lp * comp; break;
                    case 1: y = bp * a.k * 1.4f; break;
                    case 2: y = hp * comp; break;
                    case 3: y = b.low(lp) * comp; break;
                    case 4: y = b.high(hp) * comp; break;
                    case 5: y = lp + hp; break;
                    default: y = (x + bp * a.k * (1.0f + 3.0f * res)) * 0.6f; break;
                }
                buf[ch][i] = soft(y);
            }
        }
    }

    // the beam: only ever touched when its amount is above zero
    void beam(int k, float a, float& semis, float& cutoff, float& drop)
    {
        Deck& d = deck[k];
        d.beamSpeed = 1;
        float gate = 1;
        const double quarter = beat;
        switch (c.beamMode) {
            case 0: {                                             // rearrange: eighth notes swap places
                const long long at = (long long)std::floor(quarter * 2);
                if ((double)at != d.beamNext) {
                    d.beamNext = (double)at;
                    if (d.now.s && beamRng.uni() < a) jump(d, std::floor(beamRng.uni() * 8) / 8.0 * d.now.period);
                }
                break;
            }
            case 1: {                                             // rhythm: sixteenth gates, a different pattern a deck
                const int step = (int)((long long)std::floor(quarter * 4) & 15);
                const float on = gateAt(k, step);
                gate = 1 - a * (1 - on);
                cutoff *= std::pow(2.0f, -2.5f * a * (1 - on));
                break;
            }
            case 2: {                                             // unstable: wander, flutter, dips
                d.beamWob += beamRng.bi() * 0.12f - d.beamWob * 0.02f;
                semis += a * (d.beamWob * 1.2f + 0.25f * std::sin(kTau * (float)std::fmod(quarter * 3.7 + k * 0.3, 1.0)));
                if (beamRng.uni() < a * 0.004f) d.beamCount = 40 + 160 * beamRng.uni();
                if (d.beamCount > 0) { d.beamCount -= 1; gate = 1 - 0.85f * a; }
                break;
            }
            case 3:                                               // decay: the top goes, crumbs appear
                cutoff = std::min(cutoff, 18000.0f * std::pow(0.08f, a));
                break;
            case 4: {                                             // fall: once a bar the reel drags and stops short
                const float t = (float)std::fmod(quarter / 4.0 + k * 0.23, 1.0);
                if (t > 0.6f) {
                    const float u = (t - 0.6f) / 0.4f;
                    d.beamSpeed = 1.0f - a * 1.6f * std::sin(3.14159265f * u * 0.9f);
                    if (a > 0.5f && u > 0.45f && u < 0.55f) gate = 1 - a;
                }
                break;
            }
            default: {                                            // splice: bursts from elsewhere in the loop
                const double b = kBurstBeats[c.burst];
                const long long at = (long long)std::floor(quarter / b + k * 0.001);
                if ((double)at != d.beamNext) {
                    d.beamNext = (double)at;
                    if (d.now.s && beamRng.uni() < a) {
                        const double len = b * 60.0 / bpm * d.now.s->rate;
                        if (beamRng.uni() * 100 < c.coherency) jump(d, d.now.pos - len);                  // say it again
                        else jump(d, beamRng.uni() * d.now.period);
                    }
                }
                break;
            }
        }
        drop = gate;
    }

    // ---- the whole machine, at most kChunk samples --------------------------------------------------------------------
    void chunk(float* outL, float* outR, int n)
    {
        const float dt = n / sr;
        running = nHeld > 0 || latch;
        const float runStep = dt / (running ? 0.52f : 1.2f);
        if (running && run <= 0) { beat = 0; asleep = false; keep = 1; keepEnv = 0; for (auto& d : deck) { d.now.pos = 0; d.beamNext = -1; d.hopIn = 1; } }
        run = running ? std::min(1.0f, run + runStep) : std::max(0.0f, run - runStep);
        if (asleep) {
            std::memset(outL, 0, sizeof(float) * (size_t)n);
            std::memset(outR, 0, sizeof(float) * (size_t)n);
            sweep = 0;
            return;
        }
        keyShift += (keyTarget - keyShift) * (c.glide < 1 ? 1.0f : std::min(1.0f, dt / (c.glide * 0.001f / 3.0f)));
        lanes();
        sweep = run > 0 && running ? 1 + (int)((long long)std::floor(beat) & 3) : 0;

        float bus[4][2][kChunk] = {}, mixL[kChunk] = {}, mixR[kChunk] = {}, L[kChunk], R[kChunk];
        const float ent = c.entropy * 0.01f, wear = c.wear * 0.01f;
        const float spaceG = c.space <= 50 ? c.space / 50.0f : 1.0f + (c.space - 50) / 50.0f;
        bool anySolo = false;
        for (int k = 0; k < kDecks; ++k) anySolo = anySolo || c.d[k][f_solo_] > 0.5f;

        for (int k = 0; k < kDecks; ++k) {
            Deck& d = deck[k];
            const float* v = c.d[k];
            const float* m = laneMod[k];
            const int wantMode = v[f_mode_] > 0.5f ? 1 : 0;       // a short dip hides the change
            if (d.mode < 0 || run <= 0) { d.mode = wantMode; d.dip = 1; }
            else if (wantMode != d.mode) {
                // change over only when the piece before this one has already ended in silence
                if (d.dip <= 0) { d.mode = wantMode; d.clearSound(); d.now.s = nullptr; d.fade = 1; }
                else d.dip = std::max(0.0f, d.dip - dt / 0.01f);
            } else d.dip = std::min(1.0f, d.dip + dt / 0.02f);
            const bool radioMode = d.mode == 1;
            const bool audible = run > 0 && v[f_mute_] < 0.5f && (!anySolo || v[f_solo_] > 0.5f);
            if (!audible && d.gl < 1e-5f && d.gr < 1e-5f && d.send[0] + d.send[1] + d.send[2] + d.send[3] < 1e-4f) {
                if (!radioMode) stationNow[k].store(-1, std::memory_order_relaxed);
                d.gl = d.gr = d.vol = 0;
                continue;
            }
            // entropy: a slow drunk walk of the pitch
            const float driftAmt = clampf(v[f_drift_] * 0.01f + ent * 0.8f + m[4], 0.0f, 1.8f);
            d.driftV += drift.bi() * dt * 9.0f - d.driftV * dt * 3.0f;
            d.drift += d.driftV * dt - d.drift * dt * 0.4f;
            d.drift = clampf(d.drift, -1.0f, 1.0f);

            float semis = v[f_pitch_] + (v[f_plock_] < 0.5f ? keyShift : 0.0f);
            if (m[0] != 0) semis += scaled(m[0] * 12.0f);
            semis += d.drift * driftAmt * 0.9f;
            float cutoff = v[f_cutoff_] * std::pow(2.0f, m[1] * 4.0f);
            float gate = 1;
            d.beamSpeed = 1;
            if (c.beamAmt > 0) beam(k, c.beamAmt * 0.01f, semis, cutoff, gate);
            semis = clampf(semis, -36.0f, 36.0f);
            cutoff = clampf(cutoff, 40.0f, 18000.0f);
            const float wow = clampf(v[f_wow_] * 0.01f + ent * 0.35f, 0.0f, 1.0f);

            if (radioMode) radio(k, L, R, n, semis, wow, m[5]);
            else { stationNow[k].store(-1, std::memory_order_relaxed); tape(k, L, R, n, semis, wow); }
            shape(k, L, R, n, v[f_shift_], clampf(v[f_age_] + 50.0f * wear, 0.0f, 100.0f), cutoff, v[f_reso_], (int)v[f_ftype_], (int)v[f_formula_]);

            if (c.beamAmt > 0 && c.beamMode == 3) {               // decay: fewer bits, held samples, dust
                const float a = c.beamAmt * 0.01f, hold = 1 + 7 * a * a, step = std::pow(2.0f, -(14.0f - 8.0f * a));
                for (int i = 0; i < n; ++i) {
                    if ((d.dust += 1) >= hold) {
                        d.dust -= hold;
                        d.beamHold[0] = std::floor(L[i] / step + 0.5f) * step;
                        d.beamHold[1] = std::floor(R[i] / step + 0.5f) * step;
                    }
                    L[i] = d.beamHold[0]; R[i] = d.beamHold[1];
                    if (beamRng.uni() < a * 12.0f / sr) { const float x = beamRng.bi() * 0.25f * a; L[i] += x; R[i] -= x; }
                }
            }

            const float lv = audible ? v[f_level_] * 0.01f : 0.0f;
            const float ease = n / (n + 0.005f * sr);              // about 5 ms: a knob, a mute or a lane step never ticks
            const float volTo = lv * lv * 1.5f * clampf(1.0f + m[3], 0.0f, 2.0f), panTo = clampf(v[f_pan_] * 0.01f + m[2], -1.0f, 1.0f);
            if (d.gl == 0 && d.gr == 0) d.pos = panTo;             // silent: nothing to travel through
            d.vol += (volTo - d.vol) * ease; d.pos += (panTo - d.pos) * ease;
            if (std::fabs(volTo - d.vol) < 1e-6f) d.vol = volTo;
            if (std::fabs(panTo - d.pos) < 1e-5f) d.pos = panTo;
            const float lg = d.dip * d.vol * run * (c.beamAmt > 0 ? gate : 1.0f);
            const float pan = d.pos;
            const float tl = lg * std::min(1.0f, 1.0f - pan), tr = lg * std::min(1.0f, 1.0f + pan);
            const float dl = (tl - d.gl) / n, dr = (tr - d.gr) / n;
            float send[4];
            for (int s = 0; s < 4; ++s) {
                const float to = audible ? clampf(v[f_svoid_ + s] * 0.01f + m[6 + s], 0.0f, 1.0f) * spaceG : 0.0f;
                d.sendAim[s] += (to - d.sendAim[s]) * ease;
                if (std::fabs(to - d.sendAim[s]) < 1e-5f) d.sendAim[s] = to;
                send[s] = d.sendAim[s];
            }
            float ds[4];
            for (int s = 0; s < 4; ++s) ds[s] = (send[s] - d.send[s]) / n;
            for (int i = 0; i < n; ++i) {
                d.gl += dl; d.gr += dr;
                const float l = L[i] * d.gl, r = R[i] * d.gr;
                mixL[i] += l; mixR[i] += r;
                for (int s = 0; s < 4; ++s) {
                    d.send[s] += ds[s];
                    bus[s][0][i] += l * d.send[s];
                    bus[s][1][i] += r * d.send[s];
                }
            }
            if (!audible && lg <= 0) { d.gl = d.gr = d.vol = 0; for (int s = 0; s < 4; ++s) d.send[s] = d.sendAim[s] = 0; }
        }

        // returns
        room.set((running ? c.vSize : std::min(c.vSize, 75.0f)) * 0.01f, c.vShim * 0.01f, c.vDamp * 0.01f, c.vFreeze && running);
        const double eBeats = kEchoBeats[c.eTime];
        float sec = eBeats > 0 ? (float)(eBeats * 60.0 / bpm) : c.eSec * 0.001f;
        while (sec > 2.5f) sec *= 0.5f;
        echo.set(sec, (running ? c.eFb : std::min(c.eFb, 75.0f)) * 0.01f, c.eWow * 0.01f, c.ePing);
        cloud.dens = c.cDens * 0.01f; cloud.size = c.cSize * 0.001f; cloud.spread = c.cSpread * 0.01f; cloud.freeze = c.cFreeze && running;
        swirl.inc = c.mRate / sr; swirl.depth = c.mDepth * 0.01f; swirl.mode = c.mMode;
        const float gv = c.vLevel * 0.012f, ge = c.eLevel * 0.012f, gc = c.cLevel * 0.012f, gm = c.mLevel * 0.012f;
        for (int i = 0; i < n; ++i) {
            float l, r;
            room.run(bus[0][0][i], bus[0][1][i], l, r);
            mixL[i] += l * gv; mixR[i] += r * gv;
        }
        for (int i = 0; i < n; ++i) {
            float l, r;
            echo.run(bus[1][0][i], bus[1][1][i], l, r);
            mixL[i] += l * ge; mixR[i] += r * ge;
        }
        for (int i = 0; i < n; ++i) {
            float l, r;
            cloud.run(bus[2][0][i], bus[2][1][i], l, r);
            mixL[i] += l * gc; mixR[i] += r * gc;
        }
        for (int i = 0; i < n; ++i) {
            float l, r;
            swirl.run(bus[3][0][i], bus[3][1][i], l, r);
            mixL[i] += l * gm; mixR[i] += r * gm;
        }

        // master
        const float drive = 1.0f + 2.5f * clampf(c.sat * 0.01f + 0.4f * wear, 0.0f, 1.0f), deg = c.degrade * 0.01f;
        const float hold = 1 + 9 * deg * deg, qstep = std::pow(2.0f, -(15.0f - 9.0f * deg)), side = c.width * 0.01f;
        double e = 0;
        float peak = 0;
        for (int i = 0; i < n; ++i) {
            float l = soft(mixL[i] * drive) / std::sqrt(drive), r = soft(mixR[i] * drive) / std::sqrt(drive);
            if (deg > 0) {
                if ((holdCount += 1) >= hold) { holdCount -= hold; holdL = std::floor(l / qstep + 0.5f) * qstep; holdR = std::floor(r / qstep + 0.5f) * qstep; }
                l = holdL; r = holdR;
            }
            const float mid = 0.5f * (l + r), sd = 0.5f * (l - r) * side;
            l = mid + sd; r = mid - sd;
            e += (double)l * l + (double)r * r;
            mixL[i] = l; mixR[i] = r;
        }
        // level keeper: a slow hand on the volume, resting while there is nothing to hear
        const float ms = (float)(e / (2.0 * n));
        if (ms > 1e-6f && run > 0.9f) keepEnv += (ms - keepEnv) * std::min(1.0f, dt / (keepEnv <= 0 ? dt : 2.5f));
        float want = 1.0f;
        if (c.keeper && keepEnv > 0) want = clampf(0.14f / std::sqrt(keepEnv), 0.125f, 2.8f);
        const float from = keep;
        keep += (want - keep) * std::min(1.0f, dt / 1.0f);
        const float vol = (c.volume / 75.0f) * (c.volume / 75.0f);
        const float rel = 1.0f - std::exp(-1.0f / (0.2f * sr));
        for (int i = 0; i < n; ++i) {
            const float g = (from + (keep - from) * (i + 1) / n) * vol;
            const float l = mixL[i] * g, r = mixR[i] * g;
            const float pk = std::max(std::fabs(l), std::fabs(r));
            lim += (1.0f - lim) * rel;
            if (pk * lim > 0.89f) lim = 0.89f / pk;
            outL[i] = l * lim;
            outR[i] = r * lim;
            peak = std::max(peak, pk);
        }
        beat += dt * bpm / 60.0;
        // to sleep once the tails are gone
        if (!running && run <= 0 && peak < 3e-5f) { if ((quiet += dt) > 1.5f) sleep(); }
        else quiet = 0;
    }
    void sleep()
    {
        room.clear(); echo.clear(); cloud.clear(); swirl.clear();
        for (auto& d : deck) { d.clearSound(); d.gl = d.gr = 0; for (float& x : d.send) x = 0; }
        asleep = true;
        quiet = 0;
        holdL = holdR = 0;
    }
};

}  // namespace bc
