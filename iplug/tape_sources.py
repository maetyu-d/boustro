"""Generate native-only wrappers for portedplugins' two tape processors."""
from pathlib import Path
import os

src = Path(os.getenv("PORTED_SRC", "build/ported-upstream")) / "plugins/ChowDSP"
dst = Path("build/tape-state")
dst.mkdir(exist_ok=True, parents=True)

def adapt(name, *edits):
    text = (src / name).read_text()
    for a, b in edits:
        if a not in text:
            raise RuntimeError(f"Unsupported portedplugins version in {name}: {a}")
        text = text.replace(a, b)
    (dst / name).write_text(text)

adapt("SmoothedValue.h", ("  FloatType step = FloatType();", """
  FloatType step = FloatType();
 public:
  void history(float *&v,bool read){
    moveValue(v,this->currentValue,read);
    moveValue(v,this->target,read);
    moveValue(v,step,read);
    float n=this->countdown;
    moveValue(v,n,read);
    if(read)this->countdown=int(n);
  }"""))
adapt("DegradeFilter.h", ("  DegradeFilter() {", """
  void history(float *&v,bool read){
    freq.history(v,read);
    for(auto &value:a)moveValue(v,value,read);
    for(auto &value:b)moveValue(v,value,read);
    for(auto &value:z)moveValue(v,value,read);
  }
  DegradeFilter() {"""))
adapt("Dropout.h", ("  Dropout() {}", """  Dropout() {}
  void history(float *&v,bool read){
    mixSmooth.history(v,read);
    powerSmooth.history(v,read);
  }"""))
adapt("FIRFilter.h", ("  void reset() {", """
  void history(float *&v,bool read){
    float pos=float(zPtr);
    moveValue(v,pos,read);
    if(read)zPtr=size_t(pos);
    for(size_t i=0;i<order;i++){
      moveValue(v,z[i],read);
      if(read)z[i+order]=z[i];
    }
  }
  void reset() {"""))
adapt("AnalogChew.hpp", ("rand()", "randomDraw()"),
      ("% (maxVal - minVal)", "% std::max(1,maxVal - minVal)"),
      ("  AnalogChew();", """  AnalogChew();
  StateClock clock{};
  RGen rng{};
  int randomDraw(){return enabled?int(rng.trand() & RAND_MAX):std::rand();}"""))
adapt("AnalogLoss.hpp", ("  AnalogLoss();", """  AnalogLoss();
  StateClock clock{};"""))
chew = """
  checkpoint(this,nSamples,4,30,[&](float *v,bool read){
    moveValue(v,mix,read);moveValue(v,power,read);
    float until=samplesUntilChange,high=sampleCounter>>16,low=sampleCounter&65535,mode=isCrinkled;
    moveValue(v,until,read);moveValue(v,high,read);moveValue(v,low,read);moveValue(v,mode,read);
    if(read){samplesUntilChange=int(until);sampleCounter=int(high)*65536+int(low);isCrinkled=mode!=0;}
    for(auto *word:{&rng.s1,&rng.s2,&rng.s3}){
      float hi=*word>>16,lo=*word&65535;
      moveValue(v,hi,read);moveValue(v,lo,read);
      if(read)*word=(uint32_t(hi)<<16)|uint32_t(lo);
    }
    dropout.history(v,read);
    filt.history(v,read);
  });"""
loss = """
  if(curOrder==69)checkpoint(this,nSamples,5,152,[&](float *v,bool read){
    for(auto *p:{&prevGap,&prevThickness,&prevSpacing,&prevSpeed})moveValue(v,*p,read);
    for(auto &x:currentCoefs)moveValue(v,x,read);
    if(read)filter->setCoefs(currentCoefs.data());
    filter->history(v,read);
    for(auto &x:headBumpFilter.a)moveValue(v,x,read);
    for(auto &x:headBumpFilter.b)moveValue(v,x,read);
    for(auto &x:headBumpFilter.z)moveValue(v,x,read);
  });"""
