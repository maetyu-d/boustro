#include "Score.hpp"
#include "Osc.hpp"
#include <cassert>
#include <pthread.h>
#include <iostream>

using score::Sequence;

static Sequence melody() {
  Sequence s;
  s.mode="midi";
  s.w=s.worldW=4;
  s.h=s.worldH=2;
  s.limits={{"amp",{0,1}},{"cutoff",{0,20000}}};
  for(int x=0;x<4;++x)
    s.cells[{x,1}]="note("+std::to_string(60+x)+",amp:0.5)";
  return s;
}

static void nestedRamp() {
  auto s=melody();
  s.entries[0]=R"(ramp(\cutoff,from:400,to:1200,beats:4))";
  s.sectionLengths[0]=4;
  s.cells[{0,0}]=R"(flow(from:world.cell(0,1),direction:\right,beats:4))";
  int count=0;
  for(auto &e:s.run(0,0,4))if(e.x>=0) {
    assert(e.degree==60+count);
    assert(e.controls.at("cutoff")==400+200*count);
    ++count;
  }
  assert(count==4);
}

static void curvedAutomation(){
  auto s=melody();
  s.origin=17;
  s.cells[{0,0}]="wait(1)";
  s.cells[{1,0}]=R"(flow(world.cell(0,1),\right,2,curve:[3,1]))";
  s.cells[{2,0}]="note(48,step:1/2)";
  s.cells[{3,0}]="stop()";
  s.cells[{0,1}]="wait(1)";
  s.cells[{1,1}]=R"(ramp(\cutoff,from:400,to:1600,beats:3/2))";
  s.cells[{2,1}]="note(60,step:1,hits:2)";
  auto verify=[](const auto &events){
    assert(events.size()==4);
    const auto &line=events[0];
    assert(line.x==-6&&line.effect=="cutoff"&&line.beat==2.5);
    assert(line.duration==1.5&&line.degree==400&&line.amp==1600);
    for(int i=0;i<3;++i){
      assert(events[i+1].beat==2.5+.25*i);
      assert(events[i+1].controls.at("cutoff")==400+200*i);
    }
  };
  verify(s.run(0,0,5));
  score::Sequence::Cursor c;
  auto events=s.run(0,0,2,0,&c);
  auto tail=s.run(0,0,5,0,&c);
  events.insert(events.end(),tail.begin(),tail.end());
  verify(events);
}

static void listenerBoundary() {
  auto s=melody();
  s.donors[R"(\lead)"]=s.run(0,1,4);
  s.entries[0]=R"(when(\lead,\onset,{note(triggerDegree+7)}))";
  for(auto &e:s.donors.begin()->second)e.controls["amp"]=e.amp;
  s.entries[2]=R"(follow(\off))";
  s.sectionLengths={{0,2},{2,2}};
  s.cells[{0,0}]="wait(4)";
  auto events=s.run(0,0,4);
  assert(events.size()==2);
  assert(events[0].degree==67&&events[1].degree==68);
  Sequence::Cursor cursor;
  auto first=s.run(0,0,1,0,&cursor);
  auto second=s.run(0,0,2,0,&cursor);
  auto after=s.run(0,0,4,0,&cursor);
  assert(first.size()==1&&first[0].degree==67);
  assert(second.size()==1&&second[0].degree==68);
  assert(after.empty());
}

static void collisions(){
  auto s=melody();
  for(auto mode:{"pass","swap","merge","locals"}){
    s.cells[{0,0}]=std::string(R"(splitFlow([\right,\left],beats:4,from:world.cell(0,1),collision:\)")+mode+")";
    auto es=s.run(0,0,4);
    assert(es.size()==(std::string(mode)=="merge"?6:8));
    assert(es[0].x==0&&es[1].x==0&&es[2].x==1&&es[3].x==3);
    assert(es[4].x==2&&es[4].dx==(std::string(mode)=="swap"?-1:1));
  }
  s.cells[{0,1}]=R"(splitFlow([right,left],beats:2,cells:2,collision:\merge))";
  auto events=s.run(0,1,2);
  assert(events.size()==3&&events[0].x==1&&events[1].x==3&&events[2].x==2);
  assert(events[1].entryX==3);
  s.cells[{0,1}]="flow(right,cells:1,beats:1,reverse:true)";
  assert(s.run(0,1,1).at(0).x==3);
  s.cells[{0,1}]="flow(path:[right,down],cells:2,beats:2)";
  s.cells[{2,1}]="note(63)";
  assert(s.run(0,1,2).at(1).x==2);
  s.w=s.worldW=6;
  s.cells[{0,1}]=R"(splitFlow([right,left],beats:2,collision:\locals))";
  s.cells[{1,1}]="pitch=61";s.cells[{5,1}]="pitch=67";
  s.cells[{4,1}]="note(60)";s.cells[{3,1}]="note(pitch)";
  events=s.run(0,1,2);
  assert(events.size()==4&&events[2].degree==67&&events[3].degree==61);
}

