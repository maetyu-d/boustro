// SPDX-License-Identifier: GPL-3.0-or-later
GaldrOsc : MultiOutUGen {
    *ar { |freq1=440, wave1=0, uni1=1, det1=12, spread1=0.7, pw1=0.5, morph1=0.5, level1=0.8,
        freq2=440, wave2=0, uni2=1, det2=12, spread2=0.7, pw2=0.5, morph2=0.5, level2=0,
        fm=0, sync=0|
        ^this.multiNew('audio', freq1, wave1, uni1, det1, spread1, pw1, morph1, level1,
            freq2, wave2, uni2, det2, spread2, pw2, morph2, level2, fm, sync)
    }
    init { arg ... controls; inputs = controls; ^this.initOutputs(2, rate) }
}
GaldrSnow : MultiOutUGen {
    *ar { |density=20, size=0.08, pitch=900, spread=0.5, level=0|
        ^this.multiNew('audio', density, size, pitch, spread, level)
    }
    init { arg ... controls; inputs = controls; ^this.initOutputs(2, rate) }
}
