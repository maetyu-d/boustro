"""Adapt SC 3.14.1 DSP source. Only numerical histories enter the shared bank."""
from pathlib import Path
import hashlib, os, re, subprocess, zipfile

def source(module,digest):
    path=Path(os.getenv("SC_PLUGINS","build"))/(module+".cpp")
    root=Path(os.getenv("SC_INCLUDE","build/sc314-headers/include")).resolve().parent
    data=path.read_bytes() if path.exists() else subprocess.check_output(
        ["git","-C",str(root),"show","HEAD:server/plugins/"+path.name])
    if hashlib.sha256(data).hexdigest()!=digest: raise ValueError(path)
    return data.decode()

def generate(text,module,types,offset):
    code=['#include "LargeDSP.hpp"']
    for kind,name in enumerate(types,offset):
        if offset==1:
            fields=re.search("struct "+name+r" : public Unit \{([^}]+)",text)[1]
            names=re.findall(r"float (\w+)",fields)
            assert len(names)>=32
            count="+".join("sizeof(u->"+x+")" for x in names)
            count="int(("+count+")/sizeof(float))"
            history="".join("move(&u->"+x+",sizeof(u->"+x+"));" for x in names)
            registration="DefineSimpleUnit("+name+");"
            dtor="nullptr"
        else:
            # A ramp starts at the last computed value, including float rounding.
            # Keep the cursor implicit in the block/age match, never import indices.
            fields=["m_dsamp","m_delaytime"]
            guard="p[0]<"+name+"::minDelaySamples||p[0]>u->m_fdelaylen"
            if not name.startswith("Delay"):
                fields+=["m_feedbk","m_decaytime"]
                guard+="||std::abs(p[2])>1.f"
            count=f"u->m_dlybuf?int(u->m_idelaylen)+{len(fields)}:0"
            history="if(read&&("+guard+"))return false;\n"
            history+="".join(f"move(&u->{field},sizeof(float));" for field in fields)
            history+="""auto used=std::min<long>(u->m_idelaylen,std::max<long>(0,u->m_iwrphase));
            move(u->m_dlybuf,used*sizeof(float));
            if(!read)std::fill_n(p,u->m_idelaylen-used,0.f);
            return true;"""
            registration="DefineDelayUnit("+name+");"
            dtor="(UnitDtorFunc)&DelayUnit_Dtor"
        code.append(f"""
struct Large{name}: {name} {{
    largeDSP::Clock timer;
    UnitCalcFunc process;
    static void next(Unit *base,int n){{
        auto *u=static_cast<Large{name}*>(base);
        u->timer.tick(n,{{u->mParent->mNode.mID,u->mParentIndex,{kind},u->mBufLength,0,{count}}},
          [&](float *p,bool read){{
            auto move=[&](void *data,size_t bytes){{
                if(read)memcpy(data,p,bytes);else memcpy(p,data,bytes);
                p+=bytes/sizeof(float);
            }};
            {history}
          }});
        u->mCalcFunc=u->process;u->process(u,n);
        u->process=u->mCalcFunc;u->mCalcFunc=next;
    }}
    static void init(Unit *base){{
        auto *u=static_cast<Large{name}*>(base);
        {name}_Ctor(u);
        if(largeDSP::mapping.bank&&u->mCalcRate==calc_FullRate){{
            u->timer={{}};u->process=u->mCalcFunc;u->mCalcFunc=next;
        }}
    }}
}};
""")
        assert registration in text
        text=text.replace(registration,f'(*ft->fDefineUnit)("{name}",sizeof(Large{name}),Large{name}::init,{dtor},0);')
    text=text.replace("PluginLoad(","\n".join(code)+"\nPluginLoad(").replace("ft = inTable;", "ft = inTable; largeDSP::mapping.connect();")
    Path("build/Large"+module+".cpp").write_text(text)

generate(source("ReverbUGens","c3cebdf729874c7a8bfc3d449238c87dc23aa02cfe2a9fffefcd1c6a49362fe4"),"ReverbUGens",["FreeVerb","FreeVerb2"],1)
delay=source("DelayUGens","688a76b94948d120f6ff6ddcebca9ea353a157d638ad73bdbd2d5bb4e51b455f")
delay=delay.replace("#include <boost/align/is_aligned.hpp>","#ifdef NOVA_SIMD\n#include <boost/align/is_aligned.hpp>\n#endif")
generate(delay,"DelayUGens",[x+y for x in ["Delay","Comb","Allpass"] for y in "NLC"],3)