static void redirectedQueue(){
  for(bool tape:{false,true}){
    auto s=melody();
    s.cells[{0,0}]=tape?R"(recordAudio(\loop,1))":"wait(1)";
    s.cells[{1,0}]=tape?"wait(1)":"set(amp:0.5)";
    s.cells[{2,0}]=tape?R"(replayAudio(\loop,hits:8,beats:4))":"note(50,hits:8,step:4,hold:2)";
    s.cells[{3,0}]="note(51,step:4)";
    s.cells[{0,1}]="note(60,hits:8,step:4)";
    s.cells[{1,1}]="note(61,step:4)";
    s.entries[1.5]="set(amp:0.3)";
    s.entries[2]=R"(flow(world.cell(0,1), \right, 4))";
    s.entries[3]=R"(flow(cell(1,1),\left,sectionLength/2))";
    s.sectionLengths={{1.5,.5},{2,1},{3,2}};
    auto verify=[&](const auto &events){
      size_t i=tape?1:0;
      assert(events.size()==i+6);
      for(int j=0;j<6;++j)assert(events[i+j].beat==(j==5?4:1+j*.5));
      if(tape)assert(events[i].x==-5&&events[i+1].x==-5);
      else assert(events[i+1].hold==2);
      assert(events[i+4].degree==61&&events[i+5].degree==51);
    };
    verify(s.run(0,0,5));
    score::Sequence::Cursor cursor;
    std::vector<score::Event> all;
    for(double end:{1.25,2.,2.5,3.,5.}){
      auto batch=s.run(0,0,end,0,&cursor);
      all.insert(all.end(),batch.begin(),batch.end());
    }
    verify(all);
  }
}

static void noteVoiceOverride(){
  auto s=melody();
  s.instrument="glass";s.pitchModes["alt"]="midi";s.ranges["alt"]={{"drive",{0,10}}};
  s.tunings["alt"].hold=.125;
  s.cells[{0,0}]=R"(p=pattern([2,\alt,4]))";
  s.cells[{1,0}]="note(60,drive:p.next(),instrument:p.next(),hits:2)";
  s.cells[{2,0}]="note(62,cutoff:p.next())";
  s.cells[{3,0}]="stop()";
  Sequence::Cursor c;
  auto first=s.run(0,0,.75,0,&c);
  assert(first.size()==2);
  for(auto &e:first)assert(e.instrument=="alt"&&e.controls.at("drive")==2&&e.hold==.125);
  auto second=s.run(0,0,2,0,&c);
  assert(second.size()==1&&second[0].instrument=="glass"&&second[0].controls.at("cutoff")==4);
  for(auto bad:{R"(note(60,drive:11,instrument:\alt))",R"(note(60,cutoff:4,instrument:\alt))",R"(note(60,instrument:\missing))"}){
    s.cells[{1,0}]=bad;
    bool failed=false;
    try{s.run(0,0,1);}catch(const std::runtime_error&){failed=true;}
    assert(failed);
  }
}

static void chordPattern(){
  auto s=melody();
  s.cells[{0,0}]="p=pattern([[60,64],[500,900],[62,65],[800,1200]])";
  for(int i=1;i<=2;++i)s.cells[{i,0}]="note(p.next(),step:1,hits:2,cutoff:p.next())";
  s.cells[{3,0}]="stop()";
  Sequence::Cursor cursor;
  for(int i=0;i<2;++i){
    auto batch=s.run(0,0,i+1,0,&cursor);
    assert(batch.size()==4);
    std::set<std::pair<double,double>> seen;
    for(auto &e:batch){
      assert(e.beat==i||e.beat==i+.5);
      assert(e.degree==(i?62:60)||e.degree==(i?65:64));
      assert(e.controls.at("cutoff")==500+300*i+(e.beat-i)*800);
      seen.emplace(e.beat,e.degree);
    }
    assert(seen.size()==4);
  }
  s.cells[{0,0}]="p=pattern([[60,64],[500]])";
  bool rejected=false;
  try{s.run(0,0,1);}catch(const std::runtime_error&){rejected=true;}
  assert(rejected);
}

