#pragma once
#include "Processes.hpp"
#include <algorithm>
#include <cmath>
namespace score {
struct Counters {
  struct Rule {std::string key;double period,next,chance;};
  struct Ramp {double start,end,from,to;bool stepped;};
  std::vector<Rule> rules;
  std::map<std::string,Ramp> ramps;
  std::map<std::string,std::pair<double,double>> origins;
  using Values=std::map<std::string,double>;
  // Flow clock origins and ramps belong to the route. Periodic reset
  // rules belong to the playhead and apply at whichever depth is current.
  void clearFlowClocks(){
    for(auto key:{"flowStep","flowProgress"}){
      origins.erase(key);ramps.erase(key);
    }
  }
  void resumeParent(const Counters &parent){
    clearFlowClocks();
    for(auto key:{"flowStep","flowProgress"}){
      if(parent.origins.count(key))origins[key]=parent.origins.at(key);
      if(parent.ramps.count(key))ramps[key]=parent.ramps.at(key);
    }
  }
  static bool clock(const std::string &k){
    return k=="t"||k=="beat"||k=="sectionBeat"||k=="sectionProgress"||k=="flowStep"||k=="flowProgress";
  }
  static bool hit(double chance,Random &rng){
    if(chance<=0||chance>=1)return chance==1;
    // Recover the simplest fraction within floating-point evaluation error.
    // randrange consumes a different number of draws from a uniform double.
    double x=chance;
    int64_t n0=0,n1=1,d0=1,d1=0;
    for(int i=0;i<64&&x<=2147483647.;++i){
      int64_t a=int64_t(x),n=a*n1+n0,d=a*d1+d0;
      if(d>2147483647)break;
      if(n>0&&n<d&&std::abs(double(n)/d-chance)<=4*std::numeric_limits<double>::epsilon()*chance)
        return rng.index(size_t(d))<size_t(n);
      if(x==a)break;
      x=1/(x-a);n0=n1;n1=n;d0=d1;d1=d;
    }
    return rng.unit()<chance;
  }
  void set(const std::string &key,double at,double target,Values &vars,int &step){
    if(key=="flowStep")step=int(target);
    else if(clock(key))origins[key]={at,target};
    vars[key]=target;
  }
  static bool applicable(const std::string &key,bool inSong,bool inFlow){
    if(key=="sectionBeat"||key=="sectionProgress")return inSong;
    if(key=="flowStep"||key=="flowProgress")return inFlow;
    return true;
  }
  void applyResets(double now,Values &vars,int &step,Random &rng,bool inSong,bool inFlow,bool inclusive){
    int budget=100000;
    while(!rules.empty()){
      auto it=std::min_element(rules.begin(),rules.end(),[](auto &a,auto &b){return a.next<b.next;});
      if(inclusive?it->next>now+1e-9:it->next>=now-1e-9)break;
      if(!--budget)throw std::runtime_error("Counter reset event limit");
      if(applicable(it->key,inSong,inFlow)&&hit(it->chance,rng)){
        ramps.erase(it->key);
        set(it->key,it->next,0,vars,step);
      }
      it->next+=it->period;
    }
  }
  void advance(double now,double tick,double section,double length,double flowLength,
               Values &vars,int &step,Random &rng,bool inSong=true){
    applyResets(now,vars,step,rng,inSong,flowLength>0,true);
    for(auto it=ramps.begin();it!=ramps.end();){
      auto &r=it->second;
      if(now+1e-9>=r.end){
        set(it->first,r.end,r.to,vars,step);
        it=ramps.erase(it);
      }else{
        double v=r.from+(r.to-r.from)*(now-r.start)/(r.end-r.start);
        vars[it->first]=r.stepped?floor(v+1e-10):v;
        ++it;
      }
    }
    for(auto &[k,base]:origins){
      if(ramps.count(k))continue;
      double elapsed=now-base.first;
      if(k=="sectionBeat"||k=="sectionProgress")elapsed=now-std::max(section,base.first);
      if(k=="t")elapsed=floor(elapsed/tick+1e-9);
      if(k=="sectionProgress")elapsed/=length;
      if(k=="flowProgress"){if(flowLength<=0)continue;elapsed/=flowLength;}
      vars[k]=base.second+elapsed;
    }
  }
  template<class Eval,class Symbol>void command(const std::string &cmd,double now,Values &vars,int &step,
        Random &rng,Eval eval,Symbol symbol,bool inSong,bool inFlow){
    auto op=cmd.substr(0,cmd.find('('));
    std::vector<std::string> keys={"counter"};
    if(op=="rampCounter")keys.insert(keys.end(),{"to","beats","stepped"});
    if(op=="resetCounter")keys.insert(keys.end(),{"every","chance"});
    std::string key;
    Values p;
    for(auto &[field,value]:orderedArgs(cmd,keys)){
      if(field=="counter")key=symbol(value);
      else p[field]=value=="true"?1:value=="false"?0:eval(value);
    }
    if(key.size()<2||key.front()!=char(92))throw std::runtime_error("Expected a counter symbol");
    key.erase(0,1);
    if((!clock(key)&&!vars.count(key))||key=="sectionLength")throw std::runtime_error("Unknown counter "+key);
    auto rule=std::find_if(rules.begin(),rules.end(),[&](auto &r){return r.key==key;});
    if(op=="cancelReset"){
      if(rule!=rules.end())rules.erase(rule);
      return;
    }
    if(op=="rampCounter"){
      if(!p.count("to")||!(p["beats"]>0))throw std::runtime_error("Expected target and positive ramp duration");
      if(!applicable(key,inSong,inFlow)||!vars.count(key))throw std::runtime_error("Inactive counter "+key);
      double from=vars.at(key),to=p["to"];
      bool stepped=key=="t"||key=="flowStep"||p["stepped"];
      if((p["stepped"]!=0&&p["stepped"]!=1)||(stepped&&(from!=floor(from)||to!=floor(to)))||
          (key=="flowStep"&&(to<0||to>1000000000)))throw std::runtime_error("Invalid stepped ramp");
      ramps[key]={now,now+p["beats"],from,to,stepped};
      return;
    }
    double chance=p.count("chance")?p["chance"]:1;
    if(!(chance>=0&&chance<=1))throw std::runtime_error("Invalid reset probability");
    if(p.count("every")){
      double d=p["every"];
      if(!(d>0))throw std::runtime_error("Invalid reset period");
      if(rule==rules.end())rules.push_back({key,d,now+d,chance});
      else if(rule->period!=d)*rule={key,d,now+d,chance};
      else rule->chance=chance;
    }else if(applicable(key,inSong,inFlow)&&hit(chance,rng)){
      ramps.erase(key);set(key,now,0,vars,step);
    }
  }
};
}
