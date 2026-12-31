// GreasyCratez Beaconz: four worn tape loops and drifting made-up radio stations.
//
// SPDX-License-Identifier: MIT
// Copyright (c) 2026 GreasyCratez
//
// Signal flow: src/bc_engine.h (top). Loops and the reader src/bc_loops.h, the player's files src/bc_files.h, effects
// src/bc_fx.h, parameters and programs src/bc_params.h (written by tools/spec.py; never reorder). Parameter 0 is Volume,
// which the MPC nudges on every load.
//
// Keys: any key runs the machine while held; with Keys on Move Pitch it also moves the decks that are not pitch locked
// (note 60 = as recorded). Latch keeps it running. Stop, all-notes-off and the MPC's Stop end it, tails ring out.
//
// Threads:
//   audio   plays; takes a loaded file from pending_ and gives the old one back through retired_; keeps the edit knobs
//           on the chosen deck and lane; alone tells the host that a value moved (at most eight a block, none in the two
//           seconds after a load)
//   worker  reads files, browses, writes the screen's texts
#include "bc_engine.h"
#include "gc_levels.h"
#include "bc_files.h"
#include "gc_preset_report.h"
#include "gc_banks.h"
#include "mpc_plugin.h"
#include "dsp/wav.h"

#include <chrono>
#include <condition_variable>
#include <memory>
#include <mutex>
#include <thread>
#if defined(__linux__)
#include <sys/resource.h>
#include <sys/syscall.h>
#include <unistd.h>
#endif

using namespace bc;

namespace {

constexpr int kLines = 5, kLoopFrames = 160000;
constexpr uint32_t kMagic = 0x315A4342;      // "BCZ1"

int64_t nowMs() { return std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now().time_since_epoch()).count(); }
inline int deckParam(int deck, int field) { return kDeck0 + deck * kDeckFields + field; }
inline int laneParam(int lane, int field) { return kLane0 + lane * kLaneFields + field; }
}  // namespace

class Beaconz : public mpc::Plugin {
public:
    static mpc::PluginInfo info()
    {
        mpc::PluginInfo i;
        i.name = "Beaconz"; i.vendor = "GreasyCratez"; i.uniqueId = MPC_FOURCC('B', 'c', 'n', 'z'); i.version = 1020;
        i.isInstrument = true; i.numInputs = 0; i.numOutputs = 2; i.tailSamples = 441000;
        return i;
    }

    Beaconz() : mpc::Plugin(info()), eng_(std::make_unique<Engine>())
    {
        std::vector<float> seed;
        for (int i = 0; i < kNumParams; ++i) {
            const ParamSpec& s = kParams[i];
            std::vector<std::string> ch;
            for (const char* a = s.choices; *a;) {
                const char* e = std::strchr(a, '|');
                ch.push_back(e ? std::string(a, e) : std::string(a));
                a = e ? e + 1 : a + std::strlen(a);
            }
            mpc::Param q = s.kind == kLog ? mpc::logParam(s.id, s.name, s.min, s.max, s.def, "", s.dec)
                         : s.kind == kInt ? mpc::intParam(s.id, s.name, (int)s.min, (int)s.max, (int)s.def)
                         : s.kind == kBool ? mpc::boolParam(s.id, s.name, s.def >= 0.5f)
                         : s.kind == kChoice ? mpc::choiceParam(s.id, s.name, ch, (int)s.def)
                                             : mpc::floatParam(s.id, s.name, s.min, s.max, s.def, "", s.dec);
            q.automatable = s.automatable != 0;
            addParam(q);
            seed.push_back(s.def);
        }
        for (int k = 0; k < kNumPrograms; ++k) {
            std::vector<float> v(seed.begin(), seed.begin() + kSound);
            for (int j = 0; j < kProgramSizes[k]; ++j) v[(size_t)kPrograms[k][j].id] = kPrograms[k][j].value;
            addProgram(kProgramNames[k], gclev::level(kProgramNames[k], v));
        }
        pluginDir_ = mpc::detail::computePluginFolder();     // not mpc::pluginFolder(): its static crashes at unload
        loadBuiltIn();
        eng_->prepare(44100);
        shelf_.look(pluginDir_);                            // the Bank knob's names
        list_ = listPlaces(pluginDir_);
        browserText();
        for (int j = p_brup; j <= p_brload; ++j) keyLast_[j - p_brup] = get(j);
        quietUntil_.store(nowMs() + 2000);
    }