static void copyPattern(){
  auto s=melody();
  s.w=s.worldW=8;
  s.cells[{0,0}]=R"(p=pattern([60,61,62]).every(1,\reverse))";
  s.cells[{1,0}]="note(p.next(),step:1)";
  s.cells[{2,0}]="q=p";
  s.cells[{3,0}]=R"(flow(world.cell(0,1),\right,1))";
  s.cells[{0,1}]="note(q.next(),step:1)";
  s.cells[{4,0}]="note(q.next(),step:1)";
  s.cells[{5,0}]="note(p.next(),step:1)";
  s.cells[{6,0}]="note(q.next(),step:1)";
  s.cells[{7,0}]="stop()";
  Sequence::Cursor cursor;
  std::vector<double> expected={62,61,60,61,62};
  for(size_t i=0;i<expected.size();++i){
    auto events=s.run(0,0,i+1,0,&cursor);
    assert(events.size()==1&&events[0].beat==i&&events[0].degree==expected[i]);
  }
}

static void dynamicAutomation(){
  auto s=melody();
  s.w=s.worldW=6;
  s.cells[{0,0}]=R"(p=pattern([\room,0.4,2,\echo,0.25]))";
  s.cells[{1,0}]="send(p.next(),p.next(),p.next())";
  s.cells[{2,0}]="wait(1)";
  s.cells[{3,0}]="fx(effect:p.next(),mix:p.next())";
  s.cells[{4,0}]="gain(beats:3,to:-6)";
  s.cells[{5,0}]="stop()";
  Sequence::Cursor c;
  auto first=s.run(0,0,.5,0,&c);
  assert(first.size()==1&&first[0].x==-3&&first[0].effect=="room"&&first[0].amp==.4&&first[0].duration==2);
  auto next=s.run(0,0,2,0,&c);
  assert(next.size()==2&&next[0].beat==1&&next[0].effect=="echo"&&next[0].controls.at("mix")==.25);
  assert(next[1].x==-2&&next[1].amp==-6&&next[1].duration==3);
  for(auto bad:{"gain(to:1,to:2)","send(to:0.5)","modulate(1,2,3,4)",R"(ramp(\amp,0.4,1,beats:3))"}){
    s.cells[{0,0}]=bad;
    bool rejected=false;
    try{s.run(0,0,.5);}catch(const std::runtime_error&){rejected=true;}
    assert(rejected);
  }
}

static void controlRecords(){
  auto s=melody();
  s.w=s.worldW=7;
  s.cells[{0,0}]="a=500";
  s.cells[{1,0}]="r=(cutoff:[a,a+200],amp:[0.25,0.5])";
  s.cells[{2,0}]="p=pattern([r,(cutoff:900)])";
  s.cells[{3,0}]="a=1200";
  s.cells[{4,0}]="note(60,step:1,hits:2,params:p.next())";
  s.cells[{5,0}]="note(61,step:1,params:p.next())";
  s.cells[{6,0}]="stop()";
  Sequence::Cursor c;
  auto first=s.run(0,0,1,0,&c);
  assert(first.size()==2);
  for(int i=0;i<2;++i){
    assert(first[i].controls.at("cutoff")==500+200*i);
    assert(first[i].controls.at("amp")==.25*(1+i));
  }
  auto next=s.run(0,0,2,0,&c);
  assert(next.size()==1&&next.front().controls.at("cutoff")==900);
}

static void transposedVoicing(){
  auto s=melody();
  s.cells[{0,0}]=R"(scale(\major))";
  s.cells[{1,0}]="transpose(12,{chord(0,step:1)})";
  s.cells[{2,0}]="chord(4,voiceLead:true,step:1)";
  s.cells[{3,0}]="stop()";
  Sequence::Cursor c;
  auto first=s.run(0,0,1,0,&c);
  auto second=s.run(0,0,2,0,&c);
  assert(first.size()==3&&second.size()==3);
  int chord[]={71,74,79};
  for(int i=0;i<3;++i){
    assert(first[i].transpose==12);
    assert(second[i].beat==1&&second[i].degree==chord[i]);
    assert(std::abs(second[i].hz-440.*std::exp2((chord[i]-69)/12.))<1e-8);
  }
}