# Analysis, overlap-add synthesis and frozen spectral magnitudes.
for module,digest in [
    ("FFTInterfaceTable","011d4793c9e16deb45450349b33ae329230de6b568d848280d54589c8fc0f3c2"),
    ("PartitionedConvolution","c5cb4776efe2af777e2977ed0b83fed60c79e0877d5c96a1bb7f4e0ade95ca9c"),
    ("FFT_UGens","fe38c3b6217fe4e7dab58a276a1ecfdfbe6ccf8d02e78d07331a9287e14838de"),
    ("PV_UGens","91d6add4f274b5a8337ed4147ebaa8bcd8864e859c386cc7c907149e977542a5")]:
    text=source(module,digest)
    if module in ("FFT_UGens","PV_UGens"):
        text='#include "LargeDSP.hpp"\n'+text
        init="initFFT" if module=="FFT_UGens" else "initPV"
        signature=f"void {init}(InterfaceTable* inTable) {{"
        assert signature in text
        text=text.replace(signature,signature+'\n    largeDSP::mapping.connect();')
        for name,kind,field in ([("FFT",12,"m_inbuf"),("IFFT",13,"m_olabuf")] if module=="FFT_UGens" else [("PV_MagFreeze",14,"m_mags")]):
            start=text.index("{",text.index("struct "+name+" :"))+1
            text=text[:start]+"\n    largeDSP::Clock timer;"+text[start:]
            ctor=f"void {name}_Ctor({name}* unit) {{"
            text=text.replace(ctor,ctor+"\n    unit->timer={};")
            pos=re.search(r"void "+name+r"_next\([^;]+?\) \{",text).end()
            extra="" if kind!=14 else """
            if(read){unit->m_dc=p[count];unit->m_nyq=p[count+1];}
            else {p[count]=unit->m_dc;p[count+1]=unit->m_nyq;}"""
            count="unit->m_audiosize" if kind!=14 else "unit->m_numbins"
            text=text[:pos]+f"""
    if(unit->{field}){{
        int count={count};
        unit->timer.tick(FULLBUFLENGTH,{{unit->mParent->mNode.mID,unit->mParentIndex,{kind},FULLBUFLENGTH,0,count+{2 if kind==14 else 0}}},
          [&](float *p,bool read){{
            if(read)memcpy(unit->{field},p,count*sizeof(float));
            else memcpy(p,unit->{field},count*sizeof(float));{extra}
        }});
    }}
"""+text[pos:]
    Path("build/Large"+module+".cpp").write_text(text)

jp_root=Path(os.getenv("JP_SRC","build/JP-source"))
if "JP_SRC" not in os.environ:
    with zipfile.ZipFile("examples/synthdefs/effects/JPverb-source.zip") as z:
        for file in ["JPverbRaw.cpp","include/jprev.h","include/faust/dsp/dsp.h",
                     "include/faust/gui/UI.h","include/faust/gui/meta.h","include/faust/misc.h"]:
            dst=jp_root/file
            dst.parent.mkdir(parents=True,exist_ok=True)
            dst.write_bytes(z.read(file))
jp=jp_root/"JPverbRaw.cpp"
if hashlib.sha256(jp.read_bytes()).hexdigest()!="f8592318590ba729f4b1500ef5913519d0f0f26890942446499c5d077df5215b":
    raise ValueError("Unexpected JPverb source")
text=jp.read_text()
fields=re.findall(r"float\s+(f\w+)\[(\d+)\];",text[text.index("class mydsp"):text.index("virtual void metadata")])
assert sum(int(size) for name,size in fields)==561412
history="".join("move("+name+",sizeof("+name+"));\n" for name,size in fields)
pos=text.index("virtual void metadata")
text=text[:pos]+"""
    void history(float *p,bool read){
        auto move=[&](float *data,size_t bytes){
            if(read)memcpy(data,p,bytes);else memcpy(p,data,bytes);
            p+=bytes/sizeof(float);
        };
"""+history+"""
    }
"""+text[pos:]
text='#include "LargeDSP.hpp"\n'+text.replace("struct Faust : public Unit\n{","struct Faust : public Unit\n{\n    largeDSP::Clock timer;")
pos=text.index("{",text.index("void Faust_Ctor(Faust* unit)"))+1
text=text[:pos]+"\n    unit->timer={};"+text[pos:]
text=text.replace("    unit->mDSP->compute(", """    unit->timer.tick(inNumSamples,{unit->mParent->mNode.mID,unit->mParentIndex,15,unit->mBufLength,0,561412},
        [&](float *p,bool read){unit->mDSP->history(p,read);});
    unit->mDSP->compute(""")
