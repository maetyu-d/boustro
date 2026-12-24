// SPDX-License-Identifier: GPL-3.0-or-later
// Galdr DSP copyright (C) 2026 Andrea De Murtas. Adapted for scsynth.
#include "Oscillator.h"
#include "SC_PlugIn.h"
#include <array>
#include <new>

static InterfaceTable *ft;
using galdr::BlepOsc;
using galdr::Wave;

#ifdef BOUSTRO_STATE
#include "PluginCheckpoint.hpp"
#endif
struct GaldrOsc : Unit {
#ifdef BOUSTRO_STATE
    StateClock clock;
#endif
    BlepOsc phases[2][7], mod;
};

struct Stack {
    Wave wave;
    int count;
    float step, width, morph, level;
    float steps[7], left[7], right[7];

    Stack(GaldrOsc *unit, int k) {
        step = std::clamp(IN0(k), 0.01f, .45f * static_cast<float>(SAMPLERATE)) / SAMPLERATE;
        wave = static_cast<Wave>(static_cast<int>(std::clamp(IN0(k + 1), 0.f, 5.f)));
        count = static_cast<int>(std::clamp(IN0(k + 2), 1.f, 7.f));
        float cents = std::clamp(IN0(k + 3), 0.f, 100.f);
        float spread = std::clamp(IN0(k + 4), 0.f, 1.f);
        width = std::clamp(IN0(k + 5), .05f, .95f);
        morph = std::clamp(IN0(k + 6), 0.f, 1.f);
        level = std::clamp(IN0(k + 7), 0.f, 1.f);
        float norm = level / std::sqrt(static_cast<float>(count));
        for (int i = 0; i < count; ++i) {
            float pos = count == 1 ? 0.f : 2.f * i / (count - 1) - 1.f;
            steps[i] = step * std::exp2(pos * cents / 1200.f);
            float angle = (1.f + pos * spread) * 0.7853981634f;
            left[i] = norm * std::cos(angle);
            right[i] = norm * std::sin(angle);
        }
    }
    void mix(BlepOsc *osc, const galdr::Wavetable &table, float fm, float &l, float &r) const {
        if (level <= 0.0001f)
            return;
        for (int i = 0; i < count; ++i) {
            float s = osc[i].next(wave, std::min(.45f, steps[i] * fm), width, &table, morph);
            l += s * left[i];
            r += s * right[i];
        }
    }
};

static void GaldrOsc_next(GaldrOsc *unit, int frames) {
#ifdef BOUSTRO_STATE
    checkpoint(unit, frames, 1, 15, [&](float *v, bool read){
        for(auto &bank:unit->phases)for(auto &osc:bank)moveValue(v,osc.phase,read);
        moveValue(v,unit->mod.phase,read);
    });
#endif
    const auto &table = galdr::Wavetable::global();
    Stack a(unit, 0), b(unit, 8);
    float depth = std::clamp(IN0(16), 0.f, 1.f);
    bool sync = IN0(17) >= 0.5f;
    for (int i = 0; i < frames; ++i) {
        float fm = 1.f, l = 0.f, r = 0.f;
        if (sync || depth > 0.0001f) {
            float prev = unit->mod.phase;
            float m = unit->mod.next(b.wave, b.step, b.width, &table, b.morph);
            if (sync && unit->mod.phase < prev)
                for (auto &osc : unit->phases[0])
                    osc.phase = 0.f;
            fm = std::max(.02f, 1.f + 3.f * depth * m);
        }
        a.mix(unit->phases[0], table, fm, l, r);
        b.mix(unit->phases[1], table, 1.f, l, r);
        OUT(0)[i] = l;
        OUT(1)[i] = r;
    }
}
static void GaldrOsc_Ctor(GaldrOsc *unit) {
#ifdef BOUSTRO_STATE
    unit->clock={};
#endif
    new (&unit->mod) BlepOsc{};
    for (auto &bank : unit->phases)
        for (auto &osc : bank)
            new (&osc) BlepOsc{unit->mParent->mRGen->frand()};
    SETCALC(GaldrOsc_next);
    GaldrOsc_next(unit, 1);
}