    ~Beaconz() override
    {
        stopWorker();
        for (int k = 0; k < kDecks; ++k) { delete pending_[k].exchange(nullptr); delete retired_[k].exchange(nullptr); delete user_[k]; delete old_[k]; }
        for (auto* s : built_) delete s;
    }

    void startWorker() { if (!worker_.joinable()) worker_ = std::thread([this] { workerLoop(); }); }
    void stopWorker()
    {
        { std::lock_guard<std::mutex> lk(wakeMutex_); stop_.store(true); }
        wake_.notify_all();
        if (worker_.joinable()) worker_.join();
    }

    void prepare(double rate, int) override
    {
        wanted_.store(rate >= 16000 && rate <= 192000 ? (float)rate : 44100.0f);
        hard_.store(true);
        // the host's own thread: a moment for saved files, so that a quick offline render is not silent
        for (int k = 0; k < 60 && worker_.joinable() && restored_.load(); ++k) std::this_thread::sleep_for(std::chrono::milliseconds(10));
    }
    void reset() override { soft_.store(true); }

    // ----- a program pick: the player's own files stay when Keep says so ----------------------------------------------
    void beforePick()
    {
        keptLatch_ = get(p_latch);
        for (int k = 0; k < kDecks; ++k) {
            const int f[4] = { f_mode_, f_source_, f_start_, f_end_ };
            for (int j = 0; j < 4; ++j) kept_[k][j] = get(deckParam(k, f[j]));
        }
    }
    void afterPick()
    {
        set(p_latch, keptLatch_);
        if (getInt(p_keep) != 0) return;
        for (int k = 0; k < kDecks; ++k) {
            const int f[4] = { f_mode_, f_source_, f_start_, f_end_ };
            bool mine;
            { std::lock_guard<std::mutex> lk(txt_); mine = (int)(kept_[k][1] + 0.5f) == 0 && !userPath_[k].empty(); }
            if (mine) for (int j = 0; j < 4; ++j) set(deckParam(k, f[j]), kept_[k][j]);
        }
    }
    bool presetReportSkips(int j) const { return j >= p_beam_at; }

