#include "LargeDSP.hpp"
#include "RecordingArena.hpp"
#include "CheckpointFormat.h"
#pragma once
#include "External.hpp"
#include "SharedServer.hpp"
#include "AudioArchive.h"
#include <arpa/inet.h>
#include <poll.h>
#include <unistd.h>
#include <thread>
#include <mutex>
#include <fcntl.h>
#include <sys/stat.h>

// The parent owns the write end. EOF also arrives if it is force-quit.
static int audioHost(){
  NSTask *child=[NSTask new];
  NSString *helper=[NSBundle.mainBundle.resourcePath stringByAppendingPathComponent:@"../Helpers/boustroAudio.app/Contents/MacOS/scsynth"];
  child.executableURL=[NSURL fileURLWithPath:helper];
  NSArray *args=NSProcessInfo.processInfo.arguments;
  child.arguments=[args subarrayWithRange:NSMakeRange(2,args.count-2)];
  child.standardInput=NSFileHandle.fileHandleWithNullDevice;
  if(![child launchAndReturnError:nil])return 1;
  pollfd p{STDIN_FILENO,POLLIN,0};
  while(child.running){
    int n=poll(&p,1,30);
    if(n>0||(n<0&&errno!=EINTR)){
      // Only the test harness can request an abrupt loss of its own child.
      char marker=0;
      if((p.revents&POLLIN)&&getenv("BOUSTRO_RECOVERY_TEST")&&
         read(STDIN_FILENO,&marker,1)==1&&marker=='!'&&child.running)
        kill(child.processIdentifier,SIGKILL);
      else [child terminate];
      break;
    }
  }
  [child waitUntilExit];
  return child.terminationStatus;
}