text=text.replace("    ft = inTable;","    ft = inTable; largeDSP::mapping.connect();")
Path("build/LargeJPverbRaw.cpp").write_text(text+'\nextern "C" int server_type(){return sc_server_scsynth;}\n')

# Nathan Ho's NHHall. The host reconstructs the immutable configuration and
# advances the circular cursors by processing exactly the same number of frames.
with zipfile.ZipFile("examples/synthdefs/effects/NHHall-source.zip") as z:
    header=z.read("nh_hall.hpp").decode()
    wrapper=z.read("NHHall.cpp").decode()
for filename,blob in [(header,"d3e0d3f12d7b4af7290c154225341721d5fd7fb3"),(wrapper,"5719a2aef1c2b233ae68c75bbb61f37459b6187e")]:
    data=filename.encode()
    if hashlib.sha1(b"blob "+str(len(data)).encode()+b"\0"+data).hexdigest()!=blob:
        raise ValueError("Unexpected NHHall source")
pos=header.index("class NHHall {")
header=header[:pos].replace("private:","private:\n    template<class> friend class NHHall;")+header[pos:]
header=header.replace("    Stereo process(Stereo in) {", """
    int historySize() const {
        int size=41;
        auto add=[&](auto &lines){for(auto &line:lines)size+=line.m_size;};
        add(m_early_allpasses);add(m_early_delays);add(m_late_variable_allpasses);
        add(m_late_allpasses);add(m_late_delays);
        return size;
    }
    void history(float *p,bool read){
        if(read){
            auto word=[](float x){return uint32_t(std::clamp(x,0.f,65535.f));};
            m_lfo.m_lcg_state=word(p[0])|(word(p[1])<<16);
            m_lfo.m_timeout=int(std::clamp(p[2],-1.f,10000000.f));
        }else{
            p[0]=m_lfo.m_lcg_state&65535;p[1]=m_lfo.m_lcg_state>>16;p[2]=m_lfo.m_timeout;
        }
        p+=3;
        auto scalar=[&](float &v){if(read)v=*p;else *p=v;++p;};
        scalar(m_lfo.m_increment);scalar(m_lfo.m_phase);
        scalar(m_feedback[0]);scalar(m_feedback[1]);
        scalar(m_dc_blocker.m_x1);scalar(m_dc_blocker.m_y1);
        auto shelves=[&](auto &group){
            for(auto &s:group){scalar(s.m_x1);scalar(s.m_x2);scalar(s.m_y1);scalar(s.m_y2);}
        };
        shelves(m_low_shelves);shelves(m_hi_shelves);
        auto lines=[&](auto &group){
            for(auto &s:group){
                if(read)memcpy(s.m_buffer,p,sizeof(float)*s.m_size);
                else memcpy(p,s.m_buffer,sizeof(float)*s.m_size);
                p+=s.m_size;
            }
        };
        lines(m_early_allpasses);lines(m_early_delays);lines(m_late_variable_allpasses);
        lines(m_late_allpasses);lines(m_late_delays);
    }
    Stereo process(Stereo in) {""")
assert header.count("int historySize()")==1
Path("build/nh_hall.hpp").write_text(header)
wrapper='#include "LargeDSP.hpp"\n'+wrapper.replace("    void next(int inNumSamples) {","""
    largeDSP::Clock timer{};
    void next(int inNumSamples) {
        timer.tick(inNumSamples,{mParent->mNode.mID,mParentIndex,16,mBufLength,0,m_core.historySize()},
                   [&](float *p,bool read){m_core.history(p,read);});""").replace("    ft = inTable;", "    ft = inTable; largeDSP::mapping.connect();")
Path("build/LargeNHHall.cpp").write_text(wrapper)
