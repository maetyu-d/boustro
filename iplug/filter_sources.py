"""Instrument named scalar fields in SuperCollider 3.14.1 FilterUGens."""
import re, os, hashlib
from pathlib import Path
import subprocess
source = Path(os.getenv("SC_FILTERS","build/StockFilters.cpp"))
if source.exists() or "SC_FILTERS" in os.environ:
    src = source.read_bytes()
else:
    root = Path(os.getenv("SC_INCLUDE","build/sc314-headers/include")).resolve().parent
    src = subprocess.check_output(["git","-C",str(root),"show","HEAD:server/plugins/FilterUGens.cpp"])
if hashlib.sha256(src).hexdigest() != "14f778e73fa08bf33335dacb8188c31069bd5a088724e08658ac8fa44b071951":
    raise ValueError("Expected SuperCollider 3.14.1 FilterUGens.cpp")
text=src.decode()
names="""LeakDC LPF HPF RLPF RHPF BPF BRF MidEQ Resonz Ringz Lag Lag2 Lag3
LagUD Lag2UD Lag3UD OnePole OneZero Integrator Decay Decay2 TwoPole APF TwoZero
LPZ1 HPZ1 HPZ2 BPZ2 BRZ2 LPZ2 Delay1 Delay2 Slope Slew FOS SOS""".split()
code=['''
#define BOUSTRO_FILTER
#include "PluginCheckpoint.hpp"
template<class T> void filterField(float *&p, T &value, bool read){
    double d=value;
    uint64_t bits;
    if(read){
        bits=uint64_t(p[0])|(uint64_t(p[1])<<22)|(uint64_t(p[2])<<44);
        memcpy(&d,&bits,8);value=T(d);
    }else{
        memcpy(&bits,&d,8);
        p[0]=bits&4194303;p[1]=(bits>>22)&4194303;p[2]=bits>>44;
    }
    p+=3;
}
''']
for i,name in enumerate(names):
    body=re.search(r"struct "+name+r" : public Unit \{([^}]+)\};",text)[1]
    fields=re.sub(r"\b(double|float)\b","",body).replace(";",",").split(",")
    fields=[x.strip() for x in fields if x.strip()]
    assert len(fields)<=10 and all(x.isidentifier() for x in fields)
    args="".join("filterField(p,u->"+x+",read);" for x in fields)
    code.append(f"""
struct Saved{name}: {name} {{
    StateClock clock;
    UnitCalcFunc process;
    static void next(Unit *base,int n){{
        auto *u=static_cast<Saved{name}*>(base);
        int step=u->mCalcRate==calc_BufRate?u->mWorld->mBufLength:n;
        checkpoint(u,step,64+64*int(u->mParentIndex)+{i},33,[&](float *p,bool read){{
            if(!read)std::fill_n(p,33,0.f);
            {args}
        }});
        u->mCalcFunc=u->process;u->process(u,n);
        u->process=u->mCalcFunc;u->mCalcFunc=next;
    }}
    static void init(Unit *base){{
        auto *u=static_cast<Saved{name}*>(base);
        {name}_Ctor(u);
        if(enabled&&u->mParentIndex>=0&&u->mCalcRate!=calc_ScalarRate){{
            u->clock={{24000,0}};u->process=u->mCalcFunc;u->mCalcFunc=next;
        }}
    }}
}};
""")
    text=text.replace(f"DefineSimpleUnit({name});",f'(*ft->fDefineUnit)("{name}",sizeof(Saved{name}),Saved{name}::init,nullptr,0);')
text=text.replace("PluginLoad(Filter)", "".join(code)+"\nPluginLoad(Filter)").replace("ft = inTable;",'ft = inTable; DefinePlugInCmd("boustroFilters1",stateCommand,nullptr);')
Path("build/NativeFilters.cpp").write_text(text)

Path("build/filter_cases.inc").write_text("".join(
    f'check<Saved{name}>({i},"{name}");\n' for i,name in enumerate(names)))