for name, kind, body in [("AnalogChew",4,chew),("AnalogLoss",5,loss)]:
    edits = [('static InterfaceTable *ft;', ''),
             (f'#include "{name}.hpp"', f'''#include "SC_PlugIn.hpp"
static InterfaceTable *ft;
#define BOUSTRO_TAPE {kind}
#include "PluginCheckpoint.hpp"
#include "{name}.hpp"'''),
             ('ft = inTable;', f'ft = inTable;\n  DefinePlugInCmd("boustro{name}1",stateCommand,nullptr);'),
             ('::next(int nSamples) {','::next(int nSamples) {'+body)]
    if kind == 4:
        edits += [('rand()', 'randomDraw()'), ('  samplerate = sampleRate();',
                    '  if(enabled)rng.init(mParent->mRGen->trand());\n  samplerate = sampleRate();')]
    if kind == 4: edits.append(("sampleCounter++;", "if(sampleCounter<INT_MAX)++sampleCounter;"))
    adapt(name+".cpp", *edits)


# The noise and parameter jitter share a stream local to each private unit.
adapt("DegradeNoise.h",("processSample(float x)", "processSample(float x,float draw)"),
      ("((float)rand() / (RAND_MAX))","draw"),
      ("  void prepare", "  void history(float *&v,bool read){gain.history(v,read);}\n  void prepare"))
adapt("LevelDetector.hpp",("protected:", """    void history(float *&v,bool read){
        moveValue(v,yOld,read);
        float flag=increasing;moveValue(v,flag,read);
        if(read)increasing=flag!=0;
    }
protected:"""))
adapt("AnalogDegrade.hpp",("  AnalogDegrade();","""  AnalogDegrade();
  largeDSP::Clock journal{};
  RGen stream;
  bool local=false;"""))
adapt("AnalogDegrade.cpp",
      ('#include "AnalogDegrade.hpp"', '''#include "SC_PlugIn.hpp"
#include "ImportedHistory.hpp"
static inline void moveValue(float *&p,float &v,bool read){
    if(read)v=*p;else *p=v;
    ++p;
}
#include "AnalogDegrade.hpp"'''),
      ('  ft = inTable;', '  ft = inTable; boustro::connectHistory();'),
      ('  samplerate = sampleRate();','''  local=largeDSP::mapping.bank!=nullptr;
  if(local)stream.init(mParent->mRGen->trand());
  samplerate = sampleRate();'''),
      ('return ((float)rand()', 'return local?stream.frand():((float)rand()'),
      ('noiseProc.processSample(0.0f)', 'noiseProc.processSample(0.0f,uniform())'),
      ('  next(1);','  next(1);journal={};'),
      ('  float depth = in0(Depth);','''  if(local&&mCalcRate==calc_FullRate)journal.tick(nSamples,{mParent->mNode.mID,mParentIndex,33,mBufLength,0,26},
    [&](float *p,bool read){
      using Word=boustro::Scalar<uint32_t>;
      if(read){
        RGen candidate;
        if(!Word::load(p,candidate.s1)||!Word::load(p+2,candidate.s2)||!Word::load(p+4,candidate.s3)
           ||candidate.s1<2||candidate.s2<8||candidate.s3<16)return false;
        for(int i:{9,19,25})if(!(p[i]>=0&&p[i]<=2400&&p[i]==floorf(p[i])))return false;
        if(!(p[21]==0||p[21]==1))return false;
        stream=candidate;
      }else{
        Word::save(p,stream.s1);Word::save(p+2,stream.s2);Word::save(p+4,stream.s3);
      }
      p+=6;
      filterProc.history(p,read);noiseProc.history(p,read);
      levelDetector.history(p,read);gainProc.history(p,read);
      return true;
    });
  float depth = in0(Depth);'''))