// Blizzard.h's 48 Hann-windowed, pole-pair noise grains. Storage belongs to the note.
struct Grain {
    int left;
    float phase, inc, b1, b2, gain, z1, z2, panL, panR;
};
struct GaldrSnow : Unit {
    Grain grain[48];
#ifdef BOUSTRO_STATE
    StateClock clock;
    RGen random;
#endif
};
static void GaldrSnow_next(GaldrSnow *unit, int frames) {
#ifdef BOUSTRO_STATE
    auto &rng=enabled?unit->random:*unit->mParent->mRGen;
    checkpoint(unit,frames,2,486,[&](float *v,bool read){
        for(auto &g:unit->grain){
            float left=float(g.left);moveValue(v,left,read);
            if(read)g.left=int(left);
            for(float *f:{&g.phase,&g.inc,&g.b1,&g.b2,&g.gain,&g.z1,&g.z2,&g.panL,&g.panR})
                moveValue(v,*f,read);
        }
        // Store each 32-bit word as two exactly representable 16-bit integers.
        for(auto *word:{&rng.s1,&rng.s2,&rng.s3}){
            float hi=*word>>16,lo=*word&65535;
            moveValue(v,hi,read);moveValue(v,lo,read);
            if(read)*word=(uint32_t(hi)<<16)|uint32_t(lo);
        }
    });
#else
    auto &rng = *unit->mParent->mRGen;
#endif
    float sr = SAMPLERATE, prob = std::clamp(IN0(0), 0.f, 200.f) / sr;
    float size = std::clamp(IN0(1), .01f, .5f), pitch = std::clamp(IN0(2), 100.f, 8000.f);
    float spread = std::clamp(IN0(3), 0.f, 1.f), level = std::clamp(IN0(4), 0.f, 1.f);
    if (level < .001f) {
        ClearUnitOutputs(unit, frames);
        return;
    }
    for (int i = 0; i < frames; ++i) {
        if (rng.frand() < prob)
            for (auto &g : unit->grain)
                if (g.left == 0) {
                    g.left = std::max(16, static_cast<int>(sr * size * (.5f + rng.frand())));
                    g.inc = 1.f / g.left;
                    g.phase = g.z1 = g.z2 = 0;
                    float f = std::clamp(pitch * std::exp2(rng.frand2() * spread * 2), 40.f, sr * .45f);
                    float pole = std::exp(-3.14159265f * f / (12 * sr));
                    g.b1 = 2 * pole * std::cos(6.2831853f * f / sr);
                    g.b2 = pole * pole;
                    g.gain = 2 * (1 - pole);
                    float angle = (1 + rng.frand2() * spread) * .78539816f;
                    g.panL = .7f * std::cos(angle);
                    g.panR = .7f * std::sin(angle);
                    break;
                }
        float l = 0, r = 0;
        for (auto &g : unit->grain)
            if (g.left > 0) {
                float y = g.b1 * g.z1 - g.b2 * g.z2 + rng.frand2() * g.gain;
                g.z2 = g.z1;
                g.z1 = y;
                float s = y * (.5f - .5f * std::cos(g.phase * 6.2831853f));
                g.phase += g.inc;
                --g.left;
                l += s * g.panL;
                r += s * g.panR;
            }
        OUT(0)[i] = l * level;
        OUT(1)[i] = r * level;
    }
}
static void GaldrSnow_Ctor(GaldrSnow *unit) {
#ifdef BOUSTRO_STATE
    unit->clock={};
    if(enabled)unit->random.init(unit->mParent->mRGen->trand());
#endif
    for (auto &grain : unit->grain)
        grain = {};
    SETCALC(GaldrSnow_next);
    GaldrSnow_next(unit, 1);
}
PluginLoad(Galdr) {
    ft = inTable;
#ifdef BOUSTRO_STATE
    DefinePlugInCmd("boustroState1",stateCommand,nullptr);
#endif
    (void)galdr::Wavetable::global(); // Build all mip levels before the realtime thread starts.
    DefineSimpleUnit(GaldrOsc);
    DefineSimpleUnit(GaldrSnow);
}
