#pragma once
#include "Processes.hpp"
#include <numeric>
#include <set>
namespace score {
struct Processor {
  bool vocoder=false;
  std::string mode, mapping="normal";
  int source=-1,alternate=-1;
  std::map<std::string,double> controls;
  static auto arguments(const std::string &cmd){
    static const std::vector<std::string> vocode={"mode","source","amount","bands","attack","release",
      "width","low","high","shift","tilt","mapping","rotate","seed","alternate","size","smear","bins","drive","freeze"},
      spectral={"mode","source","amount","decay","after"};
    return orderedArgs(cmd,cmd.rfind("vocode(",0)==0?vocode:spectral);
  }
  // Reserve the clock before the first note, including delayed control cells.
  static int reserve(std::string text){
    text.erase(std::remove_if(text.begin(),text.end(),[](unsigned char c){return std::isspace(c);}),text.end());
    int window=0;
    for(size_t pos=0;(pos=text.find("vocode(",pos))!=text.npos;){
      pos+=7;
      size_t end=pos;
      int level=1;
      while(end<text.size()&&level){
        level+=(text[end]=='(')-(text[end]==')');
        ++end;
      }
      if(level)throw std::runtime_error("Unclosed vocoder command");
      int size=1024;
      bool fft=true;
      for(auto &[key,field]:arguments(text.substr(pos-7,end-pos+7))){
        if(key=="mode"&&(field=="\\classic"||field=="\\off"))fft=false;
        if(key=="size"){
          size=4096;
          for(int n:{256,512,1024,2048,4096})if(field==std::to_string(n))size=n;
        }
      }
      if(fft)window=std::max(window,size);
    }
    return window;
  }
  int window()const{return mode=="fft"?int(controls.at("size")):0;}
  template<class Eval>
  static Processor parse(const std::string& cmd,int head,const std::map<std::string,int>& ids,Eval eval){
    Processor p;
    p.vocoder=cmd.rfind("vocode(",0)==0;
    p.source=head;
    // Resolve once in written order. Pattern draws can choose a source
    // by numeric ID or sequence name, even before the mode is supplied.
    std::map<std::string,Pattern::Item> fields;
    for(auto &[key,value]:arguments(cmd)){
      if(value.empty())throw std::runtime_error("Missing "+key);
      fields.emplace(key,eval(value));
    }
    auto symbol=[&](const std::string& key){
      auto x=std::get_if<std::string>(&fields.at(key));
      if(!x||x->size()<2||x->front()!='\\')throw std::runtime_error("Expected symbol for "+key);
      return x->substr(1);
    };
    auto numeric=[&](const std::string &key){
      auto n=std::get_if<double>(&fields.at(key));
      if(!n||!std::isfinite(*n))throw std::runtime_error("Expected number for "+key);
      return *n;
    };
    if(!fields.count("mode"))throw std::runtime_error("Missing processor mode");
    p.mode=symbol("mode");
    if(p.mode=="off"&&fields.size()==1)return p;
    using Values=std::map<std::string,double>;
    if(!p.vocoder){
      if(p.mode!="off"&&p.mode!="envelope"&&p.mode!="morph"&&p.mode!="freeze"&&p.mode!="memory")
        throw std::runtime_error("Unknown spectral mode");
      p.controls={{"amount",1},{"decay",4},{"after",1./12}};
    }else if(p.mode=="fft"){
      p.controls={{"amount",1},{"shift",0},{"drive",64},{"size",1024},{"smear",3},{"bins",0}};
    }else if(p.mode=="classic"){
      p.controls={{"amount",1},{"shift",0},{"drive",16},{"bands",16},{"low",80},{"high",10000},
        {"attack",.004},{"release",.065},{"width",1},{"tilt",0},{"rotate",0},{"seed",0}};
    }else throw std::runtime_error("Invalid vocoder mode or options");
    for(auto &[k,v]:fields){
      if(k=="mode")continue;
      if(k=="source"||(k=="alternate"&&p.mode=="classic")){
        int id;
        if(auto name=std::get_if<std::string>(&v))id=ids.at(*name);
        else{
          auto n=numeric(k);
          if(n!=floor(n)||n<0||n>2147483647)throw std::runtime_error("Expected a playhead ID");
          id=ids.at(std::to_string(int(n)));
        }
        if(id<0)throw std::runtime_error("Ambiguous audio source");
        (k=="source"?p.source:p.alternate)=id;
      }else if(k=="mapping"&&p.mode=="classic"){
        p.mapping=symbol(k);
        if(p.mapping!="normal"&&p.mapping!="reverse"&&p.mapping!="random")throw std::runtime_error("Invalid band mapping");
      }else if(p.controls.count(k)||(p.vocoder&&k=="freeze"))p.controls[k]=numeric(k);
      else throw std::runtime_error("Unsupported processor parameter "+k);
    }
    auto &c=p.controls;
    auto range=[&](std::string k,double lo,double hi,bool integer=false){
      if(c.count(k)&&(!(c[k]>=lo&&c[k]<=hi)||(integer&&c[k]!=floor(c[k]))))throw std::runtime_error("Invalid processor parameter "+k);
    };
    range("amount",0,1);range("after",0,1024);range("decay",0,1024);
    if(!p.vocoder&&c["decay"]==0)throw std::runtime_error("Decay must be positive");
    range("drive",0,256);range("shift",-36,36);range("freeze",0,1024);
    range("attack",.0001,4);range("release",.0001,16);range("width",.1,3);
    range("tilt",-24,24);range("rotate",-64,64,true);range("seed",0,2147483647,true);
    if(p.mode=="classic"){
      range("bands",8,64,true);range("low",20,18000);range("high",20,18000);
      int n=c["bands"];
      if((n&(n-1))||c["low"]>=c["high"])throw std::runtime_error("Invalid filter bank");
    }else if(p.mode=="fft"){
      range("size",256,4096,true);range("smear",0,64,true);
      int n=c["size"];range("bins",1-n/2,n/2-1,true);
      if(n&(n-1))throw std::runtime_error("Invalid FFT size");
    }
    return p;
  }
  std::map<std::string,double> parameters(double rate)const{
    auto c=controls;
    double scale=exp2(c.at("shift")/12);
    c.erase("shift");c.erase("freeze");
    if(mode=="fft"){c["stretch"]=scale;return c;}
    int n=c.at("bands"),rotate=c.at("rotate");
    Random random(uint32_t(c.at("seed")));
    c.erase("rotate");c.erase("seed");c.erase("bands");
    std::vector<int> bands(n);std::iota(bands.begin(),bands.end(),0);
    if(mapping=="reverse")std::reverse(bands.begin(),bands.end());
    if(mapping=="random")for(int i=n-1;i>0;--i)std::swap(bands[i],bands[random.index(i+1)]);
    for(int i=0;i<n;++i){
      double pos=((bands[i]+rotate+64)%n)/double(n-1);
      c["f"+std::to_string(i)]=std::clamp(c["low"]*pow(c["high"]/c["low"],pos)*scale,20.,rate*.45);
    }
    return c;
  }
};
}