    void saveExtraState(std::vector<uint8_t>& out) override
    {
        auto put = [&](uint32_t v) { for (int i = 0; i < 4; ++i) out.push_back((uint8_t)(v >> (8 * i))); };
        std::lock_guard<std::mutex> lk(txt_);
        put(kMagic);
        for (const std::string& p : userPath_) {
            put((uint32_t)p.size());
            out.insert(out.end(), p.begin(), p.end());
        }
    }
    void loadExtraState(const uint8_t* d, size_t size) override
    {
        quietUntil_.store(nowMs() + 2000);
        stateLoaded_.store(true);
        auto get32 = [](const uint8_t* p) { return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24); };
        if (size < 4 || get32(d) != kMagic) return;
        size_t at = 4;
        std::lock_guard<std::mutex> lk(txt_);
        for (std::string& p : userPath_) {
            if (at + 4 > size) break;
            const uint32_t n = get32(d + at);
            at += 4;
            if (n > 4096 || n > size - at) break;
            p.assign((const char*)d + at, n);
            at += n;
        }
        restored_.store(true);
    }

    bool formatValue(int j, float v, std::string& out) override
    {
        char b[48];
        auto text = [&](const std::string& s) { std::lock_guard<std::mutex> lk(txt_); out = s; return true; };
        if (j >= p_t_d1 && j < p_t_d1 + kDecks) return text(deckText_[j - p_t_d1]);
        if (j >= p_t_line1 && j < p_t_line1 + kLines) return text(lines_[j - p_t_line1]);
        if (j == p_t_path) return text(path_);
        if (j == p_t_status) return text(status_);
        if (j == p_bank) { out = shelf_.text((int)std::floor(v + 0.5f)); return true; }
        const int n = (int)std::floor(v + 0.5f);
        int field = -1, lane = -1;
        if (j >= kDeck0 && j < kLane0) field = (j - kDeck0) % kDeckFields;
        else if (j >= kEdit && j < kEdit + kDeckFields) field = j - kEdit;
        if (j >= kLane0 && j < kSound) lane = (j - kLane0) % kLaneFields;
        else if (j >= kLaneEdit && j < kLaneEdit + kLaneFields) lane = j - kLaneEdit;
        if (field == f_pitch_) { std::snprintf(b, sizeof b, n ? "%+d st" : "0 st", n); out = b; return true; }
        if (field == f_pan_) { if (std::abs(v) < 0.5f) out = "Centre"; else { std::snprintf(b, sizeof b, "%s %d", v < 0 ? "L" : "R", std::abs(n)); out = b; } return true; }
        if (field == f_tune_) { std::snprintf(b, sizeof b, "%.1f", (double)v); out = b; return true; }
        if (field == f_shift_) {
            if (v <= 0.5f) out = "Off";
            else { std::snprintf(b, sizeof b, "%.0f Hz", 12.0 * std::pow(680.0 / 12.0, v * 0.01)); out = b; }
            return true;
        }
        if (lane >= 6) { std::snprintf(b, sizeof b, n ? "%+d" : "0", n); out = b; return true; }
        const std::string u = kParams[j].unit;
        if (u.empty()) return false;
        if (u == "Hz" && v >= 999.5f) { std::snprintf(b, sizeof b, "%.1f kHz", v * 0.001); out = b; return true; }
        if (u == "ms" && v >= 999.5f) { std::snprintf(b, sizeof b, "%.2f s", v * 0.001); out = b; return true; }
        out = param(j).display(v) + (u == "%" ? " %" : " " + u);
        return true;
    }

    void process(mpc::ProcessContext& ctx) override
    {
        if (ctx.numOutputs < 2 || ctx.numFrames < 1) return;
        const float rate = wanted_.load();
        const bool wipe = hard_.exchange(false) || rate != sr_;
        const bool load = soft_.exchange(false) || wipe;
        sr_ = rate;
        if (wipe) eng_->prepare(sr_);
        else if (load) eng_->reset();
        if (load) {                                 // a button left on in a saved project does nothing
            const int off[] = { p_stop, p_randomise, p_brload, p_clearfile };
            for (int p : off) if (get(p) > 0.5f) { set(p, 0); mark(p); }
            // a saved Latch waits for a key or a touch: a loaded project is silent
            if (stateLoaded_.exchange(false)) { armed_ = false; latchSeen_ = get(p_latch); }
            refresh_ = true;
        }
        const int n = ctx.numFrames;
        takeFiles();
        buttons();
        editSync(getInt(p_deck_sel), lastDeck_, kEdit, kDeck0, kDeckFields, lastEdit_);
        editSync(getInt(p_lane_sel), lastLane_, kLaneEdit, kLane0, kLaneFields, lastLaneEdit_);
        refresh_ = false;
        controls();

        const mpc::Transport& t = ctx.transport;
        const double bpm = t.tempoValid && t.bpm > 20 && t.bpm < 999 ? t.bpm : 120.0;
        const bool playing = t.valid && t.playing && t.ppqValid && std::isfinite(t.ppqPos) && std::fabs(t.ppqPos) < 1e9;
        if (wasPlaying_ && !playing) { eng_->allOff(); dropLatch(); }
        wasPlaying_ = playing;
        eng_->bpm = bpm;
        if (get(p_latch) != latchSeen_) { latchSeen_ = get(p_latch); armed_ = true; }
        eng_->latch = armed_ && get(p_latch) > 0.5f;
        float* L = ctx.outputs[0];
        float* R = ctx.outputs[1];
        int done = 0, event = 0;
        while (done < n) {
            while (event < ctx.numMidiEvents && ctx.midi[event].sampleOffset <= done) midi(ctx.midi[event++]);
            int m = std::min(n - done, kChunk);
            if (event < ctx.numMidiEvents) m = std::min(m, std::max(1, ctx.midi[event].sampleOffset - done));
            if (playing) eng_->beat = t.ppqPos + bpm / (60.0 * sr_) * done;
            eng_->chunk(L + done, R + done, m);
            done += m;
        }
        while (event < ctx.numMidiEvents) midi(ctx.midi[event++]);
        screen(n);
    }