namespace score {
inline double monotonic(){
  return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count();
}
inline double wall(){
  return std::chrono::duration<double>(std::chrono::system_clock::now().time_since_epoch()).count();
}
#include "UnitJournal.h"
struct Server {
  std::shared_ptr<recording::Arena> recordingMemory;
  std::shared_ptr<UnitJournal> journal;
  bool notified=false;
  std::vector<int> installed;
  bool allocating=false;
  unsigned growthToken=0x42000000;
  size_t growthNext=0;
  // The sync travels in the same datagram as the requests. A lost
  // allocation packet therefore cannot masquerade as a completed batch.
  void sendGrowth(){
    Packet batch;batch.text("#bundle");batch.integer(0);batch.integer(1);
    const auto end=std::min(installed.size(),growthNext+64);
    for(;growthNext<end;++growthNext){
      int id=shared?space.buf(int(growthNext)):int(growthNext);
      Packet alloc;alloc.text("/b_alloc");alloc.text(",iii");
      alloc.integer(id);alloc.integer(installed[growthNext]/2);alloc.integer(2);
      batch.append(alloc);
      if(shared)allocated.push_back(id);
    }
    growthToken=0x42000000|((growthToken+1)&0xffffff);
    Packet fence;fence.text("/sync");fence.text(",i");fence.integer(growthToken);
    batch.append(fence);send(batch);
  }
  // The live scheduler initiates growth as soon as the next window is
  // compiled. A /sync reply fences the allocations without blocking audio.
  void extend(const Plan &plan){
    auto sizes=bufferSizes(plan);
    for(size_t i=0;i<std::min(sizes.size(),installed.size());++i)
      if(sizes[i]!=installed[i])throw std::runtime_error("A live buffer changed capacity");
    if(sizes.size()<=installed.size())return;
    if(shared)space.buf(int(sizes.size()-1));
    if(allocating)throw std::runtime_error("Overlapping recording allocations");
    growthNext=installed.size();
    installed=std::move(sizes);
    allocating=true;
    sendGrowth();
  }
  void extendStaged(const Plan &plan){
    extend(plan);
    auto deadline=monotonic()+5;
    while(allocating){
      if(monotonic()>deadline)throw std::runtime_error("Recording allocation timeout");
      reply("",10);
    }
  }
  int lease=-1;
  static constexpr int tailProbe=67108862;
  int quietPeaks=0;
  bool measuredEnergy=false;
  bool watching=false;int probeCount=0;
  bool pollLease()const{
    pollfd p{lease,POLLOUT,0};
    return poll(&p,1,0)>=0&&!(p.revents&(POLLERR|POLLHUP|POLLNVAL));
  }
  int fd=-1;
  std::atomic<int>* starts=nullptr;
  std::atomic<int>* reports=nullptr;
  std::atomic<float> *left=nullptr,*right=nullptr;
  NSTask *task=nil;
  NSPipe *lifetime=nil;
  Server()=default;
  Server(const Server&)=delete;
  #include "SharedConnection.inc"
  ~Server(){
    disconnectShared();
    if(lease>=0)close(lease);
    if(fd>=0)close(fd);
    if(task.running){[lifetime.fileHandleForWriting closeFile];[task waitUntilExit];}
  }
  void send(const Packet &p){
    if(::send(fd,p.bytes.data(),p.bytes.size(),0)!=ssize_t(p.bytes.size()))
      throw std::runtime_error(std::string("SuperCollider send failed · ")+strerror(errno));
  }
  void command(const char *name){
    Packet p;p.text(name);p.text(",");send(p);
  }
  bool reply(const char *name,int ms,int syncToken=-1){
    pollfd poller{fd,POLLIN,0};
    double deadline=monotonic()+ms/1000.;
    while(poll(&poller,1,ms)>0){
      char data[4097]={};
      auto n=recv(fd,data,4096,0);
      if(n<1)return false;
      if(allocating&&n==16&&!strcmp(data,"/synced")){
        uint32_t token;memcpy(&token,data+12,4);
        if(ntohl(token)==growthToken){
          if(growthNext<installed.size())sendGrowth();
          else allocating=false;
          continue;
        }
      }
      if(!strcmp(data,"/fail")){
        std::string reason;
        for(int i=0;i<n;i++)reason+=data[i]?data[i]:' ';
        throw std::runtime_error(reason);
      }
      // SendReply is broadcast. Match the probe in our own client partition.
      if(shared&&n==36&&!strcmp(data,"/boustroPhase")){
        SharedSpace::Reader r{(const uint8_t*)data,(const uint8_t*)data+n};
        r.text();
        if(r.text()==",iif"&&r.word()==unsigned(space.base+997)){
          r.word();float offset=r.real();
          if(std::isfinite(offset)&&offset>=0&&offset<65536)measuredPhase=int(offset);
        }
      }
      if(journal&&!strcmp(data,"/boustroUnit"))journal->receive(data,int(n));
      if(watching&&reports&&!strcmp(data,"/boustroTail")&&probeCount++%40==0)
        NSLog(@"Tail packet %zd bytes, quiet windows %d",n,quietPeaks);
      if(watching&&n==40&&!strcmp(data,"/boustroTail")){
        uint32_t id;memcpy(&id,data+24,4);
        if(ntohl(id)==unsigned(shared?space.node(tailProbe):tailProbe)){
          bool silent=true;
          for(int offset:{32,36}){
            uint32_t bits;memcpy(&bits,data+offset,4);bits=ntohl(bits);
            float value;memcpy(&value,&bits,4);
            if(!std::isfinite(value)||fabs(value)>=1e-5f)silent=false;
          }
          if(!silent)measuredEnergy=true;
          quietPeaks=silent?quietPeaks+1:0;
        }
      }
      if(reports&&n>=40&&!strcmp(data,"/boustroMeter")){
        uint32_t sender;memcpy(&sender,data+24,4);
        if(shared&&(ntohl(sender)>>26)!=(unsigned(space.base)>>26))continue;
        auto peak=[&](int off,std::atomic<float>* field){
          uint32_t u;memcpy(&u,data+n-off,4);u=ntohl(u);float value;memcpy(&value,&u,4);
          if(!std::isfinite(value))throw std::runtime_error("Nonfinite output");
          *field=std::max(value,field->load());
        };
        peak(8,left);peak(4,right);++*reports;
      }
      if(starts&&!strcmp(data,"/n_go"))++*starts;
      if(syncToken>=0&&!strcmp(data,"/synced")){
        uint32_t token=0;
        if(n==16)memcpy(&token,data+12,4);
        if(n!=16||ntohl(token)!=unsigned(syncToken)){
          ms=int((deadline-monotonic())*1000);
          if(ms<=0)return false;
          continue;
        }
      }
      if(!strcmp(data,name)){if(shared||!strcmp(name,"/b_setn")||!strcmp(name,"/n_set"))response.assign(data,data+n);return true;}
      ms=std::max(0,int((deadline-monotonic())*1000));
    }
    return false;
  }
  // Both slots belong to this performance, in distinct /notify partitions
  // of the same local server. SC's copy generator counts stereo frames.
  static Packet copyCommand(int from,int to,int frames){
    if(from<0||to<0||from==to||frames<=0)throw std::runtime_error("Invalid shared recording copy");
    Packet p;p.text("/b_gen");p.text(",isiiii");p.integer(to);p.text("copy");
    p.integer(0);p.integer(from);p.integer(0);p.integer(frames);
    return p;
  }
  void copyFrames(int from,int to,int frames){
    send(copyCommand(from,to,frames));syncShared();
  }
  // A single datagram carries both commands and their completion fence.
  // Match replies on this worker's socket, even after an earlier sync.
  int bankToken=700000;
  template<class Make>
  void bankCommands(const std::vector<int>& ids,Make make){
    Packet batch;
    int queued=0,frames=0;
    auto flush=[&]{
      if(!queued)return;
      if(bankToken==INT_MAX)bankToken=700000;
      Packet fence;fence.text("/sync");fence.text(",i");fence.integer(++bankToken);
      batch.append(fence);send(batch);
      if(!reply("/synced",3000,bankToken))throw std::runtime_error("Recording batch timed out");
      batch.bytes.clear();queued=frames=0;
    };
    for(int id:ids){
      int count=0;
      auto command=make(id,count);
      if(queued&&(queued>=bankBatchSlots||frames+count>bankBatchFrames))flush();
      if(!queued){batch.text("#bundle");batch.integer(0);batch.integer(1);}
      batch.append(command);++queued;frames+=count;
    }
    flush();
  }
  void runNodes(bool active){
    Packet p;p.text("/n_run");p.text(",ii");p.integer(0);p.integer(active);dispatch(p);
  }
  void start(const Plan &plan,std::atomic<bool>&stop){
    sockaddr_in addr{};addr.sin_family=AF_INET;addr.sin_addr.s_addr=htonl(INADDR_LOOPBACK);
    int probe=socket(AF_INET,SOCK_DGRAM,0);
    socklen_t size=sizeof(addr);
    bool good=probe>=0&&bind(probe,(sockaddr*)&addr,size)==0&&getsockname(probe,(sockaddr*)&addr,&size)==0;
    if(probe>=0)close(probe);
    if(!good)throw std::runtime_error("No local OSC port");
    fd=socket(AF_INET,SOCK_DGRAM,0);
    if(fd<0||connect(fd,(sockaddr*)&addr,size))throw std::runtime_error("Cannot connect to audio server");
    NSString *helper=[NSBundle.mainBundle.resourcePath stringByAppendingPathComponent:@"../Helpers/boustroAudio.app/Contents"];
    task=[NSTask new];
    task.executableURL=NSBundle.mainBundle.executableURL;
    lifetime=[NSPipe pipe];task.standardInput=lifetime;
    task.arguments=@[@"--audio-host",@"-b",@(recording::Arena::count).stringValue,@"-u",@(ntohs(addr.sin_port)).stringValue,@"-B",@"127.0.0.1",@"-i",@"0",@"-o",@"2",@"-D",@"0",@"-m",@(plan.memory).stringValue,@"-a",@"4096",@"-c",@"16384",@"-w",@"256",@"-z",@(plan.block).stringValue,@"-U",[helper stringByAppendingPathComponent:@"Resources/plugins"]];
    NSString *testDevice=NSProcessInfo.processInfo.environment[@"BOUSTRO_METER_DEVICE"];
    if(testDevice.length&&[NSProcessInfo.processInfo.arguments containsObject:@"--test-meter"]&&
       [NSProcessInfo.processInfo.arguments containsObject:@"--check"])
      task.arguments=[task.arguments arrayByAddingObjectsFromArray:@[@"-H",testDevice]];
    if(journal)journal->configureImports(plan);
    if(journal)journal->prepare(task,plan.unitArchive.has_value()?std::any_cast<NSDictionary*>(plan.unitArchive):nil);
    if(journal&&!plan.priorTakes.empty()){
      auto memory=std::make_shared<recording::Arena>();
      if(memory->open()){
        NSMutableDictionary *env=[(task.environment?:NSProcessInfo.processInfo.environment) mutableCopy];
        env[@"BOUSTRO_RECORDING_BANK"]=@(memory->name);
        task.environment=env;
        recordingMemory=memory;
      }
    }
    if(![task launchAndReturnError:nil])throw std::runtime_error("Cannot launch scsynth");
    double deadline=monotonic()+7;
    while(!stop){
      if(!task.running||monotonic()>deadline)throw std::runtime_error("Audio server did not start");
      Packet p;p.text("/status");p.text(",");
      ::send(fd,p.bytes.data(),p.bytes.size(),0);
      if(reply("/status.reply",35))break;
    }
    if(stop)return;
    if(journal)journal->large.unlinkName();
    if(recordingMemory)recordingMemory->detach();
    if(starts||journal){
      Packet p;p.text("/notify");p.text(",i");p.integer(1);send(p);
      if(!reply("/done",1500))throw std::runtime_error("Missing server notifications");
      notified=true;
    }
    if(journal)journal->setup(*this,plan.unitArchive.has_value()?std::any_cast<NSDictionary*>(plan.unitArchive):nil);
    int serial=0,queued=0;
    Packet batch;
    auto flush=[&](){
      if(!queued)return;
      send(batch);
      Packet sync;sync.text("/sync");sync.text(",i");sync.integer(++serial);send(sync);
      double until=monotonic()+4;
      while(!stop&&!reply("/synced",20,serial))
        if(!task.running||monotonic()>until)throw std::runtime_error("SynthDef or buffer setup timed out");
      batch.bytes.clear();queued=0;
    };
    for(auto &p:plan.setup){
      if(stop)return;
      if(queued&&(queued>=16||batch.bytes.size()+p.bytes.size()+4>8192))flush();
      if(!queued){batch.text("#bundle");batch.integer(0);batch.integer(1);}
      batch.append(p);++queued;
    }
    flush();
  }
};
struct Transport {
  std::shared_ptr<UnitJournal> currentBank=std::make_shared<UnitJournal>();
  std::shared_ptr<UnitJournal> bank(){return std::atomic_load(&currentBank);}
  std::atomic<bool> stop{false},pause{false},ready{false},done{false};
  std::atomic<double> seconds{0};
  std::atomic<int> parkedSocket{-1},parkedLease{-1};
  std::atomic<int64_t> parkedFrame{0};
  std::atomic<int> tailReports{0},retiredTails{0};
  std::atomic<int> ringingCount{0};
  std::atomic<unsigned> outgoingSeed{0};
  std::shared_ptr<UnitJournal> measuredTail,replayOutgoing;
  std::shared_ptr<UnitJournal> chainProbe[2];
  void observeTail(std::shared_ptr<UnitJournal> probe){
    measuredTail=probe;
    if([NSProcessInfo.processInfo.arguments containsObject:@"--chain-test"]){
      auto index=std::atomic_load(&chainProbe[0])?1:0;
      std::atomic_store(&chainProbe[index],probe);
    }
  }
  int64_t lostFrame=-1; // consumed only after done
  std::atomic<bool> testServerExit{false},serverLost{false};
  std::atomic<float> tailL{0},tailR{0};
  struct Tail {std::shared_ptr<Server> server;};
  std::vector<Tail> tails;
  // The failed scheduler has published done. Keep the still-running wet
  // servers and rebind every callback before the next scheduler starts.
  void inheritTails(Transport *old){
    if(!old||!old->done||!old->serverLost)return;
    tails=std::move(old->tails);measuredTail=old->measuredTail;
    for(auto &tail:tails){
      auto &s=*tail.server;
      if(s.starts)s.starts=&starts;
      if(s.reports){s.reports=&tailReports;s.left=&tailL;s.right=&tailR;}
    }
  }
  Output output;
  std::shared_ptr<Server> negotiated;
  NSArray *recordings=nil;
  std::shared_ptr<AudioArchive> download;
  std::atomic<bool> capturing{false},parking{false},suspended{false};
  std::atomic<int> blockPhase{-1};
  std::atomic<int> heldTransfers{0},splitTransfers{0};
  std::atomic<int> dropped{0};
  std::atomic<int> starts{0},reports{0};
  std::atomic<float> left{0},right{0};
  std::atomic<int> late{0},revision{0},retainedRevision{0},rebuiltRevision{0},swappedRevision{0};
  std::atomic<int64_t> changeAt{0};
  std::mutex lock;
  std::shared_ptr<const Plan> pending,active;
  struct Ahead {
    std::shared_ptr<const Plan> result;
    std::string error;
    std::atomic<bool> ready{false};
    bool requested=false;
  };
  std::shared_ptr<Ahead> prepare(std::shared_ptr<const Plan> p){
    std::atomic_store(&active,p);
    if(!p->more)return {};
    auto ahead=std::make_shared<Ahead>();
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED,0),^{
      @autoreleasepool{
        @try{
          try{ahead->result=p->more();}
          catch(const std::exception &e){ahead->error=e.what();}
        }@catch(NSException *e){ahead->error=e.reason.UTF8String;}
        ahead->ready=true;
      }
    });
    return ahead;
  }
  int requested=0;
  int64_t requestedLaunch=0;
  std::string error;
  void edit(std::shared_ptr<const Plan> update,int id,int64_t launch=0){
    std::lock_guard<std::mutex> guard(lock);
    requested=id;requestedLaunch=launch;pending=std::move(update);
  }
  struct Replacement {
    std::shared_ptr<Server> server;
    std::shared_ptr<Plan> plan;
    int serial;
    std::unique_ptr<Plan> deferredAudio;
    SharedResume resumeWire;
    std::vector<int> sharedSources;
    std::vector<BankPrefix> prefixes;
    std::atomic<bool> copied{false},destinationLost{false};
    bool archiveComplete=false;
    std::map<int,std::shared_ptr<BankFile>> cutFiles;
    bool crashTest=false,crashSent=false,dualCrash=false;
    std::string copyError;
  };
  std::shared_ptr<Replacement> replacement;
  std::atomic<int> switches{0},latest{0},transfers{0};
  std::atomic<int> delayedTestRevision{0};
  struct Source {
    sockaddr_in endpoint{};
    SharedSpace space;
    std::weak_ptr<recording::Arena> bankMemory;
    std::shared_ptr<const Plan> layout;
  };
  std::shared_ptr<Source> source;
  struct SharedCheckpoint {
    bool atCut=false,reported=false;
    int token=0,revision=0;
    int64_t frame=0;
    std::shared_ptr<const Plan> plan;
    std::vector<std::string> keys;
    NSArray *samples=nil;
    std::atomic<bool> complete{false},cancel{false};
    int prefixFrames(size_t slot,int words)const{
      auto &key=keys.at(slot);
      if(key.empty())return 0;
      auto a=key.rfind('@'),b=key.rfind('/');
      if(a==key.npos||b==key.npos||a>=b)throw std::runtime_error("Shared take key");
      int64_t start=std::stoll(key.substr(a+1,b-a-1)),length=std::stoll(key.substr(b+1));
      auto frames=std::min(length,frame-start);
      if(frames<1||frames>words/2-1)throw std::runtime_error("Shared take extent");
      return int(frames)+1;
    }
    NSArray *expand(const Plan &layout)const{
      auto sizes=bufferSizes(layout);
      if(samples.count!=sizes.size()||layout.takesAt(frame-1)!=keys)
        throw std::runtime_error("Shared recording layout changed");
      NSMutableArray *bank=[NSMutableArray array];
      for(size_t i=0;i<sizes.size();++i){
        NSData *pcm=samples[i];
        if(pcm.length>4ULL*sizes[i])throw std::runtime_error("Shared recording exceeds slot");
        NSMutableData *full=[pcm mutableCopy];
        [full setLength:4ULL*sizes[i]];
        [bank addObject:[full base64EncodedStringWithOptions:0]];
      }
      return [bank copy];
    }
  };
  std::shared_ptr<SharedCheckpoint> sharedSaved,sharedPending,measuredCheckpoint;
  double sharedCheckAt=0;
  // The outgoing group is paused at the edit boundary. Keep it alive
  // until its final samples have been read, even when the new group has
  // already recycled one of the destination slots.
  void checkpointCut(Server &sc,std::shared_ptr<Replacement> edit,
                     std::shared_ptr<Server> old,std::shared_ptr<Source> origin,double when){
    if(!origin||!old||!old->sharedOwner||!sc.sharedOwner||edit->sharedSources.empty())return;
    auto result=std::make_shared<SharedCheckpoint>();
    result->token=sc.sharedOwner->token;result->revision=edit->serial;
    result->plan=edit->plan;result->frame=edit->plan->resume;result->atCut=true;
    result->keys=edit->plan->takesAt(result->frame-1);
    if(result->keys.size()!=edit->sharedSources.size())return;
    if(sharedPending)sharedPending->cancel=true;
    sharedPending=result;
    sc.sharedOwner->reading=std::shared_ptr<std::atomic<bool>>(result,&result->cancel);
    auto prior=sharedSaved;
    const bool denyCutWrite=sc.reports&&getenv("BOUSTRO_TEST_DENY_CUT_WRITE");
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_UTILITY,0),^{
      @autoreleasepool{
        try{
          while(monotonic()<when+.05||(!edit->prefixes.empty()&&!edit->copied.load())){
            if(result->cancel||monotonic()>when+30)throw std::runtime_error("Shared cut cancelled");
            std::this_thread::sleep_for(std::chrono::milliseconds(4));
          }
          if(result->cancel||!edit->copyError.empty())throw std::runtime_error("Shared transfer failed");
          Server reader;reader.shared=true;reader.space=origin->space;
          reader.fd=socket(AF_INET,SOCK_DGRAM,0);
          if(reader.fd<0||connect(reader.fd,(sockaddr*)&origin->endpoint,sizeof(origin->endpoint)))
            throw std::runtime_error("Cannot read shared cut");
          Server::SharedOwner witness;
          witness.token=old->sharedOwner->token;witness.init(reader.fd,reader.space.base+995);
          if(!witness.verify())throw std::runtime_error("Outgoing session changed");
          auto sizes=bufferSizes(*result->plan);
          NSMutableArray *saved=[NSMutableArray array];
          bool useFiles=true;
          const auto deadline=std::chrono::steady_clock::now()+std::chrono::seconds(30);
          for(size_t i=0;i<result->keys.size();++i){
            if(result->cancel)throw std::runtime_error("Shared cut cancelled");
            int from=edit->sharedSources.at(i),frames=result->prefixFrames(i,sizes.at(i));
            if(!frames||from<0){[saved addObject:[NSData data]];continue;}
            if([NSProcessInfo.processInfo.arguments containsObject:@"--early-trim"]&&
               NSProcessInfo.processInfo.environment[@"BOUSTRO_TEST_TAKE"]&&
               result->keys[i].find("liveTake@581538/")==0){
              BankFile original;
              int count=int(result->frame-581538);
              NSData *encoded=[[NSData alloc] initWithBase64EncodedString:
                original.read(reader,reader.space.buf(from),2*(count+1)) options:0];
              NSMutableData *raw=[encoded mutableCopy];
              BankFile::swap32((uint8_t*)raw.mutableBytes,raw.length);
              [raw writeToFile:NSProcessInfo.processInfo.environment[@"BOUSTRO_TEST_TAKE"] atomically:YES];
            }
            NSData *prefix=nil;
            if(prior&&prior->token==witness.token&&size_t(from)<prior->keys.size()&&
               prior->keys[from]==result->keys[i])prefix=prior->samples[from];
            if(prefix.length==8ULL*frames){[saved addObject:prefix];continue;}
            NSData *part=nil;
            if(useFiles){
              try{
                BankFile file;
                if(denyCutWrite)rmdir(file.dir);
                NSString *pcm=file.read(reader,reader.space.buf(from),frames*2);
                part=[[NSData alloc] initWithBase64EncodedString:pcm options:0];
              }catch(const std::runtime_error&){
                // The old bank is immutable. This dedicated socket accepts only
                // /b_setn replies on the fallback path, never stale /synced.
                if(result->cancel||!witness.verify())throw;
                useFiles=false;
                if(denyCutWrite)NSLog(@"Reading shared cut via OSC");
              }
            }
            if(!part){
              NSMutableData *data=prefix&&prefix.length<8ULL*frames?
                [prefix mutableCopy]:[NSMutableData data];
              downloadRange(reader,reader.space.buf(from),int(data.length/4),frames*2,data,result->cancel,deadline);
              part=[data copy];
            }
            if(part.length!=8ULL*frames)throw std::runtime_error("Incomplete shared cut");
            [saved addObject:part];
          }
          if(!result->cancel&&witness.verify())result->samples=[saved copy];
        }catch(const std::exception&){/* Try the periodic checkpoint instead. */}
        result->complete=true;
      }
    });
  }
  void checkpointShared(Server &sc,const std::shared_ptr<const Plan>&plan,int64_t now){
    if(!sc.sharedOwner||plan->priorTakes.empty())return;
    int identity=sc.sharedOwner->token;
    if(sharedPending){
      if(!sharedPending->complete)return;
      if(sc.reports&&sharedPending->atCut&&sharedPending->samples&&
         [NSProcessInfo.processInfo.arguments containsObject:@"--delay-checkpoint-ack"]){
        if(!sharedPending->reported){
          sharedPending->reported=true;
          NSLog(@"Shared pending checkpoint %lld · %lu slots",sharedPending->frame,sharedPending->samples.count);
        }
        return;
      }
      auto result=std::move(sharedPending);
      if(result->samples&&!result->cancel&&identity==result->token&&result->revision==revision&&
         (result->atCut||(result->plan==plan&&plan->checkpointIntact(result->keys,now+2048)))){
        sharedSaved=result;
        if(sc.reports&&!measuredCheckpoint&&getenv("BOUSTRO_COMPARE_GROWTH")&&
           result->frame>=60000&&result->frame<160000)measuredCheckpoint=result;
        if(sc.reports&&result->atCut)NSLog(@"Shared cut checkpoint %lld · %lu slots",result->frame,result->samples.count);
        if(sc.reports)NSLog(@"Shared checkpoint %lld · %lu slots",result->frame,result->samples.count);
      }
    }
    if(monotonic()<sharedCheckAt)return;
    sharedCheckAt=monotonic()+.65;
    int64_t frame=now-7200;
    if(frame<=std::max(plan->start,plan->resume)||now+2048>=plan->length)return;
    auto job=std::make_shared<SharedCheckpoint>();
    job->keys=plan->takesAt(frame-1);
    if(!plan->checkpointIntact(job->keys,now+2048))return;
    auto origin=std::atomic_load(&source);
    if(!origin)return;
    job->frame=frame;job->plan=plan;job->token=identity;job->revision=revision.load();
    auto previous=sharedSaved;
    sharedPending=job;
    sc.sharedOwner->reading=std::shared_ptr<std::atomic<bool>>(job,&job->cancel);
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_UTILITY,0),^{
      @autoreleasepool{
        try{
          Server reader;reader.shared=true;reader.space=origin->space;
          reader.fd=socket(AF_INET,SOCK_DGRAM,0);
          if(reader.fd<0||connect(reader.fd,(sockaddr*)&origin->endpoint,sizeof(origin->endpoint)))
            throw std::runtime_error("Cannot read shared checkpoint");
          Server::SharedOwner witness;
          witness.token=identity;witness.init(reader.fd,reader.space.base+995);
          if(!witness.verify())throw std::runtime_error("Checkpoint source changed");
          NSMutableArray *samples=[NSMutableArray array];
          auto deadline=std::chrono::steady_clock::now()+std::chrono::seconds(30);
          auto sizes=bufferSizes(*job->plan);
          if(job->keys.size()!=sizes.size())throw std::runtime_error("Shared checkpoint size");
          for(size_t i=0;i<sizes.size();++i){
            if(job->cancel)throw std::runtime_error("Shared checkpoint cancelled");
            auto &key=job->keys[i];
            if(key.empty()){[samples addObject:[NSData data]];continue;}
            int words=2*job->prefixFrames(i,sizes[i]);
            NSData *saved=nil;
            if(previous&&previous->token==identity&&i<previous->keys.size()&&previous->keys[i]==key)
              saved=previous->samples[i];
            if(saved.length==4ULL*words){[samples addObject:saved];continue;}
            NSMutableData *data=saved?[saved mutableCopy]:[NSMutableData data];
            downloadRange(reader,reader.space.buf(int(i)),int(data.length/4),words,data,job->cancel,deadline);
            [samples addObject:data];
          }
          if(!job->cancel&&witness.verify())job->samples=[samples copy];
        }catch(const std::exception&){/* Keep the last verified checkpoint. */}
        job->complete=true;
      }
    });
  }
  void publish(Server &server,std::shared_ptr<const Plan> layout){
    auto s=std::make_shared<Source>();socklen_t size=sizeof(s->endpoint);
    if(getpeername(server.fd,(sockaddr*)&s->endpoint,&size))return;
    s->space=server.space;s->layout=layout;s->bankMemory=server.recordingMemory;
    std::atomic_store(&source,s);
  }
  // The old server stays audible during all allocation, graph creation and
  // verification. Never load or free a buffer in a running client's partition.
  std::shared_ptr<Replacement> stage(std::shared_ptr<Plan> first,int serial){
    if(output.silent||pause||stop||done)
      throw std::runtime_error("Running transport required");
    auto next=std::make_shared<Server>();
    if([NSProcessInfo.processInfo.arguments containsObject:@"--test-live"])next->starts=&starts;
    if([NSProcessInfo.processInfo.arguments containsObject:@"--test-meter"]){
      next->reports=&reports;next->left=&left;next->right=&right;
    }
    if(!output.sharedPort)next->journal=std::make_shared<UnitJournal>();
    if(output.sharedPort)next->connectShared(*first,output.sharedPort,stop);else next->start(*first,stop);
    if(stop||done)throw std::runtime_error("Performance stopped");
    next->installed=bufferSizes(*first);
    next->runNodes(false);next->syncShared();
    // Read independently so the scheduler retains its own server replies.
    auto old=std::atomic_load(&source);
    if(old&&[NSProcessInfo.processInfo.arguments containsObject:@"--switch-test"])
      NSLog(@"Bank layout %zu to %zu, keys %zu to %zu",bufferSizes(*old->layout).size(),bufferSizes(*first).size(),old->layout->captureKeys.size(),first->captureKeys.size());
    auto current=std::atomic_load(&active);
    NSArray *handoff=nil;
    int64_t cut=0;
    int phase=std::max(0,blockPhase.load());
    auto aligned=[phase](int64_t frame,int block){return ((frame+phase+block-1)/block)*block-phase;};
    const bool scenarioMidTake=[NSProcessInfo.processInfo.arguments containsObject:@"--switch-test"]&&
      ([NSProcessInfo.processInfo.arguments containsObject:@"--short-bank"]||
       [NSProcessInfo.processInfo.arguments containsObject:@"--duration-bank"]);
    auto interrupted=[&]{return stop||done||pause||latest!=serial;};
    const double started=monotonic(),initialTime=seconds.load();
    BankProgress progress{int64_t(initialTime*48000.),started};
    auto advanceWindow=[&](auto& window){
      if(interrupted())throw std::runtime_error("Transfer interrupted");
      auto following=window->more();
      if(!following||following->start!=window->length||following->length<=window->length)
        throw std::runtime_error("Invalid transfer window");
      window=std::move(following);
    };
    BankCutSearch alternatives;
    std::vector<int> stagedWrites,sharedSources;
    std::vector<BankPrefix> prefixes;
    auto args=NSProcessInfo.processInfo.arguments;
    double delay=switches&&[args containsObject:@"--check"]?
      ([args containsObject:@"--long-bank"]?31.:[args containsObject:@"--slow-bank"]?6.5:0.):0.;
    if(switches&&[args containsObject:@"--check"]&&[args containsObject:@"--supersede-bank"]&&
       !delayedTestRevision.load()){
      delayedTestRevision=serial;
      delay=31.;
    }
    while(old&&current&&!current->priorTakes.empty()&&!first->priorTakes.empty())@autoreleasepool{
      if(interrupted()){
        if(latest!=serial&&delayedTestRevision==serial)
          NSLog(@"Superseded delayed bank revision %d with %d",serial,latest.load());
        throw std::runtime_error("Transfer interrupted");
      }
      auto now=monotonic();
      if(!progress.advancing(int64_t(seconds.load()*48000.),now))
        throw std::runtime_error("Recording transport stopped advancing");
      if(delay){
        if(now-started<delay){
          std::this_thread::sleep_for(std::chrono::milliseconds(10));
          continue;
        }
        auto advance=seconds.load()-initialTime;
        NSLog(@"Transport advanced %.3fs during slow staging",advance);
        if(advance<delay-.5)throw std::runtime_error("Transport stalled while staging");
        delay=0;
      }
      auto published=std::atomic_load(&source);
      if(!published||published->endpoint.sin_port!=old->endpoint.sin_port||published->space.root!=old->space.root)
        throw std::runtime_error("Recording source changed");
      old=published;
      current=std::atomic_load(&active);
      prefixes.clear();
      // Give a long-running writer a chance to finish on the new server.
      // Both block sizes are powers of two. A common boundary keeps the
      // source and successor recording clocks aligned across FFT changes.
      int alignment=std::max(current->block,first->block);
      // Stage against a moving clock for the entire preparation window.
      // Only an explicit user pause or park may freeze the outgoing graph.
      const auto at=int64_t(seconds.load()*48000.);
      if(current->start>at){
        std::this_thread::sleep_for(std::chrono::milliseconds(20));continue;
      }
      // Each old slot may need one read and each new slot an upload and
      // readback. Allow time for the server's asynchronous disk commands.
      auto stagingLead=bankLead(current->takesAt(at),output.sharedPort!=0);
      const auto earliest=aligned(at+stagingLead,alignment);
      if(scenarioMidTake||alternatives.end<=earliest)alternatives={};
      if(alternatives.pending())alternatives.candidate=std::max<int64_t>(earliest,alternatives.candidate);
      cut=alternatives.pending()?alternatives.candidate:earliest;
      auto outgoing=current;
      while(outgoing->length<cut&&outgoing->more)advanceWindow(outgoing);
      // The short-bank regression must cross a live writer, even when
      // the preferred attack is also the start of the next recording.
      bool exerciseSplit=scenarioMidTake;
      if(!scenarioMidTake&&[NSProcessInfo.processInfo.arguments containsObject:@"--cross-take"]&&
         [NSProcessInfo.processInfo.arguments containsObject:@"--shared-restart"]&&!current->priorTakes.empty()){
        cut=aligned(775385-36000,alignment);
        if(cut<earliest)throw std::runtime_error("Missed cross-take probe");
        while(outgoing->length<=cut&&outgoing->more)advanceWindow(outgoing);
        exerciseSplit=true;
      }else if(exerciseSplit&&[NSProcessInfo.processInfo.arguments containsObject:@"--early-trim"]){
        // First Steps at 104 BPM. The one-beat replay starts on beat 26,
        // across a window boundary from its source on beat 21.
        if(at<610000){std::this_thread::sleep_for(std::chrono::milliseconds(20));continue;}
        cut=aligned(llround(26.5*60*48000/104),alignment);
        if(cut<earliest)throw std::runtime_error("Missed early trim probe");
        while(outgoing->length<=cut&&outgoing->more)advanceWindow(outgoing);
      }else if(exerciseSplit&&[args containsObject:@"--window-bank"]){
        cut=aligned(llround(23.95*60*48000/104),alignment);
        if(cut<earliest)throw std::runtime_error("Missed window boundary probe");
        while(outgoing->length<=cut&&outgoing->more)advanceWindow(outgoing);
      }else if(exerciseSplit){
        auto inside=[&]{
          for(const auto &w:outgoing->writers){
            auto middle=w.start+w.frames/2;
            if(middle>=cut&&middle<outgoing->length){
              cut=aligned(middle,alignment);
              return true;
            }
          }
          return false;
        };
        if(!inside()&&outgoing->more){
          advanceWindow(outgoing);
          if(!inside())throw std::runtime_error("Expected a short-bank writer");
        }
      }
      // Prefer a musical attack within the available window. Starting
      // between notes can otherwise leave the new graph initially silent.
      if(!exerciseSplit&&!alternatives.pending()){
        for(auto &cue:outgoing->cues){
          if(cue.frame<cut||!cue.nodeOffset)continue;
          if(cue.frame-cut<=14400)cut=aligned(cue.frame,alignment);
          break;
        }
      }
      auto target=first;
      while(target->more&&target->length<=cut)advanceWindow(target);
      Server reader;reader.space=old->space;reader.shared=output.sharedPort!=0;
      reader.fd=socket(AF_INET,SOCK_DGRAM,0);
      if(reader.fd<0||connect(reader.fd,(sockaddr*)&old->endpoint,sizeof(old->endpoint)))
        throw std::runtime_error("Cannot read active recording bank");
      auto previous=outgoing->takesAt(cut-1);
      auto revised=target->takesAt(cut-1);
      auto oldSizes=bufferSizes(*old->layout),sizes=bufferSizes(*target);
      if(previous.size()>oldSizes.size()){
        std::this_thread::sleep_for(std::chrono::milliseconds(20));continue;
      }
      next->extendStaged(*target);
      auto sources=captureSources(previous,oldSizes.size(),revised,sizes.size(),cut);
      if([NSProcessInfo.processInfo.arguments containsObject:@"--duration-bank"]){
        for(size_t i=0;i<sources.size();++i)if(sources[i]>=0&&previous[sources[i]]!=revised[i])
          NSLog(@"Duration handoff %s to %s",previous[sources[i]].c_str(),revised[i].c_str());
      }
      const bool checkRetired=[NSProcessInfo.processInfo.arguments containsObject:@"--retire-bank"];
      if(checkRetired){
        if(Plan::completed(previous,cut-1)||std::any_of(sources.begin(),sources.end(),[](int id){return id>=0;}))
          throw std::runtime_error("Expected to retire an active take");
      }
      auto readSizes=oldSizes;
      auto pending=pendingSources(previous,revised,sources,at-2048-current->latency,readSizes);
      if(!retainedComplete(previous,pending,at-2048-current->latency)){
        // Only copy into slots whose takes cannot yet be replayed. The
        // recorder writes from cut onward, never into this prefix.
        prefixes=planBankPrefixes(previous,revised,oldSizes,sizes,pending,at-current->latency,cut,output.sharedPort!=0,target.get(),interrupted);
        if(prefixes.empty()){
          if(!exerciseSplit)alternatives.rejected(earliest,cut,alignment);
          if(!alternatives.pending())std::this_thread::sleep_for(std::chrono::milliseconds(20));
          continue;
        }
      }
      // Never read a slot while it is being written. The successor starts
      // with zeroes in those slots and receives only the frozen prefix.
      std::vector<int> deferred;
      for(auto part:prefixes)deferred.push_back(part.from);
      // Slots removed by the edit can also have active writers.
      std::vector<bool> retainedSlots(oldSizes.size());
      for(int id:sources)if(id>=0)retainedSlots.at(id)=true;
      for(size_t i=0;i<previous.size();++i)
        if(!retainedSlots.at(i))deferred.push_back(int(i));
      if(output.sharedPort&&(ntohs(old->endpoint.sin_port)!=output.sharedPort||old->space.root==next->space.root))
        throw std::runtime_error("Shared bank endpoints changed");
      // Fresh /b_alloc slots are silent. On a retry clear only slots
      // touched during the previous attempt, including any stale suffix.
      next->bankCommands(stagedWrites,[&](int id,int &count){
        if(stop||latest!=serial)throw std::runtime_error("Transfer cancelled");
        Packet zero;zero.text("/b_zero");zero.text(",i");
        zero.integer(output.sharedPort?next->space.buf(id):id);
        count=next->installed.at(id)/2;
        return zero;
      });
      stagedWrites.clear();
      std::vector<bool> skip(oldSizes.size());
      for(int id:deferred)skip.at(id)=true;
      std::vector<int> blank;
      for(size_t i=0;i<sources.size();++i){
        int from=sources[i];
        if(from<0||skip.at(from))blank.push_back(int(i));
        else stagedWrites.push_back(int(i));
      }
      if(output.sharedPort){
        if(checkRetired)for(int id:blank){
          BankFile file;
          NSData *audio=[[NSData alloc]initWithBase64EncodedString:file.read(*next,next->space.buf(id),sizes[id]) options:0];
          if(!audio||![audio isEqual:[NSMutableData dataWithLength:4*sizes[id]]])
            throw std::runtime_error("Retired take leaked into new recording");
        }
        // Destination slots are zero-filled by /b_alloc. Do not transfer
        // active writers or unrelated clients through the application.
        next->bankCommands(stagedWrites,[&](int i,int &count){
          if(stop||latest!=serial)throw std::runtime_error("Shared transfer interrupted");
          int from=sources[i];
          int retained=retainedSamples(previous[from],revised[i],oldSizes[from]);
          count=transferFrames(retained,sizes[i]);
          return Server::copyCommand(old->space.buf(from),next->space.buf(i),count);
        });
        if([NSProcessInfo.processInfo.arguments containsObject:@"--switch-test"]){
          for(int i:stagedWrites){
            int from=sources[i];
            int retained=retainedSamples(previous[from],revised[i],oldSizes[from]);
            BankFile file;
            auto length=std::min(retained,sizes[i]);
            NSString *a=file.read(reader,old->space.buf(from),length);
            if(![a isEqual:file.read(*next,next->space.buf(int(i)),length)])
              throw std::runtime_error("Shared slot mismatch");
            if(pending[i]<0&&!Plan::completed({previous[from]},at-current->latency))
              NSLog(@"Verified staged trim during recording %d frames",length/2-1);
          }
        }
      }else{
      NSArray *captured=downloadAudio(reader,*old->layout,stop,true,deferred,readSizes);
      NSMutableArray *pcm=[NSMutableArray arrayWithCapacity:sizes.size()];
      int moved=0;
      for(size_t i=0;i<sizes.size();++i){
        if(stop||latest!=serial)throw std::runtime_error("Superseded transfer");
        int from=sources[i];
        int retained=from<0?0:retainedSamples(previous[from],revised[i],oldSizes[from]);
        if(from>=0&&retained==oldSizes[from]&&retained==sizes[i]){
          [pcm addObject:captured[from]];++moved;
          continue;
        }
        NSMutableData *target=[NSMutableData dataWithLength:4*sizes[i]];
        if(from>=0){
          // Capacity can change independently of this take's duration. Leave
          // the full overlapping stereo region intact, including its last frame.
          NSData *original=[[NSData alloc] initWithBase64EncodedString:captured[from] options:0];
          if(original.length!=4*readSizes[from])throw std::runtime_error("Invalid source audio");
          resizeRecording(target.mutableBytes,sizes[i],original.bytes,retained);
          ++moved;
        }
        [pcm addObject:[target base64EncodedStringWithOptions:0]];
      }
      if(stop||latest!=serial||old!=std::atomic_load(&source))throw std::runtime_error("Superseded transfer");
      uploadAudio(*next,*target,pcm,stop,true,blank);
      if(!output.sharedPort&&![downloadAudio(*next,*target,stop,true) isEqual:pcm])
        throw std::runtime_error("Recording transfer mismatch");
      if([NSProcessInfo.processInfo.arguments containsObject:@"--switch-test"]){

        if([NSProcessInfo.processInfo.arguments containsObject:@"--resize-bank"]){
          bool audible=false;
          for(size_t i=0;i<sources.size();++i){
            NSData *d=[[NSData alloc]initWithBase64EncodedString:pcm[i] options:0];
            auto bytes=(const uint8_t*)d.bytes;
            SharedSpace::Reader r{bytes,bytes+d.length};
            for(int j=0;j<sizes[i];++j){
              auto sample=r.real();
              if(sources[i]<0&&sample!=0)throw std::runtime_error("Unexpected audio in new slot");
              if(fabs(sample)>1e-6)audible=true;
            }
          }
          if(!audible&&prefixes.empty())throw std::runtime_error("No recorded audio retained");
        }
        NSLog(@"Verified recording transfer byte for byte · %d of %zu slots retained",moved,sizes.size());
      }
      handoff=[pcm copy];
      }
      if(cut<=(seconds.load()+.47)*48000.){
        cut=aligned(int64_t(seconds.load()*48000.)+28800,alignment);
        while(outgoing->length<cut&&outgoing->more)advanceWindow(outgoing);
        while(target->length<cut&&target->more)advanceWindow(target);
        if(previous!=outgoing->takesAt(cut-1)||revised!=target->takesAt(cut-1))continue;
        if(!prefixes.empty()){
          // All in-flight slots are still blank on the destination. Move
          // their split point together if staging used the original lead.
          prefixes=planBankPrefixes(previous,revised,oldSizes,sizes,pending,at-current->latency,cut,output.sharedPort!=0,target.get(),interrupted);
          if(prefixes.empty())continue;
        }
      }
      if(output.sharedPort)sharedSources=std::move(sources);
      ++transfers;break;
    }
    if(!cut)cut=std::max<int64_t>(0,llround((seconds.load()+1.25)*48000));
    cut=aligned(cut,first->block);
    std::unique_ptr<Plan> audio;
    // A fully staged bank can still need an in-flight replay. Apply
    // the same phase adjustment as for a split writer.
    if(output.sharedPort&&!sharedSources.empty())audio=std::make_unique<Plan>();
    auto nextPlan=resumePlan(first,cut,interrupted,true,audio.get());
    SharedResume resumeWire;
    if(audio){
      auto pack=[&](const auto &source){
        std::vector<Packet> commands;
        source.resume(cut,commands);
        resumeWire.append(next->space,commands,cut-source.start);
      };
      for(auto &w:audio->writers)pack(w);
      for(auto &r:audio->replays)pack(r);
      if(resumeWire.batches.empty())audio.reset();
    }
    next->extendStaged(*nextPlan);
    Packet batch;
    auto flush=[&](){
      if(batch.bytes.empty())return;
      next->dispatch(batch);next->syncShared();batch.bytes.clear();
    };
    BundleBudget budget{next->shared?next->space.prefix.size():0};
    for(auto &p:nextPlan->bootstrap){
      if(stop||done||pause)throw std::runtime_error("Performance interrupted");
      if(p.bytes.size()>8172)throw std::runtime_error("Oversize DSP command");
      if(!budget.accept(batch,p)){
        flush();budget.extra=0;
        if(!budget.accept(batch,p))throw std::runtime_error("Oversize DSP command");
      }
      if(batch.bytes.empty()){batch.text("#bundle");batch.integer(0);batch.integer(1);}
      batch.append(p);
    }
    flush();
    if(handoff)nextPlan->handoffPCM=handoff;
    nextPlan->recompiled=true;
    auto result=std::make_shared<Replacement>();
    result->server=next;result->plan=nextPlan;result->serial=serial;
    result->deferredAudio=std::move(audio);
    result->resumeWire=std::move(resumeWire);
    result->sharedSources=std::move(sharedSources);
    result->prefixes=std::move(prefixes);
    // Create private destinations on the staging worker before the cut.
    if(!output.sharedPort)for(auto part:result->prefixes)
      result->cutFiles.emplace(part.to,std::make_shared<BankFile>());
    // Bank preparation can outlast the ownership heartbeat. Refresh on
    // this worker before handing the socket to the scheduler.
    if(next->sharedOwner&&!next->sharedOwner->verify())
      throw std::runtime_error("Shared session changed during staging");
    return result;
  }
  static void retire(std::shared_ptr<Server> server){
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_UTILITY,0),^{
      @autoreleasepool{
        // Waiting for scsynth shutdown must never stall the scheduling worker.
        if(server->task.running){
          [server->lifetime.fileHandleForWriting closeFile];
          [server->task waitUntilExit];
        }
      }
    });
  }
  // Cold recovery has no surviving wet process. Run the old score on a
  // separate muted server up to its cut, then let only its returns decay.
  double restoreWet(const Plan &activePlan,double look){
    if(activePlan.wetGraphs.empty()||!tails.empty())return 0;
    if(output.silent||!activePlan.resume||!activePlan.warmUntil)
      throw std::runtime_error("Invalid outgoing graph");
    // Boot every host before starting any clocks. Each graph has a separate
    // node namespace and a distinct interval of dry input on the score clock.
    std::vector<std::shared_ptr<Server>> hosts;
    for(auto &prior:activePlan.wetGraphs){
      if(prior->recoveryGate.empty()||prior->tailInputs.empty())
        throw std::runtime_error("Missing return routing");
      auto wet=std::make_shared<Server>();
      if(!output.sharedPort)wet->journal=std::make_shared<UnitJournal>();
      if([NSProcessInfo.processInfo.arguments containsObject:@"--test-meter"]){
        wet->reports=&tailReports;wet->left=&tailL;wet->right=&tailR;
      }
      if(output.sharedPort)wet->connectShared(*prior,output.sharedPort,stop);
      else wet->start(*prior,stop);
      if(stop)return 0;
      if(prior->resume){
        wet->runNodes(false);wet->syncShared();
        if(prior->handoffPCM.has_value()){
          auto sizes=bufferSizes(*prior);
          NSMutableArray *initial=[std::any_cast<NSArray*>(prior->handoffPCM) mutableCopy];
          while(initial.count<sizes.size())
            [initial addObject:[[NSMutableData dataWithLength:sizes[initial.count]*4] base64EncodedStringWithOptions:0]];
          uploadAudio(*wet,*prior,initial,stop,true);
        }
        for(auto &p:prior->bootstrap){
          if(stop)return 0;
          wet->dispatch(p);
        }
        wet->syncShared();
      }
      hosts.push_back(wet);
    }
    auto first=activePlan.wetGraphs.front();
    double zero=monotonic()+look+(first->latency-activePlan.latency-first->resume)/48000.;
    const auto clockOffset=wall()-monotonic();
    for(size_t n=0;n<hosts.size();++n){
      auto wet=hosts[n];
      auto prior=activePlan.wetGraphs[n];
      int64_t cut=prior->wetCut;
      Timeline history(prior);
      const double base=zero+(activePlan.latency-prior->latency)/48000.;
      const double epoch=clockOffset+base;
      if(prior->resume){
        history.rewindTo(prior->resume);history.transient=prior->resumeTransient;
        Packet run;run.text("/n_run");run.text(",ii");run.integer(0);run.integer(1);
        Packet start;start.text("#bundle");auto stamp=frameTag(epoch,prior->resume);
        start.integer(stamp>>32);start.integer(stamp);start.append(run);wet->dispatch(start);
      }
      auto send=[&](const Packet &p,int64_t at){
        if(monotonic()>=base+at/48000.)throw std::runtime_error("Missed outgoing replay deadline");
        wet->dispatch(p);
      };
      while(!stop){
        double now=monotonic()-base;
        int64_t limit=std::min<int64_t>(cut-1,int64_t((now+look)*48000));
        history.pump(limit,epoch,send,wet->shared?wet->space.prefix.size():0);
        if(limit>=cut-1)break;
        if(!wet->alive())throw std::runtime_error("Outgoing replay server exited");
        if(wet->journal&&wet->journal->whole)wet->journal->drain(480000);
        wet->reply("",0);std::this_thread::sleep_for(std::chrono::milliseconds(3));
      }
      if(stop)return 0;
      auto timed=[&](int64_t frame){
        Packet p;p.text("#bundle");auto stamp=frameTag(epoch,frame);
        p.integer(stamp>>32);p.integer(stamp);return p;
      };
      int64_t end=cut+prior->latency;
      auto close=timed(end);
      for(int id:prior->tailInputs){
        Packet mute;mute.text("/n_run");mute.text(",ii");mute.integer(id);mute.integer(0);close.append(mute);
      }
      send(close,end);
      auto reveal=((activePlan.warmUntil+prior->latency+prior->block-1)/prior->block)*prior->block;
      auto open=timed(reveal);
      Packet gate;gate.text("/n_free");gate.text(",i");gate.integer(901);open.append(gate);
      if(wet->shared){
        Packet priorInput;priorInput.text("/n_free");priorInput.text(",i");priorInput.integer(902);
        open.append(priorInput);
      }
      auto probe=[&](const char *name,int id,int action,int target){
        Packet p;p.text("/s_new");p.text(",siiisf");p.text(name);
        p.integer(id);p.integer(action);p.integer(target);p.text("scratch");p.real(2);open.append(p);
      };
      probe("boustroTailBefore",Server::tailProbe-1,0,0);
      probe(prior->block==1?"boustroTailSingle":"boustroTailAfter",
            Server::tailProbe,prior->monitorNode?2:1,prior->monitorNode);
      send(open,reveal);
      if(wet->journal&&wet->journal->whole)observeTail(wet->journal);
      wet->watching=true;
      tails.push_back({std::move(wet)});
    }
    // An earlier graph can expire before the last replacement starts.
    while(!stop&&monotonic()+look<zero+activePlan.resume/48000.){
      for(auto &tail:tails)tail.server->reply("",0);
      std::this_thread::sleep_for(std::chrono::milliseconds(3));
    }
    return zero;
  }
  void perform(std::shared_ptr<const Plan> plan){
    auto owner=negotiated?std::move(negotiated):std::make_shared<Server>();
    Server &sc=*owner;
    if(!output.sharedPort&&!output.silent)sc.journal=bank();
    if([NSProcessInfo.processInfo.arguments containsObject:@"--test-live"])sc.starts=&starts;
    if([NSProcessInfo.processInfo.arguments containsObject:@"--test-meter"]){
      sc.starts=&starts;sc.reports=&reports;sc.left=&left;sc.right=&right;
    }
    Datagram destination;
    destination.open(output);
    struct SilenceOnExit {
      Datagram &socket;
      const Packet &silence;
      ~SilenceOnExit(){socket.send(silence);}
    } guard{destination,plan->silence};
    auto resetClock=[&]{
          auto *clock=sc.journal->large.bank;
          __atomic_store_n(&clock->requestedOrigin,0,__ATOMIC_RELEASE);
          __atomic_store_n(&clock->reanchor,1,__ATOMIC_RELEASE);
          auto until=monotonic()+2;
          while(__atomic_load_n(&clock->reanchor,__ATOMIC_ACQUIRE)){
            if(stop)throw std::runtime_error("Resume cancelled");
            if(!sc.alive()||monotonic()>until)throw std::runtime_error("Audio resume clock timeout");
            std::this_thread::sleep_for(std::chrono::milliseconds(1));
          }
    };
    bool inherited=plan->inheritedSocket>=0;
    if(inherited){
      sc.journal->configureImports(*plan);
      sc.notified=true;
      if(plan->unitArchive.has_value())sc.journal->seed=[std::any_cast<NSDictionary*>(plan->unitArchive)[@"seed"] unsignedIntValue];
      sc.fd=plan->inheritedSocket;sc.lease=plan->inheritedLease;
      if(!sc.alive()||output.silent||output.sharedPort||!plan->resume)
        throw std::runtime_error("Missing suspended audio host");
      sc.syncShared();
      if(plan->inheritedClock>=0){
        if(!sc.journal->large.inherit(plan->inheritedClock,plan->inheritedToken)){
          close(plan->inheritedClock);
          throw std::runtime_error("Cannot reconnect to the suspended audio clock");
        }
        resetClock();
        if(sc.reports)NSLog(@"Resuming private device at frame %lld",(long long)plan->resume);
      }
    }else if(!output.silent){if(output.sharedPort)sc.connectShared(*plan,output.sharedPort,stop);else sc.start(*plan,stop);}
    if(stop)return;
    bool handoffReplayBank=plan->resume&&plan->warmUntil&&!sc.shared;
    if(recordings.count){
      if(output.silent)throw std::runtime_error("Sample restore requires audio");
      const bool localRestore=plan->sharedRecovery&&sc.shared&&
        !(sc.reports&&getenv("BOUSTRO_TEST_OSC_RECOVERY"));
      uploadAudio(sc,*plan,recordings,stop,handoffReplayBank||localRestore);
      if(plan->sharedRecovery||[NSProcessInfo.processInfo.arguments containsObject:@"--archive-test"]||[NSProcessInfo.processInfo.arguments containsObject:@"--bank-restart"]){
        auto copy=downloadAudio(sc,*plan,stop,localRestore);
        if(![copy isEqual:recordings])throw std::runtime_error("Recording bytes changed during restoration");
        if(plan->sharedRecovery&&[NSProcessInfo.processInfo.arguments containsObject:@"--shared-restart"]){
          bool heard=false;
          for(NSString *item in copy){
            NSData *pcm=[[NSData alloc] initWithBase64EncodedString:item options:0];
            const auto *start=(const uint8_t*)pcm.bytes;
            if(pcm.length>8&&std::any_of(start+8,start+pcm.length,[](auto x){return x!=0;}))heard=true;
          }
          if(!heard)throw std::runtime_error("Shared recovery test restored silent samples");
        }
        NSLog(@"Verified %lu restored buffers byte for byte",(unsigned long)copy.count);
      }
    }
    if(sc.sharedOwner&&!sc.sharedOwner->verify())throw std::runtime_error("Shared audio session lost during upload");
    sc.installed=bufferSizes(*plan);
    if(!output.silent)publish(sc,plan);
    Timeline line(plan);
    auto ahead=prepare(plan);
    auto external=plan;
    int64_t swapAt=INT64_MAX;
    size_t externalIndex=0;
    double look=(sc.shared||plan->block>=64||!plan->wetGraphs.empty())?.4:.1;
    int64_t first=std::min<int64_t>(0,plan->cues.empty()?0:plan->cues.front().frame);
    bool handoffReplay=plan->resume&&plan->warmUntil&&!inherited&&!output.silent;
    // Keep restored sample clocks stopped while bootstrap packets arrive.
    const bool frozenBootstrap=handoffReplay||plan->sharedRecovery||
      (plan->resume&&recordings.count&&!inherited&&!output.silent);
    if(frozenBootstrap){sc.runNodes(false);sc.syncShared();}
    if(plan->resume){
      first=plan->resume;line.transient=plan->resumeTransient;
      line.rewindTo(first);
      while(externalIndex<plan->external.size()&&plan->external[externalIndex].frame<first)++externalIndex;
      if(!output.silent&&!inherited){
        // Use bounded, acknowledged packets rather than flooding the UDP socket.
        Packet batch;
        int serial=100000;
        auto flush=[&](){
          if(batch.bytes.empty())return;
          sc.dispatch(batch);
          Packet sync;sync.text("/sync");sync.text(",i");sync.integer(++serial);sc.send(sync);
          double deadline=monotonic()+2;
          while(!stop&&!sc.reply("/synced",20))
            if(!sc.alive()||monotonic()>deadline)throw std::runtime_error("Snapshot graph setup timed out");
          batch.bytes.clear();
        };
        BundleBudget budget{sc.shared?sc.space.prefix.size():0};
        for(auto &p:plan->bootstrap){
          if(stop)return;
          if(!budget.accept(batch,p)){
            flush();budget.extra=0;
            if(!budget.accept(batch,p))throw std::runtime_error("Oversize DSP command");
          }
          if(batch.bytes.empty()){batch.text("#bundle");batch.integer(0);batch.integer(1);}
          batch.append(p);
        }
        flush();
      }
    }
    double wetZero=restoreWet(*plan,look);
    if(stop)return;
    double zero=wetZero?wetZero:monotonic()+look-double(first)/48000.;
    double epoch=wall()+zero-monotonic();
    ReplayClock replayClock;bool trackingPhase=false;
    if(sc.shared&&(!plan->resume||frozenBootstrap))sc.probePhase(epoch,first-3072);
    if(frozenBootstrap)replayClock.until=plan->resumeAudioThrough(first);
    if(inherited||frozenBootstrap){
      Packet run;run.text("/n_run");run.text(",ii");run.integer(0);run.integer(1);
      Packet bundle;bundle.text("#bundle");auto tick=frameTag(epoch,double(first));
      bundle.integer(tick>>32);bundle.integer(tick);bundle.append(run);sc.dispatch(bundle);
    }
    std::shared_ptr<Replacement> staged;
    std::shared_ptr<Server> fading;
    double releaseAt=0;
    std::shared_ptr<Replacement> copying;

    // Pauses and graph handoffs change the mapping from server to score time.
    auto initialJournal=sc.journal;
    bool linked=inherited&&plan->inheritedClock>=0;
    bool linear=linked||handoffReplay||(!inherited&&!plan->resume&&!plan->cues.empty());
    int64_t anchor=(linked||handoffReplay)?first:linear?plan->cues.front().frame:0;
    bool frozen=false;
    bool resetOnResume=false;
    int64_t hold=first,rebuildingUntil=-1;
    seconds=double(first)/48000.;ready=true;
    while(!stop){
      if(sc.sharedOwner&&!sc.sharedOwner->tick()){
        lostFrame=std::max<int64_t>(0,llround(seconds.load()*48000));
        // A verified cut is immutable once its worker publishes completion.
        // Ordinary background reads still require a live stability check.
        if(sharedPending&&sharedPending->atCut&&sharedPending->complete.load()&&
           !sharedPending->cancel&&sharedPending->samples&&
           sharedPending->token==sc.sharedOwner->token&&sharedPending->revision==revision&&
           sharedPending->frame==changeAt&&sharedPending->frame<=lostFrame){
          sharedSaved=std::move(sharedPending);
          if(sc.reports)NSLog(@"Accepted verified cut at server loss %lld",sharedSaved->frame);
        }
        if(sharedPending)sharedPending->cancel=true;
        if(sharedSaved&&(sharedSaved->token!=sc.sharedOwner->token||sharedSaved->revision!=revision))
          sharedSaved.reset();
        serverLost=true;
        throw std::runtime_error("Shared audio session lost");
      }
      if(measuredTail)measuredTail->drain(480000);
      for(auto it=tails.begin();it!=tails.end();){
        auto &old=it->server;
        if((!copying&&old->quietPeaks>=60)||!old->alive()){
          if(old->quietPeaks>=60)++retiredTails;
          retire(std::move(old));it=tails.erase(it);
        }else{
          try{old->reply("",0);}
          catch(const std::exception &){retire(std::move(old));it=tails.erase(it);continue;}
          ++it;
        }
      }
      if(sc.reports)ringingCount=std::count_if(tails.begin(),tails.end(),[](auto &t){return t.server->measuredEnergy;});
      if(copying&&copying->crashTest&&!copying->crashSent&&
         monotonic()>zero+(copying->plan->resume+line.plan->latency)/48000.+.025){
        copying->crashSent=true;
        if(copying->dualCrash){
          if(!fading||write(fading->lifetime.fileHandleForWriting.fileDescriptor,"!",1)!=1)
            throw std::runtime_error("Cannot interrupt outgoing test server");
          NSLog(@"Interrupted outgoing server during recording transfer");
        }
        if(write(sc.lifetime.fileHandleForWriting.fileDescriptor,"!",1)!=1)
          throw std::runtime_error("Cannot interrupt test transfer");
        NSLog(@"Interrupted replacement during recording transfer");
      }
      if(copying&&copying->copied.load()&&!copying->destinationLost&&sc.alive()){
        if(!copying->copyError.empty())throw std::runtime_error(copying->copyError);
        ++splitTransfers;revision=copying->serial;copying.reset();
      }
      if(!copying&&fading&&monotonic()>=releaseAt){retire(std::move(fading));}
      if(testServerExit.exchange(false)&&!sc.shared&&sc.task.running&&sc.reports){
        if(sc.journal&&sc.journal->compare&&getenv("BOUSTRO_RECOVERY_TEST")){
          if(write(sc.lifetime.fileHandleForWriting.fileDescriptor,"!",1)!=1)
            throw std::runtime_error("Cannot signal dedicated test server");
        }else sc.command("/quit");
      }
      if(!output.silent&&!sc.alive()){
        if(sc.journal&&sc.journal->whole)sc.journal->drain(line.plan->length);
        if(linear&&sc.journal&&sc.journal==initialJournal&&sc.journal->large.bank){
          auto rendered=__atomic_load_n(&sc.journal->large.bank->rendered,__ATOMIC_ACQUIRE);
          if(rendered>0)lostFrame=anchor+rendered-line.plan->latency;
        }
        if(copying&&!sc.shared){
          // No live audio can be scheduled on the lost endpoint. Let the
          // independent source reader seal the cut before releasing it.
          copying->destinationLost=true;
          while(!stop&&!copying->copied.load())std::this_thread::sleep_for(std::chrono::milliseconds(2));
          if(!copying->copyError.empty()&&sc.reports)NSLog(@"Recovery failed: %s",copying->copyError.c_str());
          if(!stop&&copying->archiveComplete&&lostFrame>=copying->plan->resume){
            revision=copying->serial;
            if(sc.reports)NSLog(@"Sealed interrupted bank at %lld", (long long)copying->plan->resume);
          }
        }
        serverLost=true;throw std::runtime_error("Audio server exited");
      }
      if(!output.silent)sc.reply("",0);
      if(sc.shared&&sc.measuredPhase>=0){
        int phase=sc.measuredPhase%line.plan->block;
        replayClock.observe(sc.measuredPhase,65536,trackingPhase);
        // A successor may already be recording before its first probe.
        // Publish its own anchor even if tracking was requested immediately.
        blockPhase=replayClock.anchor(line.plan->block);
        sc.measuredPhase=-1;
        if(sc.reports)NSLog(@"Shared block phase %d",phase);
      }
      // Finish a pending boundary before rounding the freeze up to a block.
      // Otherwise the pause can skip the next window's opening events.
      const bool crossingWindow=sc.shared&&ahead&&line.horizon>=line.plan->length-line.plan->block-1;
      if(pause&&!frozen&&!fading&&!crossingWindow){
        if(std::atomic_load(&replacement)||staged)++heldTransfers;
        resetOnResume=linear&&!output.silent&&!sc.shared&&sc.journal&&sc.journal->large.bank;
        linear=false;
        hold=std::max(first,int64_t(std::ceil((monotonic()-zero)*48000.)));
        if(!output.silent){
          if(sc.shared){
            // Drain already queued events without clearing other clients.
            // Gate this group on the server clock, not after a host sleep.
            const int block=line.plan->block;
            const int phase=std::max(0,replayClock.anchor(block));
            const int64_t earliest=std::max(line.horizon+1,hold+4800);
            hold=((earliest+phase+block-1)/block)*block-phase;
            line.pump(hold-1,epoch,[&](const Packet &p,int64_t){sc.dispatch(p);},sc.space.prefix.size());
            int slip=hold<replayClock.until?replayClock.drift:0;
            Packet run;run.text("/n_run");run.text(",ii");run.integer(0);run.integer(0);
            Packet freeze;freeze.text("#bundle");
            auto stamp=ntp(epoch+(hold+block*.5-slip)/48000.);
            freeze.integer(stamp>>32);freeze.integer(stamp);freeze.append(run);
            sc.dispatch(freeze);
            for(auto &tail:tails){
              try{tail.server->dispatch(freeze);}
              catch(const std::exception &){tail.server->quietPeaks=60;}
            }
            while(!stop&&monotonic()-zero<(hold+block-slip)/48000.+.04)
              std::this_thread::sleep_for(std::chrono::milliseconds(2));
            if(stop)return;
            sc.syncShared();
            seconds=double(hold-line.plan->latency)/48000.;
          }else if(parking&&!sc.shared&&line.horizon>=0){
            // Freeze the existing graph at a future block boundary. Everything
            // before that boundary has already been sent with the same epoch.
            auto block=line.plan->block;
            hold=((line.horizon+1+block-1)/block)*block;
            line.pump(hold-1,epoch,[&](const Packet &bundle,int64_t){sc.send(bundle);});
            Packet run;run.text("/n_run");run.text(",ii");run.integer(0);run.integer(0);
            Packet freeze;freeze.text("#bundle");
            auto tick=frameTag(epoch,double(hold));
            freeze.integer(tick>>32);freeze.integer(tick);freeze.append(run);sc.send(freeze);
            while(!stop&&monotonic()-zero<double(hold)/48000.+.04)
              std::this_thread::sleep_for(std::chrono::milliseconds(2));
            if(stop)return;
            sc.syncShared();
            parkedFrame=hold;parkedSocket=sc.fd;
            parkedLease=sc.lease>=0?sc.lease:sc.lifetime.fileHandleForWriting.fileDescriptor;
            seconds=double(hold-line.plan->latency)/48000.;
          }else{
          if(rebuildingUntil>=hold){
            // Keep the queued structural rebuild intact.
            hold=std::max(hold,line.horizon+1);
            while(!stop&&monotonic()-zero<double(hold)/48000.)std::this_thread::sleep_for(std::chrono::milliseconds(1));
            if(stop)return;
            seconds=double(hold-line.plan->latency)/48000.;
          }else sc.command("/clearSched");
          sc.runNodes(false);
          }
        }
        if(!sc.shared)for(auto &tail:tails){
          try{tail.server->runNodes(false);}
          catch(const std::exception &){tail.server->quietPeaks=60;}
        }
        if(resetOnResume){
          sc.syncShared();
          auto *clock=sc.journal->large.bank;
          auto at=__atomic_load_n(&clock->stoppedFrame,__ATOMIC_ACQUIRE);
          if(at>0){
            hold=anchor+at-1;
            if(parking)parkedFrame=hold;
            seconds=double(hold-line.plan->latency)/48000.;
          }else resetOnResume=false;
        }
        destination.send(plan->silence);
        line.rewindTo(hold);frozen=true;suspended=true;
      }else if(!pause&&frozen){
        if(resetOnResume){
          resetClock();
          anchor=hold;linear=true;initialJournal=sc.journal;
          if(sc.reports)NSLog(@"Resuming private device at frame %lld",(long long)hold);
        }
        zero=monotonic()+look-double(hold)/48000.;
        epoch=wall()+zero-monotonic();
        const auto priorUntil=replayClock.until;
        replayClock={};trackingPhase=false;
        double resumeCentre=0;
        if(sc.shared&&!output.silent){
          // The timing group keeps running while the performance is frozen.
          // Position the new epoch on a device block before releasing the
          // group so OffsetOut onsets line up with suspended recorders.
          const int block=line.plan->block;
          sc.measuredPhase=-1;
          // Keep the measurement close to the first resumed block. The
          // audio device and host clocks can drift by a sample over 200 ms.
          sc.probePhase(epoch,hold-3840);
          const double deadline=zero+hold/48000.-.035;
          while(!stop&&sc.measuredPhase<0&&monotonic()<deadline)sc.reply("",5);
          if(stop)return;
          if(sc.measuredPhase<0)throw std::runtime_error("Shared resume clock probe timed out");
          const int phase=int((hold+sc.measuredPhase)%block);
          const double adjustment=(phase>block/2?block-phase:-phase)/48000.;
          zero+=adjustment;epoch+=adjustment;
          resumeCentre=block*.5/48000.;
        }
        Packet run;run.text("/n_run");run.text(",ii");run.integer(0);run.integer(1);
        Packet bundle;bundle.text("#bundle");auto tick=ntp(epoch+double(hold)/48000.+resumeCentre);
        bundle.integer(tick>>32);bundle.integer(tick);bundle.append(run);if(!output.silent)sc.dispatch(bundle);
        for(auto &tail:tails){
          try{tail.server->dispatch(bundle);}
          catch(const std::exception &){tail.server->quietPeaks=60;}
        }
        if(sc.shared&&!output.silent){
          // A pause changes the wall-clock epoch. Reacquire the device
          // phase even if a writer crosses the pause without a new onset.
          blockPhase=-1;sc.measuredPhase=-1;
          replayClock.until=std::max(priorUntil,line.plan->resumeAudioThrough(hold));
          if(sc.reports)NSLog(@"Shared resume tracking %lld more frames",(long long)(replayClock.until-hold));
          sc.probePhase(epoch,hold+2*line.plan->block);
        }
        frozen=false;suspended=false;
      }
      if(frozen){
        auto request=std::atomic_exchange(&download,std::shared_ptr<AudioArchive>{});
        if(request){
          seconds=double(hold-line.plan->latency)/48000.;
          @autoreleasepool{
            try{request->buffers=downloadAudio(sc,*line.plan,stop);}
            catch(const std::exception &e){request->failure=e.what();}
          }
          request->complete=true;
        }
      }
      std::shared_ptr<const Plan> editPlan;
      int id=0;int64_t launch=0;
      {std::lock_guard<std::mutex> guard(lock);editPlan=std::move(pending);id=requested;launch=requestedLaunch;}
      auto incoming=std::atomic_exchange(&replacement,std::shared_ptr<Replacement>{});
      if(staged&&(incoming||editPlan||pause||frozen)){
        revision=-staged->serial;retire(std::move(staged->server));staged.reset();
      }
      if(incoming)staged=std::move(incoming);
      if(staged){
        auto next=staged->plan;
        int64_t cut=next->resume;
        double onset=zero+cut/48000.;
        double remaining=onset-monotonic();
        double lead=std::max(look,(next->block>=64?.4:.1));
        if(staged->serial!=latest||stop||pause||frozen||output.silent||!staged->server->alive()||
           (staged->server->sharedOwner&&!staged->server->sharedOwner->tick())||
           cut<=line.horizon||remaining<.04){
          revision=-staged->serial;retire(std::move(staged->server));staged.reset();
        }else if(!fading&&remaining<=lead+.02&&cut<=line.plan->length){
          // Dispatch the last old cues, then start the new server on the
          // same musical frame. Keep both clocks aligned across FFT sizes.
          auto toggle=[](Server &server,double when,bool enable){
            Packet run;run.text("/n_run");run.text(",ii");run.integer(0);run.integer(enable);
            Packet bundle;bundle.text("#bundle");auto tick=ntp(when);
            bundle.integer(tick>>32);bundle.integer(tick);bundle.append(run);server.dispatch(bundle);
          };
          if(auto *audio=staged->deferredAudio.get()){
            int block=line.plan->block,phase=replayClock.anchor(block);
            if(phase>=0&&cut<replayClock.until){
              auto shift=block/2-(cut+phase+block/2)%block;
              if(shift&&cut+shift>line.horizon&&
                 retimeBankCut(*line.plan,*next,*audio,cut,cut+shift,staged->prefixes,sc.shared)){
                staged->resumeWire.adjust(shift);
                cut+=shift;next->resume=cut;
                onset+=shift/48000.;remaining+=shift/48000.;
                if(sc.reports)NSLog(@"Adjusted recording cut by %lld frames",(long long)shift);
              }
            }
            for(auto &batch:staged->resumeWire.batches)staged->server->send(batch);
            if(sc.reports)NSLog(@"Shared resume bundles %zu",staged->resumeWire.batches.size());
          }
          line.pump(cut-1,epoch,[&](const Packet &packet,int64_t frame){
            // An attack just before the cut may only be dispatched here.
            // Keep the established device counter for the pending gate.
            if(sc.shared){
              auto end=line.plan->audioThrough(frame);
              if(end>frame)replayClock.until=std::max(replayClock.until,end);
            }
            sc.dispatch(packet);
          },sc.shared?sc.space.prefix.size():0);
          double delta=(line.plan->latency-next->latency)/48000.;
          // /n_run takes effect for a whole block. Target its middle to
          // avoid rounding the command into the preceding callback.
          // A long replay is clocked by the device. Undo accumulated
          // wall-clock drift for both timed graph toggles.
          int slip=sc.shared&&cut<replayClock.until?replayClock.drift:0;
          double centre=sc.shared&&blockPhase>=0?(line.plan->block*.5-slip)/48000.:0.;
          if(linear&&!sc.shared&&sc.journal&&staged->server->journal){
            auto *from=sc.journal->large.bank,*to=staged->server->journal->large.bank;
            if(from&&to){
              auto base=__atomic_load_n(&from->deviceOrigin,__ATOMIC_ACQUIRE);
              if(base>0){
                int64_t requested=base+from->outputShift+cut-anchor+line.plan->latency-next->latency;
                __atomic_store_n(&to->requestedOrigin,requested,__ATOMIC_RELEASE);
              }
            }
          }
          if(sc.shared&&sc.reports)NSLog(@"Shared cut %lld · blocks %d/%d · latency %d/%d · centre %.2f · phase %d",(long long)cut,line.plan->block,next->block,line.plan->latency,next->latency,centre*48000.,blockPhase.load());
          const int64_t counterCut=cut+replayClock.last-replayClock.drift;
          const bool counterGate=sc.shared&&cut<replayClock.until&&
            replayClock.last>=0&&counterCut%line.plan->block==0&&remaining*48000>next->latency+1024&&
            remaining*48000+line.plan->latency<64000;
          if(counterGate){
            int64_t finish=counterCut+line.plan->latency;
            // If returns keep running, the old alignment delay drains
            // with them. Close their dry input before that delay.
            auto &dry=line.plan->tailInputs;
            sc.armGate(staged->server->space,finish-next->latency,dry.empty()?finish:counterCut,dry);
            if(sc.reports)NSLog(@"Armed shared replay gate at %lld",finish);
          }else toggle(*staged->server,epoch+cut/48000.+delta+centre,true);
          double end=epoch+(cut+line.plan->latency)/48000.+centre;
          bool ringing=!line.plan->tailInputs.empty();
          if(ringing){
            // Stop dry sources and their sends, leaving the existing return
            // synths running against silence on their original buses.
            Packet stopDry;stopDry.text("#bundle");auto stamp=ntp(end);
            stopDry.integer(stamp>>32);stopDry.integer(stamp);
            if(!counterGate)for(int id:line.plan->tailInputs){
              Packet mute;mute.text("/n_run");mute.text(",ii");mute.integer(id);mute.integer(0);
              stopDry.append(mute);
            }
            // Lane groups are muted, leaving their stereo scratch bus free.
            // Bracket our group so other clients cannot keep the return alive.
            auto probe=[&](const char *name,int id,int action,int target){
              Packet p;p.text("/s_new");p.text(",siiisf");p.text(name);
              p.integer(id);p.integer(action);p.integer(target);p.text("scratch");p.real(2);
              stopDry.append(p);
            };
            probe("boustroTailBefore",Server::tailProbe-1,0,0);
            probe(line.plan->block==1?"boustroTailSingle":"boustroTailAfter",
              Server::tailProbe,line.plan->monitorNode?2:1,line.plan->monitorNode);
            if(!sc.shared&&!sc.notified){
              Packet notify;notify.text("/notify");notify.text(",i");notify.integer(1);sc.send(notify);
            }
            sc.dispatch(stopDry);
          }else if(!counterGate)toggle(sc,end,false);
          // Queue the outgoing prefix at the same boundary as the stop.
          // The temporary WAV survives termination of either server.
          bool omitFile=sc.reports&&getenv("BOUSTRO_RECOVERY_TEST")&&
            [NSProcessInfo.processInfo.arguments containsObject:@"--omit-prefix-file"]&&
            [NSProcessInfo.processInfo.arguments containsObject:@"--dual-crash"];
          auto sourceClock=linear&&!sc.shared&&!staged->prefixes.empty()?sc.journal:nullptr;
          int64_t requiredFrames=cut-anchor+line.plan->latency;
          for(auto part:staged->prefixes)if(!sc.shared&&!omitFile){
            Packet save;save.text("#bundle");auto tick=ntp(end);
            save.integer(tick>>32);save.integer(tick);
            save.append(staged->cutFiles.at(part.to)->savePacket(part.from,2*part.frames));
            sc.dispatch(save);
          }
          fading=std::move(staged->server);
          releaseAt=onset+line.plan->latency/48000.+.08;
          // The replacement has a different node namespace.
          // Shared graphs replay score history without a private journal.
          outgoingSeed=ringing?(sc.journal?sc.journal->seed:1u):0;
          std::swap(sc.journal,fading->journal);
          std::swap(sc.recordingMemory,fading->recordingMemory);
          std::swap(sc.notified,fading->notified);
          if(sc.journal)std::atomic_store(&currentBank,sc.journal);
          // Private replacement clocks start at the timestamped /n_run.
          // The old server's rendered-frame counter has a different origin.
          initialJournal=sc.journal;linear=bool(sc.journal);anchor=cut;
          if(ringing&&fading->journal&&fading->journal->whole)observeTail(fading->journal);
          if(fading->journal&&fading->journal->compare&&[NSProcessInfo.processInfo.arguments containsObject:@"--private-replay"])
            std::atomic_store(&replayOutgoing,fading->journal);
          fading->journal.reset();
          std::swap(sc.installed,fading->installed);
          std::swap(sc.allocating,fading->allocating);
          std::swap(sc.growthNext,fading->growthNext);
          std::swap(sc.growthToken,fading->growthToken);
          std::swap(sc.fd,fading->fd);std::swap(sc.lease,fading->lease);
          if(sc.sharedOwner)sc.sharedOwner->cancelReads();
          std::swap(sc.sharedOwner,fading->sharedOwner);
          std::swap(sc.space,fading->space);std::swap(sc.names,fading->names);
          std::swap(sc.allocated,fading->allocated);std::swap(sc.response,fading->response);
          auto outgoingBank=std::atomic_load(&source);
          publish(sc,next);
          NSTask *oldTask=sc.task;sc.task=fading->task;fading->task=oldTask;
          NSPipe *oldPipe=sc.lifetime;sc.lifetime=fading->lifetime;fading->lifetime=oldPipe;
          auto recordingOwner=fading;
          if(ringing){
            if(fading->reports){
              fading->reports=&tailReports;fading->left=&tailL;fading->right=&tailR;
            }
            fading->watching=true;
            tails.push_back({std::move(fading)});
          }
          if(sc.shared){
            replayClock.last=counterGate?int((65536-cut%65536)%65536):-1;
            sc.phaseRoot=counterGate?sc.space.root:-1;
            sc.phaseFrame=counterGate?cut:INT64_MIN;
            sc.measuredPhase=-1;
            trackingPhase=counterGate;
            replayClock.drift=0;
            blockPhase=replayClock.anchor(next->block);
            replayClock.until=0;
            for(auto &w:next->writers)if(w.start<=cut)
              replayClock.until=std::max<int64_t>(replayClock.until,w.start+w.frames);
            for(auto &r:next->replays)if(r.start-r.lead<=cut)
              replayClock.until=std::max<int64_t>(replayClock.until,r.start+r.frames);
            delta-=slip/48000.;
          }
          wetZero=0;zero+=delta;epoch+=delta;look=(sc.shared||next->block>=64)?.4:.1;
          line.transient=next->resumeTransient;
          line.plan=next;line.rewindTo(cut);ahead=prepare(next);swapAt=cut;
          changeAt=cut;swappedRevision=staged->serial;
          if(sc.shared)checkpointCut(sc,staged,recordingOwner,outgoingBank,onset+next->latency/48000.+delta);
          if(!staged->prefixes.empty()){
            copying=staged;
            auto job=copying;
            job->crashTest=!sc.shared&&sc.reports&&getenv("BOUSTRO_RECOVERY_TEST")&&
              [NSProcessInfo.processInfo.arguments containsObject:@"--bank-crash"];
            job->dualCrash=job->crashTest&&[NSProcessInfo.processInfo.arguments containsObject:@"--dual-crash"];
            auto previous=recordingOwner;
            double physicalCut=onset+next->latency/48000.+delta;
            if([NSProcessInfo.processInfo.arguments containsObject:@"--continuous-bank"])
              NSLog(@"Recording handoff · latency %d to %d · cut %lld",int(std::llround(delta*48000.))+slip+next->latency,next->latency,(long long)cut);
            auto destination=std::atomic_load(&source);
            dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED,0),^{
              @autoreleasepool{
                try{
                  // The old host has been timestamp-stopped at cut. Leave
                  // at least several hardware callbacks for the stop to land.
                  while(monotonic()<physicalCut+(job->crashTest?.30:.05))std::this_thread::sleep_for(std::chrono::milliseconds(2));
                  Server writer;writer.fd=socket(AF_INET,SOCK_DGRAM,0);
                  if(!previous||!destination||writer.fd<0||connect(writer.fd,(sockaddr*)&destination->endpoint,sizeof(destination->endpoint)))
                    throw std::runtime_error("Recording prefix endpoint unavailable");
                  // The tail monitor owns the outgoing socket. Use a separate
                  // reply queue for file I/O while the wet group drains.
                  Server reader;
                  if(!previous->shared){
                    reader.fd=socket(AF_INET,SOCK_DGRAM,0);
                    if(!outgoingBank||reader.fd<0||connect(reader.fd,(sockaddr*)&outgoingBank->endpoint,sizeof(outgoingBank->endpoint)))
                      throw std::runtime_error("Recording source endpoint unavailable");
                  }
                  NSMutableArray *bank=previous->shared?nil:[std::any_cast<NSArray*>(job->plan->handoffPCM) mutableCopy];
                  for(auto part:job->prefixes){
                    if(previous->shared){
                      int from=previous->space.buf(part.from),to=destination->space.buf(part.to);
                      if(monotonic()>physicalCut+part.remaining/48000.-.04)
                        throw std::runtime_error("Missed shared prefix deadline");
                      writer.copyFrames(from,to,part.frames);
                      if([NSProcessInfo.processInfo.arguments containsObject:@"--continuous-bank"]){
                        BankFile file;
                        NSString *a=file.read(writer,from,2*part.frames);
                        auto b=file.read(writer,to,2*part.frames);
                        NSData *bytes=[[NSData alloc] initWithBase64EncodedString:a options:0];
                        NSData *dest=[[NSData alloc] initWithBase64EncodedString:b options:0];
                        if(part.frames<=1||bytes.length!=8ULL*part.frames||bytes.length!=dest.length)
                          throw std::runtime_error("Incomplete shared recording prefix");
                        // boustroSampleRecord writes inactive edge samples into
                        // frame zero. The continuing writer owns that sink.
                        auto srcPCM=(const uint8_t*)bytes.bytes,dstPCM=(const uint8_t*)dest.bytes;
                        if(std::memcmp(srcPCM+8,dstPCM+8,bytes.length-8))
                          throw std::runtime_error("Shared recording prefix mismatch");
                        if(std::memcmp(srcPCM,dstPCM,8))
                          NSLog(@"Recorder scratch frame changed · %d playable frames identical",part.frames-1);
                        if(!std::any_of((const uint8_t*)bytes.bytes+8,(const uint8_t*)bytes.bytes+bytes.length,[](auto x){return x!=0;}))
                          throw std::runtime_error("Shared prefix silent");
                        NSLog(@"Shared verified prefix %d frames",part.frames-1);
                      }
                      continue;
                    }
                    BankFile file;
                    NSString *prefix=nil;
                    auto retainedPrefix=[&]() -> NSString * {
                      // A dead host cannot modify the shared samples. Only
                      // trust a prefix whose final block was published.
                      auto *clock=sourceClock?sourceClock->large.bank:nullptr;
                      auto memory=previous->recordingMemory;
                      auto *raw=memory?memory->read(part.from,part.frames):nullptr;
                      if(job->crashTest)NSLog(@"Recovery slot %d · memory %d · mapped %d · rendered %lld · need %lld",
                        part.from,int(bool(memory)),int(bool(raw)),clock?__atomic_load_n(&clock->rendered,__ATOMIC_ACQUIRE):0,requiredFrames);
                      if(!raw)throw std::runtime_error("Recording memory unavailable after server exit");
                      if(!clock||requiredFrames<=0||
                         __atomic_load_n(&clock->rendered,__ATOMIC_ACQUIRE)<requiredFrames)
                        throw std::runtime_error("Outgoing recording stopped before the cut");
                      NSMutableData *pcm=[NSMutableData dataWithBytes:raw length:8ULL*part.frames];
                      BankFile::swap32((uint8_t*)pcm.mutableBytes,pcm.length);
                      return [pcm base64EncodedStringWithOptions:0];
                    };
                    bool scheduled=false;
                    try{
                      prefix=job->cutFiles.at(part.to)->load(2*part.frames);
                      scheduled=true;
                    }catch(const std::runtime_error&){
                      if(previous->alive()){
                        if(job->crashTest)throw;
                        try{prefix=file.read(reader,part.from,2*part.frames);}
                        catch(const std::runtime_error&){if(previous->alive())throw;}
                      }
                      if(!prefix){
                        prefix=retainedPrefix();
                        if(job->crashTest)NSLog(@"Recovered mapped recording without WAV · %d frames",part.frames-1);
                      }
                    }
                    if(job->crashTest&&!job->dualCrash){
                      if(![prefix isEqual:file.read(reader,part.from,2*part.frames)])
                        throw std::runtime_error("Scheduled recording prefix differs from source");
                      NSLog(@"Matched scheduled recording prefix %d frames",part.frames-1);
                    }
                    if(job->dualCrash){
                      if(previous->alive())throw std::runtime_error("Outgoing server still alive");
                      if(scheduled){
                        if(![prefix isEqual:retainedPrefix()])
                          throw std::runtime_error("Mapped recording differs from scheduled WAV");
                        NSLog(@"Mapped recording matched scheduled WAV · %d frames",part.frames-1);
                      }
                      NSLog(@"Loaded detached recording prefix %d frames",part.frames-1);
                    }
                    NSData *data=[[NSData alloc]initWithBase64EncodedString:prefix options:0];
                    if(data.length!=8*part.frames)throw std::runtime_error("Incomplete recording prefix");
                    // The archive is independent of the replacement process.
                    // Finish collecting every source prefix even if an upload fails.
                    if(!job->destinationLost&&job->copyError.empty()){
                      try{
                        if(monotonic()>physicalCut+part.remaining/48000.-.04)
                          throw std::runtime_error("Missed recording prefix deadline");
                        file.write(writer,part.to,data);
                        if(![file.read(writer,part.to,2*part.frames) isEqual:prefix])
                          throw std::runtime_error("Recording prefix mismatch");
                      }catch(const std::exception &error){job->copyError=error.what();}
                    }
                    NSMutableData *full=[[NSMutableData alloc]initWithBase64EncodedString:bank[part.to] options:0];
                    memcpy(full.mutableBytes,data.bytes,data.length);
                    bank[part.to]=[full base64EncodedStringWithOptions:0];
                  }
                  if(bank){
                    job->plan->handoffPCM=(NSArray*)[bank copy];
                    job->archiveComplete=true;
                  }
                }catch(const std::exception &error){job->copyError=error.what();}
                job->copied=true;
              }
            });
          }else revision=staged->serial;
          ++switches;staged.reset();
        }
      }
      if(editPlan&&id==latest){
        // The worker preserved all cues strictly before launch. Never rebuild
        // or replace late at an arbitrary block if this boundary has passed.
        if(launch&&line.horizon>=launch){revision=-id;editPlan.reset();}
        if(editPlan){
          bool ok=line.replace(editPlan);
          if(ok)retainedRevision=id;
          if(!launch&&!ok&&!frozen&&line.plan->tailInputs.empty()&&line.horizon>(monotonic()-zero+.015)*48000.){
            ok=line.rebuild(editPlan,epoch,[&](const Packet &bundle,int64_t at){
              if(!output.silent)sc.dispatch(bundle);
              rebuiltRevision=id;rebuildingUntil=at;
            },sc.shared?sc.space.prefix.size():0);
          }
          changeAt=launch?launch:(line.horizon==INT64_MIN?first:line.horizon+1);
          if(ok){swapAt=std::min(swapAt,changeAt.load());ahead=prepare(line.plan);}
          revision=ok?id:-id;
        }
      }
      if(!frozen){
        double now=monotonic()-zero;
        // During a cold two-server replay keep a full scheduling horizon
        // ahead of the active server even when its clock leads wall time.
        if(wetZero&&linear&&sc.journal&&sc.journal->large.bank){
          auto rendered=__atomic_load_n(&sc.journal->large.bank->rendered,__ATOMIC_ACQUIRE);
          if(rendered>0)now=std::max(now,(anchor+rendered)/48000.);
        }
        seconds=std::max(now,double(hold)/48000.)-line.plan->latency/48000.;
        if(ahead&&ahead->ready&&ahead->result&&!ahead->requested&&!sc.allocating){
          if(!output.silent)sc.extend(*ahead->result);
          ahead->requested=true;
        }
        int64_t through=int64_t((now+look)*48000.)+1;
        if(ahead&&through>=line.plan->length){
          if(ahead->ready&&!ahead->result)
            throw std::runtime_error(ahead->error.empty()?"Cannot extend grid":ahead->error);
          if(!ahead->requested||sc.allocating){
            // The lookahead is a target, not the playback deadline. Keep
            // pumping this window while the server acknowledges /b_alloc.
            // Never advance the horizon past an unscheduled first cue.
            const auto margin=std::min(.08,look*.5);
            if((now+margin)*48000.>=line.plan->length)
              throw std::runtime_error(sc.allocating?"Recording allocation missed window boundary":"Next grid window missed its deadline");
            through=line.plan->length-1;
          }
        }
        if(ahead&&through>=line.plan->length){
          auto fresh=ahead->result;
          if(!output.silent&&fresh->priorTakes.size()>line.plan->priorTakes.size()){
            publish(sc,fresh);
            if(sc.reports)NSLog(@"Grew rolling bank %zu to %zu",line.plan->priorTakes.size(),fresh->priorTakes.size());
          }
          if(fresh->latency!=line.plan->latency||fresh->start!=line.plan->length)
            throw std::runtime_error("Grid processor latency changed during playback");
          swapAt=std::min(swapAt,fresh->start);
          line.plan=fresh;
          line.rewindTo(line.horizon+1);
          // A queued pause has already drained the old horizon. Do not
          // refill a full lookahead before honouring it in the next pass.
          if(crossingWindow&&pause&&!fading)
            through=std::min(through,fresh->start+line.plan->block);
          ahead=prepare(fresh);
        }
        if(sc.journal&&sc.journal->whole)sc.journal->drain(line.plan->length);
        else if(now>=double(line.plan->length)/48000.)break;
        line.pump(through,epoch,[&](auto &bundle,int64_t f){
          if(monotonic()-zero>=double(f)/48000.){
            ++late;
            if(sc.reports)NSLog(@"Late dispatch frame %lld at %.6f",(long long)f,monotonic()-zero);
          }
          if(sc.shared){
            // One physical counter per client. Keep an existing anchor
            // through overlapping takes instead of resetting it mid-read.
            auto through=line.plan->audioThrough(f);
            if(through>f){
              // At equality the prior writer has ended. A new OSC
              // onset has its own sample offset, even without a rest.
              if(f>=replayClock.until&&f>sc.phaseFrame+8*line.plan->block){
                trackingPhase=false;
                sc.probePhase(epoch,f);
              }
              replayClock.until=std::max(replayClock.until,through);
            }
          }
          if(!output.silent)sc.dispatch(bundle);
        },sc.shared?sc.space.prefix.size():0);
        int64_t at=int64_t(std::floor(now*48000.));
        if(sc.shared&&at>=0){
          // Window extension and queued sends may have consumed the old
          // timestamp's lead. Keep tracking probes inside the active take.
          const auto current=int64_t(std::floor((monotonic()-zero)*48000.));
          constexpr int64_t probeLead=7200;
          if(current+probeLead<replayClock.until&&current>sc.phaseFrame+21600){
            trackingPhase=true;
            sc.probePhase(epoch,current+probeLead);
          }
        }
        if(sc.sharedOwner&&!copying&&!staged&&swapAt==INT64_MAX)
          checkpointShared(sc,line.plan,int64_t(seconds.load()*48000.));
        if(at>=swapAt){
          external=line.plan;
          externalIndex=std::lower_bound(external->external.begin(),external->external.end(),swapAt,
            [](const Cue &c,int64_t f){return c.frame<f;})-external->external.begin();
          swapAt=INT64_MAX;
        }
        while(externalIndex<external->external.size()&&external->external[externalIndex].frame<=at){
          auto &cue=external->external[externalIndex++];
          if(cue.frame>=line.plan->warmUntil&&!destination.send(cue.message))++dropped;
        }
      }
      std::this_thread::sleep_for(std::chrono::milliseconds(3));
    }
  }
};
}
static dispatch_group_t playbackWorkers(){
  static dispatch_group_t workers=dispatch_group_create();
  return workers;
}
@interface LivePlayer:NSObject {
@public
  std::shared_ptr<score::Transport> engine;
}
@property(readonly) BOOL playing;
@property(readonly) double currentTime;
-(instancetype)initWithPlan:(std::shared_ptr<const score::Plan>)plan output:(const score::Output&)output;
-(instancetype)initWithPlan:(std::shared_ptr<const score::Plan>)plan output:(const score::Output&)output recordings:(NSArray*)samples;
-(instancetype)initWithPlan:(std::shared_ptr<const score::Plan>)plan output:(const score::Output&)output recordings:(NSArray*)samples previous:(score::Transport*)old negotiated:(std::shared_ptr<score::Server>)connection;
-(void)stop;
-(void)pause;
-(BOOL)play;
@end
@implementation LivePlayer
-(instancetype)initWithPlan:(std::shared_ptr<const score::Plan>)plan output:(const score::Output&)output{
  return [self initWithPlan:plan output:output recordings:nil];
}
-(instancetype)initWithPlan:(std::shared_ptr<const score::Plan>)plan output:(const score::Output&)output recordings:(NSArray*)samples{
  return [self initWithPlan:plan output:output recordings:samples previous:nullptr negotiated:nullptr];
}
-(instancetype)initWithPlan:(std::shared_ptr<const score::Plan>)plan output:(const score::Output&)output recordings:(NSArray*)samples previous:(score::Transport*)old negotiated:(std::shared_ptr<score::Server>)connection{
  if((self=[super init])){
    auto session=engine=std::make_shared<score::Transport>();
    session->negotiated=std::move(connection);
    session->inheritTails(old);
    session->output=output;session->recordings=samples;
    dispatch_group_async(playbackWorkers(),dispatch_get_global_queue(QOS_CLASS_USER_INTERACTIVE,0),^{
      @autoreleasepool{
        id activity=session->output.silent?nil:[NSProcessInfo.processInfo
          beginActivityWithOptions:NSActivityUserInitiated|NSActivityLatencyCritical
          reason:@"Scheduling live boustro audio"];
        @try{
          try{session->perform(plan);}
          catch(const std::exception &e){session->error=e.what();}
        }@catch(NSException *exception){session->error=exception.reason.UTF8String;}
        @finally{if(activity)[NSProcessInfo.processInfo endActivity:activity];}
        if(!session->serverLost||session->stop)session->tails.clear();
        session->done=true;
      }
    });
  }
  return self;
}
-(BOOL)playing{return !engine->pause&&!engine->done;}
-(double)currentTime{return engine->seconds.load();}
-(void)stop{engine->stop=true;}
-(void)dealloc{engine->stop=true;}
-(void)pause{engine->pause=true;}
-(BOOL)play{if(engine->capturing)return NO;engine->pause=false;return !engine->done;}
@end
