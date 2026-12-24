#pragma once
#include "Study.hpp"
#include <regex>
#include <set>
#include <tuple>
namespace score {
struct Harmony {
  int tonic=60;
  std::vector<int> steps;
  std::vector<double> last;
  static int integer(double v,int low,int high){
    if(v<low||v>high||v!=floor(v))throw std::runtime_error("Invalid chord parameter");
    return int(v);
  }
  void scale(const std::string& source){
    static const std::map<std::string,std::vector<int>> modes={
      {"major",{0,2,4,5,7,9,11}},{"minor",{0,2,3,5,7,8,10}},
      {"dorian",{0,2,3,5,7,9,10}},{"phrygian",{0,1,3,5,7,8,10}},
      {"lydian",{0,2,4,6,7,9,11}},{"mixolydian",{0,2,4,5,7,9,10}},
      {"locrian",{0,1,3,5,6,8,10}},{"harmonicMinor",{0,2,3,5,7,8,11}},
      {"melodicMinor",{0,2,3,5,7,9,11}},{"majorPentatonic",{0,2,4,7,9}},
      {"minorPentatonic",{0,3,5,7,10}},{"wholeTone",{0,2,4,6,8,10}},
      {"octatonic",{0,1,3,4,6,7,9,10}},{"chromatic",{0,1,2,3,4,5,6,7,8,9,10,11}}
    };
    auto fields=split(source.substr(6,source.size()-7));
    if(fields.size()==1)fields.push_back("60");
    if(fields.size()!=2||fields[0].size()<2)throw std::runtime_error("Expected mode and root");
    auto mode=fields[0].substr(1);
    if(mode=="ionian")mode="major";
    if(mode=="naturalMinor"||mode=="aeolian")mode="minor";
    steps=modes.at(mode);
    auto root=fields[1].substr(fields[1].find(':')+1);
    std::smatch m;
    static const std::regex pitchName("([A-G])([sb#]?)(-?[0-9])");
    if(std::regex_match(root,m,pitchName)){
      tonic=12*(std::stoi(m[3])+1)+int(std::string("C D EF G A B").find(m[1].str()));
      if(m[2].length())tonic+=m[2]=="b"?-1:1;
    }else tonic=integer(Expression(root,{}).evaluate(),0,127);
    integer(tonic,0,127);
  }
  int pitch(int degree)const{
    int n=int(steps.size()),i=(degree%n+n)%n;
    return tonic+12*((degree-i)/n)+steps[i];
  }
  // Raw bindings consume the voiced scale indices. Functional chords and
  // voicings with a pedal are written as chromatic offsets from the root.
  int voicedDegree(int midi,bool chromatic)const{
    int offset=midi-tonic;
    if(chromatic)return offset;
    int semitone=(offset%12+12)%12;
    auto pos=std::find(steps.begin(),steps.end(),semitone);
    if(pos==steps.end())throw std::runtime_error("Voiced pitch outside scale");
    return ((offset-semitone)/12)*int(steps.size())+int(pos-steps.begin());
  }
  std::vector<int> roman(std::string label)const{
    static const std::regex syntax("([bs#]?)(VII|VI|IV|V|III|II|I|vii|vi|iv|v|iii|ii|i)(maj|Minor|min|dim|aug|sus2|sus4)?(7|9|11|13)?(b5|s5|b9|s9|s11|b13)?(?:of([IViv]+))?");
    std::smatch m;
    if(steps.size()!=7||!std::regex_match(label,m,syntax))throw std::runtime_error("Invalid Roman chord");
    auto index=[](std::string name){
      for(auto &c:name)c=toupper(c);
      static const std::map<std::string,int> ids={{"I",0},{"II",1},{"III",2},{"IV",3},{"V",4},{"VI",5},{"VII",6}};
      return ids.at(name);
    };
    int i=index(m[2]),root=steps[i];
    static const int major[]={0,2,4,5,7,9,11};
    if(m[6].length())root=(steps[index(m[6])]+major[i])%12;
    if(m[1].length())root+=m[1]=="b"?-1:1;
    auto q=m[3].str();
    if(q.empty()&&islower(m[2].str()[0]))q="min";
    int third=q=="sus2"?2:q=="sus4"?5:q=="dim"||q=="min"||q=="Minor"?3:4;
    std::vector<int> result={0,third,q=="aug"?8:q=="dim"?6:7,q=="maj"?11:q=="dim"?9:10,14,17,21};
    result.resize(m[4].length()?(std::stoi(m[4])+1)/2:3);
    if(m[5].length())result.at((std::stoi(m[5].str().substr(1))-1)/2)+=m[5].str()[0]=='s'?1:-1;
    for(auto &d:result)d+=root+tonic;
    return result;
  }
  double attraction(double midi,const std::string &label,double amount)const{
    if(label.empty()||label[0]!='\\'||!(amount>=0&&amount<=1)||!std::isfinite(midi))
      throw std::runtime_error("Expected chord and attraction amount from 0 to 1");
    double best=24;
    for(int tone:roman(label.substr(1))){
      double lower=tone+12*floor((midi-tone)/12)-midi;
      for(double d:{lower,lower+12})
        if(fabs(d)<fabs(best)||(fabs(d)==fabs(best)&&d<best))best=d;
    }
    return best*amount;
  }
  struct Chord {
    std::string label;
    int degree=0,count=0,inv=0,spread=0,pedal=-1;
    bool fixed=false,common=false,lead=false,hasDegree=false;
    std::set<int> drops;
  };
  std::vector<int> chord(const Chord &spec,double shift)const{
    if(steps.empty()||!spec.hasDegree)throw std::runtime_error("Expected scale and chord degree");
    auto [label,degree,count,inv,spread,pedal,fixed,common,lead,hasDegree,drops]=spec;
    std::vector<int> tones;
    if(!label.empty()){
      tones=roman(label);
      if(count&&count!=tones.size())throw std::runtime_error("Chord size mismatch");
    }else{
      for(int i=0;i<(count?count:3);i++)tones.push_back(pitch(degree+2*i));
    }
    if(!drops.empty()&&*drops.rbegin()>int(tones.size()))throw std::runtime_error("Drop exceeds chord size");
    count=int(tones.size());
    auto rotate=[&](int dir){
      (dir>0?tones.front():tones.back())+=12*dir;
      std::sort(tones.begin(),tones.end());
    };
    for(int i=0;i<abs(inv);i++)rotate(inv<0?-1:1);
    bool follow=(common||lead)&&!last.empty();
    std::tuple<int,double,double,int,int> rank;
    std::vector<int> best;
    for(int turn=0;turn<(follow&&!fixed?count:1);turn++){
      auto shaped=tones;
      for(int i=0;i<count;i++)shaped[i]+=12*(spread*i/std::max(1,count-1));
      for(int d:drops)shaped.at(count-d)-=12;
      std::sort(shaped.begin(),shaped.end());
      std::vector<int> offsets={0};
      if(follow){
        std::vector<double> diff;
        for(size_t i=0;i<std::min(last.size(),shaped.size());++i)diff.push_back(last[i]-shaped[i]-shift);
        std::sort(diff.begin(),diff.end());
        int a=floor(diff[(diff.size()-1)/2]/12.),b=floor(diff[diff.size()/2]/12.);
        offsets={a,a+1,b,b+1,0};
      }
      for(int k:offsets){
        auto candidate=shaped;double total=0,worst=0;
        std::set<int> shared;
        for(size_t i=0;i<candidate.size();i++){
          int note=candidate[i]+=12*k;
          if(common&&std::any_of(last.begin(),last.end(),[&](double old){
            return std::abs(old-(note+shift))<1e-10;
          }))shared.insert(note);
          if(i<last.size()){double delta=std::abs(note+shift-last[i]);total+=delta;worst=std::max(worst,delta);}
        }
        auto score=std::make_tuple(-int(shared.size()),total,worst,abs(k),turn);
        if(best.empty()||score<rank){rank=score;best=candidate;}
      }
      rotate(1);
    }
    if(pedal>=0)best.insert(best.begin(),pedal);
    return best;
  }
};
}
