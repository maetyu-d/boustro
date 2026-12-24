#pragma once
#include <map>
#include <vector>
#include <string>
#include <stdexcept>
#include <cstdint>
#include <cmath>
#include <cstring>
#include <set>

namespace score {
struct SynthDef {
  struct Parameter { float value; bool initial; bool audio=false; };
  std::map<std::string,Parameter> controls;
  std::string name;
  std::string holdPort()const{
    for(auto key:{"i_boustroHold","i_wendHold"}){
      auto it=controls.find(key);
      if(it!=controls.end())return it->second.initial&&it->second.value==-1?key:"";
    }
    return "";
  }
  std::string rampPrefix(const std::string &port)const{
    if(!controls.count(port))return "";
    for(std::string prefix:{"boustro","wend"}){
      bool complete=true;
      for(auto field:{prefix+"To_",prefix+"Time_","t_"+prefix+"Ramp_"}){
        auto it=controls.find(field+port);
        if(it==controls.end()||it->second.initial)complete=false;
      }
      if(complete)return prefix;
    }
    return "";
  }
  bool supportsRamp(const std::string &port)const{return !rampPrefix(port).empty();}
  explicit SynthDef(const void* data,size_t size){
    const auto* bytes=static_cast<const uint8_t*>(data);
    size_t pos=0;
    auto check=[](bool ok){if(!ok)throw std::runtime_error("Expected one valid version 2 SynthDef");};
    auto take=[&](size_t n){
      check(n<=size-pos);
      auto p=bytes+pos;pos+=n;return p;
    };
    auto u16=[&](){auto p=take(2);return (p[0]<<8)|p[1];};
    auto u32=[&](){auto p=take(4);return (uint32_t(p[0])<<24)|(uint32_t(p[1])<<16)|(uint32_t(p[2])<<8)|p[3];};
    auto count=[&](){size_t n=u32();check(n<=size);return n;};
    auto text=[&](){
      size_t length=*take(1);
      auto start=take(length);
      check(length>0&&!memchr(start,0,length));
      return std::string(reinterpret_cast<const char*>(start),length);
    };
    check(data&&size<=16*1024*1024&&u32()==0x53436766&&u32()==2&&u16()==1);
    name=text();
    take(4*count());
    std::vector<float> params;
    for(size_t n=count();n--;){
      auto bits=u32();float value;memcpy(&value,&bits,4);
      check(std::isfinite(value));params.push_back(value);
    }
    std::map<std::string,size_t> indices;
    for(size_t n=count();n--;){
      auto key=text();auto index=count();
      check(index<params.size()&&indices.emplace(key,index).second);
    }
    std::set<size_t> initial,audio;
    for(size_t n=count();n--;){
      auto ugen=text();int rate=*take(1);
      size_t inputs=count(),outputs=count(),base=u16();
      take(8*inputs);take(outputs);
      if((ugen=="Control"&&rate==0)||ugen=="AudioControl"){
        check(base+outputs<=params.size());
        for(size_t i=0;i<outputs;i++)(ugen=="AudioControl"?audio:initial).insert(base+i);
      }
    }
    for(int n=u16();n--;){text();take(4*params.size());}
    check(pos==size&&!indices.empty());
    for(auto &[key,i]:indices)controls[key]={params[i],initial.count(i)!=0,audio.count(i)!=0};
  }
};
}