static void mixedPattern(){
  auto s=melody();
  s.instrument="glass";s.pitchModes["alt"]="midi";s.ranges["alt"]=s.limits;
  s.w=s.worldW=6;
  s.cells[{0,0}]=R"(p=pattern([\alt,3,\glass,5]))";
  s.cells[{1,0}]="use(p.next())";
  s.cells[{2,0}]="note(p.next(),step:1)";
  s.cells[{3,0}]="use(p.next())";
  s.cells[{4,0}]="note(p.next(),step:1)";
  s.cells[{5,0}]="stop()";
  Sequence::Cursor c;
  auto first=s.run(0,0,.25,0,&c);
  auto second=s.run(0,0,3,0,&c);
  assert(first.size()==1&&first.front().instrument=="alt"&&first.front().degree==3);
  assert(second.size()==1&&second.front().instrument=="glass"&&second.front().degree==5&&second.front().beat==1);
}

static void instrumentBank(){
  auto s=melody();
  s.instrument="glass";s.pitchModes["alt"]="midi";s.ranges["alt"]=s.limits;
  s.cells[{0,0}]=R"(bank=[\alt,\glass])";
  s.cells[{1,0}]="use(bank[beat%2])";
  s.cells[{2,0}]="note(2,step:1)";
  // Keep the bank in scope across section entries and scheduler windows.
  s.cells[{3,0}]="note(3,step:1)";
  for(int i=1;i<16;i+=2){
    s.entries[i]="use(bank[1])";
    s.sectionLengths[i]=2;
  }
  Sequence::Cursor cursor;
  std::vector<score::Event> all;
  for(int i=1;i<=64;++i){
    auto batch=s.run(0,0,i*.25,0,&cursor);
    all.insert(all.end(),batch.begin(),batch.end());
  }
  assert(all.size()==16);
  for(int i=0;i<16;++i)assert(all[i].beat==i&&all[i].instrument==(i%2?"glass":"alt"));
}

static void dynamicEntry(){
  auto s=melody();
  s.cells[{0,0}]="dest=here.offset(2,1)";
  s.cells[{1,0}]=R"(d=\left)";
  s.cells[{2,0}]="note(50,step:1)";
  s.cells[{3,0}]="stop()";
  s.entries[1]="flow(dest,d,3)";
  s.sectionLengths[1]=4;
  for(int x=0;x<4;++x)s.cells[{x,1}]="note("+std::to_string(60+x)+",step:1)";
  auto verify=[](const auto &v){
    assert(v.size()==4);
    for(int i=0;i<4;++i)assert(v[i].beat==i&&v[i].degree==(i?63-i:50));
  };
  verify(s.run(0,0,5));
  Sequence::Cursor cursor;
  std::vector<score::Event> all;
  for(double end:{.25,1.,1.125,2.,3.75,5.}){
    auto batch=s.run(0,0,end,0,&cursor);
    all.insert(all.end(),batch.begin(),batch.end());
  }
  verify(all);
}

static void sectionReturn(){
  for(auto ending:{"stop()","wait(8)"}){
    auto s=melody();
    s.cells[{0,0}]="note(50,step:1)";
    s.cells[{1,0}]="note(51,step:1)";
    s.cells[{2,0}]="stop()";
    s.cells[{1,1}]=ending;
    s.entries[1]=R"(flow(world.cell(0,1),\right,2))";
    s.sectionLengths[1]=4;
    auto verify=[](const auto &v){
      assert(v.size()==3&&v[0].degree==50&&v[1].degree==60);
      assert(v[1].beat==1&&v[2].beat==3&&v[2].degree==51);
    };
    verify(s.run(0,0,5));
    score::Sequence::Cursor c;
    auto first=s.run(0,0,3,0,&c);
    assert(!c.stopped);
    auto rest=s.run(0,0,5,0,&c);
    first.insert(first.end(),rest.begin(),rest.end());
    verify(first);
  }
}

static void *deepRoute(void*){
  auto s=melody();
  s.h=s.worldH=34;
  for(int i=0;i<32;++i)
    s.cells[{0,i}]="flow(world.cell(0,"+std::to_string(i+1)+"),\\right,1)";
  s.cells[{0,32}]="note(60,step:1)";
  auto notes=s.run(0,0,1);
  assert(notes.size()==1&&notes[0].degree==60);
  s.cells[{0,32}]=R"(flow(world.cell(0,33),\right,1))";
  bool rejected=false;
  try{s.run(0,0,1);}catch(const std::runtime_error &e){
    rejected=std::string(e.what())=="Flow nesting limit reached";
  }
  assert(rejected);
  return nullptr;
}

