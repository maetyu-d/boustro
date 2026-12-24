#include "Score.hpp"
#include <cassert>
#include <iostream>
using namespace score;
static void gridTests(){
  Patches locals;
  std::map<std::string,Area> areas;
  std::map<std::pair<int,int>,std::string> cells;
  GridHistory history;
  Random rng(27);
  int budget=100000;
  const std::function<double(const std::string&)> eval=Sequence::number;
  GridMaterial g{areas,locals,cells,history,eval,rng,{0,0,40,4},{0,0,40,4},0,budget};
  for(int i=0;i<40;++i)cells[{i,0}]=std::to_string(i);
  auto shuffled=g.material(R"(region(0,0,40,1).randomise(target:\cells,amount:10))");
  assert(shuffled[0][30]=="18"&&shuffled[0][18]=="12"&&shuffled[0][12]=="30"&&rng.index(100)==69);
  cells[{0,1}]=">";cells[{0,2}]="<";cells[{0,3}]="note(v2>3)";
  auto turned=g.material(R"(region(0,1,1,3).randomise(target:\direction,method:\replace,values:["^"]))");
  assert(turned[0][0]=="^"&&turned[1][0]=="^"&&turned[2][0]=="note(v2>3)");
  auto changed=g.material(R"(region(0,3,1,1).randomise(target:\numeric,method:\replace,values:[11]))");
  assert(changed[0][0]=="note(v2>11)");
  auto woven=g.material("region(0,0,1,4).sliceY(height:3).interleaveY()");
  assert(woven.size()==4&&woven[1][0]=="note(v2>3)"&&woven[3][0]=="<");
  for(auto bad:{"region(0,0,1,1).randomise(target:\\rows,amount:110)",
                "region(0,0,1,1).randomise(target:\\numeric,method:\\replace,min:1,max:5,step:0)",
                "region(0,0,1,1).sliceY(height:0).interleaveY()"}){
    bool failed=false;
    try{g.material(bad);}catch(const std::runtime_error&){failed=true;}
    assert(failed);
  }
}
int main(){
  gridTests();
  assert(GridMaterial::editedNote("mask([1,0],{transpose(-3,{note(1, step:1/2)})},rotate:1)","degree",7)
         =="mask([1,0],{transpose(-3,{note(7,step:1/2)})},rotate:1)");
  assert(GridMaterial::editedNote("playWhenSilent(1,{emit(0,params:(a:2,b:4))})","b",7)
         =="playWhenSilent(1,{emit(0,params:(a:2,b:7))})");
  assert(GridMaterial::editedNote("note(degree:[1,2,3])","degree",5)=="note(degree:[5,5,5])");
  bool nestedRefused=false;
  try{GridMaterial::editedNote("cell(1,1).replace({note(1)})","degree",2);}
  catch(const std::runtime_error&){nestedRefused=true;}
  assert(nestedRefused);
  Sequence s;s.mode="midi";s.w=4;s.instrument="keys";s.limits["amp"]={0,1};
  for(auto key:{"beat","t","flowStep","flowProgress","sectionBeat","sectionLength","sectionProgress","world","here","true","false"}){
    Sequence invalid=s;
    invalid.cells={{{0,0},std::string("evolve(")+key+":[0,1],over:1)"},{{1,0},"stop()"}};
    bool rejected=false;
    try{invalid.run(0,0,2);}
    catch(const std::runtime_error &e){rejected=std::string(e.what()).find("Read-only evolution variable")!=std::string::npos;}
    assert(rejected);
  }
  s.cells={{{0,0},R"(scale(\major))"},{{1,0},R"(m=attract(62,\I))"},{{2,0},R"(note(m-60))"},{{3,0},"stop()"}};
  assert(s.run(0,0,4).at(0).degree==60);
  s.cells={{{0,0},R"(mod(\a,smoothRandom(2,seed:42)))"},{{1,0},R"(modulate(\amp,\a,0,1))"},{{2,0},"note(60,step:1)"},{{3,0},R"(unmod(\amp))"}};
  auto result=s.run(0,0,2);
  int notes=0;
  for(auto &e:result)if(e.x>=0){
    assert(e.controls.at("amp")==.639427);++notes;
  }
  assert(notes==2);
  s.cells={{{0,0},R"(p=pattern([1,2,3,4]).shuffle().every(2,\shuffle))"},{{1,0},"note(p.next())"},{{2,0},"turn(\\left)"}};
  s.w=8;for(int i=1;i<8;i++)s.cells[{i,0}]="note(p.next())";
  auto shuffled=s.run(0,0,7);
  int expected[]={4,2,1,3,3,2,1};
  for(int i=0;i<7;i++)assert(shuffled.at(i).degree==expected[i]);
  s.w=4;s.cells={{{0,0},"wait(4)"},{{1,0},"a=capture(lead,start:0,end:4)"},{{2,0},R"(scale(\major))"},{{3,0},R"(play(a.sliceX(1,3).mirror(axis:\x).reharmonise(\I,amount:1/2).repeat(x:2)))"}};
  s.tick=1;
  for(int i=0;i<4;i++){Event e{};e.beat=i;e.degree=60+i;e.instrument="keys";e.hz=440*exp2((e.degree-69)/12.);s.donors["\\lead"].push_back(e);}
  auto events=s.run(0,0,8);
  assert(events.size()==4);
  for(int i=0;i<4;i++){
    assert(events[i].beat==4+i&&events[i].degree==62-i%2);
    assert(events[i].transpose==(i%2?-.5:-1));
  }
  Sequence patch;patch.mode="midi";patch.w=8;patch.worldH=2;patch.worldW=8;
  patch.areas["riff"]={0,1,4,1};
  patch.cells={{{0,0},"a=riff.sliceX(0,2)"},{{1,0},R"(b=world.region(2,1,2,1).mirror(axis:\x))"},
               {{2,0},"c=[a,b].interleaveX(strip:1)"},{{3,0},"place(c,into:region(4,0,4,1))"}};
  for(int i=0;i<4;i++)patch.cells[{i,1}]="note("+std::to_string(60+i)+")";
  auto riff=patch.run(0,0,4);
  assert(riff.size()==4&&riff[0].degree==60&&riff[1].degree==63&&riff[2].degree==61&&riff[3].degree==62);
  patch.cells[{3,0}]="place(c,into:region(4,0,3,1))";
  auto before=patch.world->writes;
  bool refused=false;
  try{patch.run(0,0,4);}catch(const std::runtime_error&){refused=true;}
  assert(refused&&patch.world->writes==before);
  Sequence t;t.w=6;t.mode="midi";
  t.cells={{{0,0},"target=world.cell(4,0)"},{{1,0},"target.replace({note(60)})"},
           {{2,0},"target.transpose(7)"},{{3,0},"here.offset(1,0).transpose(-12)"},{{5,0},"stop()"}};
  auto changed=t.run(0,0,2);
  assert(changed.size()==1&&changed[0].degree==60&&changed[0].transpose==-5);
  for(auto mode:{"table","midi","nTet","frequency","ratio","scaleDegree","raw","variant"}){
    Sequence v;v.mode=mode;v.root=220;v.ratios={1,1.5};v.divisions=19;v.w=2;
    v.cells={{{0,0},"transpose(-7/2,{mask([true,false],{note(1)})})"},{{1,0},"stop()"}};
    auto event=v.run(0,0,1).at(0);
    double expected=std::map<std::string,double>{{"table",330},{"scaleDegree",330},{"midi",440*exp2(-68./12)},
      {"nTet",220*exp2(1./19)},{"ratio",220},{"raw",1},{"frequency",1},{"variant",1}}.at(mode);
    double semis=(v.mode=="raw"||v.mode=="variant")?0:-3.5;
    assert(event.transpose==semis&&fabs(event.hz-expected*exp2(semis/12))<1e-8);
  }
  std::cout<<"Advanced language tests passed\n";
}