private:
    // ============================================= audio thread ======================================================
    void midi(const mpc::MidiEvent& e)
    {
        if (e.isNoteOn()) { eng_->noteOn(e.note()); armed_ = true; eng_->latch = get(p_latch) > 0.5f; }
        else if (e.isNoteOff()) eng_->noteOff(e.note());
        else if (e.isAllNotesOff()) { eng_->allOff(); dropLatch(); }
        else if (e.isController() && e.controller() == 64) eng_->pedal(e.controllerValue() >= 64);
    }
    void dropLatch() { eng_->latch = false; if (get(p_latch) > 0.5f) { set(p_latch, 0); mark(p_latch); } }
    void mark(int j) { if (!dirty_[j].exchange(true)) dirtyCount_.fetch_add(1); }
    void put(int j, float plain) { if (get(j) != plain) { set(j, plain); mark(j); } }

    void takeFiles()
    {
        for (int k = 0; k < kDecks; ++k) {
            if (old_[k] && !eng_->uses(old_[k]) && retired_[k].load() == nullptr) { retired_[k].store(old_[k]); old_[k] = nullptr; }
            if (!old_[k] && pending_[k].load() != nullptr) {
                Loop* s = pending_[k].exchange(nullptr);
                if (s) { old_[k] = user_[k]; user_[k] = s; }
            }
            const int src = getInt(deckParam(k, f_source_));
            const Loop* s = src <= 0 ? user_[k] : built_[std::min(src, kBuiltIn) - 1];
            eng_->loop[k] = s && s->frames >= 512 ? s : nullptr;
        }
        for (int k = 0; k < kBuiltIn; ++k) eng_->built[k] = built_[k];
    }

    void buttons()
    {
        if (get(p_stop) > 0.5f) { eng_->allOff(); dropLatch(); set(p_stop, 0); mark(p_stop); }
        if (get(p_randomise) > 0.5f) { randomise(); set(p_randomise, 0); mark(p_randomise); }
    }

    float uniform() { return rng_.uni(); }
    void randomise()
    {
        for (int k = 0; k < kDecks; ++k) {
            if (get(deckParam(k, f_rlock_)) > 0.5f) continue;
            auto w = [&](int field, float v) { put(deckParam(k, field), v); };
            auto r = [&](float lo, float hi) { return std::floor(lo + (hi - lo) * uniform() + 0.5f); };
            auto some = [&](float share, float lo, float hi) { const float a = uniform(), v = r(lo, hi); return a < share ? v : 0.0f; };
            w(f_mode_, uniform() < 0.25f ? 1.0f : 0.0f);
            if (getInt(deckParam(k, f_source_)) != 0) w(f_source_, r(1, kBuiltIn));
            w(f_tune_, ((int)(uniform() * 15.99f) + 0.5f) * 6.25f);
            w(f_start_, some(0.4f, 5, 45));
            w(f_end_, 100 - some(0.4f, 5, 45));
            w(f_pitch_, eng_->scaled((float)r(-12, 12)));
            w(f_half_, uniform() < 0.15f ? 1.0f : 0.0f);
            w(f_rev_, uniform() < 0.25f ? 1.0f : 0.0f);
            w(f_wow_, r(0, 55));
            w(f_age_, r(0, 70));
            w(f_formula_, r(0, 3));
            w(f_ftype_, uniform() < 0.7f ? 0.0f : r(1, 8));
            w(f_cutoff_, std::floor(700.0f * std::pow(18000.0f / 700.0f, uniform())));
            w(f_reso_, r(0, 55));
            w(f_shift_, some(0.15f, 5, 60));
            w(f_svoid_, r(0, 65));
            w(f_secho_, some(0.5f, 15, 55));
            w(f_scloud_, some(0.35f, 20, 70));
            w(f_smod_, some(0.3f, 20, 70));
            w(f_pan_, r(-60, 60));
        }
    }

    // the edit knobs are a window on the chosen deck or lane
    void editSync(int sel, int& lastSel, int edit, int base, int fields, float* last)
    {
        const bool fresh = refresh_ || sel != lastSel;
        lastSel = sel;
        for (int k = 0; k < fields; ++k) {
            const int e = edit + k, s = base + sel * fields + k;
            const float ev = getNormalised(e), sv = getNormalised(s);
            if (!fresh && ev != last[k]) { if (ev != sv) { setNormalised(s, ev); mark(s); } last[k] = ev; }
            else if (fresh || sv != last[k]) { if (ev != sv) { setNormalised(e, sv); mark(e); } last[k] = sv; }
        }
    }

    void controls()
    {
        Ctl& c = eng_->c;
        c.volume = get(p_volume); c.glide = get(p_glide); c.keys = getInt(p_keys);
        c.entropy = get(p_entropy); c.space = get(p_space); c.wear = get(p_wear); c.signal = get(p_signal);
        c.beamMode = getInt(p_beam_mode); c.beamAmt = get(p_beam_amt); c.burst = getInt(p_burst); c.coherency = get(p_coherency);
        c.scale = getInt(p_scale); c.root = getInt(p_root);
        c.vSize = get(p_v_size); c.vShim = get(p_v_shim); c.vDamp = get(p_v_damp); c.vFreeze = get(p_v_freeze) > 0.5f; c.vLevel = get(p_v_level);
        c.eTime = getInt(p_echo_time); c.eSec = get(p_echo_ms); c.eFb = get(p_echo_fb); c.eWow = get(p_echo_wow);
        c.ePing = get(p_echo_ping) > 0.5f; c.eLevel = get(p_echo_level);
        c.cDens = get(p_c_dens); c.cSize = get(p_c_size); c.cSpread = get(p_c_spread); c.cFreeze = get(p_c_freeze) > 0.5f; c.cLevel = get(p_c_level);
        c.mRate = get(p_m_rate); c.mDepth = get(p_m_depth); c.mMode = getInt(p_m_mode); c.mLevel = get(p_m_level);
        c.sat = get(p_sat); c.degrade = get(p_degrade); c.width = get(p_width); c.keeper = get(p_keeper) > 0.5f;
        for (int k = 0; k < kDecks; ++k)
            for (int f = 0; f < kDeckFields; ++f) c.d[k][f] = get(deckParam(k, f));
        for (int k = 0; k < kLanes; ++k) {
            Lane& l = c.lane[k];
            l.on = get(laneParam(k, 0)) > 0.5f;
            l.deck = getInt(laneParam(k, 1)); l.target = getInt(laneParam(k, 2)); l.depth = get(laneParam(k, 3));
            l.rate = getInt(laneParam(k, 4)); l.len = std::max(2, std::min(16, getInt(laneParam(k, 5))));
            for (int s = 0; s < 16; ++s) l.step[s] = get(laneParam(k, 6 + s));
        }
    }

    // the beam's place, then the reports
    void screen(int)
    {
        const bool quiet = nowMs() < quietUntil_.load(std::memory_order_relaxed);
        live_.store(eng_->sweep > 0);
        if (eng_->sweep != lastSweep_) { lastSweep_ = eng_->sweep; put(p_beam_at, (float)eng_->sweep); }
        if (quiet) return;                                  // wall clock, as the preset report does
        int sent = 0;
        for (int i = 0; dirtyCount_.load() > 0 && sent < 8 && i < kNumParams; ++i) {
            const int j = reportNext_;
            reportNext_ = (reportNext_ + 1) % kNumParams;
            if (!dirty_[j].exchange(false)) continue;
            dirtyCount_.fetch_sub(1);
            notifyHostParameterChanged(j);
            ++sent;
        }
    }

    // ============================================= worker thread =====================================================
    void loadBuiltIn()
    {
        dsp::WavData w;
        if (!dsp::loadWav(mpc::contentPath("loops.wav"), w) || w.numChannels() < 2 || (int)w.numFrames() < kBuiltIn * kLoopFrames) return;
        std::vector<int16_t> pcm((size_t)kLoopFrames * 2);
        for (int k = 0; k < kBuiltIn; ++k) {
            for (int i = 0; i < kLoopFrames; ++i)
                for (int c = 0; c < 2; ++c)
                    pcm[(size_t)(2 * i + c)] = (int16_t)std::lrintf(clampf(w.channels[(size_t)c][(size_t)(k * kLoopFrames + i)] * 32767.0f, -32767.0f, 32767.0f));
            built_[k] = makeLoop(pcm.data(), kLoopFrames, 32000.0f, 1.0f);
            built_[k]->name = kSourceNames[k + 1];
        }
    }

    void workerLoop()
    {
#if defined(__linux__)
        setpriority(PRIO_PROCESS, (id_t)syscall(SYS_gettid), 10);
#endif
        std::unique_lock<std::mutex> lk(wakeMutex_);
        while (!stop_.load()) {
            lk.unlock();
            workerRound();
            lk.lock();
            wake_.wait_for(lk, std::chrono::milliseconds(25), [this] { return stop_.load(); });
        }
    }
    void workerRound()
    {
        for (auto& r : retired_) delete r.exchange(nullptr);
        if (restored_.load()) {
            for (int j = p_brup; j <= p_brload; ++j) keyLast_[j - p_brup] = get(j);
            for (int k = 0; k < kDecks; ++k) {
                std::string path;
                { std::lock_guard<std::mutex> lk(txt_); path = userPath_[k]; }
                loadUser(k, path);
            }
            bankPath_ = "?";                                 // (the Bank knob's number again, from the path)
            restored_.store(false);
        }
        browserTick();
        banksTick();
        describe();
    }

    void say(int j, std::string& slot, const std::string& s)      // the page re-reads a text when its parameter changes
    {
        { std::lock_guard<std::mutex> lk(txt_); if (slot == s) return; slot = s; }
        set(j, get(j) > 0.5f ? 0.0f : 1.0f);
        mark(j);
    }
    void sayStatus(const std::string& s) { say(p_t_status, status_, s); }

    // read one deck's file; an empty Loop stands for "no sound"
    bool loadUser(int k, const std::string& path)
    {
        fileName_[k].clear();
        if (path.empty()) { delete pending_[k].exchange(new Loop()); return false; }
        std::string found = relocate(path, pluginDir_);
        if (found.empty()) { shelf_.look(pluginDir_); found = shelf_.path(shelf_.find(path)); }   // the plugin was moved
        Loop* s = found.empty() ? nullptr : loadLoop(found);
        if (s) {
            fileName_[k] = fitText(stem(found), 24);
            delete pending_[k].exchange(s);
            sayStatus("Deck " + std::to_string(k + 1) + ": loaded " + fitText(stem(found), 28));
            return true;
        }
        fileName_[k] = std::string(found.empty() ? "Missing: " : "Refused: ") + fitText(baseName(path), 20);
        delete pending_[k].exchange(new Loop());
        sayStatus("Deck " + std::to_string(k + 1) + " " + fileName_[k]);
        return false;
    }
    void describe()
    {
        for (int k = 0; k < kDecks; ++k) {
            std::string s;
            if (get(deckParam(k, f_mode_)) > 0.5f) {
                const int st = eng_->stationNow[k].load();
                const bool idle = !running();
                const float dial = get(deckParam(k, f_tune_));
                const int nr = std::min(15, (int)(dial / 6.25f));
                const int show = idle ? (std::fabs(dial - (nr + 0.5f) * 6.25f) < 2.0f ? nr : -1) : st;
                s = show < 0 ? "static" : kStationNames[show];
            } else {
                const int src = getInt(deckParam(k, f_source_));
                s = src > 0 ? kSourceNames[std::min(src, kBuiltIn)] : fileName_[k].empty() ? std::string("No file yet") : fileName_[k];
            }
            say(p_t_d1 + k, deckText_[k], s);
        }
    }
    bool running() const { return live_.load(); }

    // ----- browser: five lines around the cursor, any of them can be touched -----------------------------------------
    bool pressed(int j)
    {
        const float v = get(j);
        if (std::fabs(v - keyLast_[j - p_brup]) <= 0.25f) return false;
        keyLast_[j - p_brup] = v;
        return nowMs() >= quietUntil_.load();
    }
    void openFolder(const std::string& dir, const std::string& select)
    {
        brDir_ = dir;
        int other = 0;
        list_ = dir.empty() ? listPlaces(pluginDir_) : listFolder(dir, false, &other);
        if (other > 0) sayStatus(std::to_string(other) + " AIFF/MP3/FLAC here: WAV only");
        cursor_ = 0;
        for (size_t i = 0; i < list_.size(); ++i) if (list_[i].path == select) cursor_ = (int)i;
        browserText();
    }
    void browserText()
    {
        const int n = (int)list_.size();
        for (int k = 0; k < kLines; ++k) {
            const int i = cursor_ + k - kLines / 2;
            std::string s;
            if (i >= 0 && i < n) s = list_[(size_t)i].dir ? "[" + fitText(list_[(size_t)i].name, 30) + "]" : fitText(list_[(size_t)i].name, 32);
            if (n == 0 && k == kLines / 2) s = brDir_.empty() ? "(no drives found)" : "(no folders or WAV files)";
            say(p_t_line1 + k, lines_[k], s);
        }
        say(p_t_path, path_, (brDir_.empty() ? std::string("Drives and places") : fitText(brDir_, 34)) + "   " +
                                 std::to_string(n > 0 ? cursor_ + 1 : 0) + "/" + std::to_string(n));
    }
    void loadCursor()
    {
        if (cursor_ < 0 || cursor_ >= (int)list_.size()) return;
        const BrowseEntry e = list_[(size_t)cursor_];
        if (e.dir) { openFolder(e.path, ""); return; }
        loadFile(loadDeck(), e.path);
    }
    int loadDeck() const { return std::max(0, std::min(kDecks - 1, getInt(p_load_to))); }
    void loadFile(int k, const std::string& path)           // a file of yours onto a deck
    {
        std::string before;
        { std::lock_guard<std::mutex> lk(txt_); before = userPath_[k]; }
        // a file that cannot be read leaves the sound that was there
        Audio probe;
        if (!loadWav(path, 0.1f, probe)) { sayStatus("Refused: " + fitText(baseName(path), 30)); return; }
        { std::lock_guard<std::mutex> lk(txt_); userPath_[k] = path; }
        if (loadUser(k, path)) {
            const int f[4] = { f_mode_, f_source_, f_start_, f_end_ };
            const float v[4] = { 0, 0, 0, 100 };
            for (int j = 0; j < 4; ++j) { set(deckParam(k, f[j]), v[j]); mark(deckParam(k, f[j])); }
        } else { std::lock_guard<std::mutex> lk(txt_); userPath_[k] = before; }
    }
    // ----- the Bank knob: a file of the plugin's Banks folder onto the Load To deck; it follows that deck ----------------
    void banksTick()
    {
        const int n = bankKnob_.turned(getInt(p_bank), nowMs() < quietUntil_.load());
        if (n == 0 && shelf_.look(pluginDir_)) mark(p_bank);        // back at None: look for new files
        const int k = loadDeck();
        if (n > 0 && !shelf_.path(n).empty()) loadFile(k, shelf_.path(n));
        if (!bankKnob_.idle()) return;
        std::string used;
        if (getInt(deckParam(k, f_source_)) == 0) { std::lock_guard<std::mutex> lk(txt_); used = userPath_[k]; }
        if (used == bankPath_) return;
        bankPath_ = used;
        const int place = shelf_.find(used);
        if (getInt(p_bank) != place) set(p_bank, (float)place);
        bankKnob_.set(place);
        mark(p_bank);
    }
    void browserTick()
    {
        const int n = (int)list_.size();
        if (pressed(p_brup) && cursor_ > 0) { --cursor_; browserText(); }
        if (pressed(p_brdown) && cursor_ < n - 1) { ++cursor_; browserText(); }
        if (pressed(p_brback) && !brDir_.empty()) {
            const std::string from = brDir_;
            bool place = false;
            for (const BrowseEntry& pl : listPlaces(pluginDir_)) place = place || pl.path == from;
            const size_t k = from.find_last_of('/');
            openFolder(place || k == std::string::npos || k == 0 ? std::string() : from.substr(0, k), from);
        }
        for (int k = 0; k < kLines; ++k)
            if (pressed(p_pick1 + k)) {
                const int i = cursor_ + k - kLines / 2;
                if (i < 0 || i >= (int)list_.size()) continue;
                if (i != cursor_) { cursor_ = i; browserText(); }
                else if (list_[(size_t)i].dir) openFolder(list_[(size_t)i].path, "");
                break;
            }
        if (pressed(p_brload) && get(p_brload) > 0.5f) loadCursor();
        if (get(p_brload) > 0.5f) { set(p_brload, 0); keyLast_[p_brload - p_brup] = 0; mark(p_brload); }
        if (get(p_clearfile) > 0.5f) {
            set(p_clearfile, 0); mark(p_clearfile);
            if (nowMs() >= quietUntil_.load()) {
                const int k = std::max(0, std::min(kDecks - 1, getInt(p_load_to)));
                { std::lock_guard<std::mutex> lk(txt_); userPath_[k].clear(); }
                loadUser(k, "");
                const int p = deckParam(k, f_source_);
                if (getInt(p) == 0) { set(p, kParams[p].def); mark(p); }
                sayStatus("Deck " + std::to_string(k + 1) + ": file cleared");
            }
        }
    }

    // ----------------------------------------------------------------------------------------------------------------
    std::unique_ptr<Engine> eng_;
    std::string pluginDir_;
    Loop* built_[kBuiltIn] = {};
    Loop* user_[kDecks] = {};         // audio thread
    Loop* old_[kDecks] = {};          // audio thread: waiting for its head to let go
    std::atomic<Loop*> pending_[kDecks] = {}, retired_[kDecks] = {};
    std::atomic<bool> hard_{true}, soft_{true}, stop_{false}, restored_{false}, stateLoaded_{false};
    std::atomic<float> wanted_{44100};
    std::atomic<int64_t> quietUntil_{0};
    std::atomic<int> dirtyCount_{0};
    std::atomic<bool> dirty_[kNumParams] = {};
    float sr_ = 0, lastEdit_[kDeckFields] = {}, lastLaneEdit_[kLaneFields] = {}, kept_[kDecks][4] = {}, keyLast_[9] = {};
    int lastDeck_ = 0, lastLane_ = 0, reportNext_ = 0;
    bool refresh_ = true, wasPlaying_ = false, armed_ = true;
    float latchSeen_ = 0, keptLatch_ = 0;
    int lastSweep_ = 0;
    std::atomic<bool> live_{ false };
    Rng rng_;
    // worker
    std::thread worker_;
    std::mutex wakeMutex_, txt_;
    std::condition_variable wake_;
    std::vector<BrowseEntry> list_;
    std::string brDir_, fileName_[kDecks];
    gcbanks::Shelf shelf_{ gcbanks::wav };
    gcbanks::Knob bankKnob_;
    std::string bankPath_;
    int cursor_ = 0;
    // texts, under txt_
    std::string userPath_[kDecks], deckText_[kDecks], status_, path_, lines_[kLines];
};

