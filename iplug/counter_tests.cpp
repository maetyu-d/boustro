#include "Score.hpp"
#include <cassert>
#include <iostream>
int main(){
  score::Sequence s;s.mode="midi";s.w=3;s.tick=.25;
  s.cells={{{0,0},R"(resetCounter(\beat, every:1))"},{{1,0},R"(resetCounter(\t,every:1))"},{{2,0},"note(2*beat+t,step:1/2)"}};
  auto notes=s.run(0,0,2.5);
  assert(notes.size()==5);
  for(int i=0;i<5;i++)assert(notes[i].degree==(i%2)*3);
  s.w=5;
  s.cells={{{0,0},"n=12"},{{1,0},R"(rampCounter(\n,to:rand(7),beats:3/2))"},{{2,0},"note(n,step:3/4)"},{{3,0},"note(n,step:3/4)"},{{4,0},"note(n)"}};
  auto v=s.run(0,0,2);
  assert(v[0].degree==12&&v[2].degree<7&&v[1].degree==(12+v[2].degree)/2);
  s.cells[{1,0}]=R"(resetCounter(\n,every:1/3))";
  s.cells[{2,0}]="rest(1)";
  s.cells[{3,0}]=R"(cancelReset(\n))";
  assert(s.run(0,0,2).at(0).degree==0);
  s.cells[{1,0}]=R"(resetCounter(\n,every:1/3,chance:1/2))";
  auto all=s.run(0,0,80);score::Sequence::Cursor cursor;size_t i=0;
  for(int window=1;window<=10;window++)for(auto &n:s.run(0,0,window*8,0,&cursor))
    assert(n.degree==all.at(i++).degree);
  assert(i==all.size());
  score::Sequence route;
  route.mode="midi";route.w=route.worldW=5;route.h=route.worldH=2;
  route.cells={{{0,0},"wait(1)"},{{1,0},"note(50)"},{{2,0},"stop()"},
    {{0,1},R"(rampCounter(\flowStep,to:6,beats:3))"},
    {{1,1},"mask([1,0],{note(60,step:1)})"},
    {{2,1},"mask([1,0],{note(61,step:1)})"},
    {{3,1},"mask([1,0],{note(62,step:1)})"}};
  route.entries[1]=R"(flow(world.cell(0,1),\right,3))";
  route.sectionLengths[1]=4;
  score::Sequence::Cursor windows;
  auto full=route.run(0,0,5);
  assert(full.size()==4&&full.back().degree==50);
  size_t n=0;
  for(double end:{1.,1.5,2.,3.,4.,5.})
    for(auto &e:route.run(0,0,end,0,&windows)){
      assert(e.degree==full.at(n).degree&&e.beat==n+1);
      ++n;
    }
  assert(n==4);
  puts("Counter tests passed");
}
