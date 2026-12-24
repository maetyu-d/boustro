#pragma once
#include <map>
#include <set>
#include <cstring>
#include "Osc.hpp"
#include <functional>
#include <any>
#include <algorithm>
#include <cmath>
#include <stdexcept>
#include <memory>
#include <atomic>
#include <chrono>
namespace score {
// Probe replies give the timestamp offset modulo the server counter period.
// Follow successive small movements across wrap without moving the musical cut.
struct ReplayClock {
  int last=-1, drift=0;
  int64_t until=0;
  int anchor(int block)const{
    return last<0?-1:((last-drift)%block+block)%block;
  }
  void observe(int phase,int block,bool tracking){
    if(!tracking||last<0)drift=0;
    else drift+=((phase-last+block+block/2)%block)-block/2;
    last=phase;
  }
};
// Shared /s_new names grow by the client prefix and OSC alignment.
// Reserve the padded upper bound before tagging nodes or advancing a cue.
struct BundleBudget {
  size_t prefixBytes=0,extra=0;
  bool accept(const Packet &bundle,const Packet &message){
    size_t growth=0;
    if(prefixBytes&&message.bytes.size()>=8&&!std::memcmp(message.bytes.data(),"/s_new",7))
      growth=(prefixBytes+3)&~size_t(3);
    size_t raw=(bundle.bytes.empty()?16:bundle.bytes.size())+4+message.bytes.size();
    if(raw>8192||raw+extra+growth>9216)return false;
    extra+=growth;
    return true;
  }
};
struct Cue {
  int64_t frame;
  Packet message;
  bool structural;
  size_t nodeOffset=0;
  std::string identity;
  bool restore=false;
};
struct Plan {
  std::vector<Packet> setup;
  // Retain private SynthDef files for later server starts and recovery.
  std::vector<std::shared_ptr<const std::string>> revisionFiles;
  std::vector<int> tailInputs;
  int inheritedSocket=-1,inheritedLease=-1,inheritedClock=-1;
  uint64_t inheritedToken=0;
  int monitorNode=0;
  std::vector<int> groupLanes;
  std::map<int,std::string> laneSynths;
  std::vector<std::string> returnSynths;
  std::map<int,std::pair<std::string,std::string>> returnPorts;
  std::vector<std::vector<uint8_t>> returnSetup;
  std::any unitArchive,handoffPCM;
  std::vector<std::shared_ptr<Plan>> wetGraphs;
  int64_t wetCut=0;
  std::map<std::string,std::string> imports;
  uint32_t resumeTransient=100000000;
  struct Capture { size_t slot; int64_t frame; std::string key; };
  std::vector<std::string> captureKeys,priorTakes;
  std::vector<Capture> scheduledTakes;
  std::vector<std::pair<int,int64_t>> sampleReads;
  struct Replay {
    int64_t start,frames;
    int slot,node,target,first,length;
    bool reverse;
    int64_t lead=0;
    // A pending reader already dispatched with its cluster must also be
    // recreated when the cut lands before the reader becomes audible.
    bool active(int64_t cut)const{return start-lead<cut&&cut-start<frames;}
    void resume(int64_t cut,std::vector<Packet>& graph)const{
      if(!active(cut))return;
      Packet p;p.text("/s_new");p.text(",siiisfsfsfsfsfsf");p.text("boustroSampleResume");
      p.integer(node);p.integer(2);p.integer(target);
      p.text("buf");p.real(slot);p.text("first");p.real(first);
      p.text("frames");p.real(length);p.text("playFrames");p.real(frames);
      p.text("reverse");p.real(reverse);p.text("elapsed");p.real(cut-start);
      graph.push_back(std::move(p));
    }
  };
  std::vector<Replay> replays;
  // A late copy must finish before either a read or slot reuse. Only
  // certify time within this already compiled scheduling window.
  // Scheduled onsets start a clock. After a pause, already running
  // writers and pre-triggered readers also need that clock.
  int64_t resumeAudioThrough(int64_t frame)const{
    int64_t through=frame;
    for(const auto &r:replays)if(r.start-r.lead<=frame)through=std::max(through,r.start+r.frames);
    for(const auto &w:writers)if(w.start<=frame)through=std::max(through,w.start+w.frames);
    return through;
  }
  int64_t audioThrough(int64_t frame)const{
    int64_t through=frame;
    for(auto &r:replays)if(r.start-r.lead==frame)through=std::max(through,r.start+r.frames);
    for(auto &w:writers)if(w.start==frame)through=std::max(through,frame+w.frames);
    return through;
  }
  int64_t nextSlotUse(int slot,int64_t cut)const{
    int64_t until=INT64_MAX;
    for(auto &r:replays)if(r.slot==slot&&r.active(cut))return cut;
    for(auto &read:sampleReads)if(read.first==slot&&read.second>=cut)until=std::min(until,read.second);
    for(auto &take:scheduledTakes)if(int(take.slot)==slot&&take.frame>=cut)until=std::min(until,take.frame);
    return until;
  }
  int64_t unusedThrough(int slot,int64_t cut)const{
    return std::min(length,nextSlotUse(slot,cut));
  }
  // A recovery checkpoint never reads a slot that was empty at its
  // frame. A later writer there cannot change the audio being copied.
  bool checkpointIntact(const std::vector<std::string>& keys,int64_t through)const{
    if(through>=length||through<start||keys.size()!=priorTakes.size())return false;
    auto current=takesAt(through);
    for(size_t i=0;i<keys.size();++i)
      if(!keys[i].empty()&&keys[i]!=current[i])return false;
    return true;
  }
  struct Writer{
    int64_t start,frames;
    Packet clock,writer;
    size_t firstOffset,countOffset;
    bool emitClock=true;
    void resume(int64_t cut,std::vector<Packet>& graph)const{
      auto elapsed=cut-start;
      if(elapsed<=0||elapsed>=frames)return;
      Packet adjusted=writer;
      auto put=[&](size_t at,float value){
        if(at<4||at+4>adjusted.bytes.size())throw std::runtime_error("Invalid recording command");
        Packet data;data.real(value);
        std::copy(data.bytes.begin(),data.bytes.end(),adjusted.bytes.begin()+at);
      };
      put(firstOffset,1+elapsed);put(countOffset,frames-elapsed);
      if(emitClock)graph.push_back(clock);
      graph.push_back(std::move(adjusted));
    }
  };
  std::vector<Writer> writers;
  // A take's identity includes its exact score start and duration.
  static bool completed(const std::vector<std::string>& keys,int64_t frame){
    for(auto &key:keys)if(!key.empty()){
      auto a=key.rfind('@'),b=key.rfind('/');
      if(a==key.npos||b==key.npos||a>=b)return false;
      auto start=std::stoll(key.substr(a+1,b-a-1)),length=std::stoll(key.substr(b+1));
      if(length<=0||start>frame-length)return false;
    }
    return true;
  }
  std::vector<std::string> takesAt(int64_t at)const{
    auto result=priorTakes;
    for(auto &take:scheduledTakes)if(take.frame<=at)result.at(take.slot)=take.key;
    return result;
  }
  std::vector<Cue> cues,external;
  Packet silence;
  int64_t length=0;
  int latency=0;
  int64_t start=0,resume=0,warmUntil=0;
  std::vector<Packet> bootstrap,recoveryGate;
  std::function<std::shared_ptr<Plan>()> more;
  std::any checkpoint,display,evolution;
  int memory=65536,block=64;
  bool trackGates=false,recompiled=false,useSamples=false,stockReady=false,sharedRecovery=false;
  void seal(){
    std::stable_sort(cues.begin(),cues.end(),[](auto &a,auto &b){return a.frame<b.frame;});
  }
};
// Match by recording identity (name, start frame and duration) inside
// each alternating bank. Never lend a take to a newly inserted recorder.
// An eight-beat window can end partway through a grid cycle. Reserve
// for the densest phase of the observed cycle, including late-starting taps.
inline size_t rollingSlots(const std::vector<std::pair<std::string,double>>& starts,
                           size_t authored){
  std::map<std::string,double> last;
  double period=8;
  for(auto &[name,beat]:starts){
    auto it=last.find(name);
    if(it!=last.end()&&beat>it->second+1e-9)period=std::min(period,beat-it->second);
    last[name]=beat;
  }
  size_t distinct=std::max(authored,last.size());
  size_t cycles=std::min(256.,std::ceil(8./period-1e-9));
  return std::max({size_t(1),starts.size(),distinct*cycles});
}
// Sizes are interleaved float counts, including the sink at frame zero.
// The final frame of the smaller slot may be the last audible stereo pair.
inline int transferFrames(int sourceSamples,int destinationSamples){
  if(sourceSamples<2||destinationSamples<2||sourceSamples%2||destinationSamples%2)
    throw std::runtime_error("Invalid stereo transfer");
  return std::min(sourceSamples,destinationSamples)/2;
}
inline void resizeRecording(void* dest,int destSamples,const void* src,int srcSamples){
  size_t bytes=8ULL*transferFrames(srcSamples,destSamples);
  std::memmove(dest,src,bytes);
  if(destSamples>srcSamples)
    std::memset(static_cast<unsigned char*>(dest)+bytes,0,4ULL*(destSamples-srcSamples));
}
// A change to the future endpoint cannot change audio already recorded.
// A shortened take can also end before the cut if the source covers it.
inline std::string startedCapture(const std::string& key,int64_t cut){
  auto a=key.rfind('@'),b=key.rfind('/');
  if(cut<=0||a==key.npos||b==key.npos||b<=a+1||b+1>=key.size())return {};
  auto start=std::stoll(key.substr(a+1,b-a-1)),duration=std::stoll(key.substr(b+1));
  return start>=0&&start<cut&&duration>0?key.substr(0,b):std::string{};
}
inline bool coversCapture(const std::string& from,const std::string& to,int64_t cut){
  auto name=startedCapture(from,cut);
  if(name.empty()||name!=startedCapture(to,cut))return false;
  auto elapsed=cut-std::stoll(name.substr(name.rfind('@')+1));
  auto original=std::stoll(from.substr(from.rfind('/')+1));
  auto revised=std::stoll(to.substr(to.rfind('/')+1));
  return original>=revised||original>elapsed;
}
// Slots can be larger than their current take. A completed trim must
// never import the discarded suffix into that spare capacity.
inline int retainedSamples(const std::string &before,const std::string &after,int capacity){
  if(before==after)return capacity;
  auto frames=std::stoll(after.substr(after.rfind('/')+1));
  if(frames<1||frames>16777210)throw std::runtime_error("Invalid revised take length");
  return std::min(capacity,int(2*(frames+1)));
}
inline std::vector<int> captureSources(const std::vector<std::string>& prior,
    size_t oldSlots,const std::vector<std::string>& revised,size_t newSlots,int64_t cut=0){
  std::vector<int> sources(newSlots,-1);
  if(prior.empty()||revised.empty()||oldSlots%prior.size()||newSlots%revised.size()||
     oldSlots/prior.size()!=newSlots/revised.size())return sources;
  auto index=[&](const auto &keys,bool active){
    std::map<std::string,int> result;
    for(size_t i=0;i<keys.size();++i){
      auto key=active?startedCapture(keys[i],cut):keys[i];
      if(!key.empty()&&!result.emplace(key,int(i)).second)result[key]=-1;
    }
    return result;
  };
  for(bool active:{false,true}){
    if(active&&!cut)break;
    auto old=index(prior,active),next=index(revised,active);
    for(auto &[key,j]:next){
      auto it=old.find(key);
      if(j<0||it==old.end()||it->second<0||sources[j]>=0)continue;
      if(active&&!coversCapture(prior[it->second],revised[j],cut))continue;
      for(size_t bank=0;bank<newSlots/revised.size();++bank)
        sources[bank*revised.size()+j]=int(bank*prior.size()+it->second);
    }
  }
  return sources;
}
// The writer advances monotonically. Once the shorter take is behind
// the safety margin its playable frames are immutable, even if the
// source keeps recording. Limit the staged read to exactly that range.
inline std::vector<int> pendingSources(const std::vector<std::string>& prior,
    const std::vector<std::string>& revised,const std::vector<int>& sources,
    int64_t stableThrough,std::vector<int>& readSizes){
  auto pending=sources;
  for(size_t i=0;i<sources.size();++i){
    int from=sources[i];
    if(from<0||prior.at(from)==revised.at(i)||!Plan::completed({revised[i]},stableThrough))continue;
    readSizes.at(from)=retainedSamples(prior[from],revised[i],readSizes.at(from));
    pending[i]=-1;
  }
  return pending;
}
// Only writers that survive the edit can delay a handoff. An empty
// transfer is valid when the edit retires the last active recorder.
inline bool retainedComplete(const std::vector<std::string>& keys,
                             const std::vector<int>& sources,int64_t frame){
  for(int id:sources)if(id>=0){
    if(size_t(id)>=keys.size()||!Plan::completed({keys[id]},frame))return false;
  }
  return true;
}
// A busy song may offer no safe cut for many windows. Time out only
// when the transport itself has stopped advancing.
struct BankProgress {
  int64_t highWater;
  double lastAdvance;
  bool advancing(int64_t frame,double now){
    if(frame>highWater){highWater=frame;lastAdvance=now;}
    return now-lastAdvance<30.;
  }
};

// Try a musical attack first. If that leaves too little time to copy
// a prefix, test earlier block boundaries before waiting for the clock.
struct BankCutSearch {
  int64_t candidate=0, end=0;
  bool pending()const{return candidate>0&&candidate<end;}
  void rejected(int64_t earliest,int64_t cut,int block){
    if(!pending()){candidate=earliest;end=cut;}
    else candidate+=block;
  }
};
// Keep small shared copies together without sending a burst of large buffers.
constexpr int bankBatchSlots=16;
constexpr int bankBatchFrames=131072;
inline int64_t bankLead(const std::vector<std::string>& keys,bool shared){
  int64_t populated=std::count_if(keys.begin(),keys.end(),[](auto &s){return !s.empty();});
  // A shared copy stays in scsynth. Private transfers read, upload and verify.
  auto batches=(populated+bankBatchSlots-1)/bankBatchSlots;
  return std::max<int64_t>(48000,28800+(shared?batches*1680+populated*96:populated*5040));
}
// Fragments of one replay command retain the first take even if a
// later command records under the same name. Keys live only for this
// compilation pass. Across windows the queued OSC already has slot IDs.
template<class T> struct ReplaySources {
  std::map<const void*,T> pinned;
  template<class Event> T select(const Event &event,T current){
    if(!event.replayGroup)return current;
    return pinned.try_emplace(event.replayGroup.get(),current).first->second;
  }
};

// Finite arrangements know every reader before the server is booted.
// Keep legacy slot numbers where possible for compatibility with saved banks.
template<class Events,class Frame>
inline std::vector<int> finiteSlots(const Events& events,Frame frame,int latency,
                                    int block,std::vector<int>& sizes,size_t limit=512,bool compact=false){
  int64_t total=0;
  std::vector<int> ids;
  for(int n:sizes){total+=n;ids.push_back(int(ids.size()));}
  if(total<=32000000&&sizes.size()<=limit&&(!compact||sizes.size()<=512))return ids;
  std::vector<int64_t> starts,ends;
  ReplaySources<size_t> sources;
  std::map<std::string,size_t> latest;
  for(auto& e:events){
    if(e.x==-4){
      latest[e.effect]=starts.size();
      starts.push_back(frame(e.beat));
      ends.push_back(frame(e.beat+e.duration)+latency+3*block);
    }else if(e.x==-5){
      auto& end=ends.at(sources.select(e,latest.at(e.effect)));
      end=std::max<int64_t>(end,frame(e.beat+e.duration)+3*block);
    }
  }
  std::vector<int> capacities;
  std::vector<int64_t> freeAt;
  total=0;
  for(size_t i=0;i<sizes.size();++i){
    int slot=-1;
    for(int j=0;j<int(capacities.size());++j){
      if(freeAt[j]>starts.at(i))continue;
      // Smallest sufficient slot, otherwise grow the largest idle one.
      if(slot<0||(capacities[slot]<sizes[i]?capacities[j]>capacities[slot]:
          capacities[j]>=sizes[i]&&capacities[j]<capacities[slot]))slot=j;
    }
    if(slot<0){
      slot=int(capacities.size());
      capacities.push_back(0);freeAt.push_back(0);
    }
    total+=std::max(0,sizes[i]-capacities[slot]);
    if(total>32000000||capacities.size()>limit)
      throw std::runtime_error("Concurrent recording memory exhausted");
    capacities[slot]=std::max(capacities[slot],sizes[i]);
    freeAt[slot]=ends.at(i);
    ids[i]=slot;
  }
  sizes=std::move(capacities);
  return ids;
}
// BufWr listens for every rising edge while alive. A new start pulse
// must never reach an earlier recorder, including its latency and tail.
struct RecorderClocks {
  struct Pulse {int64_t start,until;};
  std::map<int,Pulse> pulses;
  int acquire(int &nextBus,int64_t start,int frames,int latency,int block){
    int64_t until=start+frames+latency+4LL*block;
    // Select a matching pulse before looking for a free bus. Its
    // lifetime must cover the longest recorder listening to this edge.
    for(auto &[bus,pulse]:pulses)if(pulse.start==start){
      pulse.until=std::max(pulse.until,until);
      return bus;
    }
    for(auto &[bus,pulse]:pulses)if(pulse.until<=start){
      pulse={start,until};
      return bus;
    }
    if(nextBus>=1024)throw std::runtime_error("No free recorder clock bus");
    pulses.emplace(nextBus,Pulse{start,until});
    return nextBus++;
  }
};

// Each alternating bank owns a list of physical IDs. Append new IDs
// instead of moving the boundary between banks when density changes.
struct RollingSlots {
  size_t limit=512;
  std::vector<int> slots[2];
  std::vector<int64_t> busy;
  std::map<std::string,int> latest;
  void reserve(size_t n){
    for(int side=0;side<2;++side)
      for(size_t i=0;i<n;++i)slots[side].push_back(int(side*n+i));
    busy.resize(n*2);
  }
  void seed(std::vector<int>& capacity,size_t desired,int longest){
    // Sparse scores can mix a single long capture with hundreds of short
    // ones. If uniform banks would exhaust memory, grow on actual writes.
    if(desired*2>limit){
      // Append slots at their first actual write. Reserve a clock input
      // even if the first capture occurs in a later window.
      return;
    }
    if(desired>256||int64_t(longest+1)*desired>16000000){
      reserve(1);
      capacity.assign(2,2);
    }else{
      reserve(desired);
      capacity.assign(desired*2,longest+1);
    }
  }
  // Associate each read with its writer before recycling any physical
  // slots. Reads preceding the first write still use the previous bank.
  template<class Events,class Frame>
  std::vector<int64_t> protectReaders(const Events& events,Frame frame,int block){
    std::vector<int64_t> ends;
    std::map<std::string,size_t> current;
    ReplaySources<std::pair<bool,size_t>> sources;
    for(const auto& e:events){
      if(e.x==-4){
        current[e.effect]=ends.size();
        ends.push_back(0);
      }
      if(e.x!=-5)continue;
      auto local=current.find(e.effect);
      auto prior=latest.find(e.effect);
      if(local==current.end()&&prior==latest.end())continue;
      auto [inWindow,index]=sources.select(e,local!=current.end()?
        std::make_pair(true,local->second):std::make_pair(false,size_t(prior->second)));
      auto& until=inWindow?ends.at(index):busy.at(index);
      until=std::max<int64_t>(until,frame(e.beat+e.duration)+3*block);
    }
    return ends;
  }
  std::vector<int> assign(int side,std::vector<int>&capacity,const std::vector<int>&lengths,
                          const std::vector<std::pair<std::string,int64_t>>&starts,
                          int latency,int block,const std::vector<int64_t>& reads={}){
    if((!reads.empty()&&reads.size()!=starts.size())||starts.size()!=lengths.size()||capacity.size()!=busy.size())
      throw std::runtime_error("Inconsistent rolling bank");
    int64_t total=0;
    for(int n:capacity)total+=n;
    std::vector<int> ids;
    std::vector<bool> used(capacity.size());
    for(size_t i=0;i<starts.size();++i){
      auto &[name,at]=starts[i];
      int id=-1;
      const int length=lengths[i]+1;
      bool full=capacity.size()>=limit||total+length>32000000;
      // At the memory boundary also consider idle slots in the other
      // bank. The busy deadline includes outstanding readers and writers.
      for(int pass=0;pass<=(full?1:0)&&id<0;++pass){
       for(int candidate:slots[side^pass]){
        if(busy[candidate]>at||capacity[candidate]<lengths[i])continue;
        // Preserve existing snapshot layouts for ordinary windows.
        if(used[candidate]&&(reads.empty()||(!full&&starts.size()<=256)))continue;
        bool retained=false;
        for(auto &[key,slot]:latest)if(key!=name&&slot==candidate){retained=true;break;}
        if(!retained&&(id<0||capacity[candidate]<capacity[id]))id=candidate;
       }
      }
      if(id<0){
        if(full)
          throw std::runtime_error("Rolling recording memory exhausted");
        id=int(capacity.size());slots[side].push_back(id);
        capacity.push_back(length);busy.push_back(0);used.push_back(false);
        total+=length;
      }
      used[id]=true;ids.push_back(id);latest[name]=id;
      busy[id]=at+lengths[i]+latency+3*block;
      if(!reads.empty())busy[id]=std::max(busy[id],reads[i]);
    }
    return ids;
  }
};
// Frames include the sink at index zero. first + elapsed is the first
// frame the new writer owns. Leave transfer time before any possible replay.
struct BankPrefix {
  int from,to,frames;
  int64_t remaining;
};
inline bool bankCopyFits(const std::vector<BankPrefix>& parts,bool shared){
  int64_t budget=4800;
  for(auto &part:parts){
    budget+=shared?960+part.frames/500:4800+part.frames/16;
    if(part.remaining<budget)return false;
  }
  return true;
}
inline std::vector<BankPrefix> planBankPrefixes(
    const std::vector<std::string>& prior,const std::vector<std::string>& revised,
    const std::vector<int>& oldSizes,const std::vector<int>& sizes,
    const std::vector<int>& sources,int64_t at,int64_t cut,bool shared=false,const Plan *target=nullptr,std::function<bool()> cancelled={}){
  if(cut<=at||prior.size()!=oldSizes.size()||revised.size()!=sizes.size()||
     sources.size()!=sizes.size())return {};
  std::vector<BankPrefix> parts;
  std::vector<bool> unbounded(sources.size());
  for(size_t i=0;i<sources.size();++i){
    int from=sources[i];
    if(from<0)continue;
    if(size_t(from)>=prior.size())return {};
    if(prior[from]!=revised[i]&&!coversCapture(prior[from],revised[i],cut))return {};
    const auto &key=prior[from];
    auto a=key.rfind('@'),b=key.rfind('/');
    if(a==key.npos||b==key.npos||b<=a)return {};
    auto start=std::stoll(key.substr(a+1,b-a-1));
    auto length=std::stoll(key.substr(b+1));
    if(start<0||start>=cut||length<=0||length>16777210)return {};
    if(length<=at-2048-start)continue;
    auto destination=std::stoll(revised[i].substr(revised[i].rfind('/')+1));
    int64_t remaining=destination-(cut-start);
    if(length>oldSizes[from]/2-1||destination>sizes[i]/2-1)return {};
    if(target){
      auto use=target->nextSlotUse(int(i),cut);
      unbounded[i]=use==INT64_MAX;
      remaining=unbounded[i]?target->length-cut:std::min(use,target->length)-cut;
    }
    if(remaining<=0)return {};
    parts.push_back({from,int(i),int(1+std::min<int64_t>(destination,cut-start)),remaining});
  }
  // When only the compiled horizon prevents a copy, inspect subsequent
  // windows off the scheduler thread. Never extend past a known slot use.
  std::shared_ptr<Plan> following;
  auto window=target;
  for(;;){
    std::stable_sort(parts.begin(),parts.end(),[](auto a,auto b){return a.remaining<b.remaining;});
    if(bankCopyFits(parts,shared))return parts;
    if(!window||!window->more)return {};
    auto boundary=window->length;
    std::vector<BankPrefix> fixed;
    for(auto &part:parts)if(!unbounded[part.to])fixed.push_back(part);
    if(fixed.size()==parts.size()||!bankCopyFits(fixed,shared))return {};
    if(cancelled&&cancelled())throw std::runtime_error("Transfer interrupted");
    auto next=window->more();
    if(!next||next->start!=boundary||next->length<=boundary)
      throw std::runtime_error("Invalid recording lookahead window");
    following=std::move(next);window=following.get();
    for(auto &part:parts)if(unbounded[part.to]){
      auto use=window->nextSlotUse(part.to,boundary);
      unbounded[part.to]=use==INT64_MAX;
      part.remaining=std::min(use,window->length)-cut;
    }
  }
}
// A probe can arrive while the replacement is preparing. Move only
// inside a cue-free interval and preserve the same take identities.
inline bool retimeBankCut(const Plan &old,const Plan &next,const Plan &audio,
                          int64_t cut,int64_t adjusted,std::vector<BankPrefix>& parts,bool shared=false){
  auto lo=std::min(cut,adjusted),hi=std::max(cut,adjusted);
  for(auto plan:{&old,&next}){
    if(lo<=plan->start||hi>=plan->length)return false;
    for(auto list:{&plan->cues,&plan->external})
      for(auto &cue:*list)if(cue.frame>=lo&&cue.frame<hi)return false;
    for(auto &w:plan->writers)if(w.start+w.frames>lo&&w.start+w.frames<=hi)return false;
    for(auto &r:plan->replays)if(r.active(cut)!=r.active(adjusted))return false;
  }
  for(auto &w:audio.writers)if(w.start>=lo||w.start+w.frames<=hi)return false;
  for(auto &r:audio.replays)if(!r.active(adjusted))return false;
  auto takes=next.takesAt(cut-1);
  if(takes!=next.takesAt(adjusted-1))return false;
  auto revised=parts;
  for(auto &p:revised){
    if(size_t(p.to)>=takes.size()||p.remaining<=hi-lo+4800)return false;
    const auto &key=takes[p.to];
    auto a=key.rfind('@'),b=key.rfind('/');
    if(a==key.npos||b==key.npos||a>=b)return false;
    int64_t start=std::stoll(key.substr(a+1,b-a-1)),length=std::stoll(key.substr(b+1));
    if(start>=lo||length<=0||length>16777210||(start+length>lo&&start+length<=hi))return false;
    p.frames=int(1+std::min(length,adjusted-start));
    p.remaining+=cut-adjusted;
  }
  // Moving the cut later increases prefix sizes and shortens every
  // deadline. Include all preceding copies, just as at initial staging.
  if(!bankCopyFits(revised,shared))return false;
  parts.swap(revised);
  return true;
}
// Re-evaluate seeded windows off the audio thread. Never dispatch historical
// notes, clock ticks, sample recordings or external OSC to the live outputs.
inline std::shared_ptr<Plan> resumePlan(std::shared_ptr<Plan> plan,int64_t frame,
                                       std::function<bool()> cancelled={},bool continueWriters=false,Plan *deferAudio=nullptr){
  if(frame<=0)return plan;
  std::vector<Packet> graph;
  uint32_t transient=100000000;
  std::set<std::vector<uint8_t>> resumedClocks;
  for(;;){
    if(cancelled&&cancelled())throw std::runtime_error("Snapshot cancelled");
    for(auto &cue:plan->cues){
      if(cue.frame>=frame||cue.frame>=plan->length)break;
      if(cue.frame>=plan->start&&cue.nodeOffset)++transient;
      if(cue.frame>=plan->start&&cue.restore){
        if(graph.size()>=65536)throw std::runtime_error("Snapshot graph too large");
        graph.push_back(cue.message);
      }
    }
    if(continueWriters)for(auto &writer:plan->writers)
      if(writer.start>=plan->start&&writer.start<frame&&frame<writer.start+writer.frames){
        // Choose the clock owner among surviving writers at this cut.
        auto active=writer;
        active.emitClock=resumedClocks.insert(writer.clock.bytes).second;
        if(deferAudio)deferAudio->writers.push_back(std::move(active));
        else active.resume(frame,graph);
      }
    if(frame<plan->length){
      if(continueWriters)for(auto &replay:plan->replays){
        if(!deferAudio)replay.resume(frame,graph);
        else if(replay.active(frame))deferAudio->replays.push_back(replay);
      }
      plan->resumeTransient=transient;
      plan->resume=frame;plan->bootstrap=std::move(graph);
      return plan;
    }
    if(!plan->more)throw std::runtime_error("Snapshot position is beyond the score");
    auto next=plan->more();
    if(!next||next->start!=plan->length||next->length<=next->start)
      throw std::runtime_error("Invalid snapshot window");
    plan=std::move(next);
  }
}
inline uint64_t ntp(double unixSeconds){
  double whole=std::floor(unixSeconds);
  return (uint64_t(whole+2208988800.)<<32)+uint64_t((unixSeconds-whole)*4294967296.);
}
// Keep the same rounded 48 kHz offsets as the private server's atFrame.
// Adding seconds to a wall-clock double first loses sub-sample precision.
inline uint64_t frameTag(double epoch,int64_t frame){
  const int64_t fraction=(frame%48000)*4294967296LL;
  return ntp(epoch)+(uint64_t(frame/48000)<<32)
      +(fraction+(fraction<0?-24000:24000))/48000;
}
// Return an absolute master-beat boundary strictly beyond the send horizon.
// Round to sample frames only after multiplying by the absolute beat.
inline double nextLaunchBeat(double seconds,double bpm,double quantum,int latency){
  if(!(quantum>=1&&bpm>0&&std::isfinite(seconds)))throw std::runtime_error("Invalid launch clock");
  double earliest=(std::max(0.,seconds)+.50+latency/48000.)*bpm/60.;
  return (std::floor(earliest/quantum)+1)*quantum;
}
struct Timeline {
  std::shared_ptr<const Plan> plan;
  size_t next=0;
  uint32_t transient=100000000;
  int64_t horizon=INT64_MIN;
  explicit Timeline(std::shared_ptr<const Plan> p):plan(std::move(p)){}
  size_t after(const Plan& p,int64_t frame)const{
    return std::upper_bound(p.cues.begin(),p.cues.end(),frame,[](auto f,const Cue &c){return f<c.frame;})-p.cues.begin();
  }
  void rewindTo(int64_t frame){horizon=frame-1;next=after(*plan,horizon);}
  // Never change an already dispatched node graph or recording allocation.
  bool replace(std::shared_ptr<const Plan> fresh){
    // Later windows omit group creation cues. Compare the persistent layout too.
    if(plan->groupLanes!=fresh->groupLanes||plan->laneSynths!=fresh->laneSynths||
       plan->returnPorts!=fresh->returnPorts||plan->returnSynths!=fresh->returnSynths||plan->returnSetup!=fresh->returnSetup)return false;
    if(plan->start!=fresh->start||plan->latency!=fresh->latency||plan->setup.size()!=fresh->setup.size())return false;
    for(size_t i=0;i<plan->setup.size();++i)
      if(plan->setup[i].bytes!=fresh->setup[i].bytes)return false;
    size_t past=after(*fresh,horizon),j=0;
    for(size_t i=0;i<next;++i){
      auto &old=plan->cues[i];
      if(!old.structural)continue;
      while(j<past&&!fresh->cues[j].structural)++j;
      if(j==past||old.frame!=fresh->cues[j].frame)return false;
      auto &replacement=fresh->cues[j];
      if(old.identity!=replacement.identity)return false;
      if(old.identity.empty()&&old.message.bytes!=replacement.message.bytes)return false;
      ++j;
    }
    while(j<past)if(fresh->cues[j++].structural)return false;
    plan=std::move(fresh);next=past;
    return true;
  }
  // Replay a previously accepted replacement at its original send boundary.
  // Splice authored, recompiled cues only. Node IDs are assigned by pump().
  static void retainPlayed(const std::shared_ptr<Plan>& before,
                           const std::shared_ptr<Plan>& after,int64_t cut,const std::vector<Packet>* rebuildPrefix=nullptr){
    if(cut<=0||cut>=before->length||cut>=after->length||before->block!=after->block||
       before->start!=after->start||cut<before->start||before->imports!=after->imports)
      throw std::runtime_error("Invalid live song boundary");
    Timeline check(before);
    check.rewindTo(cut);
    const auto oldEnd=check.next;
    std::vector<Cue> install;
    auto &cues=after->cues;
    size_t end=check.after(*after,cut-1);
    if(rebuildPrefix){
      // Regenerate the original atomic reset from compiled score data.
      // A warm private replay must reinstate its mute in that same block.
      if(before->setup.size()!=after->setup.size()||before->latency!=after->latency||
         (after->warmUntil&&after->recoveryGate.empty()))
        throw std::runtime_error("Incompatible live rebuild");
      for(size_t i=0;i<after->setup.size();++i)
        if(before->setup[i].bytes!=after->setup[i].bytes)throw std::runtime_error("Rebuild setup changed");
      size_t bytes=16;
      auto add=[&](const Packet& p){
        bytes+=4+p.bytes.size();
        if(bytes>8192)throw std::runtime_error("Recovery rebuild exceeds one bundle");
        install.push_back({cut,p,true,0,{},true});
      };
      Packet clear;clear.text("/g_freeAll");clear.text(",i");clear.integer(0);add(clear);
      for(auto &p:after->recoveryGate)add(p);
      for(auto &p:*rebuildPrefix)add(p);
      for(size_t i=0;i<end;++i)
        if(cues[i].frame>=after->start&&cues[i].restore)add(cues[i].message);
    }else if(!check.replace(after))throw std::runtime_error("Live song graph changed during recovery");
    cues.erase(cues.begin(),cues.begin()+end);
    cues.insert(cues.begin(),install.begin(),install.end());
    cues.insert(cues.begin(),std::make_move_iterator(before->cues.begin()),
                std::make_move_iterator(before->cues.begin()+oldEnd));
    after->memory=std::max(before->memory,after->memory);
  }
  // A structural edit was compiled from beat zero on the planning worker.
  // Reset only this performance and install its graph in ONE timestamped
  // bundle. Refuse the edit before dispatch if the whole change cannot fit.
  template<class Send>bool rebuild(const std::shared_ptr<const Plan>&fresh,double epoch,Send send,size_t prefixBytes=0){
    if(!fresh->recompiled||horizon<0||fresh->start!=plan->start||horizon+1>=fresh->length||
       fresh->block!=plan->block||fresh->latency!=plan->latency||fresh->warmUntil||plan->warmUntil||
       fresh->setup.size()!=plan->setup.size())return false;
    for(size_t i=0;i<plan->setup.size();++i)
      if(plan->setup[i].bytes!=fresh->setup[i].bytes)return false;
    int64_t at=horizon+1;
    size_t past=after(*fresh,horizon);
    Packet bundle;bundle.text("#bundle");
    auto tick=frameTag(epoch,at);bundle.integer(tick>>32);bundle.integer(tick);
    Packet clear;clear.text("/g_freeAll");clear.text(",i");clear.integer(0);bundle.append(clear);
    BundleBudget budget{prefixBytes};
    auto append=[&](const Packet&p){
      if(!budget.accept(bundle,p))return false;
      bundle.append(p);return true;
    };
    for(auto &p:fresh->bootstrap)if(!append(p))return false;
    for(size_t i=0;i<past;++i){
      auto &cue=fresh->cues[i];
      if(cue.frame>=fresh->start&&cue.restore&&!append(cue.message))return false;
    }
    send(bundle,at);
    plan=fresh;next=past;
    return true;
  }
  template<class Send>void pump(int64_t through,double epoch,Send send,size_t prefixBytes=0){
    while(next<plan->cues.size()&&plan->cues[next].frame<=through){
      int64_t frame=plan->cues[next].frame;
      Packet bundle;bundle.text("#bundle");
      uint64_t tick=frameTag(epoch,frame);
      bundle.integer(tick>>32);bundle.integer(tick);
      BundleBudget budget{prefixBytes};
      do{
        auto &p=plan->cues[next].message;
        if(p.bytes.size()>8172)throw std::runtime_error("OSC message too large");
        if(!budget.accept(bundle,p)){
          if(bundle.bytes.size()==16)throw std::runtime_error("OSC command exceeds shared packet limit");
          break;
        }
        size_t offset=plan->cues[next].nodeOffset;
        if(offset){
          if(offset+4>p.bytes.size())throw std::runtime_error("Invalid synth node offset");
          Packet tagged=p;
          for(int i=0;i<4;++i)tagged.bytes[offset+i]=uint8_t(transient>>(24-i*8));
          ++transient;
          bundle.append(tagged);
        }else bundle.append(p);
        ++next;
      }while(next<plan->cues.size()&&plan->cues[next].frame==frame);
      send(bundle,frame);
    }
    horizon=std::max(horizon,through);
  }
};
}
