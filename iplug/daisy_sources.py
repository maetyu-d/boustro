"""Generate private-server wrappers with explicit, versioned numerical fields."""
from pathlib import Path
import os,re,shutil

root=Path(os.getenv("PORTED_SRC","build/ported-upstream"))
dst=Path("build/daisy-state")
src=dst/"Source"
shutil.copytree(root/"DaisySP/Source",src,dirs_exist_ok=True)
# Only the staged copy exposes DSP internals. Do not change the upstream checkout.
for file in src.rglob("*.h"):
    if file.stem not in ("analogsnaredrum","analogbassdrum","stringvoice","KarplusString","dust","blosc","formantosc","variablesawosc","variableshapeosc","vosim","zoscillator","harmonic_osc","oscillatorbank","svf","dcblock","tone","crossfade","delayline"):continue
    text=file.read_text()
    if file.stem in ("analogsnaredrum","stringvoice","KarplusString","dust"):
        text=text.replace("private:", """public:
    uint32_t stream=0;
    int draw(){
        if(!stream)return rand();
        stream^=stream<<13;stream^=stream>>17;stream^=stream<<5;
        return int(stream & 0x7fffffff);
    }""",1)
    file.write_text(text.replace("private:","public:").replace("rand() * kRandFrac","draw() * kRandFrac"))
for file in ("Drums/analogsnaredrum","PhysicalModeling/stringvoice","PhysicalModeling/KarplusString"):
    path=src/(file+".cpp")
    text=path.read_text()
    assert text.count("rand()")==1
    path.write_text(text.replace("rand()","draw()"))
# Only the low twelve bits address the oscillator's circular buffer.
path=src/"Synthesis/blosc.cpp"
path.write_text(path.read_text().replace("iota_++;","iota_=(iota_+1)&4095;"))

units={
"BLOsc":("Synthesis/blosc","blosc","rec0 rec1 vec0 vec1 vec2 freq amp pw iota"),
"HarmonicOsc":("","harmosc","phase frequency amplitude newamplitude recalc first_harmonic_index"),
"NeoFormant":("Synthesis/formantosc","formantosc","carrier_phase formant_phase next_sample carrier_frequency formant_frequency phase_shift ps_inc"),
"NeoVarSawOsc":("Synthesis/variablesawosc","varsawosc","phase next_sample previous_pw high frequency pw waveshape"),
"OscBank":("Synthesis/oscillatorbank","oscbank","phase next_sample segment gain registration unshifted_registration frequency saw_8_gain saw_4_gain saw_2_gain saw_1_gain recalc recalc_gain"),
"VarShapeOsc":("Synthesis/variableshapeosc","varshapeosc","enable_sync master_phase slave_phase next_sample previous_pw high master_frequency slave_frequency pw waveshape"),
"VosimOsc":("Synthesis/vosim","vosim","carrier_phase formant_1_phase formant_2_phase carrier_frequency formant_1_frequency formant_2_frequency carrier_shape"),
"ZOsc":("Synthesis/zoscillator","zosc","carrier_phase discontinuity_phase formant_phase next_sample carrier_frequency formant_frequency carrier_shape shape_new mode mode_new"),
"AnalogBassDrum":("Drums/analogbassdrum","bd","accent f0 tone decay attack_fm_amount self_fm_amount trig sustain pulse_remaining_samples fm_pulse_remaining_samples pulse pulse_height pulse_lp fm_pulse_lp retrig_pulse lp_out tone_lp sustain_gain phase"),
"AnalogSnareDrum":("Drums/analogsnaredrum","sd","f0 tone accent snappy decay sustain trig pulse_remaining_samples pulse pulse_height pulse_lp noise_envelope sustain_gain phase"),
"StringVoice":("PhysicalModeling/stringvoice","stringvoice","sustain trig f0 brightness damping density accent aux remaining_noise_samples"),
}
for kind,(name,(source,member,state)) in enumerate(units.items(),34):
    folder=root/"plugins"/name
    header=(folder/(name+".hpp")).read_text()
    fields=list(dict.fromkeys(re.findall(r"m_\w+_past",header)))
    deps=[source] if source else []
    def add(prefix,keys):
        fields.extend(prefix+"."+key+"_" for key in keys.split())
    add(member,state)
    streams=[]
    if "dcblocker" in header:
        add("dcblocker","input output")
        deps.append("Utility/dcblock")
    def svf(path):
        add(path,"fc res drive freq damp notch low high band peak input out_low out_high out_band out_peak out_notch pre_drive")
    if kind>=42:deps.append("Filters/svf")
    if member=="bd":svf("bd.resonator_")
    if member=="sd":
        for i in range(5):svf(f"sd.resonator_[{i}]")
        svf("sd.noise_filter_")
        streams=["sd"]
    if member=="stringvoice":
        deps+=["PhysicalModeling/KarplusString","Filters/tone","Utility/dcblock","Dynamics/crossfade"]
        svf("stringvoice.excitation_filter_")
        add("stringvoice.dust_","density")
        s="stringvoice.string_"
        streams=["stringvoice","stringvoice.dust_",s]
        add(s,"frequency non_linearity_amount brightness damping dispersion_noise curved_bridge src_phase out_sample")
        add(s+".dc_blocker_","input output")
        add(s+".iir_damping_filter_","prevout freq c1 c2")
        add(s+".crossfade_","pos")
        for line in ("string_","stretch_"):fields.append(s+"."+line)
    if member in ("bd","sd","stringvoice"):
        path=src/(source+".cpp")
        path.write_text(path.read_text().replace(name+"::","daisysp::"+name+"::"))
    header=header.replace("public:", "public:\n  largeDSP::Clock history{};",1)
    (dst/(name+".hpp")).write_text('#include "LargeDSP.hpp"\n'+header)
    cpp=(folder/(name+".cpp")).read_text()
    seed="".join(f"if(largeDSP::mapping.bank){s}.stream=mParent->mRGen->trand()|1u;\n" for s in streams)
    cpp=cpp.replace("next(1);",seed+"next(1); history={};").replace("ft = inTable;","ft = inTable; largeDSP::mapping.connect();")
    call=f"\n  daisyState::tick<{kind}>(this,history,nSamples,"
    call+=",\n    ".join(fields+[s+".stream" for s in streams])+");"
    signature="::next(int nSamples) {"
    assert cpp.count(signature)==1 and "history={}" in cpp
    cpp=cpp.replace(signature,signature+call)
    cpp='#include "DaisyState.hpp"\n'+cpp
    cpp+='\n'+"".join(f'#include "{dep}.cpp"\n' for dep in deps)
    (dst/(name+".cpp")).write_text(cpp)
    print(name)
