#pragma once
#include "Study.hpp"
#include <set>
#include <functional>
namespace score {
struct Slice{
  double lo=0,hi=1;
  bool reverse=false;
};
using RecordingHistory=std::map<std::string,std::map<double,double>>;
struct MissingTake : std::runtime_error { using std::runtime_error::runtime_error; };
inline double recordedLength(const RecordingHistory& history,const std::string &name,double beat){
  auto bank=history.find(name);
  if(bank==history.end())return 0;
  auto it=bank->second.upper_bound(beat+1e-9);
  return it==bank->second.begin()?0:std::prev(it)->second;
}
struct SampleCommand{
  std::string name;
  double duration=0,takeLength=0;
  std::vector<Slice> slices;
  using Resolve=std::function<std::string(const std::string&,const std::string&)>;
  template<class Eval>
  SampleCommand(const std::string &s,const std::map<std::string,double>& lengths,Eval eval,const RecordingHistory* history=nullptr,double beat=0,
                const std::map<std::string,std::vector<double>> *arrays=nullptr,const Resolve &resolve={}){
    bool chop=s.rfind("chop(",0)==0;
    auto open=s.find('(');
    auto fields=split(s.substr(open+1,s.size()-open-2));
    bool record=s.rfind("recordAudio(",0)==0;
    static const std::vector<std::string> capture={"name","beats"},
      replay={"name","duration","beats","speed","reverse","slice","slices","from","to","hits","step"},
      cuts={"name","slices","order","step","reverse"};
    const auto &keys=record?capture:chop?cuts:replay;
    if(s.back()!=')'||fields.size()>keys.size())throw std::runtime_error("Invalid sample arguments");
    std::set<std::string> seen;
    std::map<std::string,double> args={{"speed",1},{"slices",1},{"hits",1},{"duration",1}};
    std::vector<double> order;
    for(size_t i=0;i<fields.size();++i){
      auto parts=split(fields[i],':');
      if(parts.empty()||parts.size()>2||fields[i].back()==':')throw std::runtime_error("Invalid sample argument");
      auto key=parts.size()==1?keys[i]:parts.front();
      auto &val=parts.back();
      if(std::find(keys.begin(),keys.end(),key)==keys.end())throw std::runtime_error("Unknown sample argument "+key);
      if(!seen.insert(key).second)throw std::runtime_error("Duplicate sample argument "+key);
      // Resolve typed arguments in source order alongside numeric draws.
      if(resolve&&(key=="name"||key=="order"||key=="reverse"))val=resolve(key,val);
      if(key=="name"){
        if(val.size()<2||val[0]!='\\')throw std::runtime_error("Expected sample name");
        name=val.substr(1);
      }else if(key=="order"){
        if(val.size()>=2&&val.front()=='['&&val.back()==']'){
          for(auto &v:split(val.substr(1,val.size()-2)))order.push_back(eval(v));
        }else if(arrays&&arrays->count(val))order=arrays->at(val);
        else throw std::runtime_error("Expected chop order array");
      }else if(key=="reverse"){
        if(val!="true"&&val!="false")throw std::runtime_error("Expected boolean reverse");
        args[key]=val=="true";
      }else args[key]=eval(val);
    }
    if(name.empty())throw std::runtime_error("Expected sample name");
    if(record){
      duration=args["beats"];
      if(!(duration>0&&duration<=4096))throw std::runtime_error("Invalid recording length");
      return;
    }
    if(chop&&(!seen.count("slices")||!seen.count("step")))throw std::runtime_error("Chop requires slices, order and step");
    if(!chop){
      if(seen.count("slice")!=seen.count("slices")||
         (seen.count("slice")&&(seen.count("from")||seen.count("to"))))
        throw std::runtime_error("Choose slice with slices or from/to");
      if(seen.count("duration")+seen.count("beats")+seen.count("speed")+seen.count("step")>1)
        throw std::runtime_error("Choose speed, duration, step or beats for audio replay");
    }
    double n=args["slices"],hits=args["hits"],speed=args["speed"];
    if(n<1||n>4096||floor(n)!=n||hits<1||hits>256||floor(hits)!=hits||speed==0)
      throw std::runtime_error("Invalid slice count, hits or speed");
    if(!chop)order.assign(size_t(hits),args["slice"]);
    if(order.empty()||order.size()>256)throw std::runtime_error("Invalid chop order for "+name);
    if(history)takeLength=recordedLength(*history,name,beat);
    if(!takeLength&&lengths.count(name))takeLength=lengths.at(name);
    if(!(takeLength>0))throw MissingTake("Missing recording duration for "+name);
    for(double index:order){
      double lo=args.count("from")?args["from"]:index/n;
      double hi=args.count("to")?args["to"]:(index+1)/n;
      if(index<0||index>=n||index!=floor(index)||lo<0||lo>=hi||hi>1)throw std::runtime_error("Invalid slice range");
      slices.push_back({lo,hi,bool(args["reverse"])!=(speed<0)});
      double length=takeLength*(hi-lo)*args["duration"]/fabs(speed);
      duration=(args.count("step")?args["step"]:args.count("beats")?args["beats"]:length)/hits;
      if(!(duration>0&&duration<=4096))throw std::runtime_error("Invalid playback duration");
    }
  }
};
}
