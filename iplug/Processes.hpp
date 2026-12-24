#pragma once
#include "Study.hpp"
#include <cstdint>
#include <optional>
namespace score {
// Match the integer-seeded MT19937 sequence used by existing scores.
class Random {
  uint32_t state[624];
  int cursor=624;
  uint32_t draw(){
    if(cursor==624){
      for(int i=0;i<624;i++){
        auto pair=(state[i]&0x80000000U)|(state[(i+1)%624]&0x7fffffffU);
        state[i]=state[(i+397)%624]^(pair>>1)^((pair&1)?0x9908b0dfU:0U);
      }
      cursor=0;
    }
    auto n=state[cursor++];n^=n>>11;n^=(n<<7)&0x9d2c5680U;n^=(n<<15)&0xefc60000U;
    return n^(n>>18);
  }
public:
  Random fork(){
    uint32_t low=draw(),high=draw();
    return Random(low,high);
  }
  explicit Random(uint32_t seed,uint32_t high=0){
    state[0]=19650218;
    for(int i=1;i<624;++i)state[i]=1812433253U*(state[i-1]^(state[i-1]>>30))+i;
    int i=1;
    for(int pass=0;pass<2;++pass)for(int j=0;j<624-pass;++j){
      auto prev=state[i-1];
      state[i]=(state[i]^((prev^(prev>>30))*(pass?1566083941U:1664525U)))+(pass?uint32_t(-i):(high&&(j%2)?high+1:seed));
      if(++i==624){state[0]=state[623];i=1;}
    }
    state[0]=0x80000000U;
  }
  double unit(){
    uint32_t a=draw()>>5,b=draw()>>6;
    return (a*67108864.+b)/9007199254740992.;
  }
  size_t index(size_t n){
    int bits=0;for(auto v=n;v;v>>=1)++bits;
    size_t v;do{v=draw()>>(32-bits);}while(v>=n);return v;
  }
};
struct Process{
  std::optional<Random> stream;
  std::optional<double> last;
};
inline std::vector<std::string> arrayItems(std::string text){
  if(text.size()<2||text.front()!='['||text.back()!=']')throw std::runtime_error("Expected list");
  return split(text.substr(1,text.size()-2));
}
template<class Eval>
double process(const std::string &call,Eval eval,std::map<std::string,Process>& processes,Random& shared,int x,int y){
  auto pos=call.find('(');
  auto name=call.substr(0,pos);
  auto args=split(call.substr(pos+1,call.size()-pos-2));
  std::map<std::string,std::string> p;
  for(size_t i=0;i<args.size();++i){
    auto colon=args[i].find(':');
    if(args[i].front()=='['||colon==std::string::npos){
      p[name=="markov"?(i?"transitions":"name"):"values"]=args[i];
    }else p[args[i].substr(0,colon)]=args[i].substr(colon+1);
  }
  auto key=name+":"+(p.count("name")?p["name"]:std::to_string(x)+","+std::to_string(y));
  auto &state=processes[key];
  if(processes.size()>128)throw std::runtime_error("Too many processes");
  if(!state.stream&&p.count("seed")){
    double seed=fabs(eval(p["seed"]));
    if(seed>4294967295.||seed!=floor(seed))throw std::runtime_error("Invalid seed");
    state.stream.emplace(uint32_t(seed));
  }
  auto &rng=state.stream?*state.stream:shared;
  if(name=="walk"){
    double low=eval(p.at("min")),high=eval(p.at("max")),step=p.count("step")?eval(p["step"]):1;
    double v=state.last.value_or(p.count("start")?eval(p["start"]):low);
    if(step<=0||v<low||v>high)throw std::runtime_error("Invalid walk range");
    std::vector<double> options;
    if(v-step>=low)options.push_back(v-step);
    if(v+step<=high)options.push_back(v+step);
    state.last=options.empty()?v:options[rng.index(options.size())];
  }else{
    std::vector<std::string> options;
    if(name=="markov"){
      for(auto &row:arrayItems(p.at("transitions"))){
        auto edge=arrayItems(row);
        if(edge.size()<2)throw std::runtime_error("Invalid Markov row");
        if(!state.last)state.last=eval(p.count("start")?p["start"]:edge[0]);
        if(*state.last==eval(edge[0]))options.assign(edge.begin()+1,edge.end());
      }
    }else options=arrayItems(p.at("values"));
    auto weights=p.count("weights")?arrayItems(p["weights"]):std::vector<std::string>(options.size(),"1");
    if(weights.size()!=options.size())throw std::runtime_error("Weight count mismatch");
    std::vector<std::pair<double,double>> choices;
    double sum=0;
    for(size_t i=0;i<options.size();++i){
      double v=eval(options[i]),w=eval(weights[i]);
      if(w<0)throw std::runtime_error("Negative weight");
      if(w&&!(p["avoidRepeat"]=="true"&&state.last==v))choices.emplace_back(sum+=w,v);
    }
    if(choices.empty())throw std::runtime_error("No eligible choices");
    double sample=rng.unit()*sum;
    for(auto &entry:choices)if(entry.first>sample){state.last=entry.second;break;}
  }
  return state.last.value();
}
}
