#pragma once
#include <cmath>
#include <functional>
#include <map>
#include <string>
#include <vector>
#include <stdexcept>

namespace score {
class Expression {
  const std::string &source;
  const std::map<std::string,double> &variables;
  const std::map<std::string,std::vector<double>> *arrays=nullptr;
  size_t pos=0;
  bool take(char c){
    if(pos>=source.size()||source[pos]!=c)return false;
    ++pos;return true;
  }
  void expect(char c){
    if(!take(c))throw std::runtime_error("Missing delimiter in "+source);
  }
  double value(int depth,int minimum=0){
    if(depth>64)throw std::runtime_error("Expression nesting limit");
    double left=0;
    if(take('-'))left=-value(depth+1,10);
    else if(take('(')){left=value(depth+1);expect(')');}
    else if(take('[')){
      std::vector<double> data;
      do{data.push_back(value(depth+1));}while(take(','));
      expect(']');expect('[');
      double index=value(depth+1);expect(']');
      if(index!=floor(index)||index<0||index>=data.size())throw std::runtime_error("List index outside range");
      left=data[size_t(index)];
    }else if(isalpha((unsigned char)source[pos])||source[pos]=='_'){
      size_t begin=pos;
      while(pos<source.size()&&(isalnum((unsigned char)source[pos])||source[pos]=='_'))++pos;
      auto key=source.substr(begin,pos-begin);
      if(source.compare(pos,7,".next()")==0){
        if(!patternNext)throw std::runtime_error("Pattern unavailable in this expression");
        pos+=7;left=patternNext(key);
      }else if((key=="attract"||key=="last"||key=="density"||key=="silent")&&take('(')){
        if(!relationship)throw std::runtime_error("Missing playhead history");
        std::vector<std::string> fields;
        size_t start=pos;int level=1;
        while(pos<source.size()&&level){
          char c=source[pos++];
          if(c=='('||c=='[')++level;
          if(c==')'||c==']')--level;
          if(!level||(level==1&&c==',')){
            fields.push_back(source.substr(start,pos-start-1));start=pos;
          }
        }
        if(level)throw std::runtime_error("Unclosed relationship");
        left=relationship(key,fields);
      }else if(key=="rand"&&take('(')){
        double n=value(depth+1);expect(')');
        if(!draw||n<1||n>2147483647||floor(n)!=n)throw std::runtime_error("Invalid rand bound");
        left=draw(size_t(n));
      }else if(take('[')){
        double idx=value(depth+1);expect(']');
        if(!arrays||!arrays->count(key)||idx<0||idx!=floor(idx)||idx>=arrays->at(key).size())throw std::runtime_error("Invalid index for "+key);
        left=arrays->at(key)[size_t(idx)];
      }else if(!variables.count(key)&&fallback)left=fallback(key);
      else if(!variables.count(key))throw std::runtime_error("Undefined variable "+key);
      else left=variables.at(key);
    }else{
      size_t used=0;
      try{left=std::stod(source.substr(pos),&used);}catch(const std::exception&){throw std::runtime_error("Invalid expression: "+source);}
      pos+=used;
    }
    while(pos<source.size()){
      char op=source[pos];
      bool shift=(op=='>'||op=='<')&&source[pos+1]==op;
      bool comparison=!shift&&(op=='<'||op=='>'||((op=='!'||op=='=')&&source[pos+1]=='='));
      bool equal=comparison&&source[pos+1]=='=';
      int precedence=op=='|'?1:op=='^'?2:op=='&'?3:comparison?(op=='!'||op=='='?4:5):
                     shift?6:op=='+'||op=='-'?7:op=='*'||op=='/'||op=='%'?8:-1;
      if(precedence<minimum)break;
      pos+=shift||equal?2:1;
      double right=value(depth+1,precedence+1);
      if(comparison){
        if(op=='<')left=equal?left<=right:left<right;
        else if(op=='>')left=equal?left>=right:left>right;
        else left=op=='!'?left!=right:left==right;
        continue;
      }
      if((op=='/'||op=='%')&&!right)throw std::runtime_error("Division by zero");
      switch(op){
        case '^':case '&':case '|':{
          if(floor(left)!=left||floor(right)!=right||fabs(left)>9e15||fabs(right)>9e15)throw std::runtime_error("Expected bit operands");
          int64_t a=left,b=right;left=op=='^'?(a^b):op=='&'?(a&b):(a|b);break;
        }
        case '>':case '<':
          if(floor(left)!=left||floor(right)!=right||right<0||right>52)throw std::runtime_error("Invalid bit shift");
          left=floor(ldexp(left,int(op=='>'?-right:right)));break;
        case '+':left+=right;break;
        case '-':left-=right;break;
        case '*':left*=right;break;
        case '/':left/=right;break;
        case '%':left-=floor(left/right)*right;break;
      }
    }
    if(!std::isfinite(left))throw std::runtime_error("Non-finite result");
    return left;
  }
public:
  std::function<double(const std::string&)> fallback;
  std::function<double(const std::string&,const std::vector<std::string>&)> relationship;
  std::function<double(const std::string&)> patternNext;
  std::function<size_t(size_t)> draw;
  Expression(const std::string& s,const std::map<std::string,double>& vars):source(s),variables(vars){}
  Expression(const std::string &s,const std::map<std::string,double>& vars,const std::map<std::string,std::vector<double>>& lists):source(s),variables(vars),arrays(&lists){}
  double evaluate(){
    auto result=value(0);
    if(pos!=source.size())throw std::runtime_error("Unsupported expression: "+source);
    return result;
  }
};
}
