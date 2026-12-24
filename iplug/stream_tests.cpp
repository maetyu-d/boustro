#include "Score.hpp"
#include <cassert>
#include <iostream>
int main(){
  for(bool controls:{false,true}){
    score::Sequence s;
    s.mode="midi";s.w=s.worldW=9;s.h=s.worldH=1;s.controlEvents=controls;
    s.cells={{{0,0},R"(p=pattern([\blue,\red,\blue,[2,0,3],2,\red,7]))"},
             {{1,0},"recordAudio(p.next(),1)"},{{2,0},"wait(1)"},
             {{3,0},"recordAudio(p.next(),2)"},{{4,0},"wait(2)"},
             {{5,0},"chop(p.next(),slices:4,order:p.next(),step:1/4,reverse:true)"},
             {{6,0},"replayAudio(speed:p.next(),name:p.next())"},
             {{7,0},"note(p.next())"},{{8,0},"stop()"}};
    score::Sequence::Cursor cursor;
    std::vector<score::Event> events;
    for(double end:{.5,1.25,2.75,3.125,3.5,3.75,4.,5.}){
      auto chunk=s.run(0,0,end,0,&cursor);
      events.insert(events.end(),chunk.begin(),chunk.end());
    }
    assert(events.size()==7);
    assert(events[0].x==-4&&events[0].effect=="blue"&&events[0].duration==1);
    assert(events[1].x==-4&&events[1].effect=="red"&&events[1].duration==2);
    const int indices[]={2,0,3};
    for(int i=0;i<3;++i){
      const auto &e=events[i+2];
      assert(e.x==-5&&e.effect=="blue"&&e.beat==3+i*.25&&e.duration==.25);
      assert(e.slice.reverse&&e.slice.lo==indices[i]*.25&&e.slice.hi==(indices[i]+1)*.25);
    }
    assert(events[5].x==-5&&events[5].effect=="red"&&events[5].beat==3.75&&events[5].duration==1);
    assert(events[6].degree==7&&events[6].beat==4.75);
  }
  for(bool controls:{false,true}){
    score::Sequence tape;tape.mode="midi";tape.w=tape.worldW=4;tape.h=tape.worldH=2;
    tape.controlEvents=controls;
    tape.cells={{{0,0},R"(flow(from:world.cell(0,1),direction:\right,beats:4,curve:[3,1]))"},
                {{1,0},R"(replayAudio(\loop,speed:2))"},{{2,0},"stop()"},
                {{0,1},"wait(1)"},{{1,1},"n=beat"},{{2,1},R"(recordAudio(\loop,beats:n))"},
                {{3,1},"wait(3)"}};
    score::Sequence::Cursor cursor;
    auto recording=tape.run(0,0,4,0,&cursor);
    assert(recording.size()==1&&recording[0].beat==1.5&&recording[0].duration==1.5);
    assert(cursor.recorded.at("loop")==1.5);
    auto replay=tape.run(0,0,6,0,&cursor);
    assert(replay.size()==1&&replay[0].beat==4&&replay[0].duration==.75);
  }

  {
    for(auto bad:{R"(replayAudio(\x,speed:2,beats:1))",R"(replayAudio(\x,1,duration:2))",
        R"(replayAudio(\x,slice:1))",R"(replayAudio(\x,slice:0,slices:4,to:1))",
        R"(recordAudio(\x,step:2))",R"(chop(\x,4,[0,1]))"}){
      bool rejected=false;
      try{score::SampleCommand cmd(bad,{{"x",2}},score::Sequence::number);}
      catch(const std::runtime_error&){rejected=true;}
      assert(rejected);
    }
    score::Sequence tape;tape.mode="midi";tape.w=5;
    tape.cells={{{0,0},R"(recordAudio(beats:1,name:\x))"},{{1,0},"rest(1)"},
      {{2,0},"pieces=[2,0,3]"},{{3,0},R"(chop(\x,4,pieces,1/4,true))"},{{4,0},"stop()"}};
    auto out=tape.run(0,0,3);
    assert(out.size()==4&&out[1].slice.reverse&&out[1].slice.lo==.5&&out[2].slice.lo==0&&out[3].slice.lo==.75);
    assert(out[1].replayGroup&&out[1].replayGroup==out[3].replayGroup);
  }
  {
    score::Sequence tape;tape.mode="midi";tape.w=4;tape.controlEvents=true;
    tape.cells={{{0,0},"n=1+(beat%2)"},{{1,0},R"(recordAudio(\take,beats:n))"},
      {{2,0},"note(60,step:3)"},{{3,0},R"(replayAudio(\take,speed:2))"}};
    score::Sequence::Cursor cursor;
    auto a=tape.run(0,0,3,0,&cursor);
    assert(a.front().x==-4&&a.front().duration==1);
    auto b=tape.run(0,0,4,0,&cursor);
    assert(b.front().x==-5&&b.front().duration==.5);
    assert(cursor.recorded.at("take")==2.5);
    auto c=tape.run(0,0,7,0,&cursor);
    assert(c.front().x==-5&&c.front().duration==1.25);
    score::Sequence answer;answer.world=tape.world;answer.mode="midi";answer.w=2;
    answer.cells={{{0,0},"rest(3)"},{{1,0},R"(replayAudio(\take,speed:2))"}};
    assert(answer.run(0,0,3.5).back().duration==.5);
  }
  {
    score::Sequence tape;tape.mode="midi";tape.w=3;
    tape.cells={{{0,0},R"(  recordAudio(\take,beats:2))"},{{1,0},"note(60,step:3)"},{{2,0},R"(replayAudio(\take,speed:2))"}};
    auto all=tape.run(0,0,4);
    assert(all.back().x==-5&&all.back().duration==1);
    score::Sequence::Cursor c;
    tape.run(0,0,2,0,&c);
    tape.cells.erase({0,0});
    auto replay=tape.run(0,0,4,0,&c);
    assert(replay.front().x==-5&&replay.front().duration==1);
    assert(c.recorded.at("take")==2);
  }
  score::Sequence s;s.mode="midi";s.w=3;s.step=.75;
  s.cells={{{0,0},"note(60)"},{{1,0},"note(63)"},{{2,0},"note(67)"}};
  score::Sequence::Cursor c;
  auto full=s.run(0,0,800);
  size_t n=0;
  for(int i=1;i<=100;i++)
    for(auto &e:s.run(0,0,i*8,0,&c)){
      auto &a=full.at(n++);assert(a.beat==e.beat&&a.x==e.x&&a.hz==e.hz);
    }
  assert(n==full.size());
  s.cells[{1,0}]="stop()";
  s.run(0,0,808,0,&c);assert(c.stopped&&s.run(0,0,816,0,&c).empty());
  std::cout<<"Stream matched "<<n<<" events\n";

  s.pitchModes["other"]="scaleDegree";s.ranges["other"]={};
  s.tunings["other"]={220,2,.375,{1,1.5}};
  s.cells[{0,0}]=R"(note(-1,instrument:\other))";
  auto note=s.run(0,0,1).at(0);
  assert(note.hz==165&&note.hold==.375);
  s.limits["amp"]={0,1};
  s.cells={{{0,0},R"(mod(\l,sine(7)))"},{{1,0},R"(modulate(\amp,\l,0,1))"},{{2,0},"wait(19)"}};
  score::Sequence::Cursor mod;
  auto all=s.run(0,0,16);
  auto half=s.run(0,0,8,0,&mod),tail=s.run(0,0,16,0,&mod);
  assert(half.size()+tail.size()==all.size()&&!tail.empty());
  for(size_t i=0;i<tail.size();++i){
    auto &expected=all.at(half.size()+i);
    assert(expected.beat==tail[i].beat&&expected.amp==tail[i].amp);
  }
}
