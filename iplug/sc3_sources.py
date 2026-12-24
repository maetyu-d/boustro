"""Private state adapters for the bundled sc3-plugins sources."""
from pathlib import Path
import os,re

src=Path(os.getenv("SC3_SRC","build/sc3-upstream"))/"source"
dst=Path("build/sc3-state")
dst.mkdir(exist_ok=True)
fields={
    "CrossoverDistortion":"mAmp mSmooth mRfade",
    "SmoothDecimator":"mAccum mBufferPos mBuffer",
    "Decimator":"mCount mLastOut",
    "Disintegrator":"mLastInput mActive stream",
    "MdaPiano":"prevgate note cpos voice.delta voice.frac voice.pos voice.end voice.loop voice.env voice.dec voice.ff voice.f0 voice.f1 voice.outl voice.outr cdep width trim comb"
}
for module in ("DistortionUGens","MdaUGens"):
    text=(src/module/(module+".cpp")).read_text()
    text=text.replace('#include "SC_PlugIn.h"','#include "DaisyState.hpp"')
    text=text.replace("ft = inTable;","ft = inTable; largeDSP::mapping.connect();")
    # SmoothDecimator's eight samples need no heap allocation.
    text=text.replace("float *mBuffer;","float mBuffer[8];")
    text=text.replace("unit->mBuffer = (float*)RTAlloc(unit->mWorld, 8 * sizeof(float));","Clear(8,unit->mBuffer);")
    text=text.replace("RTFree(unit->mWorld,unit->mBuffer);","")
    text=text.replace("bool mActive;", "bool mActive; uint32_t stream;")
    text=text.replace("unit->mActive = false;","unit->mActive = false; unit->stream=largeDSP::mapping.bank?(unit->mParent->mRGen->trand()|1u):0;")
    text=text.replace("rand() < prob*RAND_MAX","(unit->stream ? int(unit->stream=(1664525u*unit->stream+1013904223u)|1u)&RAND_MAX : rand()) < prob*RAND_MAX")
    # The private reader validates table and comb positions before restoring.
    for kind,(name,members) in enumerate(fields.items(),45):
        if (module=="MdaUGens")!=(name=="MdaPiano"):continue
        text,n=re.subn(r"(struct "+name+r"\s*: public Unit\s*\{)",r"\1\n  largeDSP::Clock history;",text)
        assert n==1
        text,n=re.subn(r"\b("+name+r"_next\(unit,\s*1\);)",r"unit->history={};\n  \1\n  unit->history={};",text)
        assert n==1
        args=["unit->"+key for key in members.split()]
        if name=="MdaPiano":
            text=text.replace("float *comb, cdep","float comb[256], cdep")
            text=re.sub(r"unit->comb = \(float\*\)RTAlloc[^;]+;","",text)
            text=text.replace("RTFree(unit->mWorld, unit->comb);","(void)unit;").replace("if(unit->comb)","")
        call=f"\n  daisyState::tick<{kind}>(unit,unit->history,inNumSamples,"+",".join(args)+");"
        text,n=re.subn(r"(void "+name+r"_next\([^;{}]+\)\s*\{)",lambda m:m[1]+call,text)
        assert n==1
    (dst/(module+".cpp")).write_text(text)
