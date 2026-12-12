// SPDX-License-Identifier: GPL-3.0-or-later
// Factory patch values by Andrea De Murtas, adapted from Galdr Presets.h.
[
    [\galdr, (
    )],
    [\galdrBuzzsawWall, (
        osc1Uni: 7, osc1Det: 35, osc1Spread: 0.9, osc1Lvl: 0.9,
        osc2Uni: 5, osc2Semi: 7, osc2Det: 20, osc2Spread: 0.8,
        osc2Lvl: 0.55, noiseLvl: 0.06, driftAmt: 0.2, cutoff: 9000,
        resonance: 0.15, filterDrive: 0.35, attack: 0.003, decay: 0.1,
        sustain: 0.9, release: 0.12, distType: 1, distDrive: 0.55,
        distTone: 7000, tremDepth: 0.85, tremRate: 13, delayMix: 0.12,
        delayTime: 0.38, delayFb: 0.35, revMix: 0.25, revSize: 0.6,
        revPre: 0.03, modSrc1: 5, modDst1: 2, modAmt1: 0.3
    )],
    [\galdrNecroLead, (
        osc1Wave: 1, osc1Lvl: 0.85, subWave: 1, subLvl: 0.4,
        crushBits: 6, crushRate: 6, distType: 3, distDrive: 0.5,
        filterType: 1, cutoff: 6000, resonance: 0.35, delayTime: 0.3,
        delayFb: 0.45, delayMix: 0.3, revMix: 0.3, lfo1Depth: 0.25,
        lfo1Rate: 5.5, voiceMode: 2, glide: 0.06, driftAmt: 0.2,
        modSrc1: 5, modDst1: 2, modAmt1: 0.35
    )],
    [\galdrHowlingSync, (
        voiceMode: 2, glide: 0.08, driftAmt: 0.2, osc1Oct: 1,
        osc1Lvl: 0.9, osc2Lvl: 0, oscSync: 1, fmAmt: 0.2,
        cutoff: 9000, filterDrive: 0.3, distType: 3, distDrive: 0.45,
        lfo1Depth: 0.15, lfo1Rate: 5.5, revMix: 0.35, revSize: 0.7,
        env3A: 0.01, env3D: 0.8, env3S: 0.2, env3R: 0.4,
        modSrc1: 4, modDst1: 9, modAmt1: 0.5
    )],
    [\galdrIronBell, (
        osc1Wave: 4, osc1Lvl: 0.85, osc2Wave: 4, osc2Oct: 1,
        osc2Semi: 7, osc2Lvl: 0, fmAmt: 0.55, driftAmt: 0.1,
        attack: 0.002, decay: 2.5, sustain: 0, release: 2.5,
        fAttack: 0.002, fDecay: 1.2, fSustain: 0, fRelease: 1,
        cutoff: 14000, delayMix: 0.2, delaySync: 5, delayFb: 0.3,
        revMix: 0.45, revSize: 0.85, revShimmer: 0.35, modSrc1: 3,
        modDst1: 9, modAmt1: 0.45
    )],
    [\galdrFrostWhistle, (
        osc1Wave: 4, osc1Oct: 1, osc1Lvl: 0.85, voiceMode: 2,
        glide: 0.05, noiseLvl: 0.05, attack: 0.05, decay: 0.2,
        sustain: 0.8, release: 0.5, lfo1Rate: 5, lfo1Depth: 0.3,
        delayMix: 0.25, delaySync: 5, revMix: 0.4, revSize: 0.8
    )],
    [\galdrTundraBass, (
        voiceMode: 1, osc1Lvl: 0.9, subLvl: 0.8, cutoff: 700,
        fEnvAmt: 0.55, fAttack: 0.003, fDecay: 0.35, fSustain: 0.1,
        fRelease: 0.3, filterDrive: 0.4, distDrive: 0.3, attack: 0.003,
        decay: 0.3, sustain: 0.8, release: 0.15, revMix: 0.1,
        gain: 0.85
    )],
    [\galdrBlackenedBass, (
        voiceMode: 1, osc1Oct: -1, osc1Lvl: 0.9, fmAmt: 0.5,
        crushBits: 10, distType: 3, distDrive: 0.5, cutoff: 1800,
        attack: 0.004, sustain: 0.9, release: 0.2, env3A: 0.01,
        env3D: 0.5, env3S: 0.3, env3R: 0.2, modSrc1: 4,
        modDst1: 9, modAmt1: 0.6, modSrc2: 6, modDst2: 2,
        modAmt2: 0.5, gain: 0.8
    )],
    [\galdrBoneChimes, (
        osc1Wave: 5, osc1Morph: 0.85, osc1Lvl: 0.8, attack: 0.002,
        decay: 0.6, sustain: 0, release: 0.8, cutoff: 9000,
        keytrack: 1, driftAmt: 0.15, delayMix: 0.3, delaySync: 6,
        delayFb: 0.45, revMix: 0.35, modSrc1: 8, modDst1: 5,
        modAmt1: 0.25
    )],
    [\galdrRitualBells, (
        osc1Wave: 1, osc1Oct: 1, osc1Lvl: 0.8, osc2Lvl: 0,
        oscSync: 1, fmAmt: 0.3, attack: 0.002, decay: 1.0,
        sustain: 0, release: 1.2, cutoff: 10000, keytrack: 0.6,
        revMix: 0.5, revSize: 0.9, revShimmer: 0.5
    )],
    [\galdrAshHarpsichord, (
        osc1Wave: 2, osc1PW: 0.12, osc1Lvl: 0.85, attack: 0.001,
        decay: 0.35, sustain: 0.15, release: 0.25, fEnvAmt: 0.4,
        fDecay: 0.25, fSustain: 0, cutoff: 4000, keytrack: 0.7,
        crushBits: 12, crushRate: 2, chorusMix: 0.2, delayMix: 0.15,
        delaySync: 5, revMix: 0.3
    )],
    [\galdrFrostbittenPad, (
        osc1Uni: 5, osc1Det: 18, osc1Spread: 1, osc1Lvl: 0.7,
        osc2Wave: 2, osc2PW: 0.3, osc2Semi: 7, osc2Uni: 3,
        osc2Det: 14, osc2Lvl: 0.5, noiseType: 1, noiseLvl: 0.12,
        driftAmt: 0.25, cutoff: 3500, resonance: 0.25, fEnvAmt: 0.3,
        fAttack: 1.2, fDecay: 2, fSustain: 0.6, fRelease: 2,
        attack: 1.5, decay: 1, sustain: 0.8, release: 2.5,
        chorusMix: 0.5, chorusRate: 0.8, chorusDepth: 0.35, revSize: 0.95,
        revMix: 0.5, revDamp: 0.4, revPre: 0.05, revShimmer: 0.3,
        lfo2Rate: 0.15, lfo2Depth: 0.2, distDrive: 0.2, distMix: 0.6,
        modSrc1: 6, modDst1: 2, modAmt1: 0.4, gain: 0.7
    )],
    [\galdrWinterSigil, (
        osc1Wave: 5, osc1Morph: 0.65, osc1Uni: 5, osc1Det: 15,
        osc1Spread: 1, osc2Wave: 5, osc2Morph: 0.2, osc2Semi: 7,
        osc2Lvl: 0.45, driftAmt: 0.2, cutoff: 5000, attack: 1.0,
        sustain: 0.8, release: 2.5, chorusMix: 0.3, revMix: 0.45,
        revSize: 0.8, revPre: 0.06, revShimmer: 0.4, bzLvl: 0.25,
        bzDensity: 25, bzSize: 0.12, bzPitch: 1200, bzSpread: 0.7,
        env3A: 1.5, env3D: 2, env3S: 0.6, env3R: 2,
        modSrc1: 4, modDst1: 5, modAmt1: 0.3, gain: 0.75
    )],
    [\galdrFrozenChoir, (
        osc1Wave: 5, osc1Morph: 0.3, osc1Uni: 3, osc1Det: 10,
        osc1Spread: 0.8, osc2Wave: 5, osc2Morph: 0.8, osc2Semi: 7,
        osc2Lvl: 0.5, driftAmt: 0.15, filterType: 4, vowel: 0.4,
        cutoff: 1000, resonance: 0.4, attack: 0.8, sustain: 1,
        release: 2, lfo2Rate: 0.1, lfo2Depth: 0.15, revMix: 0.5,
        revSize: 0.85, revPre: 0.06, revShimmer: 0.5, modSrc1: 6,
        modDst1: 4, modAmt1: 0.5, gain: 0.7
    )],
    [\galdrAuroraVeil, (
        osc1Wave: 5, osc1Morph: 0.3, osc1Uni: 5, osc1Det: 14,
        osc1Spread: 1, osc2Wave: 5, osc2Morph: 0.7, osc2Oct: 1,
        osc2Lvl: 0.4, driftAmt: 0.2, attack: 2, sustain: 0.9,
        release: 3.5, lfo2Shape: 0, lfo2Rate: 0.07, chorusMix: 0.4,
        revMix: 0.55, revSize: 0.95, revShimmer: 0.45, modSrc1: 2,
        modDst1: 5, modAmt1: 0.35, modSrc2: 1, modDst2: 7,
        modAmt2: 0.2, gain: 0.7
    )],
    [\galdrFuneralOrgan, (
        osc1Wave: 1, osc1Lvl: 0.7, osc2Wave: 2, osc2PW: 0.3,
        osc2Oct: 1, osc2Lvl: 0.45, subWave: 1, subLvl: 0.5,
        attack: 0.05, sustain: 1, release: 0.4, cutoff: 5000,
        keytrack: 0.3, chorusMix: 0.25, chorusRate: 0.7, revMix: 0.5,
        revSize: 0.9, revPre: 0.05, gain: 0.75
    )],
    [\galdrSpectralMass, (
        osc1Uni: 5, osc1Det: 12, osc1Spread: 0.9, noiseType: 1,
        noiseLvl: 0.1, filterType: 4, vowel: 0.55, cutoff: 1000,
        attack: 1.2, sustain: 1, release: 2.2, lfo2Rate: 0.1,
        revMix: 0.55, revShimmer: 0.6, revSize: 0.9, modSrc1: 6,
        modDst1: 4, modAmt1: 0.6, modSrc2: 2, modDst2: 4,
        modAmt2: 0.15, gain: 0.7
    )],
    [\galdrCavernDrone, (
        osc1Oct: -1, osc1Uni: 7, osc1Det: 25, osc1Spread: 1,
        osc1Lvl: 0.8, osc2Oct: -1, osc2Semi: 7, osc2Uni: 5,
        osc2Det: 18, osc2Lvl: 0.6, subLvl: 0.8, driftAmt: 0.35,
        cutoff: 900, resonance: 0.3, attack: 2, decay: 1,
        sustain: 1, release: 3, distType: 2, distDrive: 0.35,
        distMix: 0.8, revSize: 1, revMix: 0.6, revDamp: 0.2,
        revPre: 0.08, revShimmer: 0.25, lfo2Rate: 0.08, lfo2Depth: 0.35,
        bzLvl: 0.12, bzDensity: 10, bzPitch: 500, gain: 0.75
    )],
    [\galdrPermafrost, (
        osc1Wave: 5, osc1Morph: 1, osc1Oct: -1, osc1Uni: 7,
        osc1Det: 20, osc1Spread: 1, subLvl: 0.6, driftAmt: 0.5,
        cutoff: 1500, attack: 3, sustain: 1, release: 4,
        distType: 2, distDrive: 0.3, distMix: 0.7, revMix: 0.6,
        revSize: 1, revDamp: 0.15, revPre: 0.08, bzGate: 1,
        bzLvl: 0.18, bzDensity: 12, bzPitch: 700, gain: 0.7
    )],
    [\galdrIronThroat, (
        voiceMode: 1, osc1Oct: -2, osc1Uni: 3, osc1Det: 8,
        osc1Lvl: 0.85, subLvl: 0.9, subOct: 1, rmMix: 0.3,
        rmFreq: 55, distType: 3, distDrive: 0.4, cutoff: 900,
        attack: 1.5, sustain: 1, release: 2, revMix: 0.35,
        gain: 0.8
    )],
    [\galdrShriekingGale, (
        noiseLvl: 0.9, osc1Lvl: 0.15, filterType: 2, cutoff: 2500,
        resonance: 0.7, lfo2Shape: 4, lfo2Rate: 8, lfo2Depth: 0.5,
        distType: 1, distDrive: 0.45, rmMix: 0.15, rmFreq: 1800,
        revMix: 0.45, revSize: 0.85, revShimmer: 0.3, attack: 0.4,
        sustain: 1, release: 1.2, tremDepth: 0.3, tremRate: 9
    )],
    [\galdrWhiteout, (
        osc1Lvl: 0, noiseType: 1, noiseLvl: 0.3, bzLvl: 0.8,
        bzDensity: 80, bzSize: 0.25, bzPitch: 2500, bzSpread: 0.9,
        filterType: 2, cutoff: 900, lfo2Rate: 0.06, lfo2Depth: 0.3,
        attack: 2, sustain: 1, release: 3, revMix: 0.5,
        revSize: 0.95
    )],
    [\galdrWolvesInTheWalls, (
        osc1Uni: 3, osc1Det: 10, osc1Lvl: 0.6, noiseType: 1,
        noiseLvl: 0.2, filterType: 4, vowel: 0.3, cutoff: 1000,
        resonance: 0.5, lfo2Shape: 4, lfo2Rate: 2.5, rmMix: 0.15,
        rmFreq: 90, attack: 0.4, sustain: 1, release: 1.5,
        revMix: 0.45, revPre: 0.04, modSrc1: 2, modDst1: 4,
        modAmt1: 0.5, modSrc2: 8, modDst2: 1, modAmt2: 0.03
    )],
    [\galdrFrostStatic, (
        osc1Wave: 1, osc1Oct: -1, osc1Lvl: 0.3, noiseLvl: 0.5,
        crushBits: 5, crushRate: 14, rmMix: 0.4, rmFreq: 1200,
        filterType: 2, cutoff: 500, lfo2Shape: 4, lfo2Rate: 6,
        attack: 0.01, sustain: 1, release: 0.8, delayMix: 0.3,
        delayFb: 0.6, delaySync: 7, revMix: 0.25, modSrc1: 2,
        modDst1: 11, modAmt1: 0.4
    )],
    [\galdrCourtOfIcicles, (
        arpMode: 1, arpOct: 2, arpRate: 5, arpGate: 0.55,
        osc1Wave: 5, osc1Morph: 0.6, osc1Lvl: 0.85, attack: 0.002,
        decay: 0.3, sustain: 0.2, release: 0.3, cutoff: 8000,
        keytrack: 0.8, driftAmt: 0.1, delayMix: 0.3, delaySync: 6,
        delayFb: 0.45, revMix: 0.35, revShimmer: 0.3
    )],
    [\galdrBlastFurnace, (
        arpMode: 4, arpOct: 3, arpRate: 7, arpGate: 0.9,
        osc1Uni: 5, osc1Det: 25, osc1Spread: 0.8, osc1Lvl: 0.9,
        distType: 1, distDrive: 0.6, cutoff: 6000, fEnvAmt: 0.3,
        fDecay: 0.12, fSustain: 0.2, attack: 0.001, decay: 0.15,
        sustain: 0.6, release: 0.1, revMix: 0.2, gain: 0.78
    )],
    [\galdrDoomProcession, (
        arpMode: 5, arpRate: 2, arpGate: 0.95, osc1Oct: -1,
        osc1Uni: 5, osc1Det: 15, osc1Lvl: 0.9, subLvl: 0.5,
        distDrive: 0.35, cutoff: 2500, attack: 0.01, sustain: 0.9,
        release: 0.4, tremDepth: 0.4, tremSync: 7, revMix: 0.4,
        revSize: 0.8, gain: 0.78
    )]
]