static void editedTape(){
  for(bool chop:{false,true}){
    auto s=melody();
    s.w=s.worldW=7;
    s.cells[{0,0}]=R"(recordAudio(\loop,1))";
    s.cells[{1,0}]="wait(1)";
    s.cells[{2,0}]=chop?"flip(cell(4,0),true)":R"(cell(4,0).set(\reverse,true))";
    s.cells[{0,1}]=R"(def flip(dst,flag){dst.set(\reverse,flag)})";
    s.cells[{3,0}]=chop?R"(cell(4,0).set(\order,[2,0,3,1]))":R"(cell(4,0).set(\speed,2))";
    s.cells[{4,0}]=chop?R"(chop(\loop,slices:4,order:[0,1],step:1/4))":R"(replayAudio(\loop,speed:1))";
    s.cells[{5,0}]="note(60)";
    s.cells[{6,0}]="stop()";
    auto verify=[&](const auto &events){
      const int indices[]={2,0,3,1};
      const int count=chop?4:1;
      const double step=chop?.25:.5;
      assert(events.size()==size_t(count+2)&&events.front().x==-4);
      for(int i=0;i<count;i++){
        auto &e=events[i+1];
        assert(e.x==-5&&e.slice.reverse&&e.beat==1+i*step&&e.duration==step);
        assert(e.slice.lo==(chop?indices[i]*.25:0));
        assert(e.slice.hi==(chop?(indices[i]+1)*.25:1));
      }
      assert(events.back().degree==60&&events.back().beat==1+count*step);
    };
    verify(s.run(0,0,4));
    s.world=std::make_shared<score::World>();
    Sequence::Cursor cursor;
    std::vector<score::Event> all;
    for(double end:{.75,1.125,1.5,1.875,4.}){
      auto batch=s.run(0,0,end,0,&cursor);
      all.insert(all.end(),batch.begin(),batch.end());
    }
    verify(all);
    auto &tape=s.cells[{4,0}];
    tape="mask([0],{"+tape+"})";
    s.world=std::make_shared<score::World>();
    auto muted=s.run(0,0,4);
    assert(muted.size()==2&&muted.front().x==-4&&muted.back().degree==60);
    assert(muted.back().beat==all.back().beat);
    s.world=std::make_shared<score::World>();
    Sequence::Cursor mutedCursor;
    std::vector<score::Event> rolling;
    for(double end:{.75,1.125,1.5,1.875,4.}){
      auto batch=s.run(0,0,end,0,&mutedCursor);
      rolling.insert(rolling.end(),batch.begin(),batch.end());
    }
    assert(rolling.size()==2&&rolling.front().x==-4&&rolling.back().degree==60);
    assert(rolling.back().beat==all.back().beat);
  }
}

