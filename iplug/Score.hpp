#include <optional>
#include <any>
#pragma once
#include "Samples.hpp"
#include "Harmony.hpp"
#include "Processes.hpp"
#include "GridMaterial.hpp"
#include "Lists.hpp"
#include "Processor.hpp"
#include "Counters.hpp"
#include <vector>
#include <memory>
#include <string>
#include <stdexcept>
#include <cmath>
#include <map>
#include <algorithm>
#include <charconv>
namespace score {
struct ReplayGroup {};
struct Event { double beat, duration, hz, hold; int x,y; double degree; int lane=0; double amp=-1; int dx=1,dy=0; std::map<std::string,double> controls; int callerX=-1,callerY=-1,entryX=-1,entryY=-1; double launch=0,span=0; std::string effect; Slice slice; double transpose=0; std::string instrument; std::shared_ptr<Processor> processor; bool audible=true,reply=false;int phraseRow=0; std::shared_ptr<const ReplayGroup> replayGroup; bool flowTimed=false,queuedStroke=false; int replayRow=-1; };
struct MissingSharedValue:std::runtime_error{using std::runtime_error::runtime_error;};
struct ModWave{
  bool operator==(const ModWave &other)const{
    return kind==other.kind&&start==other.start&&period==other.period&&seed==other.seed;
  }
  double start,period;
  std::string kind;
  int64_t seed;
  double at(double t)const{
    double phase=(t-start)/period,lap=floor(phase),u=phase-lap;
    double level=kind=="sine"?(1-cos(6.283185307179586*u))/2:1-fabs(2*u-1);
    if(kind=="smoothRandom"){
      auto sample=[&](double offset){
        double n=fabs(seed+lap+offset);
        if(!(n<=UINT32_MAX))throw std::runtime_error("Random wave seed out of range");
        return Random(uint32_t(n)).unit();
      };
      double a=sample(0),b=sample(1);
      level=a+(b-a)*u*u*(3-2*u);
    }
    return nearbyint(1e6*level)/1e6;
  }
};
struct SharedMusic{
  using Stamp=std::pair<double,int>;
  template<class T> using Timeline=std::map<std::string,std::map<Stamp,T>>;
  GridHistory writes;
  GridTimeline<double> transpositions;
  struct Evolution {
    double from,to,start,duration;
    bool operator==(const Evolution &r)const{
      return std::tie(from,to,start,duration)==std::tie(r.from,r.to,r.start,r.duration);
    }
  };
  Timeline<Evolution> evolution;
  Timeline<ModWave> modulators;
  Timeline<Groove> grooves;
  Timeline<std::string> harmony;
  // Alternating writers can require one pass per handoff. Compare the
  // chronological prefix, including deleted keys and same-beat ordering.
  Stamp firstDifference(const SharedMusic &other)const{
    Stamp first{INFINITY,0};
    auto compare=[&](const auto &a,const auto &b){
      for(const auto &[key,history]:a){
        auto match=b.find(key);
        if(match==b.end()){
          if(!history.empty())first=std::min(first,history.begin()->first);
          continue;
        }
        const auto &rhs=match->second;
        auto left=history.begin(),right=rhs.begin();
        while(left!=history.end()&&right!=rhs.end()&&*left==*right){++left;++right;}
        if(left!=history.end())first=std::min(first,left->first);
        if(right!=rhs.end())first=std::min(first,right->first);
      }
      for(const auto &[key,history]:b)
        if(!history.empty()&&!a.count(key))first=std::min(first,history.begin()->first);
    };
    compare(writes,other.writes);
    compare(transpositions,other.transpositions);
    compare(evolution,other.evolution);
    compare(modulators,other.modulators);
    compare(grooves,other.grooves);
    compare(harmony,other.harmony);
    return first;
  }
  bool operator==(const SharedMusic &other)const{
    return evolution==other.evolution&&writes==other.writes&&transpositions==other.transpositions&&modulators==other.modulators&&grooves==other.grooves&&harmony==other.harmony;
  }
};
struct World:SharedMusic{
  std::shared_ptr<const SharedMusic> predicted;
  bool readShared=false;
  // Entry commands run in declaration order before any grid cell at that beat.
  std::map<int,int> entryOrder;
  std::set<double> boundaries;
  double sectionAt(double at)const{
    auto it=boundaries.upper_bound(historyBeat(at));
    return it==boundaries.begin()?-INFINITY:*std::prev(it);
  }
  // At equal beats the smaller playhead ID runs first. Only other lanes
  // can supply forecast values. A lane reads its own writes in cell order.
  template<class T> const T *lookup(Timeline<T> SharedMusic::*field,const std::string &name,
                                    double beat,int lane,double *at=nullptr,bool afterPlayheads=false){
    readShared=true;
    const T *found=nullptr;
    Stamp latest{-INFINITY,-1};
    auto inspect=[&](const SharedMusic &music,bool forecast){
      const auto &bank=music.*field;
      auto it=bank.find(name);
      if(it==bank.end())return;
      // A listener runs after the primary events at this beat. Keep its
      // actual lane for excluding its own forecast, even in that phase.
      auto pos=it->second.upper_bound({historyBeat(beat),afterPlayheads?std::numeric_limits<int>::max():lane});
      while(pos!=it->second.begin()){
        --pos;
        if(pos->first<=latest)break;
        if(forecast&&pos->first.second==lane)continue;
        found=&pos->second;latest=pos->first;break;
      }
    };
    inspect(*this,false);
    if(predicted)inspect(*predicted,true);
    if(at)*at=latest.first;
    return found;
  }
  RecordingHistory recordings;
  std::vector<std::tuple<std::string,double,double>> sampleDurations;
  std::map<std::pair<int,int>,std::map<std::string,std::map<double,double>>> edits;
};
struct Sequence {
  std::map<std::string,Area> areas;
  std::map<std::string,int> audioSources;
  std::map<std::string,std::set<int>> sourceLanes;
  std::shared_ptr<World> world=std::make_shared<World>();
  std::map<double,std::string> entries,sceneNames;
  std::map<std::string,std::string> sceneSources;
  std::map<std::string,std::pair<double,double>> limits;
  uint32_t seed=0;
  std::string instrument,inputVoice;
  std::map<std::string,double> inheritedTakes;
  struct Tuning { double root=440,period=2,hold=.25;std::vector<double> ratios;double divisions=12; };
  std::map<std::string,Tuning> tunings;
  using Controls=std::map<std::string,double>;
  std::map<std::string,Controls> bindingDefaults,inputControls,inputParamDefaults;
  std::map<std::string,double> inputHolds;
  std::set<std::pair<std::string,std::string>> nonContinuous;
  std::set<std::string> persistentVoices;
  std::map<std::string,std::string> pitchModes;
  static double scaleHz(double degree,double root,double period,const std::vector<double>& ratios){
    if(ratios.empty()||!(period>0&&root>0)||degree!=floor(degree)||fabs(degree)>20000)
      throw std::runtime_error("Invalid scale degree or tuning");
    int d=degree,n=ratios.size(),index=(d%n+n)%n;
    double hz=root*ratios[index]*pow(period,(d-index)/n);
    if(!(hz>=1&&hz<24000))throw std::runtime_error("Scale pitch out of range");
    return hz;
  }
  static bool pitched(const std::string &m){return m!="raw"&&m!="variant";}
  static double mapNote(const std::string &m,double degree,double root,double period,const std::vector<double>& ratios,double divisions){
    if(m=="midi")return 440*exp2((degree-69)/12.);
    if(m=="table"||m=="scaleDegree")return scaleHz(degree,root,period,ratios);
    if(m=="ratio"&&root>0)return root*degree;
    if(m=="nTet"&&root>0&&period>0&&divisions>0&&divisions==floor(divisions))return root*pow(period,degree/divisions);
    if(!pitched(m)||m=="frequency")return degree;
    throw std::runtime_error("Invalid pitch mapping");
  }
  std::map<std::string,std::map<std::string,std::pair<double,double>>> ranges;
  Lists inputLists;
  Harmony inputHarmony;
  std::string inputFollow;
  std::map<std::string,Pattern> inputPatterns;
  std::map<std::string,Process> inputProcesses;

