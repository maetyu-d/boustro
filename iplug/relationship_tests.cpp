#include "Score.hpp"
#include <cassert>
#include <iostream>
using namespace score;
int main(){
  Sequence s;s.mode="midi";s.w=4;s.lane=1;s.tick=.25;
  auto &notes=s.donors["\\lead"];
  for(int i=0;i<20;i++){
    Event e{};e.beat=i;e.degree=60+i;e.hold=.375;e.instrument="lead";e.hz=440*exp2((e.degree-69)/12.);
    e.controls["amp"]=.25;notes.push_back(e);
  }
  notes[4].reply=true;notes[5].audible=false;
  s.cells={{{0,0},R"(when(\lead,\onset,{note(triggerDegree+2,hold:triggerHold,amp:triggerAmp)}))"},
           {{1,0},"wait(17)"},{{2,0},R"(follow(\off))"},{{3,0},"wait(8)"}};
  Sequence::Cursor c;
  auto a=s.run(0,0,8,0,&c),b=s.run(0,0,16,0,&c),d=s.run(0,0,24,0,&c);
  assert(a.size()==6&&b.size()==8&&d.size()==1&&d[0].beat==16&&b[0].degree==70);
  assert(b[0].amp==.25&&b[0].hold==.375&&b[0].reply);
  s.cells[{0,0}]=R"(follow(\lead,transpose:12))";
  auto rhythm=s.run(0,0,8);
  assert(rhythm.size()==6&&rhythm[0].transpose==12&&rhythm[0].hz==2*notes[0].hz);
  s.cells[{0,0}]=R"(follow(\lead,rhythm:false,transpose:7))";
  s.cells[{1,0}]="note(33)";
  assert(s.run(0,0,1).at(0).degree==60);
  s.cells={{{0,0},"wait(17)"},{{1,0},"a=capture(lead,start:0,end:4)"},{{2,0},"play(a)"},{{3,0},"stop()"}};
  auto phrase=s.run(0,0,23);
  assert(phrase.size()==4&&phrase[0].beat==17&&phrase[0].instrument=="lead");
  s.retention=8;
  bool threw=false;try{s.run(0,0,23);}catch(const std::runtime_error &){threw=true;}
  assert(threw);
  s.cells={{{0,0},R"(note(last(\lead,\degree)+density(\lead,beats:2)*2))"}};
  assert(s.run(0,0,1).at(0).degree==61);
  s.cells[{0,0}]=R"(note(60+silent(\lead)))";
  assert(s.run(0,0,1).at(0).degree==60);
  s.cells={{{0,0},R"(follow(\lead))"},{{1,0},"wait(4)"}};
  std::vector<Sequence::Response> queue;
  s.deferred=&queue;
  auto history=s.donors;
  notes.clear();
  assert(s.run(0,0,4).empty());
  std::vector<Event> answers;
  for(auto &f:queue)f(history,answers);
  assert(answers.size()==4&&answers[3].degree==63);
  puts("Relationship tests passed");
}
