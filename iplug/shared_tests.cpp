#include "SharedServer.hpp"
#include "Timeline.hpp"
#include <cassert>
#include <iostream>
int main(){
  for(int client=0;client<32;++client){
    score::SharedSpace pool;pool.configure(client,32,4096,4,16384,1024);
    for(int id:{pool.base+640,pool.base+768,pool.root})assert(int(float(id))==id);
    assert(int(float(pool.root))==pool.root&&pool.root>pool.base&&pool.root<pool.base+995);
  }
  score::SharedSpace a,b;
  a.configure(0,64,4096,4,16384,1024);
  b.configure(1,64,4096,4,16384,1024);
  assert(a.bus(2)==4&&a.bus(64)<b.bus(2));
  assert(a.bus(255,true)<b.bus(0,true)&&a.buf(15)<b.buf(0));
  assert(b.node(0)==b.root&&b.node(1000)==(1<<26)+1000&&b.node(100000000)==-1);
  for(int i=0;i<4;i++){
    bool caught=false;
    try{
      if(i==0)a.bus(65);
      if(i==1)a.buf(16);
      if(i==2)a.bus(256,true);
      if(i==3)a.node(3);
    }catch(const std::exception&){caught=true;}
    assert(caught);
  }
  for(int id=900;id<=904;++id)assert(b.node(id)==b.base+id);
  for(int id:{899,905,995,999,1<<26}){
    bool rejected=false;
    try{b.node(id);}catch(const std::runtime_error&){rejected=true;}
    assert(rejected);
  }
  auto msg=[](int node,int parent,std::string name,int bus){
    score::Packet p;p.text("/s_new");p.text(",siiisf");p.text(name);
    p.integer(node);p.integer(1);p.integer(parent);p.text("scratch");p.real(bus);
    return p;
  };
  b.prefix="test_";
  for(bool audio:{false,true}){
    int index=audio?6:3;
    std::string prefix=audio?"a":"c";
    score::Packet bind;bind.text("/n_set");bind.text(",iss");bind.integer(1001);
    bind.text("amp");bind.text(prefix+std::to_string(index));
    auto out=b.translate(bind);
    score::SharedSpace::Reader r{out.bytes.data(),out.bytes.data()+out.bytes.size()};
    assert(r.text()=="/n_set"&&r.text()==",iss"&&int(r.word())==b.node(1001));
    assert(r.text()=="amp"&&r.text()==prefix+std::to_string(b.bus(index,!audio)));
    score::Packet line;line.text("/s_new");line.text(",siiisf");
    line.text(audio?"boustroAudioLine":"boustroControlLine");
    line.integer(1002);line.integer(0);line.integer(0);line.text("bus");line.real(index);
    auto packet=b.translate(line);
    score::SharedSpace::Reader p{packet.bytes.data(),packet.bytes.data()+packet.bytes.size()};
    p.text();p.text();p.text();p.word();p.word();p.word();
    assert(p.text()=="bus"&&p.real()==b.bus(index,!audio));
  }
  {
    score::Packet init;init.text("/c_set");init.text(",if");init.integer(3);init.real(.5);
    auto packet=b.translate(init);
    score::SharedSpace::Reader p{packet.bytes.data(),packet.bytes.data()+packet.bytes.size()};
    assert(p.text()=="/c_set"&&p.text()==",if"&&int(p.word())==b.bus(3,true)&&p.real()==.5);
  }
  {
    score::SharedResume packed;
    auto generate=[&](int shift){
      score::SharedResume result;
      for(int i=0;i<96;++i){
        auto clk=msg(1200+2*i,0,"boustroSampleClock",2);
        score::Packet w;w.text("/s_new");w.text(",siiisfsfsf");w.text("boustroSampleRecord");
        w.integer(1201+2*i);w.integer(1);w.integer(0);w.text("frames");w.real(80000-i-shift);
        w.text("buf");w.real(i%16);w.text("first");w.real(2000+i+shift);
        result.append(b,{clk,w});
      }
      return result;
    };
    packed=generate(0);
    assert(packed.batches.size()>1&&packed.fields.size()==192);
    for(int shift:{-17,0,25}){
      packed.adjust(shift);
      auto expected=generate(shift);
      assert(expected.batches.size()==packed.batches.size());
      for(size_t i=0;i<packed.batches.size();++i){
        assert(packed.batches[i].bytes.size()<=8192);
        assert(packed.batches[i].bytes==expected.batches[i].bytes);
      }
    }
  }
  b.returnPorts[1100]={"source","dest"};
  b.returnPorts[1101]={"dest","source"};
  auto effect=[](std::string name,int id,float source,float dest,int parent=1000){
    score::Packet p;p.text("/s_new");p.text(",siiisfsfsf");p.text(name);
    p.integer(id);p.integer(1);p.integer(parent);
    p.text("source");p.real(source);p.text("dest");p.real(dest);
    p.text("inBus");p.real(.75f);return p;
  };
  auto expectedFx=[&](int id,float x,float y){
    return effect("test_echo",b.node(id),x,y,b.node(1000));
  };
  assert(b.translate(effect("echo",1100,6,0)).bytes==expectedFx(1100,b.bus(6),0).bytes);
  assert(b.translate(effect("echo",1101,0,8)).bytes==expectedFx(1101,0,b.bus(8)).bytes);
  for(auto bad:{effect("echo",1100,65,0),effect("echo",1101,3,8),effect("echo",1100,4.5f,0)}){
    bool rejected=false;
    try{b.translate(bad);}catch(const std::runtime_error&){rejected=true;}
    assert(rejected);
  }
  score::Packet bundle;bundle.text("#bundle");bundle.integer(123);bundle.integer(456);
  auto expected=bundle;
  bundle.append(msg(1001,0,"boustroPartInput",2));
  expected.append(msg(b.node(1001),b.root,"test_boustroPartInput",b.bus(2)));
  // A structural rebuild must never clear or suspend another client's root.
  for(const char *cmd:{"/g_freeAll","/n_run","/n_free"}){
    bool run=std::string(cmd)=="/n_run";
    auto control=[&](int target){
      score::Packet p;p.text(cmd);p.text(run?",ii":",i");p.integer(target);
      if(run)p.integer(0);
      return p;
    };
    bundle.append(control(0));expected.append(control(b.root));
  }
  assert(b.translate(bundle).bytes==expected.bytes);
  {
    b.prefix="b12345678_";
    auto plan=std::make_shared<score::Plan>();
    for(int i=0;i<1200;++i){
      score::Packet cmd;cmd.text("/s_new");cmd.text(",siii");cmd.text("abc");
      cmd.integer(1000+i);cmd.integer(1);cmd.integer(0);
      plan->cues.push_back({1234,cmd,false});
    }
    bool overflow=false;
    score::Timeline legacy(plan);
    legacy.pump(1234,0,[&](auto &raw,auto){overflow|=b.translate(raw).bytes.size()>9216;});
    assert(overflow);
    score::Timeline live(plan);
    int index=0;
    live.pump(1234,0,[&](auto &raw,auto frame){
      assert(frame==1234);
      auto wire=b.translate(raw);
      assert(wire.bytes.size()<=9216);
      score::SharedSpace::Reader r{wire.bytes.data(),wire.bytes.data()+wire.bytes.size()};
      assert(r.text()=="#bundle");
      auto stamp=score::ntp(1234./48000.);
      assert(r.word()==(stamp>>32)&&r.word()==uint32_t(stamp));
      while(r.p<r.end){
        auto size=r.word();
        auto expected=b.translate(plan->cues.at(index++).message);
        assert(size==expected.bytes.size()&&r.end-r.p>=size);
        assert(!memcmp(r.p,expected.bytes.data(),size));r.p+=size;
      }
    },b.prefix.size());
    assert(index==1200);
  }
  std::cout<<"Shared allocation and OSC remapping passed\n";
}
