#pragma once
#include "Osc.hpp"
#include <map>
#include <stdexcept>
#include <cmath>
namespace score {
// Translate only the OSC vocabulary emitted by the native scheduler. Every
// client owns a 26-bit node range and a disjoint slice of each resource pool.
struct SharedSpace {
  int base=0,root=0,audio=0,limit=0,control=0,controls=0,buffer=0,buffers=0;
  std::string prefix;
  std::map<int,std::pair<std::string,std::string>> returnPorts;
  void configure(int client,int clients,int buses,int io,int kr,int bufs){
    if(client<0||clients<1||clients>64||client>=32||client>=clients||io<2||buses<=io||kr<clients||bufs<clients)
      throw std::runtime_error("Invalid scsynth resource allocation");
    // Pause.kr takes float node IDs. Reserve a multiple of 128 so
    // the group is exactly addressable even in the highest client range.
    base=client<<26;root=base+896;
    int n=(buses-io)/clients;
    audio=io+client*n;limit=n;
    controls=kr/clients;control=client*controls;
    buffers=bufs/clients;buffer=client*buffers;
    if(n<4)throw std::runtime_error("Shared server needs more audio buses");
  }
  int node(int id)const{
    if(!id)return root;
    if(id==-1)return id;
    if(id>=100000000)return -1; // transient, no following node references
    if(id>=900&&id<=904)return base+id; // snapshot isolation nodes
    if(id<1000||id>=(1<<26))throw std::runtime_error("Shared node range exhausted");
    return base+id;
  }
  int bus(int index,bool kr=false)const{
    if(kr&&index>=0&&index<controls)return control+index;
    if(!kr&&index>=2&&index-2<limit)return audio+index-2;
    throw std::runtime_error("Shared bus range exhausted");
  }
  int buf(int i)const{
    if(i<0||i>=buffers)throw std::runtime_error("Shared sample buffer range exhausted");
    return buffer+i;
  }
  struct Reader {
    const uint8_t *p,*end;
    uint32_t word(){
      if(end-p<4)throw std::runtime_error("Truncated OSC packet");
      uint32_t n=0;for(int i=0;i<4;i++)n=(n<<8)|*p++;return n;
    }
    std::string text(){
      auto q=(const uint8_t*)memchr(p,0,end-p);
      if(!q||((q-p+4)&~3)>end-p)throw std::runtime_error("Invalid OSC string");
      std::string s((const char*)p,q-p);p+=((q-p+4)&~3);return s;
    }
    float real(){auto u=word();float v;memcpy(&v,&u,4);return v;}
  };
  Packet translate(Reader r)const{
    Packet out;
    auto address=r.text();out.text(address);
    if(address=="#bundle"){
      out.integer(r.word());out.integer(r.word());
      while(r.p<r.end){
        auto size=r.word();
        if(!size||size>r.end-r.p)throw std::runtime_error("Invalid OSC bundle size");
        out.append(translate({r.p,r.p+size}));r.p+=size;
      }
      return out;
    }
    auto tags=r.text();out.text(tags);
    if(address=="/c_set"){
      out.integer(bus(r.word(),true));out.real(r.real());
    }else if(address=="/g_new"){
      out.integer(node(r.word()));out.integer(r.word());out.integer(node(r.word()));
    }else if(address=="/n_run"||address=="/n_free"||address=="/g_freeAll"){
      out.integer(node(r.word()));if(address=="/n_run")out.integer(r.word());
    }else if(address=="/s_new"||address=="/n_set"){
      std::string name;size_t i=2;int target;
      if(address=="/s_new"){
        name=r.text();out.text(prefix+name);
        target=r.word();out.integer(node(target));out.integer(r.word());out.integer(node(r.word()));i=5;
      }else {target=r.word();out.integer(node(target));}
      auto ports=returnPorts.find(target);
      for(;i<tags.size();i+=2){
        auto key=r.text();out.text(key);
        bool effect=ports!=returnPorts.end();
        bool input=effect&&key==ports->second.first;
        bool output=effect&&key==ports->second.second;
        if((input||output)&&(name.empty()||tags.at(i+1)!='f'))
          throw std::runtime_error("Cannot automate shared effect routing");
        if(tags.at(i+1)=='s'){
          auto map=r.text();
          if(map.size()<2||(map.front()!='c'&&map.front()!='a')||map.find_first_not_of("0123456789",1)!=map.npos)throw std::runtime_error("Unsupported shared control map");
          out.text(map.substr(0,1)+std::to_string(bus(std::stoi(map.substr(1)),map.front()=='c')));
        }else{
          auto v=r.real();
          if(effect){
            // Only declared routing controls refer to buses. Other names
            // may coincide with internal spectral or sampler controls.
            if(input){
              if(!std::isfinite(v)||v<2||v>limit||std::floor(v)!=v)
                throw std::runtime_error("Invalid shared effect stereo input");
              bus(int(v)+1);v=bus(int(v));
            }else if(output&&v!=0)throw std::runtime_error("Invalid shared effect output");
          }else if(key=="buf"&&(name=="boustroSampleRecord"||name=="boustroSampleReplay"||name=="boustroBusReplay"||name=="boustroSampleResume"))v=buf(int(v));
          else if(key=="inBus"||
                  (key=="scratch"&&(name.rfind("boustroTail",0)==0||name=="boustroPartInput"||name=="boustroPartOutput"||name=="boustroSend"))||
                  (key=="bus"&&(name=="boustroSend"||name=="boustroControlLine"||name=="boustroAudioLine"||name=="boustroSpectralCue"))||
                  (key=="prior"&&(name=="boustroSampleInput"||name=="boustroSampleRecord"||name=="boustroAlign"))||
                  (key=="clockBus"&&(name=="boustroSampleClock"||name=="boustroSampleRecord"))||
                  ((key=="cue"||key=="input"||key=="donor"||key=="previous"||key=="other")&&
                   (name.empty()||name=="boustroSpectral"||name=="boustroFFT"||name.rfind("boustroClassic",0)==0))){
            bool kr=name=="boustroControlLine";
            if(!kr&&name!="boustroAudioLine"&&key!="clockBus"&&!(name=="boustroSpectral"&&key=="input"))bus(int(v)+1);
            v=bus(int(v),kr);
          }
          out.real(v);
        }
      }
    }else throw std::runtime_error("Unsupported shared OSC command");
    if(r.p!=r.end)throw std::runtime_error("Unexpected OSC arguments");
    return out;
  }
  Packet translate(const Packet &p)const{return translate({p.bytes.data(),p.bytes.data()+p.bytes.size()});}
};
// Translate and pack before dispatch. The successor group remains paused
// while these packets arrive. Keep a recorder and its sample clock together.
struct SharedResume {
  struct Field {size_t batch,offset;int64_t base;int direction;};
  std::vector<Packet> batches;
  std::vector<Field> fields;
  void append(const SharedSpace &space,const std::vector<Packet> &commands,int64_t elapsed=0){
    std::vector<Packet> wire;
    size_t size=0;
    for(auto &p:commands){
      wire.push_back(space.translate(p));
      size+=4+wire.back().bytes.size();
    }
    if(!size||size>8192-16)throw std::runtime_error("Invalid shared resume command size");
    if(batches.empty()||batches.back().bytes.size()+size>8192){
      batches.emplace_back();
      auto &b=batches.back();b.text("#bundle");b.integer(0);b.integer(1);
    }
    auto &b=batches.back();
    for(auto &p:wire){
      SharedSpace::Reader r{p.bytes.data(),p.bytes.data()+p.bytes.size()};
      if(r.text()!="/s_new")throw std::runtime_error("Expected shared resume synth");
      auto tags=r.text(),name=r.text();
      r.word();r.word();r.word();
      bool writer=name==space.prefix+"boustroSampleRecord";
      bool replay=name==space.prefix+"boustroSampleResume";
      size_t before=fields.size();
      for(size_t i=5;i<tags.size();i+=2){
        auto key=r.text();
        if(tags.at(i+1)!='f')throw std::runtime_error("Invalid resume parameter");
        auto offset=b.bytes.size()+4+(r.p-p.bytes.data());
        float v=r.real();
        if((writer&&(key=="first"||key=="frames"))||(replay&&key=="elapsed")){
          if(!std::isfinite(v)||std::floor(v)!=v||(writer&&(v<0||v>16777216))||(replay&&v!=float(elapsed)))
            throw std::runtime_error("Invalid shared resume frame");
          fields.push_back({batches.size()-1,offset,replay?elapsed:int64_t(v),replay?0:key=="frames"?-1:1});
        }
      }
      if(fields.size()-before!=(writer?2u:replay?1u:0u))
        throw std::runtime_error("Missing resume parameter");
      b.append(p);
    }
  }
  void adjust(int64_t shift){
    for(auto &f:fields){
      auto value=f.base+(f.direction<0?-shift:shift);
      if(f.direction&&(value<0||value>16777216))throw std::runtime_error("Invalid adjusted sample offset");
      float v=float(value);uint32_t bits;std::memcpy(&bits,&v,4);
      auto *dst=batches[f.batch].bytes.data()+f.offset;
      for(int i=0;i<4;++i)dst[i]=uint8_t(bits>>(24-8*i));
    }
  }
};

}