namespace {
[[maybe_unused]] VstIntPtr beaconzDispatcher(AEffect* e, VstInt32 opcode, VstInt32 index, VstIntPtr value, void* ptr, float opt)
{
    Beaconz* p = e != nullptr && e->object != nullptr ? static_cast<Beaconz*>(static_cast<mpc::Plugin*>(e->object)) : nullptr;
    if (p != nullptr && opcode == effClose) p->stopWorker();
    const bool program = p != nullptr && opcode == effSetProgram;
    if (program) p->beforePick();
    const VstIntPtr r = gc::PresetReporting<Beaconz>::dispatcher(e, opcode, index, value, ptr, opt);
    if (program) p->afterPick();
    return r;
}
}  // namespace

extern "C" MPC_EXPORT AEffect* VSTPluginMain(audioMasterCallback host)
{
    AEffect* e = gc::PresetReporting<Beaconz>::create(host);
    if (e == nullptr) return nullptr;
    e->dispatcher = &beaconzDispatcher;
    if (e->object != nullptr) static_cast<Beaconz*>(static_cast<mpc::Plugin*>(e->object))->startWorker();
    return e;
}
#if defined(__APPLE__)
extern "C" MPC_EXPORT AEffect* main_macho(audioMasterCallback host) { return VSTPluginMain(host); }
#endif
