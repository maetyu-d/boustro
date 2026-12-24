#include "Score.hpp"
#include <cassert>
#include <iostream>
using score::Sequence;
static void closeTo(double actual,double expected){
  if(std::abs(actual-expected)>1e-9){
    std::cerr<<actual<<" expected "<<expected<<"\n";std::abort();
  }
}
int main(){
  Sequence s;s.mode="midi";s.w=s.worldW=2;s.h=s.worldH=1;
  s.cells[{0,0}]="note(60,step:1,hold:1/2,hits:2)";
  s.cells[{1,0}]="note(62,step:1,hold:1/2)";
  s.clocks.emplace_back(0,0,1,1,120,180,2,180,0);
  auto a=s.run(0,0,3);
  closeTo(a.at(1).beat,1./6);closeTo(a[0].duration,1./6);
  closeTo(a.at(2).beat,1./3);closeTo(a[2].hold,.5);closeTo(a.at(3).beat,4./3);
  s.dx=-1;closeTo(s.run(1,0,2).at(2).beat,1+1./6);
  s.dx=1;s.cells[{0,0}]="rest(1)";closeTo(s.run(0,0,2).at(0).beat,1./3);
  s.cells[{1,0}]=s.cells[{0,0}]="note(60,step:1,hold:1)";s.clocks.clear();
  for(int bpm:{60,180}){
    s.clocks.clear();s.clocks.emplace_back(0,0,2,1,120,120,1,bpm,12);
    auto whole=s.run(0,0,24);
    Sequence::Cursor cursor;size_t j=0;
    for(double end:{8.,16.,24.})for(auto &e:s.run(0,0,end,0,&cursor)){
      closeTo(e.beat,whole.at(j).beat);closeTo(e.hold,whole[j].hold);++j;
    }
    assert(j==whole.size());
    for(size_t i=0;i<whole.size();++i){
      double t=whole[i].beat,u=std::min(12.,t);
      closeTo(u+(bpm/120.-1)*u*u/24+(t-u)*bpm/120.,i);
      closeTo(whole[i].duration,whole[i].hold);
    }
    s.origin=12;closeTo(s.run(0,0,4)[1].beat,120./bpm);s.origin=0;
  }
  for(double d:{0.,.5,65.}){
    try{Sequence::RegionClock c(0,0,1,1,120,120,d,120,0);assert(false);}
    catch(const std::runtime_error&){}
  }
  std::cout<<"Region tempo, subdivision, rests, reverse, ratchets, ramps and rolling continuity passed\n";
}
