#include "Timeline.hpp"
#include <cassert>
using namespace score;
int main(){
  assert(nextLaunchBeat(0,120,1,0)==2);
  assert(nextLaunchBeat(.99,120,3,0)==3);
  assert(nextLaunchBeat(.99,120,3,2048)==6);
  assert(nextLaunchBeat(4,120,8,0)==16);
  assert(nextLaunchBeat(10,138,16,0)==32);
  {
    Packet oldHit,newHit;oldHit.text("/old");newHit.text("/new");
    auto before=std::make_shared<Plan>(),after=std::make_shared<Plan>();
    before->length=after->length=96000;
    before->cues={{47999,oldHit,false},{48000,oldHit,false}};
    after->cues={{47999,newHit,false},{48000,newHit,false}};
    Timeline::retainPlayed(before,after,48000);
    assert(after->cues.size()==2&&after->cues[0].message.bytes==oldHit.bytes&&after->cues[1].message.bytes==newHit.bytes);
  }
  for(double epoch:{1798123456.123456,1798123456.9999998,1798123456.0}){
    for(int64_t f:{-64,0,64,254981,374400,508800,172800001}){
      auto dt=int64_t(frameTag(epoch,f)-ntp(epoch));
      assert(dt==llround(f*4294967296.L/48000));
    }
  }
  {
    RecorderClocks tied;
    int next=6;
    for(int i=1;i<=2048;++i)assert(tied.acquire(next,100,i,0,64)==6);
    assert(next==7);
    assert(tied.acquire(next,2403,1,0,64)==7);
    assert(tied.acquire(next,2404,1,0,64)==6);
  }
  {
    RecorderClocks clocks;
    int bus=1023;
    assert(clocks.acquire(bus,0,100,1984,64)==1023);
    bool refused=false;
    try{clocks.acquire(bus,2339,100,0,64);}catch(const std::runtime_error&){refused=true;}
    assert(refused);
    for(int i=0;i<65536;++i)
      assert(clocks.acquire(bus,2340+356LL*i,100,0,64)==1023);
    assert(bus==1024);
  }
  {
    Plan p;p.length=12000;
    p.priorTakes={"first@0/8000","",""};
    p.scheduledTakes={{1,100,"second@100/900"},{2,200,"third@200/900"},{1,2100,"fourth@2100/900"}};
    assert(p.checkpointIntact(p.takesAt(50),2500));
    assert(p.checkpointIntact(p.takesAt(150),2099));
    assert(!p.checkpointIntact(p.takesAt(150),2100));
    assert(!p.checkpointIntact(p.takesAt(150),12000));
    assert(!p.checkpointIntact({},450));
  }
  {
    float source[]={0,0,1,2,3,4,5,6},dest[8];
    int keep=retainedSamples("tap@100/3","tap@100/2",8);
    assert(keep==6);
    resizeRecording(dest,8,source,keep);
    assert(!memcmp(dest,source,6*sizeof(float))&&dest[6]==0&&dest[7]==0);
  }
  {
    std::vector<std::string> a={"a@100/30000"},b={"a@100/60000"};
    for(bool grow:{true,false}){
      auto sources=captureSources(a,1,b,1,10100);
      assert(sources==std::vector<int>{0});
      auto parts=planBankPrefixes(a,b,{grow?60002:120002},{grow?120002:60002},sources,500,10100,true);
      assert(parts.size()==1&&parts[0].frames==10001&&parts[0].remaining==(grow?50000:20000));
      assert(captureSources(a,1,b,1,30100)[0]==(grow?-1:0));
      assert(captureSources(a,1,b,1,70000)[0]==(grow?-1:0));
      if(!grow){
        std::vector<int> sizes={120002};
        assert(pendingSources(a,b,sources,30099,sizes)==sources&&sizes[0]==120002);
        assert(pendingSources(a,b,sources,30100,sizes)[0]==-1&&sizes[0]==60002);
        Plan target;target.length=90000;
        auto trimmed=planBankPrefixes(a,b,{120002},{60002},sources,500,40100,true,&target);
        assert(trimmed.size()==1&&trimmed[0].frames==30001);
        target.sampleReads.push_back({0,40100});
        assert(planBankPrefixes(a,b,{120002},{60002},sources,500,40100,true,&target).empty());
      }
      assert(captureSources(a,1,{"a@101/60000"},1,10100)[0]==-1);
      assert(captureSources(a,1,{"a@100/45000","a@100/50000"},2,10100)[0]==-1);
      a.swap(b);
    }
  }
  {
    Plan plan;
    constexpr int64_t resume=581538;
    plan.priorTakes={"prior@387692/193846",""};
    plan.scheduledTakes={{0,resume,"next@581538/193846"},{1,resume,"layer@581538/96000"}};
    assert(plan.takesAt(resume-1)==plan.priorTakes);
    auto writers=plan.takesAt(resume);
    assert(writers[0]=="next@581538/193846"&&writers[1]=="layer@581538/96000");
    assert(plan.takesAt(resume+48000)==writers);
  }
  {
    Plan cluster;
    cluster.replays.push_back({9000,8000,1,1001,1000,1,4000,false,4000});
    assert(cluster.audioThrough(5000)==17000);
    assert(cluster.resumeAudioThrough(4999)==4999);
    assert(cluster.resumeAudioThrough(5001)==17000);
    assert(cluster.resumeAudioThrough(16000)==17000);
    cluster.writers.push_back({12000,9000});
    assert(cluster.resumeAudioThrough(11999)==17000);
    assert(cluster.resumeAudioThrough(12001)==21000);
    assert(cluster.resumeAudioThrough(21001)==21001);
    cluster.writers.pop_back();
    assert(!cluster.replays[0].active(5000));
    std::vector<Packet> pending;
    cluster.replays[0].resume(7000,pending);
    Packet expected;expected.real(-2000);
    assert(pending.size()==1&&std::equal(expected.bytes.begin(),expected.bytes.end(),pending[0].bytes.end()-4));
    assert(!cluster.replays[0].active(17000));
  }
  {
    Plan old,next,audio;
    old.length=next.length=100000;
    next.priorTakes={"loop@1000/45000","short@0/2000"};
    audio.writers.push_back({1000,45000});
    std::vector<BankPrefix> parts={{0,0,19001,26000},{1,1,2001,30000}};
    assert(retimeBankCut(old,next,audio,20000,20001,parts));
    assert(parts[0].frames==19002&&parts[1].frames==2001&&parts[0].remaining==25999);
    assert(retimeBankCut(old,next,audio,20001,19999,parts));
    assert(parts[0].frames==19000&&parts[0].remaining==26001);
    next.cues.push_back({20000});
    assert(!retimeBankCut(old,next,audio,19999,20001,parts));
    next.cues.clear();
    assert(!retimeBankCut(old,next,audio,45999,46000,parts));
    // Both copies fit before the clock correction, only the first
    // fits afterwards. Rejection must leave the staged copy intact.
    for(bool shared:{false,true}){
      auto tight=parts;
      tight[0].remaining=shared?6000:12000;
      tight[1].remaining=shared?6762:15712;
      assert(bankCopyFits(tight,shared));
      assert(!retimeBankCut(old,next,audio,19999,20015,tight,shared));
      assert(tight[0].frames==19000);
    }
    parts[1].remaining=4801;
    assert(!retimeBankCut(old,next,audio,19999,20001,parts));
    assert(parts[0].frames==19000);
  }
  {
    Plan target;
    target.length=100000;
    target.writers.push_back({60015,300});
    assert(target.audioThrough(60015)==60315);
    assert(target.audioThrough(60014)==60014);
    target.writers.push_back({60015,600});
    assert(target.audioThrough(60015)==60615);
    target.sampleReads={{0,62000}};
    std::vector<std::string> take={"loop@0/60000"};
    auto fits=[&](int64_t cut,bool shared){
      return !planBankPrefixes(take,take,{120002},{120002},{0},1000,cut,shared,&target).empty();
    };
    for(bool shared:{false,true}){
      target.sampleReads={{0,49000}};
      assert(!fits(48000,shared));
      target.sampleReads={{0,62000}};
      BankCutSearch retry;
      assert(!fits(60032,shared));
      retry.rejected(48000,60032,64);
      assert(retry.pending()&&fits(retry.candidate,shared));
      int count=0;
      while(retry.pending()){
        assert(retry.candidate%64==0&&retry.candidate<60032);
        retry.rejected(48000,retry.candidate,64);
        ++count;
      }
      assert(count==188);
      retry.rejected(61056,61056,64);
      assert(!retry.pending());
    }
  }
  {
    BankProgress progress{0,0};
    for(int i=1;i<=180;++i)assert(progress.advancing(i*48000,i));
    assert(progress.advancing(180*48000,209.99));
    assert(!progress.advancing(180*48000-1,210));
    std::vector<std::string> keys(512);
    keys[4]="kept@0/1200";keys[511]="retired@0/960000";
    auto mapping=captureSources(keys,512,{"kept@0/1200","new@0/48000"},2);
    assert(retainedComplete(keys,mapping,10000));
    assert(!retainedComplete(keys,{511},10000));
    assert(!retainedComplete(keys,{512},10000));
    assert(retainedComplete(keys,{-1,-1},0));
    assert(bankLead(keys,false)==48000&&bankLead(keys,true)==48000);
    std::fill(keys.begin(),keys.end(),"take@0/1200");
    assert(bankLead(keys,false)>bankLead(keys,true));
    assert(bankLead(keys,true)<3*48000);
    assert(bankLead(keys,false)==28800+512*5040);
  }
  {
    const uint32_t raw[]={0,0,11,12,21,22};
    uint32_t grown[10]={1,2,3,4,5,6,7,8,9,10};
    resizeRecording(grown,10,raw,6);
    assert(!std::memcmp(grown,raw,sizeof(raw)));
    for(int i=6;i<10;++i)assert(grown[i]==0);
    uint32_t shrunk[8]={0,0,0,0,0,0,99,100};
    resizeRecording(shrunk,6,grown,10);
    assert(!std::memcmp(shrunk,raw,sizeof(raw)));
    assert(shrunk[6]==99&&shrunk[7]==100);
    bool invalid=false;
    try{resizeRecording(shrunk,5,grown,10);}catch(const std::runtime_error&){invalid=true;}
    assert(invalid);
  }
  {
    score::ReplayClock successor;
    assert(successor.anchor(64)==-1);
    successor.observe(65533,65536,true);
    assert(successor.anchor(64)==61);
    successor.observe(2,65536,true);
    assert(successor.anchor(64)==61);
    successor.observe(5,65536,false);
    assert(successor.anchor(64)==5);
    score::ReplayClock wide;
    wide.observe(65530,65536,false);
    wide.observe(13,65536,true);assert(wide.drift==19);
    wide.observe(65490,65536,true);assert(wide.drift==-40);
    score::ReplayClock clk;
    clk.observe(30,32,false);
    for(int i=1;i<=37;++i)clk.observe((30+i)%32,32,true);
    assert(clk.drift==37);
    clk.observe(30,32,true);assert(clk.drift==32);
    clk.observe(1,32,false);assert(!clk.drift);
    clk.observe(31,32,true);assert(clk.drift==-2);
  }
  {
    Plan::Replay r{141,1000,3,1101,1010,67,500,true};
    auto p=std::make_shared<Plan>();p->length=2000;p->replays.push_back(r);
    assert(p->unusedThrough(3,500)==500&&p->unusedThrough(3,1141)==2000);
    assert(resumePlan(p,141,{},true)->bootstrap.empty());
    assert(resumePlan(p,1141,{},true)->bootstrap.empty());
    auto result=resumePlan(p,512,{},true);
    assert(result->bootstrap.size()==1);
    Packet elapsed;elapsed.real(371);
    assert(std::equal(elapsed.bytes.begin(),elapsed.bytes.end(),result->bootstrap.back().bytes.end()-4));
  }
  {
    struct Event{int x;std::string effect;int beat,duration;std::shared_ptr<int> replayGroup;};
    auto group=std::make_shared<int>(1);
    auto frame=[](int b){return b;};
    std::vector<Event> events{{-4,"a",0,5},{-5,"a",10,1,group},{-4,"a",20,5},
                              {-5,"a",30,10,group},{-4,"b",35,5},{-5,"a",50,1}};
    std::vector<int> lengths{5,5,5};
    bool rejected=false;
    try{finiteSlots(events,frame,0,1,lengths,2);}catch(const std::runtime_error&){rejected=true;}
    assert(rejected);
    RollingSlots bank;
    auto ends=bank.protectReaders(events,frame,1);
    assert((ends==std::vector<int64_t>{43,54,0}));
    bank.latest["a"]=0;bank.busy={0};
    events.erase(events.begin());
    ends=bank.protectReaders(events,frame,1);
    assert(bank.busy[0]==43&&ends[0]==54);
  }
  {
    struct Event {int x;std::string effect;int beat,duration;std::shared_ptr<int> replayGroup;};
    std::vector<Event> events{{-4,"a",0,10},{-5,"a",12,100},{-4,"a",30,10},{-4,"a",60,12}};
    auto frame=[](int beat){return beat;};
    std::vector<int> lengths{10,10,12};
    auto ids=finiteSlots(events,frame,0,1,lengths,2);
    assert((ids==std::vector<int>{0,1,1}));
    assert((lengths==std::vector<int>{10,12}));
    bool rejected=false;lengths={10,10,12};
    try{finiteSlots(events,frame,0,1,lengths,1);}catch(const std::runtime_error&){rejected=true;}
    assert(rejected);
  }
  {
    RollingSlots slots;slots.reserve(1);
    std::vector<int> capacity{101,101};
    assert(slots.assign(0,capacity,{100},{{"a",0}},0,1)==std::vector<int>{0});
    auto many=slots.assign(1,capacity,{90,100,130},{{"a",120},{"b",160},{"c",300}},0,1);
    assert((many==std::vector<int>{1,2,3}));
    auto next=slots.assign(0,capacity,{80,120},{{"a",500},{"b",620}},0,1);
    assert((next==std::vector<int>{0,4}));
    assert((capacity==std::vector<int>{101,101,101,131,121}));
    slots.busy[1]=2000;
    assert(slots.assign(1,capacity,{80},{{"a",900}},0,1).at(0)!=1);
    bool rejected=false;
    try{slots.assign(1,capacity,{32000000},{{"a",1000}},0,1);}
    catch(const std::runtime_error&){rejected=true;}
    assert(rejected);
  }
  {
    RollingSlots slots;slots.reserve(1);
    std::vector<int> capacity{101,101};
    slots.assign(0,capacity,{100},{{"a",0}},0,1);
    struct Event{int x;std::string effect;int beat,duration;std::shared_ptr<int> replayGroup;};
    std::vector<Event> events{{-5,"a",200,300},{-4,"a",220,100},{-5,"a",330,500}};
    slots.protectReaders(events,[](int beat){return beat;},1);
    assert(slots.busy.at(0)==503);
    assert(slots.assign(0,capacity,{100},{{"a",220}},0,1).at(0)==2);
    assert(slots.assign(0,capacity,{100},{{"a",503}},0,1).at(0)==0);
  }
  {
    RollingSlots slots;
    std::vector<int> capacity;
    slots.seed(capacity,201,15000000);
    std::vector<int> lengths(201,4800);
    lengths.front()=15000000;
    std::vector<std::pair<std::string,int64_t>> starts;
    for(int i=0;i<=200;++i)starts.emplace_back(std::to_string(i),i*1000);
    auto ids=slots.assign(0,capacity,lengths,starts,0,1);
    assert(ids.size()==201&&capacity.size()==203);
    assert(capacity.at(ids.front())==15000001);
    assert(slots.assign(0,capacity,{100},{{"1",300000}},0,1).front()==ids[1]);
  }
  {
    RollingSlots slots;
    std::vector<int> capacity;
    slots.seed(capacity,1,15999999);
    slots.assign(0,capacity,{100},{{"a",0}},0,1);
    assert(slots.assign(0,capacity,{100},{{"b",200}},0,1).front()==1);
    bool protectedTake=false;
    try{slots.assign(0,capacity,{100},{{"c",400}},0,1);}
    catch(const std::runtime_error&){protectedTake=true;}
    assert(protectedTake);
  }
  {
    // Exactly fill a shared partition with independent simultaneous takes.
    for(size_t limit:{1,511,512,520,1024}){
      RollingSlots bank;bank.limit=limit;
      std::vector<int> sizes;
      bank.seed(sizes,limit,100);
      std::vector<std::pair<std::string,int64_t>> starts;
      for(size_t i=0;i<limit;++i)starts.emplace_back(std::to_string(i),0);
      auto ids=bank.assign(0,sizes,std::vector<int>(limit,100),starts,1984,64);
      assert(sizes.size()==limit&&ids.back()==int(limit-1));
    }
  }
  assert(rollingSlots({{"a",0},{"b",6},{"a",6}},2)==4);
  assert(rollingSlots({{"a",0},{"a",7}},1)==2);
  assert(rollingSlots({{"a",0},{"a",2},{"a",4},{"a",6}},3)==12);
  assert(rollingSlots({},3)==3);
  {
    Plan target;target.length=48000;
    int visits=0;
    auto next=std::make_shared<Plan>();next->start=48000;next->length=96000;
    target.more=[&]{++visits;return next;};
    std::vector<std::string> keys={"tap@32000/16000"};
    auto stage=[&](bool shared){
      return planBankPrefixes(keys,keys,{32002},{32002},{0},30000,47936,shared,&target);
    };
    for(bool shared:{false,true}){
      next->sampleReads={{0,90000}};
      auto parts=stage(shared);
      assert(parts.size()==1&&parts.front().remaining==42064);
      next->sampleReads={{0,48001}};
      assert(stage(shared).empty());
      next->sampleReads.clear();
      next->scheduledTakes={{0,48000,"tap@48000/16000"}};
      assert(stage(shared).empty());
      next->scheduledTakes.clear();
      target.sampleReads={{0,48000}};
      assert(stage(shared).empty());
      target.sampleReads.clear();
    }
    assert(visits==6);
    // A flexible second slot must not trigger endless lookahead when
    // the first slot already has an impossible deadline.
    keys.push_back("second@32000/16000");
    target.sampleReads={{0,47950}};
    assert(planBankPrefixes(keys,keys,{32002,32002},{32002,32002},{0,1},
                            30000,47936,true,&target).empty());
    assert(visits==6);
    target.sampleReads.clear();
    next->length=49000;next->more=[]{
      auto tail=std::make_shared<Plan>();
      tail->start=49000;tail->length=96000;
      tail->sampleReads={{1,82000}};
      return tail;
    };
    auto across=planBankPrefixes(keys,keys,{32002,32002},{32002,32002},{0,1},
                                 30000,47936,false,&target);
    assert(across.size()==2&&across[0].to==1&&across[0].remaining==34064);
  }
  {
    Plan target;
    target.length=150000;
    std::vector<std::string> incoming={"a@12000/12000","b@24000/12000"};
    auto parts=[&](){return planBankPrefixes(incoming,incoming,{24002,24002},{24002,24002},{0,1},5000,35000,false,&target);};
    auto ok=parts();
    assert(ok.size()==2&&ok[0].frames==12001&&ok[1].frames==11001);
    target.sampleReads={{0,36000}};
    assert(parts().empty());
    target.sampleReads.clear();
    target.scheduledTakes.push_back({0,36000,"a@36000/12000"});
    assert(parts().empty());
  }
  {
    std::vector<std::string> before={"done@0/8000","running@9000/192000"};
    std::vector<std::string> after={before[1],"",before[0]};
    auto plan=[&](int64_t cut,int size=384002){
      return planBankPrefixes(before,after,{16002,384002},{size,1024,16002},{1,-1,0},100000,cut);
    };
    auto parts=plan(129000);
    assert(parts.size()==1&&parts[0].from==1&&parts[0].to==0);
    assert(parts[0].frames==120001&&parts[0].remaining==72000);
    assert(plan(129001).size()==1&&plan(200999).empty()&&plan(100000).empty()&&plan(129000,384000).empty());
    std::vector<std::string> keys;
    std::vector<int> ids,capacities;
    for(int i=0;i<9;++i){
      keys.push_back("loop"+std::to_string(i)+"@0/"+std::to_string(1800000-i*10000));
      ids.push_back(i);capacities.push_back(3600002);
    }
    for(bool shared:{false,true}){
      auto many=planBankPrefixes(keys,keys,capacities,capacities,ids,900000,960000,shared);
      assert(many.size()==9&&many.front().from==8&&many.back().frames==960001);
      assert(planBankPrefixes(keys,keys,capacities,capacities,ids,900000,1719990,shared).empty());
    }
    after[0]="other@9000/192000";
    assert(plan(129000).empty());
  }
  assert((captureSources({"a","b"},4,{"b","new","a"},6)==std::vector<int>{1,-1,0,3,-1,2}));
  assert((captureSources({"a","b"},4,{"b"},2)==std::vector<int>{1,3}));
  assert((captureSources({"a","a"},2,{"a"},1)==std::vector<int>{-1}));
  assert((captureSources({"a"},2,{"a"},1)==std::vector<int>{-1}));
  assert(!Plan::completed({"take@300/200",""},499));
  assert(Plan::completed({"take@300/200",""},500));
  assert(!Plan::completed({"take@300/200","next@500/50"},500));
  {
    Packet record;record.integer(42);record.real(1);record.real(80);
    Plan::Writer writer{100,80,Packet{},record,4,8};
    std::vector<Packet> resumed;
    writer.resume(100,resumed);writer.resume(180,resumed);
    assert(resumed.empty());
    writer.resume(119,resumed);
    Packet expected;expected.integer(42);expected.real(20);expected.real(61);
    assert(resumed.size()==2&&resumed.back().bytes==expected.bytes);
    assert(writer.writer.bytes==record.bytes);
    auto first=std::make_shared<Plan>(),second=std::make_shared<Plan>();
    first->writers={writer};first->length=110;
    second->start=110;second->length=200;first->more=[second]{return second;};
    auto at119=resumePlan(first,119,{},true);
    assert(at119->bootstrap.size()==2&&at119->bootstrap.back().bytes==expected.bytes);
    auto shortTake=writer;shortTake.frames=10;
    auto other=writer;other.clock.integer(2);
    first->writers={shortTake,writer,writer,other};
    auto joined=resumePlan(first,119,{},true);
    assert(joined->bootstrap.size()==5&&joined->bootstrap[2].bytes==expected.bytes);
    Plan pending;
    resumePlan(first,119,{},true,&pending);
    assert(pending.writers.size()==3&&pending.writers[0].emitClock&&
           !pending.writers[1].emitClock&&pending.writers[2].emitClock);
  }
  Plan banks;
  banks.priorTakes={"a","b","c","d"};
  banks.scheduledTakes={{2,45,"e"},{3,80,"f"}};
  assert((banks.takesAt(45)==std::vector<std::string>{"a","b","e","d"}));
  assert(banks.takesAt(44)==banks.priorTakes);
  assert(ntp(0)==(uint64_t(2208988800)<<32));
  assert(ntp(0.5)-ntp(0)==2147483648ULL);
  Packet a,b;a.text("/first");b.text("/other");
  auto plan=std::make_shared<Plan>();
  plan->cues={{0,a,true},{0,b,false},{4800,b,false},{9600,a,false}};
  Timeline t(plan);
  std::vector<int64_t> seen;
  auto emit=[&](auto &p,auto frame){assert(p.bytes.size()==(frame?28:40));seen.push_back(frame);};
  t.pump(4800,123,emit);
  t.pump(4800,123,emit);
  auto edit=std::make_shared<Plan>(*plan);
  edit->groupLanes={0,1};assert(!t.replace(edit));edit->groupLanes.clear();
  edit->laneSynths[0]="slide303";assert(!t.replace(edit));edit->laneSynths.clear();
  edit->returnSynths={"bus","verb"};assert(!t.replace(edit));edit->returnSynths.clear();
  edit->returnSetup={{1,2,3}};assert(!t.replace(edit));edit->returnSetup.clear();
  edit->cues[0].message=b;
  assert(!t.replace(edit));
  edit->cues[0].message=a;
  edit->cues.erase(edit->cues.begin()+1);
  edit->cues.push_back({7200,b,false});edit->seal();
  assert(t.replace(edit));
  t.pump(9600,123,emit);
  assert((seen==std::vector<int64_t>{0,4800,7200,9600}));
  t.rewindTo(7200);t.pump(7200,130,emit);assert(seen.back()==7200);
  {
    auto old=std::make_shared<Plan>(*plan),fresh=std::make_shared<Plan>(*edit);
    old->length=fresh->length=12000;
    Timeline::retainPlayed(old,fresh,7200);
    assert(fresh->cues.size()==5&&fresh->cues[1].message.bytes==b.bytes);
    assert(fresh->cues[2].frame==4800&&fresh->cues[3].frame==7200);
    bool rejected=false;
    fresh->cues[0].message=b;
    auto original=std::make_shared<Plan>(*plan);original->length=12000;
    try{Timeline::retainPlayed(original,fresh,7200);}catch(const std::runtime_error&){rejected=true;}
    assert(rejected);
  }
  {
    auto original=std::make_shared<Plan>(*plan),fresh=std::make_shared<Plan>(*plan);
    original->length=fresh->length=12000;
    fresh->cues[0].restore=true;
    fresh->warmUntil=9000;
    std::vector<Packet> prior{b};
    auto mustReject=[&](){
      try{Timeline::retainPlayed(original,fresh,7200,&prior);}catch(const std::runtime_error&){return;}
      assert(false);
    };
    mustReject(); // Never rebuild without the warm-up gate.
    fresh->recoveryGate={a,b};
    fresh->setup.push_back(a);mustReject();fresh->setup.clear();
    prior.resize(1024,b);mustReject();prior.resize(1);
    Timeline::retainPlayed(original,fresh,7200,&prior);
    assert(fresh->cues.size()==9);
    assert(!strcmp((const char*)fresh->cues[3].message.bytes.data(),"/g_freeAll"));
    for(int i=3;i<8;i++)assert(fresh->cues[i].frame==7200&&fresh->cues[i].restore);
    assert(fresh->cues[6].message.bytes==b.bytes&&fresh->cues[7].message.bytes==a.bytes);
    assert(fresh->cues.back().frame==9600);
  }
  auto structural=std::make_shared<Plan>(*plan);
  structural->length=14400;structural->recompiled=true;
  structural->cues[0].message=b;structural->cues[0].restore=true;
  int commits=0;
  auto install=[&](const Packet&p,int64_t at){
    assert(at==7201&&p.bytes.size()<=8192);
    assert(!strcmp((const char*)p.bytes.data()+20,"/g_freeAll"));++commits;
  };
  structural->bootstrap.resize(1024,b);
  assert(!t.rebuild(structural,0,install)&&commits==0);
  structural->bootstrap.clear();
  assert(t.rebuild(structural,0,install)&&commits==1&&t.plan==structural);
  auto cluster=std::make_shared<Plan>();
  for(int i=0;i<1200;i++)cluster->cues.push_back({1234,b,false});
  Timeline dense(cluster);int packets=0,events=0;
  dense.pump(1234,0,[&](auto &p,auto frame){
    assert(p.bytes.size()<=8192&&frame==1234);
    ++packets;events+=(p.bytes.size()-16)/12;
  });
  assert(packets>1&&events==1200);
  // A node created on the recovery boundary still belongs to the future.
  // Window overlap may contain the previous transient again.
  auto previous=std::make_shared<Plan>(),future=std::make_shared<Plan>();
  previous->length=100;
  previous->cues={{0,a,false,4},{50,b,false,4},{100,a,false,4}};
  future->start=100;future->length=200;
  future->cues={{50,b,false,4},{100,a,false,4},{150,b,false,4}};
  previous->more=[future]{return future;};
  assert(resumePlan(previous,150)->resumeTransient==100000003);
}
