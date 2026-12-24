#pragma once
#include "Harmony.hpp"
#include "Processes.hpp"
#include <array>
#include <cmath>
#include <set>
#include <sstream>
#include <iomanip>
#include <locale>
#include <cctype>
namespace score {
using Area=std::array<int,4>;
using Patch=std::vector<std::vector<std::string>>;
using Patches=std::map<std::string,std::vector<Patch>>;
// Canonicalise only shared history keys. The original uses rational beats,
// so 1/10 + 1/5 and 3/10 must compare by playhead ID. Keep the map's
// ordering strict and leave sample times and event durations untouched.
inline double historyBeat(double beat){
  if(!std::isfinite(beat))return beat;
  double whole;
  double part=std::modf(beat,&whole);
  return whole+std::round(part*1e12)/1e12;
}
template<class T> using GridTimeline=std::map<std::pair<int,int>,std::map<std::pair<double,int>,T>>;
using GridHistory=GridTimeline<std::string>;
struct GridMaterial{
  const std::map<std::string,Area> &areas;
  Patches &locals;
  const std::map<std::pair<int,int>,std::string> &cells;
  GridHistory &writes;
  const std::function<double(const std::string&)> &eval;
  Random &rng;
  Area frame,world;
  double now;
  int &budget;
  std::map<std::string,Area> *regions=nullptr;
  GridTimeline<double> *shifts=nullptr;
  std::function<std::string(const std::string&)> resolve;
  std::function<bool(const std::string&)> bound;
  int lane=0;
  const GridHistory *forecastWrites=nullptr;
  const GridTimeline<double> *forecastShifts=nullptr;
  template<class T> const T *latest(const GridTimeline<T> &actual,const GridTimeline<T> *forecast,int x,int y)const{
    std::pair<double,int> stamp{-INFINITY,0};
    const T *result=nullptr;
    for(auto bank:{&actual,forecast}){
      if(!bank)continue;
      auto it=bank->find({x,y});
      if(it==bank->end())continue;
      auto pos=it->second.upper_bound({now,lane});
      while(pos!=it->second.begin()){
        --pos;
        if(pos->first<=stamp)break;
        if(bank==forecast&&pos->first.second==lane)continue;
        stamp=pos->first;result=&pos->second;break;
      }
    }
    return result;
  }
  double shiftAt(int x,int y)const{
    auto value=shifts?latest(*shifts,forecastShifts,x,y):nullptr;
    return value?*value:0;
  }
  std::string symbol(const std::string &v)const{return resolve?resolve(v):v;}
  static bool flag(const std::string &v){
    if(v!="true"&&v!="false")throw std::runtime_error("Expected boolean");
    return v=="true";
  }
  static auto randomArgs(const std::string &call){
    return orderedArgs(call,{"target","method","amount","seed","values","min","max","step","param","strip"});
  }
  static std::pair<int,int> sliceBounds(const std::string &call,int size,
                                        const std::function<double(const std::string&)> &number){
    int start=-1,end=-1;
    for(auto &[key,expr]:orderedArgs(call,{"start","end"})){
      double n=number(expr);
      if(!std::isfinite(n)||n<0||n>size||n!=std::floor(n))
        throw std::runtime_error(call.substr(0,call.find('('))+" "+key+" must be an integer from 0 to "+std::to_string(size));
      (key=="start"?start:end)=int(n);
    }
    if(start<0||end<=start)throw std::runtime_error("Invalid slice bounds");
    return {start,end};
  }
  bool regionValue(const std::string &expr)const{
    if(regions&&regions->count(expr))return true;
    if(areas.count(expr))return !locals.count(expr)&&(!bound||!bound(expr));
    size_t prefix=expr.rfind("world.",0)==0?6:0;
    return expr.compare(prefix,7,"region(")==0&&split(expr.substr(prefix),'.').size()==1;
  }
  bool gridValue(const std::string &expr)const{
    auto start=expr.rfind("[",0)==0?1u:0u;
    auto name=expr.substr(start,expr.find_first_of("[.,",start)-start);
    if(locals.count(name))return true;
    // Indexing selects a partition, never a named frame. A local list or
    // pattern may share its name with a sequence in the same score.
    if(start+name.size()<expr.size()&&expr[start+name.size()]=='[')return false;
    return expr.compare(start,7,"region(")==0||expr.compare(start,13,"world.region(")==0||
      ((areas.count(name)||(regions&&regions->count(name)))&&regionValue(name));
  }
  std::string snapshot(int x,int y)const{
    auto src=read(x,y);
    double shift=shiftAt(x,y);
    if(shift!=0)src="transpose("+literal(shift)+",{"+src+"})";
    return src;
  }
  void charge(int64_t n){
    if(n<=0||n>budget)throw std::runtime_error("Grid transform work limit");
    budget-=int(n);
  }
  std::string read(int x,int y)const{
    auto pos=std::make_pair(x,y);
    if(auto value=latest(writes,forecastWrites,x,y))return *value;
    auto c=cells.find(pos);return c==cells.end()?"":c->second;
  }
  int integer(std::string field,int low=0){
    return Harmony::integer(eval(field.substr(field.find(':')+1)),low,65536);
  }
  Area address(std::string name){
    if(regions&&regions->count(name))return regions->at(name);
    if(areas.count(name))return areas.at(name);
    bool absolute=name.rfind("world.",0)==0;
    if(absolute)name.erase(0,6);
    if(name.rfind("region(",0)!=0||name.back()!=')')throw std::runtime_error("Expected a region");
    auto fields=orderedArgs(name,{"x","y","width","height"});
    if(fields.size()!=4)throw std::runtime_error("Expected x, y, width and height");
    auto base=absolute?world:frame;
    Area r{};
    for(auto &[key,expr]:fields){
      int i=key=="x"?0:key=="y"?1:key=="width"?2:3;
      r[i]=integer(expr,i>=2?1:0);
    }
    if(r[0]+r[2]>base[2]||r[1]+r[3]>base[3])throw std::runtime_error("Region outside frame");
    r[0]+=base[0];r[1]+=base[1];return r;
  }
  static Patch transpose(const Patch &p){
    Patch out(p.front().size(),std::vector<std::string>(p.size()));
    for(size_t i=0;i<p.size();++i)for(size_t j=0;j<p[i].size();++j)out[j][i]=p[i][j];
    return out;
  }
  std::vector<Patch> collection(std::string expr,int depth){
    if(depth>32)throw std::runtime_error("Grid expression too deep");
    if(expr.empty()||expr.back()=='.')throw std::runtime_error("Missing grid material");
    if(locals.count(expr)){
      auto &items=locals.at(expr);
      for(auto &p:items)charge(p.size()*p.front().size());
      return items;
    }
    std::vector<Patch> out;
    if(expr.size()>2&&expr.front()=='['&&expr.back()==']'){
      for(auto &arg:split(expr.substr(1,expr.size()-2)))out.push_back(material(arg,depth+1));
    }else{
      auto parts=split(expr,'.');
      auto last=parts.back();
      bool x=last.rfind("sliceX(width:",0)==0;
      if(!x&&last.rfind("sliceY(height:",0)!=0)return {material(expr,depth+1)};
      if(parts.size()<2||last.back()!=')')throw std::runtime_error("Invalid partition");
      auto p=material(expr.substr(0,expr.size()-last.size()-1),depth+1);
      auto n=integer(last.substr(0,last.size()-1),1);
      charge(p.size()*p[0].size());
      if(x)p=transpose(p);
      for(size_t i=0;i<p.size();i+=n){
        Patch strip(p.begin()+i,p.begin()+std::min(p.size(),i+n));
        out.push_back(x?transpose(strip):std::move(strip));
      }
    }
    if(out.empty())throw std::runtime_error("Empty partition");
    return out;
  }
  // Match random.sample(range(n), k), including its sparse rejection path.
  static std::vector<size_t> sample(Random &stream,size_t n,size_t k){
    size_t limit=21;
    if(k>5){size_t m=1;while(m<3*k)m*=4;limit+=m;}
    std::vector<size_t> result;
    if(n<=limit){
      std::vector<size_t> pool;
      for(size_t i=0;i<n;++i)pool.push_back(i);
      while(result.size()<k){
        auto j=stream.index(pool.size());
        result.push_back(pool[j]);pool[j]=pool.back();pool.pop_back();
      }
    }else{
      std::set<size_t> seen;
      while(result.size()<k){
        auto j=stream.index(n);
        if(seen.insert(j).second)result.push_back(j);
      }
    }
    return result;
  }
  // Keep strings, identifiers (including digits) and comparison operators intact.
  struct Slot{std::string *cell;size_t start,length;};
  static std::vector<Slot> slots(Patch &p,bool numeric){
    std::vector<Slot> out;
    for(auto &row:p)for(auto &s:row){
      for(size_t i=0;i<s.size();){
        auto c=(unsigned char)s[i];
        if(std::isspace(c)){++i;continue;}
        if(c=='"'){
          ++i;
          while(i<s.size()){
            auto t=s[i++];
            if(t=='"')break;
            if(t=='\\'&&i<s.size())++i;
          }
        }else if(std::isdigit(c)||(c=='.'&&i+1<s.size()&&std::isdigit((unsigned char)s[i+1]))){
          auto start=i;
          while(i<s.size()&&std::isdigit((unsigned char)s[i]))++i;
          if(i<s.size()&&s[i]=='.'){
            ++i;while(i<s.size()&&std::isdigit((unsigned char)s[i]))++i;
          }
          if(i<s.size()&&(s[i]=='e'||s[i]=='E')){
            ++i;if(i<s.size()&&(s[i]=='+'||s[i]=='-'))++i;
            while(i<s.size()&&std::isdigit((unsigned char)s[i]))++i;
          }
          if(numeric)out.push_back({&s,start,i-start});
        }else{
          if(!numeric&&(c=='<'||c=='>'||c=='^'||c=='v')){
            auto left=i?s.find_last_not_of(" \t\r\n",i-1):s.npos;
            auto right=s.find_first_not_of(" \t\r\n",i+1);
            if((left==s.npos||s[left]=='{'||s[left]==';')&&
               (right==s.npos||s[right]=='}'||s[right]==';'))out.push_back({&s,i,1});
          }
          ++i;
          if(std::isalpha(c)||c=='_'||c=='\\')
            while(i<s.size()&&(std::isalnum((unsigned char)s[i])||s[i]=='_'))++i;
        }
      }
    }
    return out;
  }
  static std::string literal(double v){
    if(!std::isfinite(v))throw std::runtime_error("Nonfinite replacement");
    std::ostringstream text;
    text.imbue(std::locale::classic());
    text<<std::setprecision(17)<<v;
    auto result=text.str();
    return v<0?"("+result+")":result;
  }
  static auto wrapperArgs(const std::string &call){
    static const std::vector<std::string> mask={"pattern","instruction","rotate"},
      transpose={"semitones","instruction"},silent={"part","instruction"};
    return orderedArgs(call,call.front()=='m'?mask:call.front()=='t'?transpose:silent);
  }
  // Validate without evaluating pattern cursors or trigger variables.
  static std::string soundingBody(const std::string &quoted){
    if(quoted.size()<3||quoted.front()!='{'||quoted.back()!='}')
      throw std::runtime_error("Expected a quoted sounding cell");
    auto body=quoted.substr(1,quoted.size()-2);
    auto leaf=body;
    while(leaf.rfind("mask(",0)==0||leaf.rfind("transpose(",0)==0){
      auto args=wrapperArgs(leaf);
      auto it=std::find_if(args.begin(),args.end(),[](auto &a){return a.first=="instruction";});
      if(it==args.end()||it->second.size()<3||it->second.front()!='{'||it->second.back()!='}')
        throw std::runtime_error("Expected a quoted instruction");
      leaf=it->second.substr(1,it->second.size()-2);
    }
    auto op=leaf.substr(0,leaf.find('('));
    if(op!="note"&&op!="emit"&&op!="chord"&&op!="chop"&&op!="replayAudio")
      throw std::runtime_error("Expected a quoted sounding cell");
    return body;
  }
  // Materialise the edited leaf without touching wrapper arguments or
  // quoted cells inside unrelated instructions such as replace().
  static std::pair<size_t,size_t> editedLeaf(std::string &src,const std::string &key){
    src.erase(std::remove_if(src.begin(),src.end(),[](unsigned char c){return std::isspace(c);}),src.end());
    if(key.empty()||key.find_first_not_of("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_")!=key.npos)
      throw std::runtime_error("Invalid edited field");
    size_t start=0,end=src.size();
    while(!src.compare(start,5,"mask(")||!src.compare(start,10,"transpose(")||!src.compare(start,15,"playWhenSilent(")){
      auto open=src.find('(',start);
      if(end<=open+1||src[end-1]!=')')throw std::runtime_error("Invalid edited wrapper");
      auto fields=wrapperArgs(src.substr(start,end-start));
      auto args=split(src.substr(open+1,end-open-2));
      size_t index=0,offset=open+1;
      while(index<fields.size()&&fields[index].first!="instruction"){
        offset+=args[index].size()+1;
        ++index;
      }
      if(index==fields.size())throw std::runtime_error("Missing wrapped instruction");
      auto &body=fields[index].second;
      if(body.size()<3||body.front()!='{'||body.back()!='}')throw std::runtime_error("Expected a quoted note");
      start=offset+(args[index].size()-body.size())+1;
      end=start+body.size()-2;
    }
    return {start,end};
  }
  static std::string cellField(std::string src,const std::string &key,std::optional<std::string> replacement={}){
    auto [start,end]=editedLeaf(src,key);
    auto call=src.substr(start,end-start);
    auto name=call.substr(0,call.find('('));
    static const std::map<std::string,std::vector<std::string>> signatures={
      {"branch",{"condition","yes","no"}},
      {"cancelReset",{"counter"}},
      {"chop",{"name","slices","order","step","reverse"}},
      {"chord",{"degree","voices","step","hold","instrument","params","hits","inversion","spread","drop","voiceLead"}},
      {"emit",{"degree","hold","instrument","params"}},
      {"evolve",{"over"}},
      {"flow",{"from","direction","beats","curve","path","cells","transpose","reverse"}},
      {"follow",{"part","pitch","rhythm","transpose"}},
      {"followHarmony",{"name"}},
      {"fx",{"effect"}},
      {"gain",{"to","beats"}},
      {"groove",{"name","swing","division","offsets","phrase"}},
      {"harmony",{"name","root","mode"}},
      {"mask",{"pattern","instruction","rotate"}},
      {"mod",{"name","wave"}},
      {"modulate",{"control","name","min","max"}},
      {"note",{"degree","step","hold","instrument","params","hits"}},
      {"place",{"patch","into","clear"}},
      {"play",{"phrase"}},
      {"playWhenSilent",{"part","instruction"}},
      {"ramp",{"control","to","beats","from"}},
      {"rampCounter",{"counter","to","beats","stepped"}},
      {"recordAudio",{"name","beats"}},
      {"replace",{"instruction"}},
      {"replayAudio",{"name","duration","beats","speed","reverse","slice","slices","from","to","hits","step"}},
      {"resetCounter",{"counter","every","chance"}},
      {"rest",{"beats"}},
      {"scale",{"mode","root"}},
      {"section",{"name","inherit","transpose","density"}},
      {"send",{"effect","to","beats"}},
      {"set",{"step","hold","params"}},
      {"spectral",{"mode","source","amount","decay","after"}},
      {"splitFlow",{"directions","beats","from","curve","transpose","cells","collision"}},
      {"stop",{}},
      {"transpose",{"semitones","instruction"}},
      {"turn",{"direction"}},
      {"unmod",{"control"}},
      {"use",{"instrument"}},
      {"useGroove",{"name","amount"}},
      {"vocode",{"mode","source","amount","bands","attack","release","width","low","high","shift","tilt","mapping","rotate","seed","alternate","size","smear","bins","drive","freeze"}},
      {"wait",{"beats"}},
      {"when",{"part","trigger","instruction"}},
    };
    auto signature=signatures.find(name);
    if(signature==signatures.end())throw std::runtime_error("Unsupported cell edit for "+name);
    const bool controls=name=="set"||name=="note"||name=="chord"||name=="emit"||name=="fx"||name=="evolve";
    const auto &keys=signature->second;
    if((!controls|| (name=="emit"&&key=="step"))&&std::find(keys.begin(),keys.end(),key)==keys.end())
      throw std::runtime_error("Unknown edited field "+key);
    auto fields=orderedArgs(call,keys,controls);
    auto args=split(call.substr(name.size()+1,call.size()-name.size()-2));
    size_t index=0;
    while(index<fields.size()&&fields[index].first!=key)++index;
    if(!replacement){
      if(index==fields.size())throw std::runtime_error("Missing cell field "+key);
      return fields[index].second;
    }
    auto &value=*replacement;
    if(index==fields.size())args.push_back(key+":"+value);
    else args[index]=(args[index].rfind(key+":",0)==0?key+":":"")+value;
    std::string result=src.substr(0,start)+name+"(";
    for(size_t i=0;i<args.size();++i)result+=(i?",":"")+args[i];
    return result+")"+src.substr(end);
  }
  static std::string editedNote(std::string src,const std::string &key,double value){
    auto [start,end]=editedLeaf(src,key);
    if(end<start+7||src[end-1]!=')'||(src.compare(start,5,"note(")&&src.compare(start,5,"emit(")))
      throw std::runtime_error("Expected a note or emit inside the edited cell");
    auto args=split(src.substr(start+5,end-start-6));
    if(args.empty()||args[0].empty())throw std::runtime_error("Missing edited pitch");
    auto join=[](const auto &parts){
      std::string out;
      for(auto &arg:parts){if(!out.empty())out+=",";out+=arg;}
      return out;
    };
    auto replacement=literal(value);
    if(key=="degree"){
      const bool named=args[0].rfind("degree:",0)==0;
      auto pitch=args[0].substr(named?7:0);
      if(pitch.size()>1&&pitch.front()=='['&&pitch.back()==']'){
        auto voices=split(pitch.substr(1,pitch.size()-2));
        std::fill(voices.begin(),voices.end(),replacement);
        replacement="["+join(voices)+"]";
      }
      args[0]=(named?"degree:":"")+replacement;
    }else{
      bool changed=false;
      auto update=[&](std::string &arg){
        if(arg.rfind(key+":",0)==0){arg=key+":"+replacement;changed=true;}
      };
      for(size_t i=1;i<args.size();++i){
        auto &arg=args[i];
        if(arg.rfind("params:(",0)==0&&arg.back()==')'){
          auto params=split(arg.substr(8,arg.size()-9));
          for(auto &param:params)update(param);
          arg="params:("+join(params)+")";
        }else update(arg);
      }
      if(!changed)args.push_back(key+":"+replacement);
    }
    return src.substr(0,start+5)+join(args)+src.substr(end-1);
  }
  void randomise(Patch &p,const std::string &call,int depth){
    std::string target,method="\\shuffle",values;
    std::optional<Random> seeded;
    std::map<std::string,double> range;
    double amount=100;
    size_t strip=1;
    for(auto &[key,v]:randomArgs(call)){
      if(key=="seed")seeded.emplace(integer(v));
      else if(key=="target")target=symbol(v);
      else if(key=="method")method=symbol(v);
      else if(key=="amount")amount=eval(v);
      else if(key=="min"||key=="max"||key=="step")range[key]=eval(v);
      else if(key=="strip")strip=integer(v,1);
      else if(key=="values")values=v;
      else throw std::runtime_error("Unknown randomisation field "+key);
    }
    bool replace=method=="\\replace",columns=target=="\\columns",flat=target=="\\cells";
    bool numeric=target=="\\numeric",direction=target=="\\direction";
    if(!(amount>=0&&amount<=100)||(!replace&&method!="\\shuffle")||
       (!numeric&&!direction&&!flat&&!columns&&target!="\\rows"))throw std::runtime_error("Invalid grid randomisation");
    auto &stream=seeded?*seeded:rng;
    if(numeric||direction){
      auto tokens=slots(p,numeric);
      if(!tokens.empty())charge(tokens.size());
      std::vector<std::string> pool;
      if(replace){
        if(values.size()>2&&values.front()=='['&&values.back()==']'){
          for(auto &v:split(values.substr(1,values.size()-2))){
            if(numeric)pool.push_back(literal(eval(v)));
            else if(v.size()==3&&v.front()=='"'&&v.back()=='"'&&std::string("<>^v").find(v[1])!=std::string::npos)
              pool.push_back(v.substr(1,1));
            else throw std::runtime_error("Expected direction strings");
          }
        }else if(numeric&&range.size()==3){
          auto lo=range["min"],hi=range["max"],step=range["step"];
          if(!(step>0&&hi>=lo))throw std::runtime_error("Invalid replacement range");
          double count=std::floor((hi-lo)/step+1e-10)+1;
          if(!(count>=1&&count<=budget))throw std::runtime_error("Replacement range too large");
          charge(int64_t(count));
          for(int i=0;i<count;++i)pool.push_back(literal(lo+i*step));
        }
        if(pool.empty())throw std::runtime_error("Missing replacement values");
      }
      auto selected=sample(stream,tokens.size(),size_t(tokens.size()*amount/100));
      std::vector<std::string> picks;
      for(auto i:selected){
        auto &t=tokens[i];
        picks.push_back(replace?pool[stream.index(pool.size())]:t.cell->substr(t.start,t.length));
      }
      if(!replace)for(size_t i=picks.size();i>1;--i)std::swap(picks[i-1],picks[stream.index(i)]);
      std::map<size_t,std::string> changes;
      for(size_t i=0;i<selected.size();++i)changes[selected[i]]=picks[i];
      for(auto it=changes.rbegin();it!=changes.rend();++it){
        auto &t=tokens[it->first];t.cell->replace(t.start,t.length,it->second);
      }
      return;
    }
    if(columns)p=transpose(p);
    size_t w=p.front().size();
    if(flat){Patch cells;for(auto &row:p)for(auto &v:row)cells.push_back({v});p.swap(cells);strip=1;}
    size_t n=(p.size()+strip-1)/strip;
    auto selected=sample(stream,n,size_t(n*amount/100));
    Patch result;
    if(replace){
      std::vector<Patch> choices;
      if(flat){
        if(values.size()<3||values.front()!='['||values.back()!=']')throw std::runtime_error("Expected instruction array");
        for(auto &v:split(values.substr(1,values.size()-2))){
          if(v.size()>2&&v.front()=='{'&&v.back()=='}'){
            choices.push_back(Patch{{v.substr(1,v.size()-2)}});
          }else{
            bool absolute=v.rfind("world.",0)==0;
            auto call=absolute?v.substr(6):v;
            if(call.rfind("cell(",0)!=0||call.size()<20||call.substr(call.size()-15)!=").instruction()")
              throw std::runtime_error("Expected cell instruction");
            auto r=address((absolute?"world.region(":"region(")+call.substr(5,call.size()-20)+",1,1)");
            choices.push_back(Patch{{read(r[0],r[1])}});
          }
        }
        if(choices.empty())throw std::runtime_error("Empty instruction array");
      }else choices=collection(values,depth+1);
      std::map<size_t,std::vector<size_t>> bySize;
      for(size_t i=0;i<choices.size();++i){
        auto &q=choices[i];if(columns)q=transpose(q);
        if(q.front().size()==p.front().size())bySize[q.size()].push_back(i);
      }
      result=p;
      if(!flat)std::sort(selected.begin(),selected.end());
      if(!bySize.count(std::min(strip,p.size()))||(p.size()%strip&&!bySize.count(p.size()%strip)))
        throw std::runtime_error("Incompatible replacement strip");
      for(auto i:selected){
        auto &ids=bySize.at(std::min(strip,p.size()-i*strip));
        auto &q=choices[ids[stream.index(ids.size())]];
        std::copy(q.begin(),q.end(),result.begin()+i*strip);
      }
    }else{
      auto order=selected;
      for(size_t i=order.size();i>1;--i)std::swap(order[i-1],order[stream.index(i)]);
      std::vector<size_t> src(n);
      for(size_t i=0;i<n;++i)src[i]=i;
      for(size_t i=0;i<order.size();++i)src[selected[i]]=order[i];
      for(auto i:src)result.insert(result.end(),p.begin()+i*strip,p.begin()+std::min(p.size(),(i+1)*strip));
    }
    if(flat)p=Patch(result.size()/w,std::vector<std::string>(w));
    if(flat)for(size_t i=0;i<result.size();++i)p[i/w][i%w]=result[i][0];
    else p=columns?transpose(result):std::move(result);
  }
  Patch material(std::string expr,int depth=0){
    if(depth>32)throw std::runtime_error("Grid expression too deep");
    bool absolute=expr.rfind("world.",0)==0;
    auto parts=split(absolute?expr.substr(6):expr,'.');
    if(parts.empty())throw std::runtime_error("Empty patch");
    auto name=(absolute?"world.":"")+parts[0];
    size_t start=1;
    Patch p;
    for(size_t j=2;j<parts.size();++j){
      if(parts[j].rfind("interleave",0)==0){
        for(size_t k=1;k<j;++k)name+="."+parts[k];
        parts.erase(parts.begin()+1,parts.begin()+j);
        break;
      }
    }
    if(parts.size()>1&&parts[1].rfind("interleave",0)==0){
      if(parts[1].size()<13||parts[1].back()!=')')throw std::runtime_error("Invalid interleave");
      bool x=parts[1].rfind("interleaveX(",0)==0;
      if(!x&&parts[1].rfind("interleaveY(",0)!=0)throw std::runtime_error("Expected interleave");
      int strip=1;bool strict=false;
      for(auto &[field,v]:orderedArgs(parts[1],{"strip","strict"})){
        if(field=="strict")strict=flag(symbol(v));
        else strip=integer(v,1);
      }
      std::vector<Patch> sources;size_t length=0,width=0,total=0;
      for(auto &q:collection(name,depth+1)){
        if(x)q=transpose(q);
        if(strict&&width&&q[0].size()!=width)throw std::runtime_error("Unequal interleave dimensions");
        width=std::max(width,q[0].size());length=std::max(length,q.size());total+=q.size();
        sources.push_back(std::move(q));
      }
      charge(total*width);
      for(size_t i=0;i<length;i+=strip)for(auto &q:sources)
        for(size_t j=i;j<q.size()&&j<i+strip;++j){p.push_back(q[j]);p.back().resize(width);}
      if(x)p=transpose(p);
      start=2;
    }else if(locals.count(name)){
      if(locals.at(name).size()!=1)throw std::runtime_error("Select a partition first");
      p=locals.at(name).front();
    }else if(name.find('[')!=name.npos&&name.back()==']'&&locals.count(name.substr(0,name.find('[')))){
      auto pos=name.find('[');
      auto &items=locals.at(name.substr(0,pos));
      auto index=integer(name.substr(pos+1,name.size()-pos-2));
      if(index>=items.size())throw std::runtime_error("Partition index outside array");
      p=items[index];
    }else{
      auto r=address(name);charge(int64_t(r[2])*r[3]);
      p.resize(r[3]);
      for(int y=0;y<r[3];++y)for(int x=0;x<r[2];++x)p[y].push_back(snapshot(r[0]+x,r[1]+y));
    }
    for(size_t i=start;i<parts.size();++i){
      auto &cmd=parts[i];auto open=cmd.find('(');
      if(open==cmd.npos||cmd.back()!=')')throw std::runtime_error("Malformed patch command");
      auto op=cmd.substr(0,open);auto fields=split(cmd.substr(open+1,cmd.size()-open-2));
      auto value=[&](size_t j){auto &f=fields.at(j);return f.substr(f.find(':')+1);};
      charge(p.size()*p.front().size());
      if(op=="duplicate")continue;
      if(op=="mirror"){
        auto axis=symbol(orderedArgs(cmd,{"axis"}).at(0).second);
        if(axis!="\\x"&&axis!="\\y"&&axis!="\\both")throw std::runtime_error("Invalid mirror axis");
        if(axis!="\\x")std::reverse(p.begin(),p.end());
        if(axis!="\\y")for(auto &line:p)std::reverse(line.begin(),line.end());
      }else if(op=="sliceX"||op=="sliceY"){
        if(op=="sliceX")p=transpose(p);
        auto [a,b]=sliceBounds(cmd,int(p.size()),eval);
        p=Patch(p.begin()+a,p.begin()+b);
        if(op=="sliceX")p=transpose(p);
      }else if(op=="repeat"){
        int nx=1,ny=1;
        for(size_t j=0;j<fields.size();++j)
          if(fields[j].rfind("y:",0)==0||(j==1&&fields[j]==value(j)))ny=integer(value(j),1);
          else nx=integer(value(j),1);
        charge(int64_t(nx)*ny*p.size()*p[0].size());
        auto old=p;p.clear();
        for(int k=0;k<ny;k++)for(auto &line:old){
          p.emplace_back();for(int l=0;l<nx;l++)p.back().insert(p.back().end(),line.begin(),line.end());
        }
      }else if(op=="randomise"){
        randomise(p,cmd,depth);
      }else throw std::runtime_error("Unknown patch method "+op);
    }
    return p;
  }
  bool apply(const std::string &s){
    if(s.rfind("place(",0)==0&&s.back()==')'){
      Patch p;
      Area r{};
      bool clear=false;
      for(auto &[key,value]:orderedArgs(s,{"patch","into","clear"})){
        if(key=="patch")p=material(value);
        else if(key=="into")r=address(value);
        else clear=flag(symbol(value));
      }
      if(p.empty()||!r[2])throw std::runtime_error("Expected patch and destination");
      if(p.size()>r[3]||p[0].size()>r[2])throw std::runtime_error("Patch exceeds destination");
      int h=clear?r[3]:int(p.size()),w=clear?r[2]:int(p[0].size());
      charge(int64_t(h)*w);
      for(int y=0;y<h;y++)for(int x=0;x<w;x++){
        auto point=std::make_pair(r[0]+x,r[1]+y);
        writes[point][{now,lane}]=(y<p.size()&&x<p[0].size())?p[y][x]:"";
        if(shifts)(*shifts)[point][{now,lane}]=0;
      }
      return true;
    }
    auto eq=s.find('=');
    if(eq==s.npos||eq==0||s.find('(')<eq)return false;
    auto rhs=s.substr(eq+1),key=s.substr(0,eq);
    if(regions&&regionValue(rhs)){
      (*regions)[key]=address(rhs);
      locals.erase(key);return true;
    }
    if(gridValue(rhs)){
      locals[key]=collection(rhs,0);
      if(regions)regions->erase(key);
      return true;
    }
    return false;
  }
};
}
