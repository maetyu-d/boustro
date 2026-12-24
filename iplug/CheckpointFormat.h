#pragma once
// Version one OSC record sizes including the unit's checkpoint sequence.
constexpr bool isFilter(int kind){
    return kind>=64 && kind<64*32769 && kind%64<36;
}
constexpr int unitWords(int kind){
    switch(kind){
        case 1:return 16;  // GaldrOsc
        case 2:return 487; // GaldrSnow
        case 3:return 618; // GutterSynth
        case 4:return 31;  // AnalogChew
        case 5:return 153; // AnalogLoss at 48 kHz
        case 6:return 53; // Resonator
        default:return isFilter(kind)?34:0;
    }
}
