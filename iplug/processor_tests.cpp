#include "Score.hpp"
#include <cassert>
#include <iostream>
int main(){
  score::Sequence s;s.mode="midi";s.w=2;
  s.audioSources={{"2",2},{"\\drums",2}};
  s.cells[{1,0}]="note(60)";
  for(auto cmd:{R"(spectral(mode: \memory,source:\drums,decay:6))",R"(spectral(\morph,source:2))",R"(spectral(\freeze))",R"(spectral(\envelope))",R"(vocode(\classic,source:2,bands:64,mapping:\reverse))",R"(vocode(\fft,size:512))"}){
    s.cells[{0,0}]=cmd;auto events=s.run(0,0,1);
    assert(events.size()==2&&events[0].processor&&events[1].beat==0);
    auto &p=*events.front().processor;
    if(p.mode=="classic")assert(fabs(p.parameters(48000)["f0"]-10000)<.001);
    if(p.mode=="fft")assert(p.window()==512);
  }
  for(auto cmd:{R"(spectral(\x))",R"(vocode(\classic,bands:12))",R"(vocode(\fft,size:400))",R"(spectral(\memory,source:8))"}){
    s.cells[{0,0}]=cmd;bool rejected=false;try{s.run(0,0,1);}catch(const std::exception&){rejected=true;}assert(rejected);
  }
  assert(score::Processor::reserve(R"(vocode(\classic))")==0);
  assert(score::Processor::reserve(R"(vocode(\fft,size: 512); vocode(\fft,size:2048))")==2048);
  assert(score::Processor::reserve(R"(vocode(mode:\fft,size:n))")==4096);
  s.w=5;
  s.audioSources["3"]=3;
  s.cells[ {0,0} ]=R"(p=pattern([8,\classic,\drums,3,\reverse,1/2,5]))";
  s.cells[ {1,0} ]="vocode(bands:p.next(),mode:p.next(),source:p.next(),alternate:p.next(),mapping:p.next(),amount:p.next())";
  s.cells[ {2,0} ]="note(p.next())";
  s.cells[ {3,0} ]="stop()";
  auto events=s.run(0,0,2);
  assert(events.size()==2&&events.back().degree==5);
  auto &voice=*events.front().processor;
  assert(voice.mode=="classic"&&voice.source==2&&voice.alternate==3);
  assert(voice.mapping=="reverse"&&voice.controls.at("bands")==8&&voice.controls.at("amount")==.5);
  s.cells[{0,0}]=R"(p=pattern([\memory,2,1/2,4,7]))";
  s.cells[{1,0}]="spectral(p.next(),p.next(),p.next(),p.next())";
  auto spectral=s.run(0,0,2);
  auto &memory=*spectral.front().processor;
  assert(memory.mode=="memory"&&memory.source==2&&memory.controls.at("amount")==.5);
  assert(memory.controls.at("decay")==4&&spectral.back().degree==7);
  assert(score::Processor::reserve(R"(vocode(\fft,\classic,size:n))")==4096);
  puts("Processor tests passed");
}
