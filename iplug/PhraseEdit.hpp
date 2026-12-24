#pragma once
#include "Score.hpp"
namespace score {
struct Clip {
  double column=.25;
  int width=0;
  std::vector<Event> notes;
  double beats()const{return width*column;}
  static Clip capture(const std::vector<Event>& history,int lane,double start,double end,double step){
    if(!(start>=0&&end>start&&step>0&&end-start<=2048))
      throw std::runtime_error("Choose a positive range of up to 2048 beats");
    double n=(end-start)/step;
    if(!(n>=1&&n<=65536&&fabs(round(n)-n)<1e-7))
      throw std::runtime_error("Choose a column span dividing the capture exactly");
    Clip out{step,int(round(n)),{}};
    for(auto &e:history)if(e.lane==lane&&e.x>=0&&e.beat>=start-1e-9&&e.beat<end-1e-9){
      out.notes.push_back(e);out.notes.back().beat-=start;
      out.notes.back().lane=0;
      if(out.notes.size()>16384)throw std::runtime_error("Capture a shorter phrase");
    }
    if(out.notes.empty())throw std::runtime_error("No completed notes on that playhead in the selected range");
    return out;
  }
  Clip edit(int first,int end,bool reverse,int copies)const{
    if(first<0||end<=first||end>width||copies<1||copies>128||column*(end-first)*copies>2048)
      throw std::runtime_error("Invalid column range or number of copies");
    Clip out{column,(end-first)*copies,{}};
    for(auto &e:notes){
      int i=int(floor(e.beat/column+1e-9));
      if(i<first||i>=end)continue;
      for(int k=0;k<copies;k++){
        Event copy=e;
        int to=(reverse?end-1-i:i-first)+k*(end-first);
        copy.beat=std::max(0.,e.beat+(to-i)*column);
        out.notes.push_back(std::move(copy));
        if(out.notes.size()>16384)throw std::runtime_error("Too many notes in edited phrase");
      }
    }
    if(out.notes.empty())throw std::runtime_error("The selected columns contain no notes");
    std::stable_sort(out.notes.begin(),out.notes.end(),[](auto &a,auto &b){return a.beat<b.beat;});
    return out;
  }
};
}