  double inputShift=0,inputDensity=1,inputFlowShift=0;
  std::optional<Random> inputRandom;
  static bool strokeOrder(const Event &a,const Event &b){
    return std::make_pair(historyBeat(a.beat),a.phraseRow)<std::make_pair(historyBeat(b.beat),b.phraseRow);
  }
  struct Phrase{double span,column;std::vector<Event> events;int height=1;};
  std::map<std::string,Phrase> inputPhrases;
  std::map<std::string,std::vector<Phrase>> inputPhraseArrays;
  std::map<std::string,std::string> inputSymbols;
  std::map<std::string,std::pair<int,int>> inputAddresses;
  struct Automation{
    using Wave=ModWave;
    struct Modulation{
      Wave wave;double low,high,start;
      double interval()const{return std::max(1./16,wave.period/32);}
      double level(double t)const{return low+(high-low)*wave.at(t);}
      double segment(double t)const{return start+floor((t-start)/interval()+1e-10)*interval();}
    };
    std::map<std::string,Wave> waves;
    struct Line{double start,end,low,high;
      double at(double t)const{return low+(high-low)*std::clamp((t-start)/(end-start),0.,1.);}
    };
    std::map<std::pair<std::string,std::string>,Line> ramps;
    struct Sounding{double start,end;Controls values;int replayRow;};
    std::map<std::string,std::vector<Sounding>> sounding;
    std::map<std::pair<std::string,std::string>,Modulation> modulations;
  };
  using Line=Automation::Line;
  Automation *flowAutomation=nullptr;
  Counters inputCounters;
  struct EndState{
    Counters counters;
    Random rng{0};
    std::map<std::string,Pattern> patterns;
    std::map<std::string,Process> processes;
    std::string voice,follow;
    double spacing=0,gateLength=0;
    std::map<std::string,Controls> controls,paramDefaults;
    std::map<std::string,double> holds,variables;
    std::map<std::string,std::vector<double>> arrays;
    Lists lists;
    Harmony harmony;
    decltype(inputPhrases) phrases;
    decltype(inputPhraseArrays) phraseArrays;
    decltype(inputSymbols) symbols;
    decltype(inputAddresses) addresses;
  };
  EndState *continuation=nullptr;
  // Elapsed time until an outer arrangement redirect. This is independent
  // of the route length used to map written beats onto its speed curve.
  double interruptAt=INFINITY;
  std::vector<double> weights;
  std::map<std::string,std::vector<double>> inputArrays;
  int worldW=0,worldH=0,visits=0;
  std::vector<std::pair<int,int>> path;
  std::map<std::string,double> inputs;
  using History=std::map<std::string,std::vector<Event>>;
  using Response=std::function<void(const History&,std::vector<Event>&)>;
  std::vector<Response> *deferred=nullptr;
  std::set<std::string> publishedParts;
  bool *pendingCapture=nullptr;
  bool evaluatingReply=false;
  int replyStep=0;
  const History *triggerForecast=nullptr;
  std::set<std::string> *requestedTriggers=nullptr;
  double windowStart=0,retention=64,evictedThrough=-1;
  std::map<std::string,std::vector<Event>> donors;
  std::map<double,double> sectionLengths;
  bool controlEvents=false;
  int lane=0; std::string mode="scaleDegree";
  int x=0,y=0,w=1,h=1,dx=1,dy=0;
  // Rates in local beats per master beat. Clock phase is absolute, including
  // when a playhead re-enters a region or resumes in another streaming window.
  struct RegionClock {
    int x,y,width,height;
    double initial,target,span;
    RegionClock(int x,int y,int w,int h,double master,double bpm,double divisions,double to,double beats)
      :x(x),y(y),width(w),height(h),span(beats){
      if(!(master>0&&std::isfinite(master)&&bpm>=1&&bpm<=999&&to>=1&&to<=999&&
           divisions>=1&&divisions<=64&&divisions==std::floor(divisions)&&
           span>=0&&span<=1000000&&(bpm==to||span>0)))
        throw std::runtime_error("Invalid region tempo, subdivisions or ramp length");
      initial=bpm*divisions/master;target=to*divisions/master;
    }
    bool contains(int col,int row)const{return col>=x&&row>=y&&col-x<width&&row-y<height;}
    double elapsed(double start,double written)const{
      if(start>=span||initial==target)return written/target;
      // Invert the integral of the linear rate, then coast at the target.
      double slope=(target-initial)/span,rate=initial+slope*start;
      double remaining=span-start,capacity=remaining*(rate+target)*.5;
      if(written>=capacity)return remaining+(written-capacity)/target;
      return 2*written/(rate+std::sqrt(rate*rate+2*slope*written));
    }
  };
  std::vector<RegionClock> clocks;
  double tick=.25,origin=0;
  double step=1,hold=.25,root=440,period=2,divisions=12;
  std::vector<double> ratios;
  std::map<std::pair<int,int>,std::string> cells;
  static double number(std::string s){
    auto slash=s.find('/');
    auto parse=[](const std::string &t){
      size_t end=0; double n=std::stod(t,&end);
      if(end!=t.size()||!std::isfinite(n))throw std::runtime_error("Expected a number");
      return n;
    };
    double value=parse(s.substr(0,slash));
    if(slash!=s.npos)value/=parse(s.substr(slash+1));
    if(!std::isfinite(value))throw std::runtime_error("Invalid fraction");
    return value;
  }
  // Reserve literal takes up front. Runtime expressions must see the
  // playhead's current bindings, counters and RNG exactly once.
  static SampleCommand plannedTake(const std::string &text){
    bool dynamic=false;
    SampleCommand take(text,{},[&](const std::string &expr){
      if(expr.find_first_not_of("0123456789./")!=std::string::npos){
        dynamic=true;return 1.;
      }
      return number(expr);
    },nullptr,0,nullptr,[&](const std::string &,const std::string &value){
      if(!value.empty()&&value.front()==char(92))return value;
      dynamic=true;
      return std::string("\\runtime");
    });
    if(dynamic){take.duration=0;take.name.clear();}
    return take;
  }
  struct Cursor { bool branch=false; int work=0; std::any state; bool stopped=false; std::map<std::string,double> recorded; };
  std::vector<Event> run(int col,int row,double end,int flowDepth=0,Cursor *cursor=nullptr) const {
    if(cursor&&cursor->stopped)return {};
    if(w<=0||h<=0||(mode=="scaleDegree"&&ratios.empty()))throw std::runtime_error("Invalid sequence");
    int a=dx,b=dy;
    double beat=0,spacing=step,gateLength=hold;
    auto lengths=inheritedTakes;
    for(auto &item:cells){
      auto text=item.second;
      text.erase(std::remove_if(text.begin(),text.end(),[](unsigned char c){return std::isspace(c);}),text.end());
      if(text.rfind("recordAudio(",0)!=0)continue;
      auto take=plannedTake(text);
      if(take.duration)lengths.emplace(take.name,take.duration);
    }
    // A replay before the next write reads the previous window's actual take.
    if(cursor)for(const auto &[name,length]:cursor->recorded)lengths[name]=length;
    // An arrangement redirect cancels queued onsets, even if they were
    // generated in the previous scheduling window. Other entries do not.
    std::vector<double> redirects;
    for(const auto &[at,source]:entries){
      for(auto command:split(source,';')){
        command.erase(std::remove_if(command.begin(),command.end(),[](unsigned char c){return std::isspace(c);}),command.end());
        if(command.rfind("flow(",0)==0){redirects.push_back(at);break;}
        if(command.rfind("section(",0)==0){
          for(auto &[field,value]:orderedArgs(command,{"name","inherit","transpose","density"})){
            if(field!="inherit"||value.empty()||value.front()!=char(92))continue;
            auto parent=sceneSources.find(value.substr(1));
            if(parent==sceneSources.end())continue;
            for(auto inherited:split(parent->second,';')){
              inherited.erase(std::remove_if(inherited.begin(),inherited.end(),[](unsigned char c){return std::isspace(c);}),inherited.end());
              if(inherited.rfind("flow(",0)==0){redirects.push_back(at);break;}
            }
          }
        }
      }
    }
    auto entry=entries.begin();
    double lastEntry=-1;
    std::map<std::string,double> state,vars;
    auto symbols=inputSymbols;
    auto symbolValue=[&](const std::string &value){
      auto it=symbols.find(value);
      return it==symbols.end()?value:it->second;
    };
    auto addresses=inputAddresses;
    int patchBudget=100000;
    Patches patches;
    auto patterns=inputPatterns;
    std::map<std::string,std::pair<std::vector<std::string>,std::string>> functions;
    for(auto &item:cells){
      auto text=item.second;
      if(text.rfind("def ",0)!=0)continue;
      text.erase(std::remove_if(text.begin(),text.end(),[](unsigned char c){return std::isspace(c);}),text.end());
      auto open=text.find('('),end=text.find("){");
      if(open==text.npos||end==text.npos||text.back()!='}')throw std::runtime_error("Invalid definition");
      auto name=text.substr(3,open-3);
      auto params=split(text.substr(open+1,end-open-1));
      if(functions.count(name)||functions.size()>=128)throw std::runtime_error("Duplicate function or definition limit");
      std::set<std::string> seen={"sectionBeat","sectionLength","sectionProgress","flowStep","flowProgress",
                                  "beat","t","world","here","true","false"};
      if(name.empty()||seen.count(name))throw std::runtime_error("Invalid function name");
      for(auto &key:params)if(key.empty()||params.size()>32||!seen.insert(key).second)
        throw std::runtime_error("Invalid function parameter");
      functions[name]={std::move(params),text.substr(end+2,text.size()-end-3)};
    }
    Lists lists=inputLists;vars=inputs;auto arrays=inputArrays;int stepIndex=evaluatingReply?replyStep:0;
    auto listValue=[&](const std::string &name){
      auto it=lists.data.find(name);
      return it==lists.data.end()?name:it->second;
    };
    auto rngStorage=inputRandom?std::make_unique<Random>(*inputRandom):std::make_unique<Random>(seed+lane);
    auto &random=*rngStorage;
    std::vector<Event> result;
    auto counters=inputCounters;
    Harmony harmony=inputHarmony;
    // Ordinary routes share the playhead's elapsed clock and automation.
    // A fork and a response own independent state.
    auto localAutomation=flowAutomation?nullptr:std::make_unique<Automation>();
    auto &automation=flowAutomation?*flowAutomation:*localAutomation;
    auto &waves=automation.waves;
    auto &ramps=automation.ramps;
    auto &sounding=automation.sounding;
    auto &modulations=automation.modulations;
    auto clockAt=[&](double written){return origin+warpTime(written,end,weights);};
    // Parameter aliases share a caller's mutable pattern cursor. Resolve
    // them before binding any arguments so swaps and nested calls are safe.
    std::map<std::string,std::string> patternAliases;
    auto patternKey=[&](const std::string &name){
      auto it=patternAliases.find(name);
      return it==patternAliases.end()?name:it->second;
    };
    auto nextPattern=[&](const std::string &text)->std::optional<Pattern::Item>{
      if(text.size()<8||text.compare(text.size()-7,7,".next()"))return {};
      auto it=patterns.find(patternKey(text.substr(0,text.size()-7)));
      if(it==patterns.end())return {};
      return it->second.next(random);
    };
    auto patternNumbers=[](const Pattern::Item &item){
      if(auto group=std::get_if<Pattern::Group>(&item))return **group;
      if(auto n=std::get_if<double>(&item))return std::vector<double>{*n};
      throw std::runtime_error("Expected a number or numeric list from the pattern");
    };
    auto nextSymbol=[&](const std::string &text){
      if(auto item=nextPattern(text)){
        if(auto name=std::get_if<std::string>(&*item))return *name;
        throw std::runtime_error("Expected a symbol from the pattern");
      }
      return symbolValue(text);
    };
    std::function<double(const std::string&)> number;
    auto sourcePart=[&](const std::string &v){
      std::string part;
      auto name=symbolValue(v);
      std::optional<double> id;
      if(auto draw=nextPattern(v)){
        if(auto sym=std::get_if<std::string>(&*draw))name=*sym;
        else if(auto n=std::get_if<double>(&*draw))id=*n;
        else throw std::runtime_error("Invalid source part");
      }
      if(!id&&!name.empty()&&name.front()==char(92))part=name;
      else{
        double n=id?*id:number(v);
        if(!(n>=0&&n<=2147483647&&floor(n)==n))throw std::runtime_error("Invalid source part");
        part=std::to_string(int(n));
      }
      return part;
    };
    auto laterEvent=[](const Event *last,double lastAt,const Event &candidate,double at){
      if(!last||at!=lastAt)return !last||at>lastAt;
      if(last->reply!=candidate.reply)return candidate.reply;
      return candidate.reply||candidate.lane>=last->lane;
    };
    auto visitHistory=[&](const std::string &part,auto read){
      if(!donors.count(part))throw std::runtime_error("Unknown source part");
      // At equal times the original engine evaluates lower playhead IDs
      // first. A later lane can supply earlier history, never a future note.
      const double now=origin+warpTime(beat,end,weights);
      auto observe=[&](const Event &e){
        // A quoted response runs after the primary generation for this beat.
        if((e.reply||(!e.queuedStroke&&!evaluatingReply&&e.lane>lane))&&std::abs(e.beat-now)<1e-9)return;
        read(e,e.beat);
      };
      for(auto &e:donors.at(part))observe(e);
      if(triggerForecast&&requestedTriggers){
        auto prior=[&](int id){
          auto key=std::to_string(id);
          requestedTriggers->insert(key);
          auto found=triggerForecast->find(key);
          if(found==triggerForecast->end())return;
          // The forecast ends with replies published after all primary
          // notes. Read only missing primary events and earlier replies.
          const auto &notes=found->second;
          for(size_t i=donors.at(key).size();i<notes.size();++i)
            if(notes[i].reply||((evaluatingReply||id!=lane)&&!publishedParts.count(key)))observe(notes[i]);
        };
        if(sourceLanes.count(part)){for(int id:sourceLanes.at(part))prior(id);}
        else if(!part.empty()&&part.front()!=char(92))prior(std::stoi(part));
      }
      if(part==std::to_string(lane)||(sourceLanes.count(part)&&sourceLanes.at(part).count(lane)))
        for(auto &e:result)read(e,origin+e.beat);
    };
    std::string follow=inputFollow;
    // Expressions and phrase assignments can run before the next note,
    // including immediately after a conductor updates the shared scale.
    bool inEntry=false;
    auto musicOrder=[&]{
      auto it=world->entryOrder.find(lane);
      return inEntry&&it!=world->entryOrder.end()?it->second:lane;
    };
    auto activeHarmony=[&]() -> const Harmony& {
      if(!follow.empty()){
        auto tuning=world->lookup(&SharedMusic::harmony,follow,clockAt(beat),musicOrder(),nullptr,evaluatingReply);
        if(!tuning)throw MissingSharedValue("Missing harmony "+follow);
        harmony.scale(*tuning);
      }
      return harmony;
    };
    auto activeWave=[&](const std::string &name)->const ModWave&{
      auto found=world->lookup(&SharedMusic::modulators,name,clockAt(beat),musicOrder(),nullptr,evaluatingReply);
      if(!found)throw MissingSharedValue("Undefined variable or modulator "+name);
      return *found;
    };
    number=[&](const std::string &s)->double{
      Expression expression(s,vars,arrays);
      expression.fallback=[&](const std::string &name){
        const double at=clockAt(beat);
        auto ramp=world->lookup(&SharedMusic::evolution,name,at,musicOrder(),nullptr,evaluatingReply);
        if(ramp&&historyBeat(ramp->start)>=world->sectionAt(at))
          return ramp->from+std::clamp((at-ramp->start)/ramp->duration,0.,1.)*(ramp->to-ramp->from);
        return activeWave(std::string(1,char(92))+name).at(at);
      };
      expression.patternNext=[&](const std::string &name)->double{
        auto it=patterns.find(patternKey(name));
        if(it==patterns.end())throw std::runtime_error("Unknown pattern "+name);
        auto item=it->second.next(random);
        if(auto n=std::get_if<double>(&item))return *n;
        throw std::runtime_error("Expected a number from the pattern");
      };
      expression.relationship=[&](const std::string &op,const std::vector<std::string>& fields){
        std::string call=op+"(";
        for(size_t i=0;i<fields.size();++i){if(i)call+=",";call+=fields[i];}
        call+=")";
        if(op=="attract"){
          double midi=0,amount=1;
          bool pitch=false;
          std::string chord;
          for(auto &[k,v]:orderedArgs(call,{"midi","chord","amount"})){
            if(k=="midi"){midi=number(v);pitch=true;}
            else if(k=="chord")chord=nextSymbol(v);
            else amount=number(v);
          }
          if(!pitch||chord.empty())throw std::runtime_error("Expected pitch and chord");
          return midi+activeHarmony().attraction(midi,chord,amount);
        }
        const double now=origin+warpTime(beat,end,weights);
        double window=0,fallback=0;
        std::string key,part;
        std::vector<std::string> keys={"part"};
        if(op=="last")keys={"part","field","default"};
        if(op=="density")keys.push_back("beats");
        for(auto &[k,v]:orderedArgs(call,keys)){
          if(k=="part"){
            part=sourcePart(v);
          }else if(k=="field"){
            auto field=nextSymbol(v);
            if(field.size()<2||field.front()!=char(92))throw std::runtime_error("Expected field symbol");
            key=field.substr(1);
          }else if(k=="beats")window=number(v);
          else fallback=number(v);
        }
        if(!donors.count(part))throw std::runtime_error("Unknown source part");
        if(op=="last"&&key.empty())throw std::runtime_error("Expected field symbol");
        if(op=="density"&&(!(window>0)||(now>retention&&window>retention)))throw std::runtime_error("Invalid density window");
        const Event *latest=nullptr;
        double latestAt=0;
        int count=0;
        auto read=[&](const Event &e,double at){
          if(!e.audible||e.x<0||at>now+1e-9||at<now-retention-1e-9)return;
          if(op=="density"&&at>now-window+1e-9)++count;
          if(op=="silent"&&at+e.hold>now+1e-9)++count;
          if(op=="last"&&laterEvent(latest,latestAt,e,at)){latest=&e;latestAt=at;}
        };
        visitHistory(part,read);
        if(op=="density")return count/window;
        if(op=="silent")return count?0.:1.;
        if(!latest)return fallback;
        if(key=="degree")return latest->degree;
        if(key=="hold")return latest->hold;
        if(key=="beat")return latestAt;
        if(key=="age")return now-latestAt;
        if(key=="amp"&&latest->amp>=0)return latest->amp;
        return latest->controls.count(key)?latest->controls.at(key):fallback;
      };
      expression.draw=[&](size_t n){return random.index(n);};
      return expression.evaluate();
    };


    auto processes=inputProcesses;

    double shift=inputShift,density=inputDensity,sectionStart=0,sectionLength=end;
    Groove groove;
    std::map<std::pair<int,int>,double> degrees;
    std::string voice=inputVoice.empty()?instrument:inputVoice;
    // A params record replaces the previous record for this instrument.
    // Keep direct defaults underneath it so replacing the record reveals them.
    auto paramDefaults=inputParamDefaults;
    auto voiceControls=inputControls;
    auto holds=inputHolds;
    state=voiceControls[instrument];
    auto currentControls=[&]() -> Controls& {return voice==instrument?state:voiceControls[voice];};
    auto validate=[&](const std::string &key,double value){
      const auto &range=voice==instrument?limits:ranges.at(voice);
      if(!std::isfinite(value)||!range.count(key)||value<range.at(key).first||value>range.at(key).second)
        throw std::runtime_error("Invalid control: "+key);
    };
    auto levels=[&](Event &e,double at){
      for(const auto &[id,m]:modulations)if(id.first==e.instrument&&at>=m.start){
        double t=m.segment(at),u=t+m.interval();
        e.controls[id.second]=Line{t,u,m.level(t),m.level(u)}.at(at);
        if(id.second=="amp")e.amp=-1;
      }
      for(const auto &[id,r]:ramps)if(id.first==e.instrument&&at>=r.start&&at<r.end){
        e.controls[id.second]=r.at(at);
        if(id.second=="amp")e.amp=-1;
      }
    };
    // A sweep without an explicit start inherits the latest still-sounding
    // voice. Ratchets and chords are generated in voice order, not onset order.
    auto rememberVoice=[&](const Event &e){
      const auto &id=e.instrument;
      bool persistent=persistentVoices.count(id);
      if(!persistent&&e.hold<=0)return;
      auto &active=sounding[id];
      double now=historyBeat(clockAt(beat));
      double start=historyBeat(clockAt(e.beat));
      double release=persistent?INFINITY:historyBeat(clockAt(e.beat+e.hold));
      if(active.size()>=64&&active.size()%64==0)
        active.erase(std::remove_if(active.begin(),active.end(),[&](auto &n){return n.end<=now;}),active.end());
      auto pos=std::upper_bound(active.begin(),active.end(),start,
        [](double at,const auto &n){return at<n.start;});
      if(persistent){
        // A persistent update replaces only the previous note of this row.
        for(auto it=pos;it!=active.begin();){
          --it;
          if(it->replayRow==e.replayRow){it->end=start;break;}
        }
        for(auto it=pos;it!=active.end();++it)
          if(it->replayRow==e.replayRow){release=it->start;break;}
      }
      auto note=active.insert(pos,Automation::Sounding{start,release,e.controls,e.replayRow});
      if(e.amp>=0)note->values["amp"]=e.amp;
    };
    auto phrases=inputPhrases;
    auto phraseArrays=inputPhraseArrays;
    int savedX=0,savedY=0,savedA=1,savedB=0,savedStep=0;
    const int routeW=worldW?worldW:w,routeH=worldH?worldH:h;
    double resume=-1,launch=-1;
    struct EntryRoute{
      std::vector<double> curve;
      std::vector<std::pair<int,int>> path;
      int limit=0,visited=0;
      double transpose=0;
    } route;
    const RegionClock *localClock=nullptr;
    auto performed=[&](double offset){
      if(localClock)offset=localClock->elapsed(origin+beat,offset);
      if(resume<0||route.curve.empty())return beat+offset;
      double span=resume-launch;
      return launch+warpTime(writtenTime(beat-launch,span,route.curve)+offset,span,route.curve);
    };
    auto advanceRoute=[&](double length){
      double due=performed(length);
      beat=resume<0?due:std::min(resume,due);
      ++stepIndex;
    };
    // Snapshot values only. Evaluator closures are rebuilt against this window's cells.
    struct ReplyState{
      std::map<std::string,Pattern> patterns;
      std::optional<Random> rng;
      Counters clocks;
      Counters::Values readings;
      int step=0;
    };
    struct Listener{
      std::string part,body;double start=0,shift=0;int x=0,y=0;
      std::shared_ptr<ReplyState> replies;
    };
    Listener listener;
    std::string pitchDonor;
    double pitchShift=0;
    auto checkpoint=[&]{
      return std::tie(col,row,a,b,beat,spacing,gateLength,state,vars,patterns,lists,arrays,
        stepIndex,voice,voiceControls,paramDefaults,counters,random,processes,patches,addresses,symbols,shift,density,waves,modulations,groove,harmony,
        degrees,ramps,phrases,phraseArrays,follow,listener,pitchDonor,pitchShift,savedX,savedY,savedA,savedB,resume,launch,lastEntry,sectionStart,sectionLength,holds,sounding,savedStep,route);
    };
    auto snapshot=[&]{return std::apply([](const auto&... v){return std::make_tuple(v...);},checkpoint());};
    if(cursor&&cursor->state.has_value())
      checkpoint()=std::any_cast<const decltype(snapshot())&>(cursor->state);
    // Deferred replies finish after all lanes publish their notes. Consume
    // their values on resume without mutating a retained scheduler checkpoint.
    if(listener.replies){
      for(auto &[name,p]:listener.replies->patterns)if(patterns.count(name))patterns[name]=p;
      if(listener.replies->rng)random=*listener.replies->rng;
      listener.replies.reset();
    }
    if(lastEntry>=0)entry=entries.upper_bound(lastEntry);
    // Renew one segment at its boundary, after any intervening voice changes.
    auto scheduleModulation=[&](const auto &key,Automation::Modulation &m,double t){
      m.start=t;
      Event e{};e.x=-6;e.effect=key.second;e.instrument=key.first;e.lane=lane;
      e.duration=m.interval();e.beat=t-origin;e.flowTimed=true;e.degree=m.level(t);e.amp=m.level(t+e.duration);
      if(!(t+e.duration>t))throw std::runtime_error("Invalid modulation interval");
      ramps[key]={t,t+e.duration,e.degree,e.amp};
      result.push_back(e);
      if(result.size()>50000)throw std::runtime_error("Automation event limit");
    };
    auto respond=[&](double until){
      if(listener.body.empty()||until<=listener.start)return;
      // Earlier source lanes have already published this window. Consume
      // their triggers before the next cell can read the same pattern.
      bool ready=!deferred||publishedParts.count(listener.part);
      const History *triggers=&donors;
      if(!ready&&requestedTriggers&&triggerForecast){
        requestedTriggers->insert(listener.part);
        if(!triggerForecast->count(listener.part)){listener.start=until;return;}
        triggers=triggerForecast;
        ready=true;
      }
      if(ready){
        auto &events=triggers->at(listener.part);
        if(std::none_of(events.begin(),events.end(),[&](const Event &e){
          return e.audible&&!e.reply&&e.beat>=origin+listener.start-1e-9&&e.beat<origin+until-1e-9;
        })){listener.start=until;return;}
      }
      Sequence child=*this;child.flowAutomation=nullptr;
      child.inheritedTakes=lengths;
      child.cells.clear();child.entries.clear();
      child.evaluatingReply=true;
      if(listener.body.find("last(")==std::string::npos&&listener.body.find("density(")==std::string::npos&&
         listener.body.find("silent(")==std::string::npos)child.donors.clear();
      child.cells[{listener.x,listener.y}]=listener.body;
      child.visits=1;child.continuation=nullptr;
      child.inputHarmony=harmony;child.inputFollow=follow;child.inputVoice=voice;
      child.inputShift=listener.shift;child.hold=gateLength;
      child.inputArrays=arrays;child.inputLists=lists;child.inputSymbols=symbols;
      child.inputControls=voiceControls;child.inputControls[instrument]=state;
      child.inputParamDefaults=paramDefaults;child.inputHolds=holds;
      child.inputPatterns=patterns;child.inputRandom=random;
      if(!listener.replies)listener.replies=std::make_shared<ReplyState>();
      child.deferred=nullptr;
      // Replies read the listener's continuous controls at each onset. The
      // parent alone publishes modulation segments to the synthesis server.
      Automation replyControls;
      replyControls.modulations=modulations;
      for(const auto &[key,line]:ramps)
        if(!modulations.count(key))replyControls.ramps.emplace(key,line);
      // Between grid visits a listener can observe several beats. Advance
      // its clock and RNG in trigger order, consuming each reset only once.
      auto &timeline=*listener.replies;
      timeline.clocks=counters;
      timeline.readings=vars;
      timeline.step=stepIndex;
      const double sectionAt=flowDepth&&inputs.count("sectionBeat")?origin-inputs.at("sectionBeat"):origin+sectionStart;
      const double sectionSpan=flowDepth&&inputs.count("sectionLength")?inputs.at("sectionLength"):sectionLength;
      const double flowSpan=resume>=0?resume-launch:(flowDepth?end:0);
      auto replyTo=[sectionAt,sectionSpan,flowSpan,controls=std::move(replyControls),child=std::move(child),listener,until,end,base=origin,absolute=bool(deferred),rollingReply=bool(cursor)&&!cursor->branch]
                   (const History &history,std::vector<Event> &answers) mutable {
      const auto &source=history.at(listener.part);
      // Sequence histories collect whole lanes. Merge their onsets before
      // consuming a shared pattern, preserving chord order inside each lane.
      std::vector<const Event*> triggersInTime;
      for(const auto &event:source){
        double onset=event.beat-base;
        if(!event.audible||event.reply||onset<listener.start-1e-9||onset>=until-1e-9)continue;
        triggersInTime.push_back(&event);
      }
      std::stable_sort(triggersInTime.begin(),triggersInTime.end(),[](auto a,auto b){
        return a->beat==b->beat?a->lane<b->lane:a->beat<b->beat;
      });
      for(auto item:triggersInTime){
        const auto &event=*item;
        double onset=event.beat-base;
        child.origin=event.beat;
        auto &progress=*listener.replies;
        for(auto &[name,p]:progress.patterns)if(child.inputPatterns.count(name))child.inputPatterns[name]=p;
        if(progress.rng)child.inputRandom=progress.rng;
        progress.clocks.advance(event.beat,child.tick,sectionAt,sectionSpan,flowSpan,
                                progress.readings,progress.step,*child.inputRandom,!child.world->boundaries.empty());
        child.replyStep=progress.step;
        child.inputs=progress.readings;
        child.inputCounters=progress.clocks;
        child.inputs["sectionBeat"]=event.beat-sectionAt;
        child.inputs["sectionLength"]=sectionSpan;
        auto next=std::make_unique<EndState>();
        child.continuation=next.get();
        child.inputs["triggerDegree"]=event.degree;
        child.inputs["triggerHold"]=event.hold;
        child.inputs["triggerAmp"]=event.controls.count("amp")?event.controls.at("amp"):std::max(0.,event.amp);
        // A rolling parent owns delayed strokes beyond this window, just
        // like a directly played ratchet. The child still visits one cell.
        Cursor replyCursor;
        auto localControls=controls;
        child.flowAutomation=&localControls;
        for(auto reply:child.run(listener.x,listener.y,end-onset,0,rollingReply?&replyCursor:nullptr)){
          // Deferred replies bypass the lane finish pass that adds its origin.
          reply.queuedStroke=reply.beat>1e-9;
          reply.beat+=absolute?event.beat:onset;reply.reply=!reply.queuedStroke;
          answers.push_back(std::move(reply));
          if(answers.size()>65536)throw std::runtime_error("Listener event limit");
        }
        child.flowAutomation=nullptr;
        child.continuation=nullptr;
        progress.patterns=std::move(next->patterns);
        progress.rng=next->rng;
      }
      };
      if(!ready){
        if(deferred->size()>=4096)throw std::runtime_error("Listener change limit");
        deferred->push_back(std::move(replyTo));
      }else{
        std::vector<Event> batch;
        replyTo(*triggers,batch);
        for(auto &reply:batch)if(reply.x>=0&&reply.audible){
          const double saved=reply.beat;
          if(deferred)reply.beat-=origin;
          rememberVoice(reply);
          reply.beat=saved;
        }
        if(deferred){
          if(deferred->size()>=4096)throw std::runtime_error("Listener change limit");
          deferred->push_back([batch=std::move(batch)](const History &,std::vector<Event> &answers){
            if(batch.size()+answers.size()>65536)throw std::runtime_error("Listener event limit");
            answers.insert(answers.end(),batch.begin(),batch.end());
          });
        }else{
          if(result.size()+batch.size()>65536)throw std::runtime_error("Listener event limit");
          result.insert(result.end(),batch.begin(),batch.end());
        }
        for(auto &[name,p]:listener.replies->patterns)patterns[name]=p;
        if(listener.replies->rng)random=*listener.replies->rng;
        counters=std::move(timeline.clocks);
        vars=std::move(timeline.readings);
        stepIndex=timeline.step;
        listener.replies.reset();
      }
      listener.start=until;
    };
    std::function<Phrase(const std::string&,const std::string&,std::vector<Phrase>*)> evaluateMaterial;
    auto evaluatePhrase=[&](const std::string &expr,const std::string &save){
      return evaluateMaterial(expr,save,nullptr);
    };
    unsigned phraseDepth=0;
    auto transformPhrase=[&](Phrase &phrase,const std::string &chain){
      if(chain.empty())return;
      if(chain.front()!='.')throw std::runtime_error("Invalid phrase transform");
      for(auto method:split(chain.substr(1),'.')){
        auto open=method.find('(');
        if(open==method.npos||method.back()!=')')throw std::runtime_error("Invalid phrase method");
        auto name=method.substr(0,open),op="."+method;
        auto fields=split(method.substr(open+1,method.size()-open-2));
        auto arg=[&](size_t i){auto &f=fields.at(i);return f.substr(f.find(':')+1);};
        if(name=="duplicate"&&fields.empty())continue;
        if(name=="mirror"){
          auto axis=nextSymbol(orderedArgs(method,{"axis"}).at(0).second);
          if(axis!="\\x"&&axis!="\\y"&&axis!="\\both")throw std::runtime_error("Invalid mirror axis");
          if(axis!="\\x")for(auto &e:phrase.events)e.phraseRow=phrase.height-e.phraseRow-1;
          if(axis!="\\y")for(auto &e:phrase.events)
            e.beat+=phrase.span-phrase.column-2*floor(e.beat/phrase.column+1e-9)*phrase.column;
        }else if(name=="sliceX"||name=="sliceY"){
          if(fields.size()!=2)throw std::runtime_error("Expected slice start and end");
          int width=name=="sliceX"?Harmony::integer(round(phrase.span/phrase.column),1,1000000):phrase.height;
          auto bounds=GridMaterial::sliceBounds(method,width,number);
          int lo=bounds.first,hi=bounds.second;
          if(name=="sliceY"){
            auto &notes=phrase.events;
            notes.erase(std::remove_if(notes.begin(),notes.end(),[&](auto &e){return e.phraseRow<lo||e.phraseRow>=hi;}),notes.end());
            for(auto &e:notes)e.phraseRow-=lo;
            phrase.height=hi-lo;
            continue;
          }
          auto &events=phrase.events;
          events.erase(std::remove_if(events.begin(),events.end(),[&](auto &e){
            return e.beat<lo*phrase.column-1e-9||e.beat>=hi*phrase.column-1e-9;
          }),events.end());
          for(auto &e:events)e.beat-=lo*phrase.column;
          phrase.span=(hi-lo)*phrase.column;
        }else if(name=="repeat"){
          int nx=1,ny=1;
          for(size_t i=0;i<fields.size();++i){
            int count=Harmony::integer(number(arg(i)),1,1024);
            auto field=fields[i].substr(0,fields[i].find(':'));
            if(field=="y"||(field==fields[i]&&i==1))ny=count;
            else if(field=="x"||(field==fields[i]&&!i))nx=count;
            else throw std::runtime_error("Unknown repeat axis");
          }
          if(phrase.events.size()*nx*ny>100000||phrase.span*nx>1000000||phrase.height>100000/ny)throw std::runtime_error("Phrase repeat too large");
          auto base=phrase.events;
          if(!base.empty())for(int k=1;k<nx*ny;k++)for(auto e:base){
            e.beat+=(k%nx)*phrase.span;e.phraseRow+=(k/nx)*phrase.height;phrase.events.push_back(e);
          }
          phrase.span*=nx;phrase.height*=ny;
        }else if(name=="randomise"){
          std::string target,method="\\shuffle",param,values;
          size_t strip=1;
          std::map<std::string,double> bounds;
          double amount=100;
          std::optional<Random> seeded;
          for(auto &[key,value]:GridMaterial::randomArgs(op.substr(1))){
            if(key=="target")target=nextSymbol(value);
            else if(key=="method")method=nextSymbol(value);
            else if(key=="param"){
              auto resolved=nextSymbol(value);
              if(resolved.size()<2||resolved.front()!=char(92))throw std::runtime_error("Expected a parameter symbol");
              param=resolved.substr(1);
            }
            else if(key=="seed")seeded.emplace(Harmony::integer(number(value),0,2147483647));
            else if(key=="values")values=value;
            else if(key=="strip")strip=Harmony::integer(number(value),1,100000);
            else if(key=="amount")amount=number(value);
            else if(key=="min"||key=="max"||key=="step")bounds[key]=number(value);
            else throw std::runtime_error("Unknown phrase randomisation option");
          }
          bool replace=method=="\\replace";
          if(!(amount>=0&&amount<=100)||(!replace&&method!="\\shuffle"))
            throw std::runtime_error("Invalid phrase randomisation");
          auto &stream=seeded?*seeded:random;
          auto &events=phrase.events;
          size_t n=events.size();
          if(n>size_t(patchBudget))throw std::runtime_error("Phrase work limit");
          patchBudget-=int(n);
          std::stable_sort(events.begin(),events.end(),[](auto &a,auto &b){
            return std::tie(a.phraseRow,a.beat)<std::tie(b.phraseRow,b.beat);
          });
          if(target=="\\instrument"){
            std::vector<std::string> pool;
            auto bind=[&](Event &e,const std::string &id){
              bool other=id!=instrument;
              if(other&&(!pitchModes.count(id)||!ranges.count(id)))throw std::runtime_error("Unknown phrase instrument "+id);
              auto &rules=other?ranges.at(id):limits;
              for(auto &kv:e.controls){
                auto rule=rules.find(kv.first);
                if(rule==rules.end()||kv.second<rule->second.first||kv.second>rule->second.second)
                  throw std::runtime_error("Incompatible instrument control "+kv.first);
              }
              auto &m=other?pitchModes.at(id):mode;
              auto *t=other&&tunings.count(id)?&tunings.at(id):nullptr;
              e.hz=mapNote(m,e.degree,t?t->root:root,t?t->period:period,t?t->ratios:ratios,t?t->divisions:divisions);
              if(pitched(m)){
                e.hz*=exp2(e.transpose/12);
                if(!(e.hz>0&&e.hz<24000))throw std::runtime_error("Invalid phrase instrument pitch");
              }
              e.instrument=id;
            };
            if(replace){
              values=listValue(lists.expand(values,number));
              if(values.size()<3||values.front()!='['||values.back()!=']')throw std::runtime_error("Expected instrument pool");
              for(auto &v:split(values.substr(1,values.size()-2))){
                v=symbolValue(v);
                if(v.size()<2||v.front()!='\\')throw std::runtime_error("Expected instrument symbol");
                if(n+1>size_t(patchBudget))throw std::runtime_error("Phrase work limit");
                patchBudget-=int(n+1);
                pool.push_back(v.substr(1));
                for(auto copy:events)bind(copy,pool.back());
              }
              if(pool.empty())throw std::runtime_error("Empty instrument pool");
            }
            auto dest=GridMaterial::sample(stream,n,size_t(n*amount/100));
            std::vector<std::string> picks;
            for(auto j:dest)picks.push_back(replace?pool[stream.index(pool.size())]:events[j].instrument);
            if(!replace)for(size_t k=picks.size();k>1;--k)std::swap(picks[k-1],picks[stream.index(k)]);
            for(size_t j=0;j<dest.size();++j)bind(events[dest[j]],picks[j]);
          }else if(target=="\\columns"||target=="\\bundles"||target=="\\rows"){
            bool rows=target=="\\rows",bundles=target=="\\bundles";
            if(bundles)strip=1;
            size_t width=Harmony::integer(round(phrase.span/phrase.column),1,100000);
            size_t length=rows?phrase.height:width;
            size_t groups=(length+strip-1)/strip,passes=bundles?phrase.height:1;
            if(length*passes>size_t(patchBudget))throw std::runtime_error("Phrase work limit");
            patchBudget-=int(length*passes);
            std::vector<Phrase> candidates;
            std::map<size_t,std::vector<const Phrase*>> choices;
            if(replace){
              // Resolve literal, saved and inline partitions through the
              // same evaluator before taking pointers into the finished pool.
              evaluateMaterial(values,"",&candidates);
              for(auto &q:candidates){
                if(q.events.size()>size_t(patchBudget))throw std::runtime_error("Phrase pool work limit");
                patchBudget-=int(q.events.size());
                if(fabs(q.column-phrase.column)>1e-9)throw std::runtime_error("Incompatible phrase resolution");
                size_t w=llround(q.span/q.column);
                if(rows?w==width:q.height==(bundles?1:phrase.height))choices[rows?q.height:w].push_back(&q);
              }
              if(!choices.count(std::min(strip,length))||(length%strip&&!choices.count(length%strip)))
                throw std::runtime_error("Incompatible phrase strip");
            }
            std::vector<Event> result;
            size_t pos=0;
            for(size_t pass=0;pass<passes;pass++){
              auto selected=GridMaterial::sample(stream,groups,size_t(groups*amount/100));
              auto shuffled=selected;
              if(!replace)for(size_t k=shuffled.size();k>1;--k)std::swap(shuffled[k-1],shuffled[stream.index(k)]);
              else if(!bundles)std::sort(selected.begin(),selected.end());
              std::vector<int> order(groups),destination(groups);
              for(size_t k=0;k<groups;k++)order[k]=int(k);
              for(size_t k=0;k<selected.size();k++){
                auto j=selected[k];
                if(!replace){order[j]=int(shuffled[k]);continue;}
                order[j]=-1;
                auto &pool=choices.at(std::min(strip,length-j*strip));
                auto q=pool[stream.index(pool.size())];
                if(q->events.size()>size_t(patchBudget))throw std::runtime_error("Phrase work limit");
                patchBudget-=int(q->events.size());
                for(auto e:q->events){
                  if(rows)e.phraseRow+=int(j*strip);
                  else e.beat+=j*strip*phrase.column;
                  if(bundles)e.phraseRow=int(pass);
                  result.push_back(e);
                }
              }
              int offset=0;
              for(auto j:order)if(j>=0){
                destination[j]=offset-int(j*strip);
                offset+=int(std::min(strip,length-j*strip));
              }
              while(pos<events.size()&&(!bundles||events[pos].phraseRow==int(pass))){
                auto e=events[pos++];
                size_t k=(rows?size_t(e.phraseRow):size_t(floor(e.beat/phrase.column+1e-9)))/strip;
                if(k>=groups)throw std::runtime_error("Event outside phrase");
                if(replace&&order[k]<0)continue;
                if(!replace){
                  if(rows)e.phraseRow+=destination[k];
                  else e.beat+=destination[k]*phrase.column;
                }
                result.push_back(e);
              }
            }
            events=std::move(result);
          }else{
            bool pitch=target=="\\pitch",hold=target=="\\hold";
            if(!pitch&&!hold&&(target!="\\parameter"||param.empty()))throw std::runtime_error("Invalid phrase target");
            auto update=[&](Event &e,double value){
              if(!std::isfinite(value))throw std::runtime_error("Invalid phrase value");
              if(hold){
                if(value<0)throw std::runtime_error("Negative hold");
                e.hold=value;
              }else if(pitch){
                bool other=!e.instrument.empty()&&e.instrument!=instrument;
                auto &m=other?pitchModes.at(e.instrument):mode;
                auto *t=other&&tunings.count(e.instrument)?&tunings.at(e.instrument):nullptr;
                e.degree=value;
                e.hz=mapNote(m,value,t?t->root:root,t?t->period:period,t?t->ratios:ratios,t?t->divisions:divisions);
                if(pitched(m)){
                  e.hz*=exp2(e.transpose/12);
                  if(!(e.hz>0&&e.hz<24000))throw std::runtime_error("Phrase pitch out of range");
                }
              }else{
                auto &range=e.instrument.empty()||e.instrument==instrument?limits:ranges.at(e.instrument);
                auto bound=range.at(param);
                if(value<bound.first||value>bound.second)throw std::runtime_error("Phrase control out of range");
                e.controls.at(param)=value;
                if(param=="amp")e.amp=value;
              }
            };
            std::vector<double> pool;
            if(replace){
              values=listValue(lists.expand(values,number));
              if(arrays.count(values))pool=arrays.at(values);
              else if(auto item=nextPattern(values)){
                if(!std::holds_alternative<Pattern::Group>(*item))throw std::runtime_error("Expected replacement array");
                pool=patternNumbers(*item);
              }else if(values.size()>2&&values.front()=='['&&values.back()==']'){
                for(auto &v:arrayItems(values))pool.push_back(number(v));
              }else if(bounds.size()==3){
                auto low=bounds["min"],high=bounds["max"],step=bounds["step"];
                if(!(step>0&&high>=low))throw std::runtime_error("Invalid replacement range");
                auto count=floor((high-low)/step+1e-10)+1;
                if(!(count>=1&&count<=patchBudget))throw std::runtime_error("Phrase range too large");
                for(int k=0;k<count;++k)pool.push_back(low+k*step);
              }
              if(pool.empty()||pool.size()>size_t(patchBudget)/(n+1))throw std::runtime_error("Invalid phrase pool size");
              patchBudget-=int(pool.size()*(n+1));
              for(auto v:pool)for(auto copy:events)update(copy,v);
            }
            auto dest=GridMaterial::sample(stream,n,size_t(n*amount/100));
            std::vector<double> picks;
            for(auto j:dest){
              auto &e=events[j];
              picks.push_back(replace?pool[stream.index(pool.size())]:pitch?e.degree:hold?e.hold:e.controls.at(param));
            }
            if(!replace)for(size_t k=picks.size();k>1;--k)std::swap(picks[k-1],picks[stream.index(k)]);
            for(size_t j=0;j<dest.size();++j)update(events[dest[j]],picks[j]);
          }
        }else if(name=="reharmonise"){
          double amount=1;
          std::string chord;
          for(auto &[key,value]:orderedArgs(method,{"chord","amount"})){
            if(key=="chord")chord=nextSymbol(value);
            else amount=number(value);
          }
          const auto &scale=activeHarmony();
          scale.attraction(60,chord,amount);
          for(auto &e:phrase.events){
            auto source=pitchModes.find(e.instrument);
            if(!pitched(source==pitchModes.end()?mode:source->second))continue;
            if(!(e.hz>0))throw std::runtime_error("Cannot retune a nonpositive frequency");
            double midi=round((69+12*log2(e.hz/440))*1e8)/1e8;
            double delta=scale.attraction(midi,chord,amount);
            e.transpose+=delta;e.hz*=exp2(delta/12);
          }
        }else if(name=="sustain"||name=="follow"){
          // A phrase answer creates new notes in the current binding. Only
          // the stroke times and explicitly mapped controls come from the donor.
          const bool single=name=="sustain",other=voice!=instrument;
          const auto *tuning=other&&tunings.count(voice)?&tunings.at(voice):nullptr;
          const auto &pitch=other?pitchModes.at(voice):mode;
          double length=other?(holds.count(voice)?holds.at(voice):tuning?tuning->hold:.25):gateLength;
          std::vector<double> degrees;
          std::string from,to;
          const std::vector<std::string> keys=single?std::vector<std::string>{"degree"}:
            std::vector<std::string>{"degrees","from","to","hold"};
          for(auto &[key,expr]:orderedArgs(method,keys)){
            if(key=="degree")degrees.push_back(number(expr));
            else if(key=="degrees"){
              auto values=lists.expand(expr,number);
              if(auto item=nextPattern(values)){
                if(!std::holds_alternative<Pattern::Group>(*item))throw std::runtime_error("Expected pitch array");
                degrees=patternNumbers(*item);
              }else if(arrays.count(values))degrees=arrays.at(values);
              else for(auto &v:arrayItems(listValue(values)))degrees.push_back(number(v));
            }else if(key=="hold")length=number(expr);
            else{
              auto symbol=nextSymbol(expr);
              if(symbol.size()<2||symbol.front()!=char(92))throw std::runtime_error("Expected control name");
              (key=="from"?from:to)=symbol.substr(1);
            }
          }
          if(degrees.empty()||from.empty()!=to.empty()||!(length>=0&&std::isfinite(length)))
            throw std::runtime_error("Invalid phrase answer");
          if(!to.empty()&&!(other?ranges.at(voice):limits).count(to))throw std::runtime_error("Unknown destination "+to);
          Controls defaults=currentControls();
          if(bindingDefaults.count(voice))defaults.insert(bindingDefaults.at(voice).begin(),bindingDefaults.at(voice).end());
          if(paramDefaults.count(voice))for(auto &[k,v]:paramDefaults.at(voice))defaults[k]=v;
          if(single&&!phrase.events.empty()){
            double until=0;
            for(auto &e:phrase.events)until=std::max(until,e.beat+e.hold);
            phrase.events.resize(1);
            length=until-phrase.events.front().beat;
          }
          phrase.height=1;
          size_t index=0;
          for(auto &e:phrase.events){
            auto controls=defaults;
            if(!from.empty()){
              double value;
              if(from=="amp"&&e.amp>=0)value=e.amp;
              else if(e.controls.count(from))value=e.controls.at(from);
              else if(bindingDefaults.count(e.instrument)&&bindingDefaults.at(e.instrument).count(from))
                value=bindingDefaults.at(e.instrument).at(from);
              else throw std::runtime_error("Missing source control "+from);
              validate(to,value);controls[to]=value;
            }
            Event answer{};
            answer.beat=e.beat;answer.hold=answer.duration=length;
            answer.degree=degrees[index++%degrees.size()];
            answer.controls=std::move(controls);answer.instrument=voice;
            answer.hz=mapNote(pitch,answer.degree,tuning?tuning->root:root,tuning?tuning->period:period,
                              tuning?tuning->ratios:ratios,tuning?tuning->divisions:divisions);
            if(!std::isfinite(answer.hz)||(pitched(pitch)&&(answer.hz<1||answer.hz>=24000)))
              throw std::runtime_error("Invalid answer pitch");
            e=std::move(answer);
          }
        }
        else throw std::runtime_error("Unknown phrase transform: "+name);
        std::stable_sort(phrase.events.begin(),phrase.events.end(),strokeOrder);
      }
    };
    auto capturePhrase=[&](const std::string &call){
        double start=-1,finish=-1,column=tick;
        std::string name;
        std::optional<std::vector<double>> selected;
        for(auto &[key,v]:orderedArgs(call,{"source","start","end","lanes","column"})){
          if(key=="source")name=nextSymbol(v);
          else if(key=="start")start=number(v);
          else if(key=="end")finish=number(v);
          else if(key=="column")column=number(v);
          else{
            auto value=lists.expand(v,number);
            selected.emplace();
            if(auto item=nextPattern(value)){
              if(!std::holds_alternative<Pattern::Group>(*item))throw std::runtime_error("Expected lane array");
              *selected=patternNumbers(*item);
            }else if(arrays.count(value))*selected=arrays.at(value);
            else for(auto &item:arrayItems(listValue(value)))selected->push_back(number(item));
          }
        }
        Phrase phrase{finish-start,column,{}};
        if(start<0||start<=evictedThrough||finish>origin+beat+1e-9||start<origin+beat-retention-1e-9)
          throw std::runtime_error("Capture window incomplete or evicted");
        if(phrase.span<=0||column<=0)throw std::runtime_error("Invalid phrase window");
        int width=Harmony::integer(phrase.span/column,1,100000);
        auto key=name.size()&&name.front()=='\\'?name:"\\"+name;
        if(pendingCapture&&sourceLanes.count(key))
          for(int id:sourceLanes.at(key))if(id!=lane&&!publishedParts.count(std::to_string(id)))
            *pendingCapture=true;
        std::vector<Event> source;
        visitHistory(key,[&](const Event &e,double at){
          if(e.x<0||at<start-1e-9||at>=finish-1e-9)return;
          source.push_back(e);
          auto &copy=source.back();
          copy.beat=at;
          // Freeze effective source controls before a transform can change
          // the binding. Direct and per-stroke overrides take precedence.
          if(copy.instrument.empty())copy.instrument=instrument;
          auto defaults=bindingDefaults.find(copy.instrument);
          if(defaults!=bindingDefaults.end())copy.controls.insert(defaults->second.begin(),defaults->second.end());
          if(copy.amp>=0)copy.controls["amp"]=copy.amp;
        });
        // Primary notes have lane (playhead,), while play() publishes
        // (playhead,row). A numeric lanes: selector addresses only primaries.
        using CaptureLane=std::pair<int,int>;
        std::set<CaptureLane> lanes;
        if(sourceLanes.count(key))for(int id:sourceLanes.at(key))lanes.emplace(id,-1);
        for(const auto &e:source)lanes.emplace(e.lane,e.replayRow);
        std::map<CaptureLane,int> indices;
        if(selected){
          for(double item:*selected){
            CaptureLane id{Harmony::integer(item,0,2147483647),-1};
            if(!lanes.count(id)||indices.count(id))throw std::runtime_error("Invalid capture lanes");
            indices.emplace(id,int(indices.size()));
          }
        }else for(auto id:lanes)indices.emplace(id,int(indices.size()));
        if(indices.empty()||indices.size()*width>size_t(patchBudget))throw std::runtime_error("Invalid capture size or sequence");
        phrase.height=int(indices.size());patchBudget-=phrase.height*width;
        for(auto &e:source){
          auto row=indices.find({e.lane,e.replayRow});
          if(row==indices.end())continue;
          e.beat=historyBeat(e.beat-start);e.phraseRow=row->second;e.replayRow=-1;
          e.reply=false;e.audible=true;phrase.events.push_back(std::move(e));
        }
        // History can arrive in scheduler order. Tied strokes follow the
        // requested row order, retaining the original chord order per row.
        std::stable_sort(phrase.events.begin(),phrase.events.end(),strokeOrder);
        return phrase;
    };
    auto phraseSource=[&](std::string expr){
      if(expr.empty())return false;
      size_t start=expr.front()=='['?1:0;
      auto key=expr.substr(start,expr.find_first_of(",.[",start)-start);
      return key.rfind("capture(",0)==0||phrases.count(key)||phraseArrays.count(key);
    };
    auto phraseAt=[&](const std::string &key)->const Phrase&{
      auto pos=key.find('[');
      if(pos==key.npos)return phrases.at(key);
      if(key.back()!=']')throw std::runtime_error("Invalid phrase index");
      auto &parts=phraseArrays.at(key.substr(0,pos));
      int index=Harmony::integer(number(key.substr(pos+1,key.size()-pos-2)),0,int(parts.size())-1);
      return parts[index];
    };
    auto combine=[&](const std::vector<Phrase>&items,std::string cmd){
      bool x=cmd.rfind("interleaveX(",0)==0;
      if(items.empty()||(!x&&cmd.rfind("interleaveY(",0)!=0)||cmd.back()!=')')
        throw std::runtime_error("Expected phrase interleave");
      bool strict=false;int strip=1;
      for(auto &[key,v]:orderedArgs(cmd,{"strip","strict"})){
        if(key=="strict")strict=GridMaterial::flag(nextSymbol(v));
        else strip=Harmony::integer(number(v),1,100000);
      }
      Phrase out{0,items[0].column,{}};
      int cross=0,total=0;
      std::vector<std::vector<int>> positions(items.size());
      std::vector<size_t> active;
      for(size_t k=0;k<items.size();k++){
        auto &p=items[k];
        if(fabs(p.column-out.column)>1e-9)throw std::runtime_error("Incompatible phrase resolution");
        int width=Harmony::integer(round(p.span/p.column),1,100000);
        int n=x?width:p.height,other=x?p.height:width;
        if(strict&&cross&&other!=cross)throw std::runtime_error("Unequal phrase dimensions");
        if(n>patchBudget)throw std::runtime_error("Phrase work limit");
        patchBudget-=n;cross=std::max(cross,other);positions[k].resize(n);active.push_back(k);
      }
      for(size_t start=0;!active.empty();start+=strip){
        std::vector<size_t> next;
        for(auto k:active){
          auto &map=positions[k];
          for(size_t j=start;j<map.size()&&j<start+strip;j++)map[j]=total++;
          if(start+strip<map.size())next.push_back(k);
        }
        active.swap(next);
      }
      if(int64_t(cross)*total>patchBudget)throw std::runtime_error("Phrase work limit");
      patchBudget-=cross*total;out.height=x?cross:total;out.span=out.column*(x?total:cross);
      for(size_t k=0;k<items.size();k++)for(auto e:items[k].events){
        if(--patchBudget<0)throw std::runtime_error("Phrase work limit");
        if(x){
          int j=int(floor(e.beat/out.column+1e-9));
          e.beat+=(positions[k].at(j)-j)*out.column;
        }else e.phraseRow=positions[k].at(e.phraseRow);
        out.events.push_back(e);
      }
      std::stable_sort(out.events.begin(),out.events.end(),strokeOrder);
      return out;
    };
    evaluateMaterial=[&](const std::string &expr,const std::string &save,std::vector<Phrase> *pool)->Phrase{
      if(phraseDepth>=32||expr.empty()||patchBudget<=0)throw std::runtime_error("Phrase nesting or work limit");
      struct DepthGuard { unsigned &depth; ~DepthGuard(){--depth;} } guard{phraseDepth};
      ++phraseDepth;--patchBudget;
      auto parts=split(expr,'.');
      auto &key=parts.at(0);
      std::vector<Phrase> items;
      Phrase p{};
      if(key.rfind("capture(",0)==0)p=capturePhrase(key);
      else if(phraseArrays.count(key))items=phraseArrays.at(key);
      else if(key.size()>2&&key.front()=='['&&key.back()==']'){
        for(auto &v:split(key.substr(1,key.size()-2))){
          auto item=evaluatePhrase(v,"");
          if(item.events.size()+1>size_t(patchBudget))throw std::runtime_error("Phrase work limit");
          patchBudget-=int(item.events.size()+1);items.push_back(std::move(item));
        }
      }else p=phraseAt(key);
      for(size_t j=1;j<parts.size();++j){
        auto &cmd=parts[j];
        if(!items.empty()){p=combine(items,cmd);items.clear();continue;}
        bool x=cmd.rfind("sliceX(width:",0)==0;
        if(x||cmd.rfind("sliceY(height:",0)==0){
          if(cmd.back()!=')')throw std::runtime_error("Invalid partition");
          auto colon=cmd.find(':');
          int step=Harmony::integer(number(cmd.substr(colon+1,cmd.size()-colon-2)),1,100000);
          int n=x?Harmony::integer(round(p.span/p.column),1,100000):p.height;
          if(n>patchBudget)throw std::runtime_error("Phrase work limit");
          patchBudget-=n;
          for(int pos=0;pos<n;pos+=step){
            int size=std::min(step,n-pos);
            items.push_back({x?size*p.column:p.span,p.column,{},x?p.height:size});
          }
          for(auto e:p.events){
            int idx=(x?int(floor(e.beat/p.column+1e-9)):e.phraseRow)/step;
            if(x)e.beat-=idx*step*p.column;else e.phraseRow-=idx*step;
            items.at(idx).events.push_back(e);
          }
        }else transformPhrase(p,"."+cmd);
      }
      if(pool){
        if(items.empty())throw std::runtime_error("Expected phrase pool");
        *pool=std::move(items);
      }else if(!items.empty()){
        if(save.empty())throw std::runtime_error("Select a phrase partition first");
        phraseArrays[save]=std::move(items);phrases.erase(save);
      }else if(!save.empty()){phrases[save]=p;phraseArrays.erase(save);}
      return p;
    };
    auto resolveAddress=[&](const std::string &target)->std::optional<std::tuple<int,int,std::string>>{
      auto method=target.find('.');
      auto alias=addresses.find(target.substr(0,method));
      bool relative=target.rfind("here.offset(",0)==0;
      bool local=target.rfind("cell(",0)==0;
      if(!relative&&!local&&target.rfind("world.cell(",0)!=0&&alias==addresses.end())return std::nullopt;
      int cx,cy;
      std::string action;
      if(alias!=addresses.end()){
        std::tie(cx,cy)=alias->second;
        if(method!=target.npos)action=target.substr(method);
      }else{
        int level=1;size_t begin=target.find('(')+1,stop=begin;
        while(stop<target.size()&&level){
          char c=target[stop++];if(c=='(')++level;if(c==')')--level;
        }
        if(level)throw std::runtime_error("Incomplete cell address");
        auto fields=orderedArgs(target.substr(0,stop),relative?std::vector<std::string>{"dx","dy"}:
                                                            std::vector<std::string>{"x","y"});
        if(fields.size()!=2)throw std::runtime_error("Expected two coordinates");
        for(auto &[key,value]:fields){
          int coordinate=Harmony::integer(number(value),-65536,65536);
          if(key=="x"||key=="dx")cx=coordinate;
          else cy=coordinate;
        }
        if(local){
          if(cx<0||cy<0||cx>=w||cy>=h)throw std::runtime_error("Cell outside sequence");
          cx+=x;cy+=y;
        }
        if(relative){cx+=col;cy+=row;}
        if(cx<0||cy<0||cx>=(worldW?worldW:w)||cy>=(worldH?worldH:h))throw std::runtime_error("Cell outside grid");
        action=target.substr(stop);
      }
      return std::make_tuple(cx,cy,action);
    };
    auto dir=[&](std::string v){
      v=nextSymbol(v);
      if(!v.empty()&&v.front()=='\\')v.erase(0,1);
      int dx=(v=="right")-(v=="left"),dy=(v=="down")-(v=="up");
      if(!dx&&!dy)throw std::runtime_error("Invalid flow direction");
      return std::make_pair(dx,dy);
    };
    auto isRecord=[&](const std::string &expr){
      if(lists.records.count(expr))return true;
      if(expr.size()<4||expr.front()!='('||expr.back()!=')')return false;
      auto colon=expr.find(':');
      return colon!=expr.npos&&expr.find_first_not_of("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_",1)==colon;
    };
    // Capture values once. Immutable records can be shared across copies,
    // scheduler checkpoints and nested flows without sharing pattern cursors.
    auto readRecord=[&](const std::string &expr)->Pattern::RecordPtr{
      if(auto it=lists.records.find(expr);it!=lists.records.end())return it->second;
      if(auto item=nextPattern(expr)){
        if(auto record=std::get_if<Pattern::RecordPtr>(&*item))return *record;
        throw std::runtime_error("Expected a parameter record from the pattern");
      }
      if(!isRecord(expr))throw std::runtime_error("Expected a parameter record");
      auto record=std::make_shared<Pattern::Record>();
      for(auto &[key,value]:orderedArgs(expr,{},true)){
        if(auto item=nextPattern(value)){
          if(auto n=std::get_if<double>(&*item))record->values[key]=*n;
          else record->strokes[key]=patternNumbers(*item);
        }else if(arrays.count(value))record->strokes[key]=arrays.at(value);
        else if(!value.empty()&&value.front()=='['&&Lists::end(value,0)==value.size()-1){
          auto &list=record->strokes[key];
          for(auto &v:arrayItems(value))list.push_back(number(v));
        }else record->values[key]=number(value);
      }
      return record;
    };
    // Pattern draws can change type on each step. Evaluate once in source
    // order and keep the numeric fast path until a non-number actually occurs.
    auto captureList=[&](auto &self,const std::string &source,int level,std::vector<double> &numbers)->std::string{
      if(level>32)throw std::runtime_error("List nesting limit");
      std::string out;
      for(auto &v:arrayItems(source)){
        if(v.empty())throw std::runtime_error("Missing list element");
        std::string value;
        std::optional<double> scalar;
        if(v.front()=='['&&Lists::end(v,0)==v.size()-1){
          std::vector<double> group;
          value=self(self,v,level+1,group);
          if(value.empty())value=Lists::literal(group);
        }else if(lists.data.count(v))value=lists.data.at(v);
        else if(arrays.count(v))value=Lists::literal(arrays.at(v));
        else if(isRecord(v))value=Lists::literal(*readRecord(v));
        else if(v.front()==char(92)||symbols.count(v))value=symbolValue(v);
        else if(auto item=nextPattern(v)){
          if(auto n=std::get_if<double>(&*item))scalar=*n;
          else value=Lists::literal(*item);
        }else scalar=number(v);
        if(scalar&&out.empty()){numbers.push_back(*scalar);continue;}
        if(out.empty()){
          out=Lists::literal(numbers);out.pop_back();
        }
        if(out.size()>1)out+=",";
        out+=scalar?Lists::literal(*scalar):value;
        if(out.size()>262144)throw std::runtime_error("Stored list too large");
      }
      if(!out.empty())out+="]";
      return out;
    };
    auto automationName=[&](const std::string &expr){
      auto v=nextSymbol(expr);
      if(v.size()<2||v.front()!=char(92))throw std::runtime_error("Expected automation symbol");
      return v.substr(1);
    };
    auto selectGroove=[&](const std::string &name,double amount,double at){
      const Groove *choice=world->lookup(&SharedMusic::grooves,name,at,musicOrder(),nullptr,evaluatingReply);
      if(!choice)throw MissingSharedValue("Undefined groove "+name);
      groove=*choice;groove.amount=amount;
    };
    auto waveSource=[&](const std::string &expr){
      return waves.count(expr)||expr.rfind("sine(",0)==0||expr.rfind("triangle(",0)==0||expr.rfind("smoothRandom(",0)==0;
    };
    auto waveValue=[&](const std::string &expr)->ModWave{
      if(auto it=waves.find(expr);it!=waves.end())return it->second;
      if(!waveSource(expr))throw std::runtime_error("Expected a waveform");
      auto kind=expr.substr(0,expr.find('('));
      double period=0,initial=double(seed)+lane;
      for(auto &[key,v]:orderedArgs(expr,kind=="smoothRandom"?std::vector<std::string>{"period","seed"}:
                                                               std::vector<std::string>{"period"})){
        if(key=="period")period=number(v);
        else initial=number(v);
      }
      if(!(period>0)||initial!=floor(initial)||fabs(initial)>UINT32_MAX)
        throw std::runtime_error("Invalid modulation period or seed");
      return {clockAt(beat),period,kind,int64_t(initial)};
    };
    static const std::set<std::string> reserved={"sectionBeat","sectionLength","sectionProgress","flowStep","flowProgress",
                                                     "beat","t","world","here","true","false"};
    std::function<void(std::string)> apply=[&](std::string cmd){
      cmd.erase(std::remove_if(cmd.begin(),cmd.end(),[](unsigned char c){return std::isspace(c);}),cmd.end());
      if(cmd.rfind("use(",0)==0){
        auto name=cmd.substr(4,cmd.size()-5);
        if(name.rfind("instrument:",0)==0)name.erase(0,11);
        name=nextSymbol(name);
        if(name.size()<2||name.front()!=char(92)||cmd.back()!=')')throw std::runtime_error("Expected instrument symbol");
        name.erase(0,1);
        if(name!=instrument&&!pitchModes.count(name))throw std::runtime_error("Unknown instrument "+name);
        voice=name;return;
      }
      if(cmd.rfind("resetCounter(",0)==0||cmd.rfind("rampCounter(",0)==0||cmd.rfind("cancelReset(",0)==0){
        counters.command(cmd,origin+warpTime(beat,end,weights),vars,stepIndex,random,number,nextSymbol,
                         !world->boundaries.empty(),flowDepth||resume>=0);
        return;
      }
      if(cmd.rfind("spectral(",0)==0||cmd.rfind("vocode(",0)==0){
        Event event{};event.x=-10;event.beat=beat;event.lane=lane;
        event.processor=std::make_shared<Processor>(Processor::parse(cmd,lane,audioSources,
          [&](const std::string &expr)->Pattern::Item{
            if(auto item=nextPattern(expr))return *item;
            if(expr.front()==char(92)||symbols.count(expr))return symbolValue(expr);
            return number(expr);
          }));
        result.push_back(event);return;
      }
      if(cmd.rfind("ramp(",0)==0){
        Controls fields;
        std::string key;
        for(auto &[name,expr]:orderedArgs(cmd,{"control","to","beats","from"})){
          if(name=="control")key=automationName(expr);
          else fields[name]=number(expr);
        }
        if(key.empty())throw std::runtime_error("Missing ramp control");
        auto id=std::make_pair(voice,key);
        if(nonContinuous.count(id))throw std::runtime_error("Not a continuous control: "+key);
        if(!fields.count("to")||!fields.count("beats"))throw std::runtime_error("Expected ramp to and beats");
        double span=fields.at("beats"),finish=fields.at("to");
        if(!(span>0&&span<=4096))throw std::runtime_error("Invalid ramp length");
        const double now=clockAt(beat);
        auto &defaults=currentControls();
        double start=0;
        if(fields.count("from"))start=fields.at("from");
        else if(ramps.count(id)&&now<ramps.at(id).end)start=ramps.at(id).at(now);
        else{
          bool known=false;
          if(bindingDefaults.count(voice)&&bindingDefaults.at(voice).count(key)){
            start=bindingDefaults.at(voice).at(key);known=true;
          }
          if(defaults.count(key)){start=defaults.at(key);known=true;}
          if(paramDefaults.count(voice)&&paramDefaults.at(voice).count(key)){
            start=paramDefaults.at(voice).at(key);known=true;
          }
          for(auto &note:sounding[voice])if(note.start<=historyBeat(now)&&note.end>historyBeat(now)&&note.values.count(key)){
            start=note.values.at(key);known=true;
          }
          if(!known)throw std::runtime_error("Ramp needs from: for "+key);
        }
        validate(key,start);validate(key,finish);
        modulations.erase(id);
        ramps[id]={now,now+span,start,finish};
        Event e{};e.x=-6;e.effect=key;e.instrument=voice;e.lane=lane;e.duration=span;e.beat=now-origin;e.flowTimed=true;
        e.degree=start;e.amp=finish;result.push_back(e);return;
      }
      if(cmd.rfind("fx(",0)==0){
        Event change{};change.x=-8;change.beat=beat;change.lane=lane;
        for(auto &[name,expr]:orderedArgs(cmd,{"effect"},true)){
          if(name=="effect")change.effect=automationName(expr);
          else change.controls[name]=number(expr);
        }
        if(change.effect.empty()||change.controls.empty())throw std::runtime_error("Invalid effect");
        result.push_back(change);return;
      }
      if(cmd.rfind("mod(",0)==0){
        std::string waveName;
        std::optional<ModWave> wave;
        for(auto &[key,value]:orderedArgs(cmd,{"name","wave"})){
          if(key=="name")waveName=char(92)+automationName(value);
          else wave=waveValue(value);
        }

        if(!wave||waveName.empty()||reserved.count(waveName.substr(1))||
           (!world->modulators.count(waveName)&&world->modulators.size()>=128))
          throw std::runtime_error("Invalid modulator");
        world->modulators[waveName][{historyBeat(clockAt(beat)),musicOrder()}]=*wave;
        return;
      }
      if(cmd.rfind("unmod(",0)==0){
        auto fields=orderedArgs(cmd,{"control"});
        if(fields.empty())throw std::runtime_error("Missing modulation control");
        auto key=automationName(fields.front().second);
        modulations.erase({voice,key}); // Leave the current segment running.
        return;
      }
      if(cmd.rfind("modulate(",0)==0){
        auto fields=orderedArgs(cmd,{"control","name","min","max"});
        if(fields.size()!=4)throw std::runtime_error("Expected control, waveform and range");
        std::string key,waveName;
        double low=0,high=0;
        for(auto &[name,value]:fields){
          if(name=="control")key=automationName(value);
          else if(name=="name")waveName=char(92)+automationName(value);
          else if(name=="min")low=number(value);
          else high=number(value);
        }
        auto wave=activeWave(waveName);
        if(wave.period<.25)throw std::runtime_error("Modulation period below 1/4 beat");
        validate(key,low);validate(key,high);
        if(nonContinuous.count({voice,key}))throw std::runtime_error("Invalid modulation control");
        auto id=std::make_pair(voice,key);
        modulations[id]={wave,low,high,clockAt(beat)};
        scheduleModulation(id,modulations.at(id),clockAt(beat));
        return;
      }
      if(cmd.rfind("followHarmony(",0)==0){
        auto fields=orderedArgs(cmd,{"name"});
        if(fields.empty())throw std::runtime_error("Missing harmony name");
        follow=char(92)+automationName(fields.front().second);
        if(follow=="\\off"){follow.clear();harmony.steps.clear();}
        return;
      }
      if(cmd.rfind("scale(",0)==0||cmd.rfind("harmony(",0)==0){
        bool shared=cmd.front()=='h';
        auto fields=shared?orderedArgs(cmd,{"name","root","mode"}):orderedArgs(cmd,{"mode","root"});
        std::map<std::string,std::string> args(fields.begin(),fields.end());
        if(!args.count("mode")||(shared&&args.size()!=3))throw std::runtime_error("Incomplete harmony");
        auto name=shared?char(92)+automationName(args.at("name")):std::string();
        auto rootExpr=args.count("root")?args.at("root"):"60";
        static const std::regex pitchName("([A-G])([sb#]?)(-?[0-9])");
        rootExpr=symbolValue(rootExpr);
        if(!rootExpr.empty()&&rootExpr.front()==char(92))rootExpr.erase(0,1);
        else if(vars.count(rootExpr)||!std::regex_match(rootExpr,pitchName))
          rootExpr=std::to_string(Harmony::integer(number(rootExpr),0,127));
        auto tuning="scale("+nextSymbol(args.at("mode"))+","+rootExpr+")";
        if(shared){
          if(name=="\\off"||(!world->harmony.count(name)&&world->harmony.size()>=128))
            throw std::runtime_error("Invalid harmony name or too many environments");
          Harmony check;check.scale(tuning);
          world->harmony[name][{historyBeat(clockAt(beat)),musicOrder()}]=tuning;
        }else{harmony.scale(tuning);follow.clear();}
        return;
      }
      if(cmd.rfind("flow(",0)==0){
        static const std::vector<std::string> keys={"from","direction","beats","curve","path","cells","transpose","reverse"};
        route={};
        std::pair<int,int> heading{1,0};
        std::optional<std::tuple<int,int,std::string>> address;
        bool reverse=false;
        double duration=0;
        // Evaluate in source order. Pattern cursors may be shared by the
        // address, duration, path and transposition expressions.
        for(auto &[key,value]:orderedArgs(cmd,keys)){
          if(key=="from"){
            auto start=symbolValue(value);
            if(start=="\\right"||start=="\\left"||start=="\\up"||start=="\\down")heading=dir(start);
            else if(start!="here"&&start!="\\here"){
              address=resolveAddress(start);
              if(!address||!std::get<2>(*address).empty())throw std::runtime_error("Invalid entry address");
            }
          }else if(key=="direction")heading=dir(value);
          else if(key=="beats")duration=number(value);
          else if(key=="cells")route.limit=Harmony::integer(number(value),1,65536);
          else if(key=="transpose")route.transpose=number(value);
          else if(key=="reverse"){
            auto flag=nextSymbol(value);
            if(flag!="true"&&flag!="false")throw std::runtime_error("Invalid reverse flag");
            reverse=flag=="true";
          }else if(key=="path"){
            for(auto &v:arrayItems(listValue(value)))route.path.push_back(dir(v));
            if(route.path.size()>256)throw std::runtime_error("Entry path too long");
          }else if(key=="curve"){
            auto curve=symbolValue(value);
            if(auto item=nextPattern(value)){
              if(auto symbol=std::get_if<std::string>(&*item))curve=*symbol;
              else curve=Lists::literal(patternNumbers(*item));
            }
            if(curve=="\\accelerate"||curve=="\\decelerate")
              for(int i=0;i<8;++i)route.curve.push_back(curve=="\\accelerate"?9-i:2+i);
            else if(arrays.count(curve))route.curve=arrays.at(curve);
            else if(curve!="\\linear")for(auto &v:arrayItems(curve))route.curve.push_back(number(v));
            if((curve!="\\linear"&&route.curve.empty())||route.curve.size()>256)throw std::runtime_error("Expected 1 to 256 entry curve weights");
            for(double w:route.curve)if(!(w>0))throw std::runtime_error("Invalid entry weight");
          }
        }
        if(reverse){
          heading={-heading.first,-heading.second};
          std::reverse(route.path.begin(),route.path.end());
          for(auto &[dx,dy]:route.path){dx=-dx;dy=-dy;}
        }
        if(!route.path.empty())heading=route.path.front();
        int u=address?std::get<0>(*address):(col+heading.first+routeW)%routeW;
        int v=address?std::get<1>(*address):(row+heading.second+routeH)%routeH;
        // A parent chosen by a variable or pattern is only known now.
        // Drop queued strokes at the redirect, leaving earlier gates intact.
        if(!std::binary_search(redirects.begin(),redirects.end(),sectionStart)){
          result.erase(std::remove_if(result.begin(),result.end(),[&](const Event &e){
            return (e.x>=0||e.x==-5)&&e.beat>=sectionStart-1e-9;
          }),result.end());
          const double cutoff=historyBeat(clockAt(sectionStart));
          for(auto &[id,notes]:sounding){
            auto first=std::lower_bound(notes.begin(),notes.end(),cutoff,
              [](const auto &note,double at){return note.start<at;});
            if(first==notes.end())continue;
            notes.erase(first,notes.end());
            if(persistentVoices.count(id)){
              std::set<int> rows;
              for(auto it=notes.rbegin();it!=notes.rend();++it)
                if(rows.insert(it->replayRow).second&&it->end>=cutoff)it->end=INFINITY;
            }
          }
        }
        if(resume<0){savedX=col;savedY=row;savedA=a;savedB=b;savedStep=stepIndex;}
        counters.clearFlowClocks();
        stepIndex=0;col=u;row=v;std::tie(a,b)=heading;
        beat=sectionStart;launch=beat;resume=beat+duration;
        if(!(resume>beat))throw std::runtime_error("Invalid entry route");
        return;
      }
      if(cmd.empty())return;
      if(cmd.rfind("follow(",0)==0||cmd.rfind("when(",0)==0){
        bool following=cmd.rfind("follow(",0)==0;
        std::string part,trigger,quoted;
        bool pitch=true,rhythm=true;
        double semitones=0;
        auto keys=following?std::vector<std::string>{"part","pitch","rhythm","transpose"}:
                            std::vector<std::string>{"part","trigger","instruction"};
        for(auto &[key,v]:orderedArgs(cmd,keys)){
          if(key=="part")part=sourcePart(v);
          else if(key=="trigger")trigger=nextSymbol(v);
          else if(key=="instruction")quoted=v;
          else if(key=="transpose")semitones=number(v);
          else{
            if(v!="true"&&v!="false")throw std::runtime_error("Expected boolean follow option");
            (key=="pitch"?pitch:rhythm)=v=="true";
          }
        }
        respond(beat);
        listener={};
        if(!following){
          if(trigger!="\\onset"||quoted.size()<3||quoted.front()!='{'||quoted.back()!='}')
            throw std::runtime_error("Expected onset and quoted instruction");
          auto body=GridMaterial::soundingBody(quoted);
          listener={part,body,beat,0,col,row};
        }else{
          pitchDonor.clear();pitchShift=0;
          if(part=="\\off")return;
          if(rhythm)listener={part,pitch?"note(triggerDegree,hold:triggerHold)":"note(0,hold:triggerHold)",beat,semitones,col,row};
          else if(pitch){pitchDonor=part;pitchShift=semitones;}
        }
        if(!donors.count(part))throw std::runtime_error("Unknown source part");
        return;
      }
      if(cmd.rfind("section(",0)==0){
        if(!sceneNames.count(sectionStart))throw std::runtime_error("Section needs an arrangement");
        const auto &scene=sceneNames.at(sectionStart);
        double semitones=0,multiplier=1;
        std::string parent;
        for(auto &[field,value]:orderedArgs(cmd,{"name","inherit","transpose","density"})){
          if(field=="transpose")semitones=number(value);
          else if(field=="density")multiplier=number(value);
          else{
            auto symbol=nextSymbol(value);
            if(symbol.size()<2||symbol.front()!=char(92))throw std::runtime_error("Expected scene symbol");
            if(field=="inherit")parent=symbol.substr(1);
            else if(symbol.substr(1)!=scene)throw std::runtime_error("Section name mismatch");
          }
        }
        if(!parent.empty()){
          if(parent==scene||!sceneSources.count(parent))throw std::runtime_error("Invalid inherited section");
          for(auto inherited:split(sceneSources.at(parent),';')){
            inherited.erase(std::remove_if(inherited.begin(),inherited.end(),[](unsigned char c){return std::isspace(c);}),inherited.end());
            if(inherited.rfind("section(",0)==0)throw std::runtime_error("Nested section inheritance");
            if(!inherited.empty())apply(lists.expand(inherited,number));
          }
        }
        if(multiplier<0||multiplier>4)throw std::runtime_error("Invalid section density");
        shift=semitones;density=multiplier;
        return;
      }
      if(cmd.rfind("evolve(",0)==0){
        const double at=clockAt(beat);
        auto nextSection=world->boundaries.upper_bound(historyBeat(at));
        double span=nextSection==world->boundaries.end()?0:*nextSection-at;
        std::map<std::string,SharedMusic::Evolution> changes;
        for(auto &[key,value]:orderedArgs(cmd,{},true)){
          if(key=="over"){span=number(value);continue;}
          if(reserved.count(key))throw std::runtime_error("Read-only evolution variable "+key);
          std::vector<double> pair;
          if(auto item=nextPattern(value))pair=patternNumbers(*item);
          else if(arrays.count(value))pair=arrays.at(value);
          else for(auto &field:arrayItems(listValue(value)))pair.push_back(number(field));
          if(pair.size()!=2)throw std::runtime_error("Expected two evolution values");
          changes[key]={pair[0],pair[1],at,0};
        }
        if(!(span>0)||changes.empty())throw std::runtime_error("Expected evolution values and a positive duration");
        for(auto &[key,ramp]:changes){
          ramp.duration=span;
          world->evolution[key][{historyBeat(at),musicOrder()}]=ramp;
        }
        if(world->evolution.size()>128){
          size_t count=0;
          for(auto &[name,history]:world->evolution){
            auto it=history.upper_bound({historyBeat(at),std::numeric_limits<int>::max()});
            if(it!=history.begin()&&std::prev(it)->first.first>=world->sectionAt(at))++count;
          }
          if(count>128)throw std::runtime_error("Too many evolution variables");
        }
        return;
      }
      if(cmd.rfind("gain(",0)==0||cmd.rfind("send(",0)==0){
        Event automation{};
        automation.beat=beat;automation.lane=lane;
        automation.x=cmd[0]=='g'?-2:-3;
        bool target=false;
        auto args=automation.x==-3?orderedArgs(cmd,{"effect","to","beats"}):orderedArgs(cmd,{"to","beats"});
        for(auto &[name,value]:args){
          if(name=="effect")automation.effect=automationName(value);
          else if(name=="to"){automation.amp=number(value);target=true;}
          else{
            automation.duration=number(value);
            if(!(automation.duration>0))throw std::runtime_error("Expected positive automation duration");
          }
        }
        if(!target||(automation.x==-3&&automation.effect.empty()))throw std::runtime_error("Incomplete gain or send");
        if(automation.duration<0||automation.duration>4096||
          (automation.x==-2?(automation.amp < -160 || automation.amp>60):(automation.amp<0||automation.amp>1)))
          throw std::runtime_error("Invalid gain or send");
        result.push_back(automation);
        return;
      }
      if(cmd.rfind("groove(",0)==0){
        std::string name;
        double d=.25;
        std::optional<double> swing;
        std::optional<Phrase> phrase;
        std::vector<double> values;
        int sources=0;
        for(auto &[key,v]:orderedArgs(cmd,{"name","swing","division","offsets","phrase"})){
          if(key=="name")name=nextSymbol(v);
          else if(key=="division")d=number(v);
          else{
            ++sources;
            if(key=="swing")swing=number(v);
            else if(key=="phrase")phrase=evaluatePhrase(v,"");
            else if(auto item=nextPattern(v)){
              if(!std::holds_alternative<Pattern::Group>(*item))throw std::runtime_error("Expected groove offsets");
              values=patternNumbers(*item);
            }else if(arrays.count(v))values=arrays.at(v);
            else for(auto &expr:arrayItems(v))values.push_back(number(expr));
          }
        }
        if(sources!=1||!(d>0))throw std::runtime_error("Choose swing, offsets or phrase and a positive division");
        if(swing)values={0,(2 * *swing-1)*d};
        if(phrase){
          int count=Harmony::integer(phrase->span/d,1,512);
          values.assign(count,0);
          // When strokes share a subdivision, the earliest onset wins.
          std::vector<double> first(count,INFINITY);
          for(auto &event:phrase->events){
            int i=int(std::nearbyint(event.beat/d));
            int slot=(i%count+count)%count;
            if(event.beat<first[slot]){
              first[slot]=event.beat;
              values[slot]=event.beat-i*d;
            }
          }
        }
        if(world->grooves.size()>=128&&!world->grooves.count(name))throw std::runtime_error("Groove limit");
        world->grooves[name][{historyBeat(clockAt(beat)),musicOrder()}]=Groove::make(name,d,std::move(values));
        return;
      }
      if(cmd.rfind("useGroove(",0)==0){
        std::string name;
        double amount=1;
        for(auto &[key,v]:orderedArgs(cmd,{"name","amount"})){
          if(key=="name")name=nextSymbol(v);
          else amount=number(v);
        }
        if(!(amount>=0&&amount<=1))throw std::runtime_error("Invalid groove amount");
        if(name==std::string(1,char(92))+"off")groove={};
        else selectGroove(name,amount,clockAt(beat));
        return;
      }
      auto eq=cmd.find('=');
      if(eq!=cmd.npos){
        auto rhs=cmd.substr(eq+1);
        auto key=cmd.substr(0,eq);
        auto dot=rhs.find('.');
        if(waveSource(rhs)){
          waves[key]=waveValue(rhs);
          lists.records.erase(key);lists.data.erase(key);arrays.erase(key);vars.erase(key);
          patterns.erase(key);symbols.erase(key);addresses.erase(key);counters.ramps.erase(key);
          return;
        }
        waves.erase(key);
        if(phraseSource(rhs)){
          evaluatePhrase(rhs,key);
          lists.records.erase(key);lists.data.erase(key);arrays.erase(key);vars.erase(key);
          patterns.erase(key);symbols.erase(key);addresses.erase(key);counters.ramps.erase(key);
          return;
        }
        if(isRecord(rhs)){
          auto captured=readRecord(rhs);
          lists.records[key]=captured;lists.data.erase(key);arrays.erase(key);
          vars.erase(key);symbols.erase(key);patterns.erase(key);addresses.erase(key);counters.ramps.erase(key);return;
        }
        if(arrays.count(rhs)){
          arrays[key]=arrays.at(rhs);patterns.erase(key);symbols.erase(key);addresses.erase(key);
          lists.records.erase(key);lists.data.erase(key);vars.erase(key);counters.ramps.erase(key);return;
        }
        if(patterns.count(patternKey(rhs.substr(0,dot)))&&(dot==rhs.npos||rhs.compare(dot,7,".next()")!=0)){
          // Assignment copies the current cycle and read position. An explicit
          // transform starts a new cycle without advancing the source.
          Pattern derived=patterns.at(patternKey(rhs.substr(0,dot)));
          if(dot!=rhs.npos)derived.transform(rhs.substr(dot),number,random,nextSymbol);
          patterns[key]=std::move(derived);symbols.erase(key);addresses.erase(key);
          lists.records.erase(key);lists.data.erase(key);arrays.erase(key);vars.erase(key);counters.ramps.erase(key);return;
        }
        if(rhs.rfind("pattern(",0)==0){
          int level=1;size_t close=8;
          for(;close<rhs.size()&&level;++close)level+=(rhs[close]=='(')-(rhs[close]==')');
          if(level)throw std::runtime_error("Unclosed pattern");
          auto source=rhs.substr(8,close-9);
          if(source.rfind("values:",0)==0)source.erase(0,7);
          Pattern p;
          if(arrays.count(source)){
            for(double n:arrays.at(source))p.values.emplace_back(n);
          }else if(auto draw=nextPattern(source)){
            auto group=std::get_if<Pattern::Group>(&*draw);
            if(!group)throw std::runtime_error("Expected a list as the pattern source");
            for(double n:**group)p.values.emplace_back(n);
          }else for(auto &expr:arrayItems(listValue(source))){
            if(auto draw=nextPattern(expr)){p.values.push_back(*draw);continue;}
            auto value=symbolValue(expr);
            if(value.size()>1&&value.front()==char(92))p.values.emplace_back(value);
            else if(isRecord(expr))p.values.emplace_back(readRecord(expr));
            else if(arrays.count(expr)){
              p.values.emplace_back(std::make_shared<const std::vector<double>>(arrays.at(expr)));
            }else if(expr.size()>1&&expr.front()=='['&&Lists::end(expr,0)==expr.size()-1){
              std::vector<double> group;
              for(const auto &member:arrayItems(expr))group.push_back(number(member));
              p.values.emplace_back(std::make_shared<const std::vector<double>>(std::move(group)));
            }else p.values.emplace_back(number(expr));
          }
          p.transform(rhs.substr(close),number,random,nextSymbol);
          patterns[key]=std::move(p);symbols.erase(key);addresses.erase(key);
          lists.records.erase(key);lists.data.erase(key);arrays.erase(key);vars.erase(key);counters.ramps.erase(key);return;
        }
        if(auto item=nextPattern(rhs)){
          lists.records.erase(key);lists.data.erase(key);arrays.erase(key);addresses.erase(key);counters.ramps.erase(key);
          patterns.erase(key);
          if(auto n=std::get_if<double>(&*item)){vars[key]=*n;symbols.erase(key);}
          else if(auto record=std::get_if<Pattern::RecordPtr>(&*item)){
            lists.records[key]=*record;symbols.erase(key);vars.erase(key);
          }else if(auto group=std::get_if<Pattern::Group>(&*item)){
            arrays[key]=**group;symbols.erase(key);vars.erase(key);
          }else{symbols[key]=std::get<std::string>(*item);vars.erase(key);}
          return;
        }
        if(lists.data.count(rhs)||(rhs.size()>=2&&rhs.front()=='['&&Lists::end(rhs,0)==rhs.size()-1)){
          std::vector<double> numbers;
          auto bank=lists.data.count(rhs)?listValue(rhs):captureList(captureList,rhs,0,numbers);
          if(bank.empty()){arrays[key]=std::move(numbers);lists.data.erase(key);}
          else{lists.data[key]=std::move(bank);arrays.erase(key);}
          patterns.erase(key);lists.records.erase(key);vars.erase(key);
          symbols.erase(key);addresses.erase(key);counters.ramps.erase(key);return;
        }
        auto value=symbolValue(rhs);
        if(value.size()>1&&value.front()==char(92)&&value.find_first_not_of("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_",1)==value.npos){
          lists.records.erase(key);lists.data.erase(key);arrays.erase(key);
          patterns.erase(key);symbols[key]=value;addresses.erase(key);vars.erase(key);counters.ramps.erase(key);
          return;
        }
        symbols.erase(key);addresses.erase(key);

      }
      if(eq!=cmd.npos){vars[cmd.substr(0,eq)]=number(cmd.substr(eq+1));patterns.erase(cmd.substr(0,eq));lists.records.erase(cmd.substr(0,eq));lists.data.erase(cmd.substr(0,eq));arrays.erase(cmd.substr(0,eq));counters.ramps.erase(cmd.substr(0,eq));return;}
      if(cmd.rfind("set(",0)!=0||cmd.back()!=')')throw std::runtime_error("Unsupported entry: "+cmd);
      Controls params;
      for(auto &[key,expr]:orderedArgs(cmd,{"step","hold","params"},true)){
        if(key=="instrument"||key=="degree")throw std::runtime_error("Invalid default field "+key);
        if(key=="params"){
          auto record=readRecord(expr);
          if(!record->strokes.empty())throw std::runtime_error("Expected scalar defaults");
          for(auto &[port,value]:record->values){validate(port,value);params[port]=value;}
          continue;
        }
        double value=number(expr);
        if(key=="step"){
          if(!(value>0))throw std::runtime_error("Invalid step");
          spacing=value;
        }else if(key=="hold"){
          if(value<0)throw std::runtime_error("Invalid hold");
          if(voice==instrument)gateLength=value;else holds[voice]=value;
        }else{
          validate(key,value);currentControls()[key]=value;
        }
      }
      if(!params.empty())paramDefaults[voice]=std::move(params);
    };
    auto finishRamps=[&](double now){
      for(auto it=ramps.begin();it!=ramps.end();){
        const auto &[owner,key]=it->first;
        const auto &line=it->second;
        if(now<line.end){++it;continue;}
        auto &defaults=owner==instrument?state:voiceControls[owner];
        if(paramDefaults.count(owner)&&paramDefaults.at(owner).count(key))
          paramDefaults.at(owner)[key]=line.high;
        else defaults[key]=line.high;
        for(auto &note:sounding[owner])if(note.start< historyBeat(line.end)&&note.end>historyBeat(now))note.values[key]=line.high;
        auto wave=modulations.find(it->first);
        if(wave!=modulations.end()){
          if(owner==voice){
            scheduleModulation(it->first,wave->second,line.end);
            continue;
          }
          modulations.erase(wave);
        }
        it=ramps.erase(it);
      }
    };
    const double initialBeat=beat;
    const double visitEnd=interruptAt<end?writtenTime(interruptAt,end,weights):end;
    for(int work=cursor&&cursor->branch?cursor->work:0;beat<visitEnd-1e-9||(entry!=entries.end()&&entry->first<end-1e-9);++work){
      if(cursor&&cursor->branch){
        cursor->work=work;
        if(visits&&work>=visits){cursor->stopped=true;break;}
        if(beat>initialBeat+1e-9)break;
      }
      if(visits&&work>=visits)break;
      if(!path.empty())std::tie(a,b)=path[work%path.size()];
      if(work>=100000)throw std::runtime_error("Loop without sufficient beat progress");
      if(resume>=0&&beat>=resume-1e-9){
        counters.applyResets(clockAt(resume),vars,stepIndex,random,!world->boundaries.empty(),true,false);
        counters.clearFlowClocks();
        col=savedX;row=savedY;a=savedA;b=savedB;stepIndex=savedStep;beat=resume;resume=-1;route={};
      }
      double time=warpTime(beat,end,weights);
      vars["flowStep"]=stepIndex;
      vars["flowProgress"]=resume>=0?(beat-launch)/(resume-launch):time/end;
      vars["t"]=floor((origin+time)/tick+1e-9);
      vars["beat"]=origin+time;
      // Section commands have their own clock, even during a long wait.
      while(entry!=entries.end()&&entry->first<end-1e-9&&entry->first<=beat+1e-9){
        const double nextCell=beat;
        respond(entry->first);
        beat=lastEntry=entry->first;
        time=warpTime(beat,end,weights);
        vars["t"]=floor((origin+time)/tick+1e-9);
        vars["beat"]=origin+time;
        sectionStart=entry->first;sectionLength=sectionLengths.at(sectionStart);
        shift=0;density=1;

        vars["sectionLength"]=sectionLength;
        vars["sectionBeat"]=vars["sectionProgress"]=0;
        for(auto k:{"sectionBeat","sectionProgress"}){counters.ramps.erase(k);counters.origins.erase(k);}
        counters.advance(origin+time,tick,origin+sectionStart,sectionLength,resume>=0?resume-launch:0,vars,stepIndex,random,!world->boundaries.empty());
        finishRamps(clockAt(beat));
        inEntry=true;
        for(auto &command:split((entry++)->second,';'))apply(lists.expand(command,number));
        inEntry=false;
        if(launch!=sectionStart)beat=nextCell;
      }
      if(beat>=end-1e-9)break;
      respond(std::min(beat,visitEnd));
      finishRamps(clockAt(beat));
      auto redirect=std::upper_bound(redirects.begin(),redirects.end(),beat+1e-9);
      double onsetLimit=redirect==redirects.end()?interruptAt:std::min(interruptAt,*redirect);
      if(resume>=0){
        if(route.limit&&route.visited>=route.limit){beat=resume;continue;}
        if(!route.path.empty())std::tie(a,b)=route.path[route.visited%route.path.size()];
        ++route.visited;
      }
      time=warpTime(beat,end,weights);
      localClock=nullptr;
      for(auto &region:clocks)if(region.contains(col,row))localClock=&region;
      vars["t"]=floor((origin+time)/tick+1e-9);
      vars["beat"]=origin+time;
      vars["flowStep"]=stepIndex;
      vars["flowProgress"]=resume>=0?(beat-launch)/(resume-launch):time/end;
      if((flowDepth||evaluatingReply)&&inputs.count("sectionLength")){
        vars["sectionBeat"]=inputs.at("sectionBeat")+time;
        vars["sectionLength"]=inputs.at("sectionLength");
      }else{
        vars["sectionBeat"]=beat-sectionStart;
        vars["sectionLength"]=sectionLength;
      }
      vars["sectionProgress"]=vars["sectionBeat"]/vars["sectionLength"];
      const double sectionOrigin=(flowDepth||evaluatingReply)&&inputs.count("sectionBeat")?origin-inputs.at("sectionBeat"):origin+sectionStart;
      counters.advance(origin+time,tick,sectionOrigin,vars["sectionLength"],resume>=0?resume-launch:(flowDepth?end:0),vars,stepIndex,random,!world->boundaries.empty());

      if(!groove.name.empty())selectGroove(groove.name,groove.amount,origin+time);
      GridMaterial patch{areas,patches,cells,world->writes,number,random,{x,y,w,h},
        {0,0,worldW?worldW:w,worldH?worldH:h},historyBeat(origin+time),patchBudget,&lists.regions,&world->transpositions,nextSymbol,
        [&](const std::string &name){
          return vars.count(name)||arrays.count(name)||lists.data.count(name)||lists.records.count(name)||
            symbols.count(name)||patterns.count(patternKey(name))||addresses.count(name)||
            lists.instructions.count(name)||phrases.count(name)||phraseArrays.count(name);
        }};
      patch.lane=lane;
      if(world->predicted){
        patch.forecastWrites=&world->predicted->writes;
        patch.forecastShifts=&world->predicted->transpositions;
      }
      // A listener executes its registered quotation, not a second visit
      // to the grid position that installed it. Explicit grid reads inside
      // the quotation still see live edits through the shared world.
      std::string s=evaluatingReply?cells.at({col,row}):patch.read(col,row);
      if(s.rfind("def ",0)==0)s.clear();
      s.erase(std::remove_if(s.begin(),s.end(),[](unsigned char c){return std::isspace(c);}),s.end());
      // Read the version visible at this beat. Keep variable references
      // unevaluated until the destination cell actually plays.
      auto readInstruction=[&](int cx,int cy,const std::string &method){
        auto src=patch.read(cx,cy);
        if(method.rfind(".get(",0)==0){
          auto args=orderedArgs(method,{"field"});
          if(args.size()!=1)throw std::runtime_error("Expected a field name");
          return GridMaterial::cellField(src,automationName(args.front().second));
        }
        if(method!=".instruction()")throw std::runtime_error("Expected cell instruction");
        return patch.snapshot(cx,cy);
      };
      auto quoted=[&](const std::string &v)->std::optional<std::string>{
        if(v.size()>=2&&v.front()=='{'&&v.back()=='}')return v.substr(1,v.size()-2);
        auto it=lists.instructions.find(v);
        if(it!=lists.instructions.end())return it->second;
        return {};
      };
      // Restore lexical bindings on every exit, including stop and flow jumps.
      // Pattern draws advance the caller's stream even when a parameter shadows it.
      struct CallScope {
        decltype(std::tie(vars,symbols,arrays,lists,addresses,phrases,phraseArrays,patches,waves)) refs;
        std::unique_ptr<decltype(std::make_tuple(vars,symbols,arrays,lists,addresses,phrases,phraseArrays,patches,waves))> saved;
        decltype(patternAliases)& aliases;
        decltype(patterns)& streams;
        std::string destination;
        // A definition has one body instruction. Protect the assignment
        // target while allowing its RHS to consume the original pattern.
        void protect(const std::string &key){
          destination=key;
          auto node=streams.extract(key);
          if(node.empty())return;
          node.key()="$caller";
          streams.insert(std::move(node));
          for(auto &[param,source]:aliases)if(source==key)source="$caller";
          aliases.try_emplace(key,"$caller");
        }
        ~CallScope(){
          if(!destination.empty()){
            streams.erase(destination);
            auto node=streams.extract("$caller");
            if(!node.empty()){
              node.key().swap(destination);
              streams.insert(std::move(node));
            }
          }
          if(saved)refs=std::move(*saved);
          aliases.clear();
        }
      } scope{std::tie(vars,symbols,arrays,lists,addresses,phrases,phraseArrays,patches,waves),{},patternAliases,patterns,{}};
      std::set<std::string> calls;
      bool silentOnly=false;
      double cellShift=evaluatingReply?0:patch.shiftAt(col,row)+route.transpose;
      // A function body may itself transpose another call. Resolve each
      // wrapper in the lexical scope in which its arguments were written.
      while(true){
        if(s.rfind("playWhenSilent(",0)==0){
          std::string part,quoted;
          for(auto &[k,v]:orderedArgs(s,{"part","instruction"})){
            if(k=="part")part=sourcePart(v);else quoted=v;
          }
          if(!donors.count(part))throw std::runtime_error("Invalid response");
          if(!number("silent("+part+")"))silentOnly=true;
          s=GridMaterial::soundingBody(quoted);
          continue;
        }
        if(s.rfind("mask(",0)==0||s.rfind("transpose(",0)==0){
          bool maskOp=s.front()=='m';
          auto args=GridMaterial::wrapperArgs(s);
          std::map<std::string,std::string> fields(args.begin(),args.end());
          const auto &body=fields.at("instruction");
          if(body.size()<2||body.front()!='{'||body.back()!='}')throw std::runtime_error("Expected a quoted cell");
          if(maskOp){
            auto source=lists.expand(fields.at("pattern"),number);
            std::vector<double> mask;
            if(auto item=nextPattern(source)){
              if(!std::holds_alternative<Pattern::Group>(*item))throw std::runtime_error("Expected a mask list");
              mask=patternNumbers(*item);
            }else if(!source.empty()&&source.front()=='['){
              for(auto &v:arrayItems(source))mask.push_back(v=="true"?1:v=="false"?0:number(v));
            }else mask=arrays.at(source);
            if(mask.empty()||mask.size()>256)throw std::runtime_error("Mask needs 1 to 256 steps");
            for(double bit:mask)if(bit!=0&&bit!=1)throw std::runtime_error("Mask steps must be 0 or 1");
            int n=int(mask.size());
            int rot=fields.count("rotate")?Harmony::integer(number(lists.expand(fields.at("rotate"),number)),-100000,100000):0;
            int maskStep=counters.ramps.count("flowStep")?int(vars.at("flowStep")):stepIndex;
            silentOnly|=!mask[((maskStep-rot)%n+n)%n];
          }else cellShift+=number(lists.expand(fields.at("semitones"),number));
          s=body.substr(1,body.size()-2);
          continue;
        }
        if(functions.empty())break;
        auto pos=s.find('(');
        if(pos==s.npos)break;
        auto name=s.substr(0,pos);
        auto fn=functions.find(name);
        if(fn==functions.end())break;
        if(calls.size()>=16||!calls.insert(name).second)throw std::runtime_error("Recursive function or call depth limit");
        auto &[params,body]=fn->second;
        auto args=orderedArgs(s,params);
        if(args.size()!=params.size())throw std::runtime_error("Argument count mismatch");
        if(!scope.saved)scope.saved=std::make_unique<decltype(std::make_tuple(vars,symbols,arrays,lists,addresses,phrases,phraseArrays,patches,waves))>(vars,symbols,arrays,lists,addresses,phrases,phraseArrays,patches,waves);
        // Evaluate the complete argument list in source order before binding parameters.
        std::map<std::string,std::string> streamArgs;
        decltype(addresses) cellArgs;
        decltype(lists.regions) regions;
        Patches grids;
        std::map<std::string,ModWave> waveArgs;
        decltype(phrases) material;
        decltype(phraseArrays) partitions;
        decltype(lists.instructions) instructions;
        std::vector<Pattern::Item> actual;
        for(auto &[key,expr]:args){
          auto v=lists.expand(expr,number);
          if(v.empty())throw std::runtime_error("Missing function argument");
          if(waveSource(v)){
            waveArgs[key]=waveValue(v);actual.emplace_back();
          }else if(phraseSource(v)){
            // Use an unspellable destination until every argument has
            // evaluated against the caller's original bindings.
            const std::string scratch="$material";
            evaluatePhrase(v,scratch);
            if(auto saved=phrases.extract(scratch);!saved.empty()){
              saved.key()=key;material.insert(std::move(saved));
            }else{
              auto group=phraseArrays.extract(scratch);
              if(group.empty())throw std::runtime_error("Missing phrase value");
              group.key()=key;partitions.insert(std::move(group));
            }
            actual.emplace_back();
          }else if(patch.regionValue(v)){
            regions[key]=patch.address(v);actual.emplace_back();
          }else if(patch.gridValue(v)){
            grids[key]=patch.collection(v,0);actual.emplace_back();
          }else if(auto point=resolveAddress(v)){
            auto &[cx,cy,operation]=*point;
            if(operation.empty())cellArgs[key]={cx,cy};
            else instructions[key]=readInstruction(cx,cy,operation);
            actual.emplace_back();
          }else if(auto body=quoted(v)){
            instructions[key]=*body;
            actual.emplace_back();
          }else if(patterns.count(patternKey(v))){
            streamArgs[key]=patternKey(v);
            actual.emplace_back();
          }else if(auto item=nextPattern(v))actual.push_back(*item);
          else if(v=="true"||v=="false"||v.front()==char(92)||symbols.count(v))actual.emplace_back(symbolValue(v));
          else if(lists.data.count(v))actual.emplace_back(listValue(v));
          else if(arrays.count(v))actual.emplace_back(std::make_shared<const std::vector<double>>(arrays.at(v)));
          else if(isRecord(v))actual.emplace_back(readRecord(v));
          else if(v.front()=='['&&Lists::end(v,0)==v.size()-1){
            std::vector<double> numbers;
            auto bank=captureList(captureList,v,0,numbers);
            if(bank.empty())actual.emplace_back(std::make_shared<const std::vector<double>>(std::move(numbers)));
            else actual.emplace_back(bank);
          }else if(v.rfind("choose(",0)==0)actual.emplace_back(process(v,number,processes,random,col,row));
          else actual.emplace_back(number(v));
        }
        for(size_t i=0;i<actual.size();++i){
          auto &key=args[i].first;
          auto &value=actual[i];
          vars.erase(key);symbols.erase(key);arrays.erase(key);lists.data.erase(key);lists.records.erase(key);addresses.erase(key);
          lists.instructions.erase(key);
          phrases.erase(key);phraseArrays.erase(key);
          lists.regions.erase(key);patches.erase(key);waves.erase(key);
          if(waveArgs.count(key)){
            patternAliases[key].clear();waves.insert(waveArgs.extract(key));continue;
          }
          if(regions.count(key)||grids.count(key)){
            patternAliases[key].clear();
            if(regions.count(key))lists.regions.insert(regions.extract(key));
            else patches.insert(grids.extract(key));
            continue;
          }
          if(material.count(key)||partitions.count(key)){
            patternAliases[key].clear();
            if(material.count(key))phrases.insert(material.extract(key));
            else phraseArrays.insert(partitions.extract(key));
            continue;
          }
          if(instructions.count(key)){
            patternAliases[key].clear();
            lists.instructions[key]=instructions.at(key);
            continue;
          }
          if(streamArgs.count(key)){
            patternAliases[key]=streamArgs.at(key);
            continue;
          }
          patternAliases[key].clear();
          if(auto point=cellArgs.find(key);point!=cellArgs.end())addresses[key]=point->second;
          else if(auto n=std::get_if<double>(&value))vars[key]=*n;
          else if(auto group=std::get_if<Pattern::Group>(&value))arrays[key]=**group;
          else if(auto record=std::get_if<Pattern::RecordPtr>(&value))lists.records[key]=*record;
          else{
            auto &text=std::get<std::string>(value);
            if(!text.empty()&&text.front()=='[')lists.data[key]=text;
            else symbols[key]=text;
          }
        }
        s=body;
      }
      auto eqAddress=s.find('=');
      if(scope.saved&&eqAddress!=s.npos&&eqAddress<s.find('(')&&s[eqAddress+1]!='=')
        scope.protect(s.substr(0,eqAddress));
      auto target=eqAddress!=s.npos&&eqAddress<s.find('(')?s.substr(eqAddress+1):s;
      auto saveInstruction=[&](const std::string &key,const std::string &body){
        symbols.erase(key);vars.erase(key);counters.ramps.erase(key);patterns.erase(key);
        lists.records.erase(key);lists.data.erase(key);arrays.erase(key);addresses.erase(key);
        lists.instructions[key]=body;
        s.clear();
      };
      if(target!=s&&quoted(target))saveInstruction(s.substr(0,eqAddress),*quoted(target));
      else if(auto result=resolveAddress(target)){
        auto [cx,cy,action]=*result;
        auto point=std::make_pair(cx,cy);
        if(target!=s&&(action==".instruction()"||action.rfind(".get(",0)==0)){
          saveInstruction(s.substr(0,eqAddress),readInstruction(cx,cy,action));
        }else if(action.empty()&&target!=s){
          auto key=s.substr(0,eqAddress);
          symbols.erase(key);vars.erase(key);counters.ramps.erase(key);
          lists.instructions.erase(key);patterns.erase(key);lists.records.erase(key);lists.data.erase(key);arrays.erase(key);addresses[key]=point;s.clear();
        }else if(action.rfind(".transpose(",0)==0&&action.back()==')'){
          auto value=action.substr(11,action.size()-12);
          double interval=number(value.substr(value.find(':')+1));
          world->transpositions[point][{patch.now,lane}]=patch.shiftAt(point.first,point.second)+interval;s.clear();
        }else if(action.rfind(".replace(",0)==0&&action.back()==')'){
          auto expr=action.substr(9,action.size()-10);
          if(expr.rfind("instruction:",0)==0)expr.erase(0,12);
          std::string body;
          if(auto value=quoted(expr))body=*value;
          else if(auto src=resolveAddress(expr)){
            auto &[u,v,method]=*src;
            body=readInstruction(u,v,method);
          }else throw std::runtime_error("Expected a quoted cell or instruction");
          split(body);
          world->writes[point][{patch.now,lane}]=body;
          world->transpositions[point][{patch.now,lane}]=0;
          degrees.erase(point);s.clear();
        }else if(action.rfind(".set(",0)==0){
          auto fields=orderedArgs(action,{"field","value"});
          if(fields.size()!=2)throw std::runtime_error("Expected field and value");
          std::string field,value;
          for(auto &[key,expr]:fields){
            auto v=lists.expand(expr,number);
            if(key=="field")field=automationName(v);
            else if(quoted(v)||v.find(".get(")!=v.npos||v.find(".instruction()")!=v.npos)
              throw std::runtime_error("Expected literal for set. Use replace for instructions");
            else if(v=="true"||v=="false")value=v;
            else if(auto item=nextPattern(v))value=Lists::literal(*item);
            else if(!v.empty()&&(v.front()==char(92)||symbols.count(v)))value=symbolValue(v);
            else if(isRecord(v))value=Lists::literal(*readRecord(v));
            else if(arrays.count(v))value=Lists::literal(arrays.at(v));
            else if(lists.data.count(v))value=listValue(v);
            else if(!v.empty()&&v.front()=='['){
              std::vector<double> numbers;
              value=captureList(captureList,v,0,numbers);
              if(value.empty())value=Lists::literal(numbers);
            }else value=GridMaterial::literal(number(v));
          }
          // Replace the expression before execution so overwritten patterns
          // do not advance and edits to step, hits and hold affect scheduling.
          world->writes[point][{patch.now,lane}]=GridMaterial::cellField(patch.read(cx,cy),field,value);
          degrees.erase(point);
          s.clear();
        }else throw std::runtime_error("Unknown cell operation");
      }
      if(target!=s&&!s.empty()&&eqAddress<s.size())lists.instructions.erase(s.substr(0,eqAddress));
      if(s.size()>=2&&s.front()=='{'&&s.back()=='}')s.clear();
      if(!(eqAddress<s.size()&&phraseSource(target))&&patch.apply(s))s="";
      // A branch evaluates its condition first and only the chosen arm.
      // Expand list indices afterwards so skipped arms consume no pattern draws.
      if(s.rfind("branch(",0)==0||s.rfind("turn(",0)==0){
        bool branch=s.front()=='b';
        auto args=orderedArgs(s,branch?std::vector<std::string>{"condition","yes","no"}:
                                      std::vector<std::string>{"direction"});
        if(args.size()!=(branch?3:1))throw std::runtime_error("Incomplete direction command");
        std::map<std::string,std::string> fields(args.begin(),args.end());
        std::string selected="direction";
        if(branch){
          auto test=symbolValue(lists.expand(fields.at("condition"),number));
          bool yes=test=="true"|| (test!="false"&&number(test)!=0);
          selected=yes?"yes":"no";
        }
        auto direction=nextSymbol(lists.expand(fields.at(selected),number));
        if(direction==std::string(1,char(92))+"right")s=">";
        else if(direction==std::string(1,char(92))+"left")s="<";
        else if(direction==std::string(1,char(92))+"up")s="^";
        else if(direction==std::string(1,char(92))+"down")s="v";
        else throw std::runtime_error("Invalid direction");
      }
      if(s.find("[[")!=s.npos||!lists.data.empty()||s.find("][")!=s.npos)s=lists.expand(s,number);
      std::vector<std::string> branches;
      std::string collision="pass";
      bool forked=s.rfind("splitFlow(",0)==0, adjacent=false, reverseFlow=false;
      if(forked||s.rfind("flow(",0)==0){
        if(forked&&flowDepth)throw std::runtime_error("Split requires a main playhead");
        std::string start,options;
        const std::vector<std::string> keys=forked?
          std::vector<std::string>{"directions","beats","from","curve","transpose","cells","collision"}:
          std::vector<std::string>{"from","direction","beats","curve","path","cells","transpose","reverse"};
        size_t prefix=forked?10:5;
        size_t pos=0;
        for(auto field:split(s.substr(prefix,s.size()-prefix-1))){
          auto sep=field.find(':');
          auto key=sep==field.npos?keys.at(pos++):field.substr(0,sep);
          auto value=sep==field.npos?field:field.substr(sep+1);
          if(key=="curve"||key=="collision")value=nextSymbol(value);
          if(forked&&key=="directions")branches=arrayItems(listValue(value));
          else if(!forked&&key=="reverse"){
            if(value!="true"&&value!="false")throw std::runtime_error("Invalid reverse flag");
            reverseFlow=value=="true";
          }
          else if(!forked&&(key=="direction"||key=="path"))options+=","+key+":"+value;
          else if(key=="from")start=value;
          else if(forked&&key=="collision")collision=value.substr(value.rfind("\\",0)==0);
          else if(key=="beats"||key=="curve"||key=="transpose"||key=="cells")options+=","+key+":"+value;
          else throw std::runtime_error("Invalid split argument");
        }
        if(!forked){
          if(symbols.count(start))start=symbols.at(start);
          auto name=start.substr(start.rfind("\\",0)==0);
          if(name=="left"||name=="right"||name=="up"||name=="down"){
            options+=",direction:"+start;
            start.clear();
          }
        }
        if(forked&&(branches.empty()||branches.size()>8))throw std::runtime_error("Invalid branch count");
        if(collision!="pass"&&collision!="swap"&&collision!="merge"&&collision!="locals")
          throw std::runtime_error("Invalid collision mode");
        adjacent=start.empty()||start=="here"||start=="\\here";
        if(adjacent)start="world.cell("+std::to_string(col)+","+std::to_string(row)+")";
        auto address=resolveAddress(start);
        if(!address||!std::get<2>(*address).empty())throw std::runtime_error("Invalid flow address");
        start="world.cell("+std::to_string(std::get<0>(*address))+","+std::to_string(std::get<1>(*address))+")";
        s="flow(from:"+start+options+")";
      }
      if(s.rfind("flow(",0)==0){
        int xx,yy;
        if(flowDepth+(resume>=0)>=32)throw std::runtime_error("Flow nesting limit reached");
        if(sscanf(s.c_str(),"flow(from:world.cell(%d,%d)",&xx,&yy)!=2||xx<0||xx>=(worldW?worldW:w)||yy<0||yy>=(worldH?worldH:h))throw std::runtime_error("Unsupported flow");
        auto at=s.find(",beats:");
        if(at==s.npos)throw std::runtime_error("Missing flow length");
        double span=number(split(s.substr(at+7,s.size()-at-8)).at(0));
        if(!(span>0&&span<=4096))throw std::runtime_error("Invalid flow length");
        if(flowDepth)span=std::min(span,end-time);
        if(resume>=0)span=std::min(span,resume-time);
        // Each nested route owns a score and RNG. Keep them off the audio
        // scheduler worker's limited stack, including the return state.
        auto childStorage=std::make_unique<Sequence>(*this);
        auto &sub=*childStorage;
        sub.interruptAt=onsetLimit-time;
        sub.inheritedTakes=lengths;sub.path.clear();sub.weights.clear();sub.visits=0;sub.entries.clear();sub.step=spacing;sub.origin=origin+time;
        if(worldW&&worldH){sub.x=sub.y=0;sub.w=worldW;sub.h=worldH;}
        for(auto &field:split(s.substr(5,s.size()-6))){
          if(field.rfind("cells:",0)==0)sub.visits=Harmony::integer(number(field.substr(6)),1,100000);
          if(field.rfind("path:",0)==0)for(auto &move:arrayItems(listValue(field.substr(5))))sub.path.push_back(dir(move));
          if(field.rfind("direction:",0)==0)branches.push_back(field.substr(10));
        }
        if(branches.empty())branches.push_back("right");
        if(reverseFlow){
          std::reverse(sub.path.begin(),sub.path.end());
          for(auto &[dx,dy]:sub.path){dx=-dx;dy=-dy;}
        }
        int curve=(s.find("\\accelerate")!=s.npos)-(s.find("\\decelerate")!=s.npos);
        sub.inputCounters=counters;sub.inputCounters.clearFlowClocks();
        sub.inputHolds=holds;sub.inputParamDefaults=paramDefaults;sub.inputControls=voiceControls;sub.inputControls[instrument]=state;
        sub.inputVoice=voice;sub.hold=gateLength;sub.inputs=vars;sub.inputArrays=arrays;sub.inputLists=lists;sub.inputHarmony=harmony;sub.inputFollow=follow;sub.inputPatterns=patterns;
        sub.inputDensity=density;
        // Section transposition applies at playback. A flow transposition
        // also participates in the voice-leading distance calculation.
        double routeShift=cellShift;
        for(auto &field:split(s.substr(5,s.size()-6)))if(field.rfind("transpose:",0)==0)routeShift+=number(field.substr(10));
        sub.inputShift=shift+routeShift;sub.inputFlowShift=inputFlowShift+routeShift;
        sub.inputRandom=random;sub.inputProcesses=processes;
        sub.inputPhrases=phrases;sub.inputPhraseArrays=phraseArrays;sub.inputAddresses=addresses;sub.inputSymbols=symbols;
        auto returnStorage=std::make_unique<EndState>();
        auto &next=*returnStorage;
        sub.continuation=&next;
        sub.flowAutomation=forked?nullptr:&automation;
        if(curve)for(int i=0;i<8;i++)sub.weights.push_back(curve>0?9-i:2+i);
        else for(auto &field:split(s.substr(5,s.size()-6)))if(field.rfind("curve:",0)==0){
          auto value=field.substr(6);
          if(arrays.count(value))sub.weights=arrays.at(value);
          else if(value!="\\linear")for(auto &v:arrayItems(value))sub.weights.push_back(number(v));
          if(sub.weights.size()>256)throw std::runtime_error("Curve too long");
          for(auto w:sub.weights)if(w<=0)throw std::runtime_error("Invalid curve weight");
        }
        auto warp=[&](double t){return warpTime(t,span,sub.weights);};
        const size_t n=branches.size();
        std::vector<std::vector<Event>> tracks(n);
        std::vector<std::pair<int,int>> starts(n,{xx,yy});
        std::vector<Cursor> children(n);
        using Frame=decltype(snapshot());
        auto frame=[&](size_t i)->Frame&{return std::any_cast<Frame&>(children[i].state);};
        if(forked)sub.continuation=nullptr;
        for(size_t i=0;i<n;++i){
          std::tie(sub.dx,sub.dy)=dir(branches[i]);
          if(reverseFlow){sub.dx=-sub.dx;sub.dy=-sub.dy;}
          if(!sub.path.empty())std::tie(sub.dx,sub.dy)=sub.path.front();
          auto &[cx,cy]=starts[i];
          if(adjacent){
            cx=sub.x+(col-sub.x+sub.dx+sub.w)%sub.w;
            cy=sub.y+(row-sub.y+sub.dy+sub.h)%sub.h;
          }
          if(forked)sub.inputRandom=random.fork();
          children[i].branch=collision!="pass";
          tracks[i]=sub.run(cx,cy,span,flowDepth+1,children[i].branch?&children[i]:nullptr);
        }
        // A regular flow temporarily redirects one playhead. Split children
        // have their own bindings and must never overwrite the caller.
        if(!forked){
          next.counters.resumeParent(counters);counters=std::move(next.counters);
          patterns=std::move(next.patterns);processes=std::move(next.processes);random=next.rng;
          voice=std::move(next.voice);follow=std::move(next.follow);
          spacing=next.spacing;gateLength=next.gateLength;
          paramDefaults=std::move(next.paramDefaults);voiceControls=std::move(next.controls);state=voiceControls[instrument];
          holds=std::move(next.holds);vars=std::move(next.variables);
          arrays=std::move(next.arrays);lists=std::move(next.lists);
          harmony=std::move(next.harmony);phrases=std::move(next.phrases);
          phraseArrays=std::move(next.phraseArrays);addresses=std::move(next.addresses);symbols=std::move(next.symbols);
        }
        // Launch is collision-free. Group incoming positions before executing any due cell.
        while(collision!="pass"){
          double due=span;
          for(size_t i=0;i<n;++i)if(!children[i].stopped)due=std::min(due,std::get<4>(frame(i)));
          if(due>=span-1e-9||warp(due)>=sub.interruptAt-1e-9)break;
          std::map<std::pair<int,int>,std::vector<size_t>> meetings;
          for(size_t i=0;i<n;++i)if(!children[i].stopped){
            auto &f=frame(i);
            if(std::get<4>(f)<=due+1e-9)meetings[{std::get<0>(f),std::get<1>(f)}].push_back(i);
          }
          // Match checkpoint fields for direction and local bindings only.
          auto locals=[](Frame &f){return std::tie(std::get<8>(f),std::get<10>(f),std::get<11>(f),
            std::get<18>(f),std::get<29>(f),std::get<30>(f));};
          for(auto &[cell,group]:meetings)for(size_t k=group.size()-1;k>0;--k){
            auto &left=frame(group[k-1]),&right=frame(group[k]);
            if(collision=="merge")children[group[k]].stopped=true;
            else if(collision=="locals"){auto l=locals(left),r=locals(right);l.swap(r);}
            else{
              std::swap(std::get<2>(left),std::get<2>(right));
              std::swap(std::get<3>(left),std::get<3>(right));
            }
          }
          for(size_t i=0;i<n;++i)if(!children[i].stopped&&std::get<4>(frame(i))<=due+1e-9){
            auto events=sub.run(xx,yy,span,flowDepth+1,&children[i]);
            if(!children[i].stopped&&std::get<4>(frame(i))<=due)throw std::runtime_error("Split flow stalled");
            tracks[i].insert(tracks[i].end(),events.begin(),events.end());
            if(tracks[i].size()>65536)throw std::runtime_error("Too many split events");
          }
        }
        auto firstBranchEvent=result.size();
        for(size_t i=0;i<n;++i)for(auto e:tracks[i]){
          // Audio commands are scheduled in elapsed beats at their source.
          // Only the playhead advances through the curve between cells.
          const bool audio=e.x==-4||e.x==-5;
          if(audio||e.flowTimed){
            e.beat+=time;
            if(e.x==-5&&groove.amount)e.beat=groove.move(origin+e.beat)-origin;
          }else{
            double t=warp(e.beat);
            e.hold=warp(e.beat+e.hold)-t;
            e.duration=warp(e.beat+e.duration)-t;
            e.beat=time+t;
          }
          e.flowTimed=true;

          if(forked&&e.x>=0)levels(e,origin+e.beat);
          if(e.x>=0&&groove.amount){
            double at=origin+e.beat;
            e.hold=groove.move(at+e.hold)-groove.move(at);
            e.beat=groove.move(at)-origin;
          }
          e.callerX=col;e.callerY=row;e.entryX=starts[i].first;e.entryY=starts[i].second;
          e.launch=time;e.span=std::min(span,onsetLimit-time);
          if(e.beat>=onsetLimit-1e-9)continue;
          if((flowDepth&&audio)||(cursor&&!cursor->branch)||e.beat<end-1e-9)result.push_back(e);
        }
        if(forked)std::stable_sort(result.begin()+firstBranchEvent,result.end(),
          [](const Event &a,const Event &b){return a.beat<b.beat;});
        for(size_t j=firstBranchEvent;j<result.size();++j){
          const auto &take=result[j];
          if(take.x!=-4)continue;
          lengths[take.effect]=take.duration;
          if(cursor)cursor->recorded[take.effect]=take.duration;
        }
        beat=writtenTime(time+span,end,weights);++stepIndex;
        if(resume>=0){col=(col+a+routeW)%routeW;row=(row+b+routeH)%routeH;}
        else {col=x+(col-x+a+w)%w;row=y+(row-y+b+h)%h;}
        continue;
      }
      if(s=="stop"||s=="stop()"){
        if(resume>=0){beat=resume;continue;}
        if(!flowDepth)modulations.clear();
        respond(beat);listener={};if(cursor)cursor->stopped=true;break;
      }
      if(!follow.empty()){
        auto tuning=world->lookup(&SharedMusic::harmony,follow,origin+time,musicOrder(),nullptr,evaluatingReply);
        if(tuning)harmony.scale(*tuning);
        else if(s.rfind("chord(",0)==0||s.rfind("note(",0)==0||s.rfind("emit(",0)==0)
          throw MissingSharedValue("Missing harmony "+follow);
      }
      bool harmonized=s.rfind("chord(",0)==0;
      if(harmonized&&harmony.steps.empty())throw std::runtime_error("Missing harmony lane "+std::to_string(lane)+" beat "+std::to_string(origin+beat));
      if(s.rfind("play(",0)==0){
        auto args=orderedArgs(s,{"phrase"});
        if(args.size()!=1)throw std::runtime_error("Expected a phrase");
        auto phrase=evaluatePhrase(args.front().second,"");
        // Section density resamples whole onset groups in written time,
        // before flow curvature and groove move the individual gate endpoints.
        if(!silentOnly&&density!=1&&!phrase.events.empty()){
          std::stable_sort(phrase.events.begin(),phrase.events.end(),strokeOrder);
          std::vector<Event> expanded;
          for(size_t first=0,last;first<phrase.events.size();first=last){
            double at=phrase.events[first].beat;
            last=first+1;
            while(last<phrase.events.size()&&historyBeat(phrase.events[last].beat)==historyBeat(at))++last;
            double span=(last<phrase.events.size()?phrase.events[last].beat:phrase.span)-at;
            int copies=int(density)+(random.unit()<density-floor(density));
            if(span<=0)copies=std::min(copies,1);
            if(expanded.size()+(last-first)*copies>65536)throw std::runtime_error("Playback queue full");
            for(int k=0;k<copies;++k)for(size_t i=first;i<last;++i){
              expanded.push_back(phrase.events[i]);
              expanded.back().beat=at+span*k/copies;
            }
          }
          phrase.events=std::move(expanded);
        }
        for(auto e:phrase.events){
          double onset=performed(e.beat);
          if((resume>=0&&onset>=resume-1e-9)||((!cursor||cursor->branch)&&onset>=end-1e-9))continue;
          // Phrase offsets follow the same flow and groove as written strokes.
          // Move the absolute release separately, leaving the phrase span intact.
          double start=groove.move(origin+onset);
          e.hold=groove.move(origin+performed(e.beat+e.hold))-start;
          e.beat=start-origin;
          if(warpTime(e.beat,end,weights)>=onsetLimit-1e-9)continue;
          e.lane=lane;e.replayRow=e.phraseRow;e.x=col;e.y=row;e.duration=e.hold;
          if(e.instrument.empty()){
            e.instrument=instrument;
            e.hz=mapNote(mode,e.degree,root,period,ratios,divisions);
          }
          if(pitched(pitchModes.count(e.instrument)?pitchModes.at(e.instrument):mode)){
            e.hz*=exp2((shift+cellShift)/12);e.transpose+=shift+cellShift;
          }
          if(!std::isfinite(e.hz)||e.hz>=24000)throw std::runtime_error("Replay pitch out of range");
          levels(e,clockAt(e.beat));
          if(!silentOnly){rememberVoice(e);result.push_back(e);}
        }
        advanceRoute(phrase.span);
      }
      else if(s.rfind("harmony(",0)==0||s.rfind("scale(",0)==0||s.rfind("followHarmony(",0)==0)apply(s);
      else if(s.rfind("audioSlice(",0)==0){
        auto args=orderedArgs(s,{"from","step"});
        if(args.empty()||args.front().first!="from")throw std::runtime_error("Expected audioSlice(from, step)");
        double from=number(args.front().second),stride=args.size()>1?number(args[1].second):spacing;
        if(from<0&&from> -1e-9)from=0;
        if(!(from>=0&&stride>0&&std::isfinite(from)&&std::isfinite(stride)))throw std::runtime_error("Invalid audio slice");
        double until=performed(stride);
        if(entry!=entries.end())until=std::min(until,entry->first);
        if(resume>=0)until=std::min(until,resume);
        if(!cursor)until=std::min(until,end);
        if(!silentOnly&&until>beat){
          Event slice{beat,until-beat,0,until-beat,col,row,from,lane,-1,a,b};
          slice.effect="audioSlice";result.push_back(slice);
        }
        beat=until;++stepIndex;
      }
      else if(s.rfind("recordAudio(",0)==0||s.rfind("replayAudio(",0)==0||s.rfind("chop(",0)==0){
        SampleCommand sample(s,lengths,number,&world->recordings,origin+time,&arrays,
          [&](const std::string &key,const std::string &expr){
            if(key=="name")return nextSymbol(expr);
            if(key=="reverse")return symbolValue(expr);
            if(auto item=nextPattern(expr)){
              if(auto order=std::get_if<Pattern::Group>(&*item))return Lists::literal(**order);
              throw std::runtime_error("Expected a list of slice indices");
            }
            return expr;
          });
        if(!silentOnly&&controlEvents&&sample.takeLength)
          world->sampleDurations.emplace_back(sample.name,origin+time,sample.takeLength);
        Event e{};e.effect=sample.name;e.lane=lane;e.duration=sample.duration;e.beat=time;
        if(sample.slices.size()>1)e.replayGroup=std::make_shared<ReplayGroup>();
        if(sample.slices.empty()){
          lengths[sample.name]=sample.duration;
          if(controlEvents)world->recordings[sample.name][origin+time]=sample.duration;
          if(cursor)cursor->recorded[sample.name]=sample.duration;
          e.x=-4;result.push_back(e);
        }else{
          double onset=time;
          if(!silentOnly)for(auto slice:sample.slices){
            if(!cursor&&!flowDepth&&onset>=end-1e-9)break;
            e.x=-5;e.slice=slice;e.beat=groove.move(origin+onset)-origin;
            if(e.beat<onsetLimit-1e-9)result.push_back(e);
            onset+=e.duration;
          }
          // Tape plays at the requested rate. Only the next cell follows the curve.
          advanceRoute(sample.slices.size()*e.duration);
        }
      }
      else if(s.rfind("evolve(",0)==0||s.rfind("follow(",0)==0||s.rfind("use(",0)==0||s.rfind("resetCounter(",0)==0||s.rfind("rampCounter(",0)==0||s.rfind("cancelReset(",0)==0||s.rfind("vocode(",0)==0||s.rfind("spectral(",0)==0||s.rfind("groove(",0)==0||s.rfind("when(",0)==0||s.rfind("ramp(",0)==0||s.rfind("fx(",0)==0||s.rfind("unmod(",0)==0||s.rfind("mod(",0)==0||s.rfind("modulate(",0)==0||s.rfind("set(",0)==0||s.rfind("send(",0)==0||s.rfind("gain(",0)==0||s.rfind("useGroove(",0)==0||s.find('=')!=s.npos)apply(s);
      else if(s=="<"||s==">"||s=="^"||s=="v"){
        a=(s==">")-(s=="<");b=(s=="v")-(s=="^");
      } else if(!s.empty()) {
        bool emit=s.rfind("emit(",0)==0;
        bool note=harmonized||emit||s.rfind("note(",0)==0;
        double length=spacing;
        if(!s.empty()){
          if((!note&&s.rfind("rest(",0)!=0&&s.rfind("wait(",0)!=0)||s.back()!=')')throw std::runtime_error("Unsupported cell: "+s);
          if(note){
            std::string voiceId=voice;
            std::optional<double> writtenHold,writtenHits;
            int hits=1; std::vector<double> amps;
            Harmony::Chord spec;
            auto fields=harmonized?orderedArgs(s,{"degree","voices","step","hold","instrument","params","hits","inversion","spread","drop","voiceLead"},true):
                        emit?orderedArgs(s,{"degree","hold","instrument","params"},true):
                             orderedArgs(s,{"degree","step","hold","instrument","params","hits"},true);
            std::vector<double> writtenDegrees;
            double borrowedShift=0;
            auto readPitch=[&](std::string pitchArg){
              if(pitchArg.rfind("choose(",0)==0||pitchArg.rfind("walk(",0)==0||pitchArg.rfind("markov(",0)==0){
                vars["processValue"]=process(pitchArg,number,processes,random,col,row);
                pitchArg="processValue";
              }
              if(pitchArg.empty())throw std::runtime_error("Missing note degree");
              if(arrays.count(pitchArg)){
                auto &list=arrays.at(pitchArg);pitchArg="[";
                for(size_t i=0;i<list.size();i++){
                  auto name="_chord"+std::to_string(i);
                  vars[name]=list[i];pitchArg+=name+",";
                }
                if(list.empty())throw std::runtime_error("Empty chord");
                pitchArg.back()=']';
              }
              if(pitchArg.rfind("[[",0)==0){
                auto pos=pitchArg.rfind("][");
                if(pos!=pitchArg.npos&&pitchArg.back()==']'){
                  auto list=arrayItems(pitchArg.substr(0,pos+1));
                  int idx=Harmony::integer(number(pitchArg.substr(pos+2,pitchArg.size()-pos-3)),0,int(list.size())-1);
                  pitchArg=list[idx];
                }
              }
              int level=0;bool outer=true;
              for(size_t n=0;n+1<pitchArg.size();n++){
                level+=(pitchArg[n]=='[')-(pitchArg[n]==']');
                if(!level){outer=false;break;}
              }
              bool chord=outer&&pitchArg.front()=='['&&pitchArg.back()==']';
              auto pitches=chord?arrayItems(pitchArg):std::vector<std::string>{pitchArg};
              if(!pitchDonor.empty()&&!harmonized){
                const Event *latest=nullptr;
                const double now=origin+warpTime(beat,end,weights);
                double latestAt=0;
                visitHistory(pitchDonor,[&](const Event &event,double at){
                  if(event.audible&&event.x>=0&&at<=now+1e-9&&at>=now-retention-1e-9&&laterEvent(latest,latestAt,event,at)){
                    latest=&event;latestAt=at;
                  }
                });
                if(latest){
                  vars["borrowedDegree"]=latest->degree;
                  pitches={"borrowedDegree"};borrowedShift=pitchShift;
                }
              }
              if(pitches.empty())throw std::runtime_error("Empty chord");
              if(auto item=nextPattern(chord?"":pitches.front()))writtenDegrees=patternNumbers(*item);
              else for(const auto &pitch:pitches)writtenDegrees.push_back(number(pitch));
              if(writtenDegrees.empty()||writtenDegrees.size()>16)throw std::runtime_error("Expected 1 to 16 pitches");
            };
            std::map<std::string,std::vector<double>> strokeControls;
            decltype(strokeControls) paramStrokes;
            std::map<std::string,double> paramValues;
            bool ampList=false,explicitRecord=false;
            // Evaluate in source order, then validate against the selected
            // binding. A later instrument argument can share a pattern with
            // earlier pitch, duration and control arguments.
            std::map<std::string,double> overrides;
            auto control=[&](const std::string &key,const std::string &value){
              if(auto item=nextPattern(value)){
                if(std::holds_alternative<Pattern::Group>(*item))strokeControls[key]=patternNumbers(*item);
                else{strokeControls.erase(key);overrides[key]=patternNumbers(*item).front();}
              }else if(value.size()>=2&&value.front()=='['&&value.back()==']'&&value.find("][")==value.npos){
                auto &list=strokeControls[key];list.clear();
                for(auto &v:arrayItems(value))list.push_back(number(v));
              }else if(arrays.count(value)){
                strokeControls[key]=arrays.at(value);
              }else{
                strokeControls.erase(key);
                overrides[key]=number(value);
              }
            };
            for(const auto &[field,expr]:fields){
              if(harmonized){
                if(field=="degree"){
                  spec.hasDegree=true;
                  if(auto item=nextPattern(expr)){
                    if(auto n=std::get_if<double>(&*item))spec.degree=Harmony::integer(*n,-1024,1024);
                    else if(auto label=std::get_if<std::string>(&*item))spec.label=label->substr(1);
                    else throw std::runtime_error("Expected a chord degree or symbol");
                  }else if(auto value=symbolValue(expr);value.size()>1&&value.front()==char(92))spec.label=value.substr(1);
                  else spec.degree=Harmony::integer(number(expr),-1024,1024);
                  continue;
                }
                if(field=="voices"){spec.count=Harmony::integer(number(expr),1,16);continue;}
                if(field=="spread"){spec.spread=Harmony::integer(number(expr),0,8);continue;}
                if(field=="pedal"){spec.pedal=Harmony::integer(number(expr),0,127);continue;}
                if(field=="inversion"){spec.fixed=true;spec.inv=Harmony::integer(number(expr),-128,128);continue;}
                if(field=="common"||field=="voiceLead"){
                  if(expr!="true"&&expr!="false")throw std::runtime_error("Expected boolean");
                  (field=="common"?spec.common:spec.lead)=expr=="true";continue;
                }
                if(field=="drop"){
                  auto add=[&](double n){
                    if(!spec.drops.insert(Harmony::integer(n,1,16)).second)throw std::runtime_error("Duplicate drop voice");
                  };
                  if(arrays.count(expr))for(auto n:arrays.at(expr))add(n);
                  else if(auto item=nextPattern(expr))for(auto n:patternNumbers(*item))add(n);
                  else if(!expr.empty()&&expr.front()=='['&&Lists::end(expr,0)==expr.size()-1)
                    for(auto &v:arrayItems(expr))add(number(v));
                  else add(number(expr));
                  continue;
                }
              }
              if(field=="degree"){readPitch(expr);continue;}
              if(emit&&field=="step")throw std::runtime_error("emit does not take step");
              auto opt=","+field+":"+expr;
              if(field=="params"){
                explicitRecord=true;
                auto record=readRecord(expr);
                paramValues=record->values;paramStrokes=record->strokes;
                continue;
              }
              if(opt.rfind(",instrument:",0)==0){
                auto chosen=nextSymbol(opt.substr(12));
                if(chosen.size()<2||chosen.front()!=char(92))throw std::runtime_error("Expected instrument symbol");
                voiceId=chosen.substr(1);
                if(voiceId!=instrument&&(!pitchModes.count(voiceId)||!ranges.count(voiceId)))
                  throw std::runtime_error("Unknown instrument "+voiceId);
                continue;
              }
              if(opt.rfind(",step:",0)==0)length=number(opt.substr(6));
              else if(opt.rfind(",hold:",0)==0)writtenHold=number(opt.substr(6));
              else if(opt.rfind(",hits:",0)==0){
                writtenHits=number(opt.substr(6));
              }else if(opt.rfind(",amp:",0)==0){
                auto values=opt.substr(5);
                if(values.rfind("[[",0)==0){
                  auto at=values.rfind("][");
                  if(at==values.npos)throw std::runtime_error("Expected stroke list index");
                  auto groups=arrayItems(values.substr(0,at+1));
                  int idx=Harmony::integer(number(values.substr(at+2,values.size()-at-3)),0,int(groups.size())-1);
                  values=groups.at(idx);
                }
                ampList=values.size()>1&&values.front()=='['&&values.back()==']'&&values.find("][")==values.npos;
                if(auto item=nextPattern(values)){
                  amps=patternNumbers(*item);ampList=std::holds_alternative<Pattern::Group>(*item);
                  for(double v:amps)if(!(v>=0&&v<=1))throw std::runtime_error("Invalid amp");
                }else if(arrays.count(values)){
                  amps=arrays.at(values);ampList=true;
                  for(double v:amps)if(!(v>=0&&v<=1))throw std::runtime_error("Invalid amp");
                }else if(values.find("][")!=values.npos){
                  double amp=number(values);
                  if(amp<0||amp>1)throw std::runtime_error("Invalid amp");
                  amps.push_back(amp);
                }else{
                if(values.size()>1&&values.front()=='['&&values.back()==']')values=values.substr(1,values.size()-2);
                while(true){
                  auto sep=values.find(',');
                  double amp=number(values.substr(0,sep));
                  if(amp<0||amp>1)throw std::runtime_error("Invalid amp");
                  amps.push_back(amp);
                  if(sep==values.npos)break;
                  values=values.substr(sep+1);
                }
              }
              }else {
                auto sep=opt.find(':');
                if(sep==opt.npos)throw std::runtime_error("Invalid option");
                control(opt.substr(1,sep-1),opt.substr(sep+1));
              }
            }
            if(harmonized){
              double voicingShift=cellShift+inputFlowShift;
              auto tones=harmony.chord(spec,voicingShift);
              writtenDegrees.assign(tones.begin(),tones.end());
              if(!pitched(voiceId==instrument?mode:pitchModes.at(voiceId))){
                for(size_t i=0;i<tones.size();++i)
                  writtenDegrees[i]=harmony.voicedDegree(tones[i],!spec.label.empty()||spec.pedal>=0);
              }else if(!silentOnly){
                harmony.last.clear();
                for(int tone:tones)harmony.last.push_back(tone+voicingShift);
              }
            }
            if(writtenDegrees.empty())throw std::runtime_error("Missing note pitch");
            if(!explicitRecord&&paramDefaults.count(voiceId))paramValues=paramDefaults.at(voiceId);
            if(paramValues.count("amp")||paramStrokes.count("amp")){amps.clear();ampList=false;}
            for(auto &[key,value]:paramValues){strokeControls.erase(key);overrides[key]=value;}
            for(auto &[key,list]:paramStrokes){overrides.erase(key);strokeControls[key]=std::move(list);}
            bool alternate=voiceId!=instrument;
            auto &range=alternate?ranges.at(voiceId):limits;
            // Older bindings can own a physical control called hits.
            // Resolve it only after the note's instrument is known.
            if(writtenHits){
              if(range.count("hits")){
                if(!paramValues.count("hits")&&!paramStrokes.count("hits"))overrides["hits"]=*writtenHits;
              }else{
                if(emit)throw std::runtime_error("emit does not support ratchets");
                hits=Harmony::integer(*writtenHits,1,65536);
              }
            }
            std::string pitchMode=alternate?pitchModes.at(voiceId):mode;
            const auto *tuning=alternate&&tunings.count(voiceId)?&tunings.at(voiceId):nullptr;
            if(alternate&&pitchMode=="scaleDegree"&&!tuning)throw std::runtime_error("Missing tuning");
            double voiceRoot=tuning?tuning->root:root,voicePeriod=tuning?tuning->period:period;
            const auto &voiceRatios=tuning?tuning->ratios:ratios;
            std::map<std::string,double> controls=alternate?voiceControls[voiceId]:state;
            double sustain=writtenHold?*writtenHold:alternate?(holds.count(voiceId)?holds.at(voiceId):tuning?tuning->hold:.25):gateLength;
            auto checkControl=[&](const std::string &key,double value){
              if(!range.count(key))throw std::runtime_error("Unknown note field "+key);
              auto bounds=range.at(key);
              if(!(value>=bounds.first&&value<=bounds.second))throw std::runtime_error("Invalid stroke value for "+key);
            };
            for(auto &[key,value]:overrides){checkControl(key,value);controls[key]=value;}
            for(auto &[key,list]:strokeControls)for(double value:list)checkControl(key,value);
            if(ampList&&amps.size()!=hits)throw std::runtime_error("Expected one amplitude per stroke");
            for(auto &[key,list]:strokeControls)if(list.size()!=hits)
              throw std::runtime_error("Expected one "+key+" value per stroke");
            auto updates=world->edits.find({col,row});
            if(!evaluatingReply&&updates!=world->edits.end())for(auto &change:updates->second){
              auto pos=change.second.upper_bound(origin+time+1e-9);
              if(pos==change.second.begin())continue;
              auto replacements=world->writes.find({col,row});
              if(replacements!=world->writes.end()){
                auto before=replacements->second.upper_bound({patch.now,lane});
                if(before!=replacements->second.begin()&&std::prev(before)->first.first>std::prev(pos)->first)continue;
              }
              double value=std::prev(pos)->second;
              if(change.first=="degree")degrees[{col,row}]=value;
              else controls[change.first]=value;
            }
            if(!amps.empty())controls.erase("amp");
            if(!(sustain>=0&&std::isfinite(sustain)))throw std::runtime_error("Invalid hold");
            std::vector<int> copies(hits,1);
            if(!silentOnly&&density!=1)for(auto &count:copies){
              count=int(density)+(random.unit()<density-floor(density));
              // An emit consumes no interval in which to place extra strokes.
              if(emit)count=std::min(count,1);
            }
            for(size_t voice=0;voice<writtenDegrees.size();voice++){
              double degree=degrees.count({col,row})?degrees.at({col,row}):writtenDegrees[voice];
              if(voice>=16||std::abs(degree)>20000)throw std::runtime_error("Invalid pitches");
              double hz=degree,transpose=0;
              if(!harmony.steps.empty()&&pitched(pitchMode)){
                int midi=harmonized?int(degree):harmony.pitch(Harmony::integer(degree,-1024,1024));
                hz=440*exp2((midi-69)/12.);
                if(pitchMode=="midi")degree=midi;
                else {
                  degree=(pitchMode=="frequency"||pitchMode=="ratio")?1:0;
                  transpose=midi-(69+12*log2((mapNote(pitchMode,degree,voiceRoot,voicePeriod,voiceRatios,tuning?tuning->divisions:divisions))/440));
                }
              }else hz=mapNote(pitchMode,degree,voiceRoot,voicePeriod,voiceRatios,tuning?tuning->divisions:divisions);
              if(!std::isfinite(hz)||(pitched(pitchMode)&&(hz<1||hz>=24000)))throw std::runtime_error("Frequency out of range");
              if(pitched(pitchMode)){hz*=exp2((shift+borrowedShift+cellShift)/12);transpose+=shift+borrowedShift+cellShift;}
              if(!std::isfinite(hz)||hz>=24000)throw std::runtime_error("Transposition out of range");
              if(!silentOnly)for(int j=0;j<hits;j++)for(int k=0;k<copies[j];k++){
                double offset=(j+double(k)/copies[j])*length/hits;
                double onset=performed(offset);
                if((resume>=0&&onset>=resume-1e-9)||(!cursor&&onset>=end-1e-9))break;
                result.push_back({onset,length/hits/copies[j],hz,sustain,col,row,degree,lane,amps.empty()?-1:amps[j%amps.size()],a,b,controls});
                auto &event=result.back();
                if(localClock)event.duration=performed(offset+event.duration)-onset;
                event.queuedStroke=offset>1e-9;
                for(auto &[key,list]:strokeControls)event.controls[key]=list[j];

                if(resume>=0){event.launch=launch;event.span=resume-launch;event.entryX=col;event.entryY=row;event.callerX=savedX;event.callerY=savedY;}
                event.instrument=voiceId;event.transpose=transpose;
                double start=event.beat+origin;
                event.hold=groove.move(origin+performed(offset+sustain))-groove.move(start);
                event.beat=groove.move(start)-origin;
                if(warpTime(event.beat,end,weights)>=onsetLimit-1e-9){result.pop_back();continue;}
                levels(event,clockAt(event.beat));
                rememberVoice(event);
                if(result.size()>65536)throw std::runtime_error("Too many notes");
              }

            }
          }else{
            auto timing=orderedArgs(s,{"beats"});
            if(!timing.empty())length=number(timing.front().second);
            else if(s.rfind("wait(",0)==0)throw std::runtime_error("Missing wait length");
          }
        }
        if(!(length>0))throw std::runtime_error("Duration must be positive");
        if(!emit)advanceRoute(length);
      }
      if(resume>=0){col=(col+a+routeW)%routeW;row=(row+b+routeH)%routeH;}
      else{col=x+(col-x+a+w)%w;row=y+(row-y+b+h)%h;}
    }
    respond(cursor&&cursor->branch?std::min(beat,visitEnd):visitEnd);
    // A wait may span several windows. The next window owns its first frame.
    if(!cursor||!cursor->branch)finishRamps(std::nextafter(origin+std::min(end,interruptAt),-INFINITY));
    if(cursor)std::apply([&](const auto&... v){cursor->state.emplace<decltype(snapshot())>(v...);},checkpoint());
    if(continuation){
      // A wait or stop can leave the child idle until its deadline. Resets
      // before that deadline still run at this depth, including RNG draws.
      // At the exact deadline the caller has already recovered its clocks.
      if(flowDepth&&!evaluatingReply)
        counters.applyResets(origin+std::min(end,interruptAt),vars,stepIndex,random,!world->boundaries.empty(),true,false);
      auto &out=*continuation;
      out.counters=std::move(counters);
      out.rng=random;out.patterns=std::move(patterns);out.processes=std::move(processes);
      out.voice=std::move(voice);out.follow=std::move(follow);
      out.spacing=spacing;out.gateLength=gateLength;
      out.paramDefaults=std::move(paramDefaults);out.controls=std::move(voiceControls);out.controls[instrument]=std::move(state);
      out.holds=std::move(holds);out.variables=std::move(vars);
      out.arrays=std::move(arrays);out.lists=std::move(lists);
      out.harmony=std::move(harmony);out.phrases=std::move(phrases);
      out.phraseArrays=std::move(phraseArrays);out.addresses=std::move(addresses);out.symbols=std::move(symbols);
    }
    return result;
  }
};
}