int main() {
  editedTape();
  for(auto bad:{"def line(x){note(x)}","def other(x,x){note(x)}","def other(beat){note(beat)}"}){
    auto s=melody();
    s.cells[{0,0}]="stop()";
    s.cells[{1,0}]="def line(x){note(x)}";
    s.cells[{2,0}]=bad;
    bool rejected=false;
    try{s.run(0,0,1);}catch(const std::runtime_error &){rejected=true;}
    assert(rejected);
  }
  for(auto call:{"line(1,2)","line(x:1,x:2)","line(x:1,z:2)","line(1)"}){
    auto s=melody();
    s.cells[{0,0}]=call;
    s.cells[{1,0}]="stop()";
    s.cells[{2,0}]="def line(x,y){line(y,x)}";
    bool rejected=false;
    try{s.run(0,0,1);}catch(const std::runtime_error &){rejected=true;}
    assert(rejected);
  }
  {
    auto s=melody();
    s.cells[{0,0}]="a=pattern([60,62])";
    s.cells[{1,0}]="p=pattern(a.next())";
    s.cells[{2,0}]="note(p.next())";
    s.cells[{3,0}]="stop()";
    bool rejected=false;
    try{s.run(0,0,1);}catch(const std::runtime_error &e){
      rejected=std::string(e.what()).find("list as the pattern source")!=std::string::npos;
    }
    assert(rejected);
    s.cells[{1,0}]="p=pattern([a.next()])";
    assert(s.run(0,0,1).front().degree==60);
  }
#ifdef __OPTIMIZE__
  constexpr size_t stackKiB=512;
#else
  constexpr size_t stackKiB=2048;
#endif
  pthread_attr_t attr;
  pthread_t worker;
  if(pthread_attr_init(&attr)||pthread_attr_setstacksize(&attr,stackKiB*1024)||
     pthread_create(&worker,&attr,deepRoute,nullptr)||pthread_join(worker,nullptr))return 1;
  pthread_attr_destroy(&attr);
  std::cout<<"32 levels accepted, 33 rejected on a "<<stackKiB<<" KiB thread\n";
  redirectedQueue();
  noteVoiceOverride();
  chordPattern();
  copyPattern();
  dynamicAutomation();
  controlRecords();
  transposedVoicing();
  mixedPattern();
  instrumentBank();
  dynamicEntry();
  sectionReturn();
  collisions();
  nestedRamp();
  curvedAutomation();
  listenerBoundary();
  for(auto source:{"note(60,step:0)","rest(-1)","flow(from:world.cell(0,0),beats:1)"}) {
    auto s=melody();
    s.cells[{0,0}]=source;
    bool rejected=false;
    try {s.run(0,0,1);} catch(const std::exception&){rejected=true;}
    assert(rejected);
  }
  for(bool slowFirst:{true,false}){
    score::Sequence tape;tape.mode="midi";tape.w=tape.worldW=5;tape.h=tape.worldH=2;
    tape.cells={{{0,0},std::string(R"(flow(from:world.cell(0,1),direction:\right,beats:8,curve:[)")+
                         (slowFirst?"3,1])":"1,3])")},
                {{1,0},"stop()"},{{0,1},"wait(1)"},{{1,1},R"(recordAudio(\x,1))"},
                {{2,1},"wait(2)"},{{3,1},R"(replayAudio(\x,hits:4,beats:2))"},{{4,1},"note(3,step:3)"}};
    auto events=tape.run(0,0,9);
    assert(events.size()==6);
    assert(events[0].x==-4&&events[0].beat==(slowFirst?1.5:.5)&&events[0].duration==1);
    for(int i=0;i<4;++i){
      auto &hit=events[i+1];
      assert(hit.x==-5&&hit.beat==(slowFirst?4.5:1.5)+i*.5&&hit.duration==.5);
    }
    assert(events.back().beat==(slowFirst?6.5:3.5));
    tape.entries[0]=tape.cells.at({0,0});
    tape.sectionLengths[0]=9;
    tape.cells[{0,0}]="stop()";
    score::Sequence::Cursor section;
    auto routed=tape.run(0,0,3,0,&section);
    auto tail=tape.run(0,0,9,0,&section);
    routed.insert(routed.end(),tail.begin(),tail.end());
    assert(routed.size()==events.size());
    for(size_t i=0;i<events.size();++i){
      assert(routed[i].x==events[i].x&&fabs(routed[i].beat-events[i].beat)<1e-9);
      if(events[i].x<0)assert(routed[i].duration==events[i].duration);
    }
  }
  for(bool slowFirst:{true,false})for(bool clipped:{true,false}){
    score::Sequence t;t.mode="midi";t.w=t.worldW=5;t.h=t.worldH=3;
    t.cells={{{0,0},std::string(R"(flow(from:world.cell(0,1),direction:\right,beats:8,curve:[)")+
                    (slowFirst?"3,1])":"1,3])")},
             {{1,0},"note(6)"},{{2,0},"stop()"},{{0,1},"wait(1)"},
             {{1,1},std::string(R"(flow(from:world.cell(0,2),direction:\right,beats:)")+
                    (clipped?"10":"2")+",curve:[1,3])"},
             {{2,1},"note(4)"},{{3,1},"wait(8)"},{{0,2},R"(recordAudio(\x,1/2))"},
             {{1,2},"note(2,step:1)"},{{2,2},R"(replayAudio(\x,hits:2,beats:1))"},{{3,2},"wait(10)"}};
    auto notes=t.run(0,0,10);
    double start=slowFirst?1.5:.5;
    assert(notes.size()==(clipped?5:6));
    assert(notes[0].x==-4&&notes[0].beat==start);
    assert(notes[1].beat==start&&notes[1].hold==.125);
    assert(notes[2].beat==start+.5&&notes[3].beat==start+1);
    if(!clipped){
      assert(std::abs(notes[4].beat-start-2)<1e-9);
      assert(std::abs(notes[4].hold-.375)<1e-9);
    }
    assert(notes.back().beat==8);
  }
  for(int size:{1,8,16,32,64,128,256}) {
    score::Packet p;
    p.block=size;
    for(int frame=1;frame<48000;++frame)
      assert(p.timetag(frame)>p.timetag(frame-1));
  }
  std::cout<<"Score regressions passed\n";
}
