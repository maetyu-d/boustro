#pragma once
#include "Study.hpp"
#include <array>
#include <sstream>
#include <iomanip>
namespace score {
struct Lists{
  std::map<std::string,std::array<int,4>> regions;
  // Unevaluated grid instructions travel with the playhead's other local values.
  std::map<std::string,std::string> instructions;
  std::map<std::string,Pattern::RecordPtr> records;
  std::map<std::string,std::string> data;
  // Stored lists feed the expression parser. Encode immutable values with
  // enough digits to round-trip when an indexed expression is expanded.
  static std::string literal(double n){
    std::ostringstream out;out<<std::setprecision(17)<<n;return out.str();
  }
  static std::string literal(const std::vector<double> &values){
    std::string out="[";
    for(double value:values){if(out.size()>1)out+=",";out+=literal(value);}
    return out+"]";
  }
  static std::string literal(const Pattern::Record &record){
    std::string out="(";
    auto field=[&](const auto &entry){
      if(out.size()>1)out+=",";
      out+=entry.first+":"+literal(entry.second);
    };
    for(auto &v:record.values)field(v);
    for(auto &v:record.strokes)field(v);
    return out+")";
  }
  static std::string literal(const Pattern::Item &item){
    if(auto n=std::get_if<double>(&item))return literal(*n);
    if(auto name=std::get_if<std::string>(&item))return *name;
    if(auto group=std::get_if<Pattern::Group>(&item))return literal(**group);
    return literal(*std::get<Pattern::RecordPtr>(item));
  }
  static size_t end(const std::string &s,size_t start){
    int depth=0;
    for(size_t i=start;i<s.size();++i){
      depth+=(s[i]=='[')-(s[i]==']');
      if(!depth)return i;
    }
    throw std::runtime_error("Unclosed list");
  }
  template<class Eval>
  std::string expand(const std::string &s,Eval &number,int depth=0)const{
    if(depth>32)throw std::runtime_error("List nesting limit");
    std::string out;
    for(size_t i=0;i<s.size();){
      std::string value;
      if(s[i]=='['){
        auto stop=end(s,i);
        value="["+expand(s.substr(i+1,stop-i-1),number,depth+1)+"]";
        i=stop+1;
      }else if(isalpha((unsigned char)s[i])||s[i]=='_'){
        size_t start=i++;
        while(i<s.size()&&(isalnum((unsigned char)s[i])||s[i]=='_'))++i;
        value=s.substr(start,i-start);
        if(data.count(value)&&i<s.size()&&s[i]=='[')value=data.at(value);
      }else{out+=s[i++];continue;}
      while(!value.empty()&&value[0]=='['&&i<s.size()&&s[i]=='['){
        auto stop=end(s,i);
        double index=number(expand(s.substr(i+1,stop-i-1),number,depth+1));
        auto values=arrayItems(value);
        if(index<0||index>=values.size()||floor(index)!=index)throw std::runtime_error("Invalid list index");
        value=values[size_t(index)];
        i=stop+1;
        if(!value.empty()&&value[0]!='['&&value[0]!='('&&value[0]!='\\')value="("+value+")";
      }
      out+=value;
      if(out.size()>262144)throw std::runtime_error("Expanded cell too large");
    }
    return out;
  }
};
// Recover the parent score position after a nested flow consumed real beats.
inline double writtenTime(double elapsed,double length,const std::vector<double>& weights){
  if(weights.empty()||elapsed>=length||elapsed<=0)return elapsed;
  double total=0;
  for(double weight:weights)total+=weight;
  double remaining=elapsed/length*total;
  for(size_t i=0;i<weights.size();++i){
    if(remaining<=weights[i])
      return length*(i+remaining/weights[i])/weights.size();
    remaining-=weights[i];
  }
  return length;
}
inline double warpTime(double t,double length,const std::vector<double>& weights){
  if(weights.empty()||t>=length)return t;
  double total=0,sum=0;
  for(size_t i=0;i<weights.size();++i){
    total+=weights[i];sum+=weights[i]*std::clamp(t*weights.size()/length-i,0.,1.);
  }
  return length*sum/total;
}
}
