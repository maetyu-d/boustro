// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Andrea De Murtas

#pragma once

#include <cmath>
#include "Wavetable.h"

namespace galdr {

enum class Wave { saw, square, pulse, triangle, sine, wavetable };

// Polynomial band-limited step: removes the aliasing of hard waveform edges.
inline float polyBlep(float t, float dt) {
    if (t < dt) {
        t /= dt;
        return t + t - t * t - 1.0f;
    }
    if (t > 1.0f - dt) {
        t = (t - 1.0f) / dt;
        return t * t + t + t + 1.0f;
    }
    return 0.0f;
}

struct BlepOsc {
    float phase = 0.0f;

    float next(Wave wave, float dt, float pw, const Wavetable *wt = nullptr, float morph = 0.0f) {
        const float t = phase;
        phase += dt;
        if (phase >= 1.0f)
            phase -= 1.0f;

        switch (wave) {
        case Wave::wavetable:
            if (wt != nullptr)
                return wt->sample(wt->mipForDt(dt), morph, t);
            [[fallthrough]];
        case Wave::saw:
            return 2.0f * t - 1.0f - polyBlep(t, dt);

        case Wave::square:
            pw = 0.5f;
            [[fallthrough]];
        case Wave::pulse: {
            float v = t < pw ? 1.0f : -1.0f;
            v += polyBlep(t, dt);
            float t2 = t - pw;
            if (t2 < 0.0f)
                t2 += 1.0f;
            return v - polyBlep(t2, dt);
        }

        case Wave::triangle:
            return t < 0.5f ? 4.0f * t - 1.0f : 3.0f - 4.0f * t;

        case Wave::sine:
        default:
            return std::sin(t * 6.28318530718f);
        }
    }
};

} // namespace galdr
