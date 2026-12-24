#pragma once
#include "Expression.hpp"
#include <algorithm>
#include <variant>
#include <memory>
namespace score {
inline std::vector<std::string> split(const std::string& text,char delim=','){
  std::vector<std::string> parts;
  int level=0;size_t start=0;
  for(size_t i=0;i<text.size();++i){
    char c=text[i];
    if(c=='('||c=='[')++level;
    if(c==')'||c==']')--level;
    if(!level&&c==delim){parts.push_back(text.substr(start,i-start));start=i+1;}
  }
  if(level)throw std::runtime_error("Unbalanced expression");
  if(start<text.size())parts.push_back(text.substr(start));
  return parts;
}
// Preserve source order for stateful expressions, including named arguments.
inline std::vector<std::pair<std::string,std::string>> orderedArgs(
    const std::string &cmd,const std::vector<std::string> &keys,bool extra=false){
  auto start=cmd.find('(');
  if(start==cmd.npos||cmd.back()!=')')throw std::runtime_error("Invalid automation call");
  std::vector<std::pair<std::string,std::string>> out;
  for(auto &arg:split(cmd.substr(start+1,cmd.size()-start-2))){
    auto colon=arg.find(':');
    if(colon>arg.find('(')||colon>arg.find('['))colon=arg.npos;
    if(colon==arg.npos&&out.size()>=keys.size())throw std::runtime_error("Too many call arguments");
    auto key=colon==arg.npos?keys[out.size()]:arg.substr(0,colon);
    if(key.empty()||(!extra&&std::find(keys.begin(),keys.end(),key)==keys.end()))
      throw std::runtime_error("Unknown argument "+key);
    for(auto &prev:out)if(prev.first==key)throw std::runtime_error("Duplicate argument "+key);
    out.emplace_back(key,colon==arg.npos?arg:arg.substr(colon+1));
  }
  return out;
}
struct Pattern{
  using Group=std::shared_ptr<const std::vector<double>>;
  struct Record {
    std::map<std::string,double> values;
    std::map<std::string,std::vector<double>> strokes;
  };
  using RecordPtr=std::shared_ptr<const Record>;
  using Item=std::variant<double,std::string,Group,RecordPtr>;
  std::vector<Item> values;
  size_t cursor=0,every=0;
  bool shuffleEvery=false;
  std::vector<Item> cycle;
  template<class RNG> static void sample(std::vector<Item>& v,RNG &rng){
    auto pool=v;
    for(size_t i=0;i<v.size();++i){
      auto j=rng.index(pool.size());
      v[i]=pool[j];pool[j]=pool.back();pool.pop_back();
    }
  }
  template<class RNG> Item next(RNG &rng){
    size_t index=cursor%values.size(),lap=cursor++/values.size();
    if(!index){
      cycle=values;
      if(every&&(lap+1)%every==0){
        if(shuffleEvery)sample(cycle,rng);else std::reverse(cycle.begin(),cycle.end());
      }
    }
    return cycle.at(index);
  }
  template<class Eval,class RNG,class Symbol> void transform(std::string text,Eval &eval,RNG &rng,Symbol &symbol){
    if(values.empty()||values.size()>1024)throw std::runtime_error("Invalid pattern length");
    while(!text.empty()){
      auto start=text.find('(');
      if(start==text.npos)throw std::runtime_error("Invalid pattern transform");
      int depth=1;size_t stop=start;
      while(++stop<text.size()){
        if(text[stop]=='(')++depth;
        if(text[stop]==')'&&!--depth)break;
      }
      if(depth)throw std::runtime_error("Invalid pattern transform");
      auto op=text.substr(0,stop+1);text.erase(0,stop+1);
      // Each operation constructs a fresh pattern with its own cursor.
      every=cursor=0;shuffleEvery=false;cycle.clear();
      if(op==".shuffle()")sample(values,rng);
      else if(op==".reverse()")std::reverse(values.begin(),values.end());
      else if(op==".palindrome()"){
        for(int n=int(values.size())-2;n>0;--n)values.push_back(values[n]);
      }else{
        bool periodic=op.rfind(".every(",0)==0;
        auto args=orderedArgs(op,periodic?std::vector<std::string>{"n","action"}:std::vector<std::string>{"n"});
        if(args.size()!=(periodic?2:1))throw std::runtime_error("Missing pattern argument");
        double v=0;
        std::string action;
        for(auto &[key,expr]:args){
          if(key=="n")v=eval(expr);
          else action=symbol(expr);
        }
        if(v!=floor(v)||fabs(v)>100000)throw std::runtime_error("Expected integer");
        int n=int(v),size=int(values.size());
        if(op.rfind(".rotate(",0)==0)std::rotate(values.begin(),values.begin()+(n%size+size)%size,values.end());
        else if(periodic&&n>0&&(action=="\\reverse"||action=="\\shuffle")){every=n;shuffleEvery=action=="\\shuffle";}
        else if(op.rfind(".stutter(",0)==0&&n>0&&n*size<=1024){
          auto old=values;values.clear();
          for(auto item:old)values.insert(values.end(),n,item);
        }else throw std::runtime_error("Invalid pattern transform");
      }
      if(values.size()>1024)throw std::runtime_error("Pattern too long");
    }
  }
};
struct Groove{
  double division=1,amount=0;
  std::string name;
  std::shared_ptr<const std::vector<double>> offsets;
  bool operator==(const Groove &g)const{
    return division==g.division&&amount==g.amount&&name==g.name&&
      (offsets==g.offsets||(offsets&&g.offsets&&*offsets==*g.offsets));
  }
  static Groove make(std::string key,double d,std::vector<double> values){
    if(key.size()<2||key.front()!=char(92)||key=="\\off"||!(d>0)||!std::isfinite(d))
      throw std::runtime_error("Invalid groove name or division");
    if(values.empty()||values.size()>512)throw std::runtime_error("Expected 1 to 512 groove offsets");
    double low=std::min(0.,*std::min_element(values.begin(),values.end()));
    for(auto &v:values){
      v-=low;
      if(!(v<d))throw std::runtime_error("Groove displacement must be shorter than division");
    }
    return {d,1,std::move(key),std::make_shared<const std::vector<double>>(std::move(values))};
  }
  double move(double t)const{
    if(!amount||!offsets)return t;
    const auto &steps=*offsets;
    double phase=t/division,whole=std::floor(phase);
    double index=std::fmod(whole,double(steps.size()));
    size_t i=size_t(index<0?index+steps.size():index);
    double a=steps[i],b=steps[(i+1)%steps.size()];
    return t+amount*(a+(b-a)*(phase-whole));
  }
};
}
