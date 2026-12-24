#include "Score.hpp"
#include <cassert>
#include <iostream>
int main(){
  score::Sequence s;s.mode="midi";s.w=1;s.step=.25;
  for(auto hold:{0,128}){
    s.cells[{0,0}]="note(48,hold:"+std::to_string(hold)+")";
    assert(s.run(0,0,.25).at(0).hold==hold);
    s.w=2;s.cells[{0,0}]="set(hold:"+std::to_string(hold)+")";s.cells[{1,0}]="note(48)";
    assert(s.run(0,0,.25).at(0).hold==hold);
    s.w=1;s.cells.clear();
  }
  s.limits={{"hit",{0,1}},{"accent",{0,1}},{"slide",{0,1}}};
  s.cells[{0,0}]="note(48,hits:3,hit:[0,1,0],slide:0.15,params:(accent:[1,0,1]))";
  auto v=s.run(0,0,.25);
  assert(v.size()==3);
  for(int i=0;i<3;i++){
    assert(v[i].beat==i/12.&&v[i].controls.at("hit")==i%2);
    assert(v[i].controls.at("accent")==1-i%2&&v[i].controls.at("slide")==.15);
  }
  for(auto expr:{"note(49,hits:3,amp:[0.2,0.1])","note(49,hits:2,hit:[0,2])","note(49,hits:2,params:(accent:[1]))"}){
    s.cells[{0,0}]=expr;bool bad=false;
    try{s.run(0,0,.25);}catch(const std::exception&){bad=true;}
    assert(bad);
  }
  {
    auto legacy=s;
    legacy.instrument="base";legacy.pitchModes["alt"]="midi";
    legacy.ranges["alt"]["hits"]={0,8};
    legacy.cells[{0,0}]=R"(note(49,hits:0.5,instrument:\alt))";
    auto single=legacy.run(0,0,.25);
    assert(single.size()==1&&single.front().controls.at("hits")==.5);
    legacy.cells[{0,0}]=R"(note(49,hits:3,instrument:\alt))";
    single=legacy.run(0,0,.25);
    assert(single.size()==1&&single.front().controls.at("hits")==3);
    legacy.cells[{0,0}]="note(49,hits:3)";
    assert(legacy.run(0,0,.25).size()==3);
  }
  s.instrument="base";s.w=5;
  s.pitchModes["alt"]="frequency";s.ranges["alt"]["pan"]={-1,1};
  s.cells={{{0,0},R"(use(\alt))"},{{1,0},"set(pan:0.25)"},{{2,0},"note(440)"},{{3,0},R"(use(\base))"},{{4,0},"note(69)"}};
  score::Sequence::Cursor c;
  auto a=s.run(0,0,.25,0,&c),b=s.run(0,0,.5,0,&c);
  assert(a.at(0).instrument=="alt"&&a[0].controls.at("pan")==.25&&a[0].hz==440);
  assert(b.at(0).instrument=="base"&&b[0].controls.empty()&&b[0].hz==440);
  s.w=8;s.hold=.125;s.limits["cutoff"]={0,20000};
  s.ranges["alt"]["cutoff"]={0,5000};
  s.cells={{{0,0},R"(use(\alt))"},{{1,0},"set(hold:1/2,params:(cutoff:400,pan:1/4))"},
    {{2,0},R"(ramp(\cutoff,to:2000,beats:1))"},{{3,0},"note(440,step:1/4)"},
    {{4,0},R"(ramp(\cutoff,beats:1/2,to:500))"},{{5,0},R"(note(69,instrument:\base,step:1/4))"},
    {{6,0},"note(220,step:1/4)"},{{7,0},"note(110)"}};
  score::Sequence::Cursor resume;
  auto first=s.run(0,0,.25,0,&resume);
  auto next=s.run(0,0,1,0,&resume);
  assert(first.size()==2&&first[0].instrument=="alt"&&first[0].degree==400);
  assert(first[1].hold==.5&&first[1].controls.at("pan")==.25);
  assert(next.size()==4&&next[0].degree==800&&next[0].amp==500);
  assert(next[1].hold==.125&&!next[1].controls.count("cutoff"));
  assert(next[2].controls.at("cutoff")==650&&next[3].controls.at("cutoff")==500);
  s.bindingDefaults["base"]["cutoff"]=400;
  s.cells={{{0,0},R"(ramp(\cutoff,to:2000,beats:1))"},{{1,0},"note(36,hits:3,step:1,cutoff:500)"}};
  auto roll=s.run(0,0,1);
  for(int i=0;i<3;i++)assert(fabs(roll.at(i+1).controls.at("cutoff")-(400+1600.*i/3))<1e-8);
  for(bool during:{false,true}){
    s.w=5;
    std::string sweep=R"(ramp(\cutoff,to:1800,beats:1/4))";
    std::string held="note(48,hold:2,step:1/4,cutoff:600)";
    s.cells={{{0,0},during?sweep:held},{{1,0},during?held:sweep},{{2,0},"rest(1/2)"},
      {{3,0},R"(ramp(\cutoff,to:300,beats:1/4))"},{{4,0},"note(48,step:1/4)"}};
    score::Sequence::Cursor cursor;
    s.run(0,0,.5,0,&cursor);
    auto tail=s.run(0,0,1,0,&cursor);
    assert(tail.at(0).x==-6&&tail[0].degree==1800);
    assert(s.run(0,0,1).at(2).degree==1800);
  }
  s.w=7;s.controlEvents=true;
  s.cells={{{0,0},R"(ramp(\cutoff,from:400,to:1600,beats:1))"},{{1,0},"rest(1/2)"},
    {{2,0},"set(cutoff:300)"},{{3,0},"note(48,step:1/2)"},{{4,0},"note(48,step:1/4)"},
    {{5,0},"set(cutoff:700)"},{{6,0},"note(48,step:1/4)"}};
  score::Sequence::Cursor edit;
  auto start=s.run(0,0,.75,0,&edit),finish=s.run(0,0,1.5,0,&edit);
  assert(start.size()==2&&start[1].controls.at("cutoff")==1000);
  assert(finish.size()==2&&finish[0].controls.at("cutoff")==1600&&finish[1].controls.at("cutoff")==700);
  s.limits["amp"]={0,1};
  s.cells={{{0,0},R"(mod(\l,sine(1)))"},{{1,0},R"(modulate(\amp,\l,0,1))"},
    {{2,0},"note(60,hits:3,step:3/32)"},{{3,0},R"(unmod(\amp))"},
    {{4,0},"note(62,step:1/32)"},{{5,0},"note(64,step:1/8)"},{{6,0},"stop()"}};
  auto checkWave=[](const auto &events){
    std::vector<double> values;
    for(auto &e:events)if(e.x>=0)values.push_back(e.controls.at("amp"));
    return values;
  };
  auto wave=checkWave(s.run(0,0,.25));
  assert(wave.size()==5&&wave[0]==0&&fabs(wave[1]-.01903)<1e-8&&wave[2]==.03806);
  assert(fabs(wave[3]-(.03806+.146447)/2)<1e-8&&wave[4]==.146447);
  score::Sequence::Cursor mod;
  auto early=checkWave(s.run(0,0,3./32,0,&mod)),late=checkWave(s.run(0,0,.25,0,&mod));
  early.insert(early.end(),late.begin(),late.end());
  assert(early==wave);
  // A voice switch only cancels renewal if still away at the boundary.
  for(bool away:{true,false}){
    s.w=8;
    s.cells={{{0,0},R"(mod(\l,triangle(1)))"},{{1,0},R"(modulate(\amp,\l,0,1))"},
      {{2,0},R"(use(\alt))"},{{3,0},away?"wait(1/8)":"wait(1/32)"},
      {{4,0},R"(use(\base))"},{{5,0},"wait(1/8)"},{{6,0},"emit(48)"},{{7,0},"stop()"}};
    auto verify=[&](const auto &events){
      assert(checkWave(events)==std::vector<double>{away?.125:.3125});
      assert(std::count_if(events.begin(),events.end(),[](auto &e){return e.x==-6;})==(away?1:3));
    };
    verify(s.run(0,0,4));
    score::Sequence::Cursor split;
    auto a=s.run(0,0,.0625,0,&split),b=s.run(0,0,4,0,&split);
    a.insert(a.end(),b.begin(),b.end());verify(a);
  }
  s.cells[{0,0}]=R"(ramp(\cutoff,to:800,beats:1))";
  s.nonContinuous.emplace("base","cutoff");
  bool rejected=false;
  try{s.run(0,0,1);}catch(const std::runtime_error&){rejected=true;}
  assert(rejected);
  puts("Stroke tests passed");
}
