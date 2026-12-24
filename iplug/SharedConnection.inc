// Included inside Server. Only the transport worker owns this connection.
  SharedSpace space;
  int measuredPhase=-1, phaseRoot=-1;
  int64_t phaseFrame=INT64_MIN;
  void probePhase(double epoch,int64_t first){
    // Run before part processing, which replaces the scratch bus.
    phaseFrame=first;
    Packet b;b.text("#bundle");
    auto tick=ntp(epoch+double(first)/48000.);
    b.integer(tick>>32);b.integer(tick);
    Packet clock;clock.text("/s_new");clock.text(",siiisf");
    clock.text(space.prefix+"boustroPhaseClock");
    clock.integer(space.base+996);clock.integer(0);clock.integer(space.base+640);
    clock.text("bus");clock.real(space.bus(2));b.append(clock);
    Packet reader;
    if(phaseRoot!=space.root){
      reader.text("/s_new");reader.text(",siiisfsfsf");
      reader.text(space.prefix+"boustroPhaseRead");
      reader.integer(space.base+997);reader.integer(3);reader.integer(space.base+996);
      reader.text("bus");reader.real(space.bus(2));
      phaseRoot=space.root;
    }else{
      reader.text("/n_set");reader.text(",isfsf");reader.integer(space.base+997);
    }
    reader.text("scoreFrame");reader.real(first%65536);
    reader.text("t_probe");reader.real(1);b.append(reader);
    send(b);
  }
  void armGate(const SharedSpace& successor,int64_t begin,int64_t finish,const std::vector<int>& dry){
    int incoming=successor.root;
    if(incoming<=0||incoming==space.root||int(float(incoming))!=incoming)
      throw std::runtime_error("Invalid shared playback group");
    // Pause.kr addresses groups as floats. Move the dry lanes, in
    // execution order, under one exactly representable client-local ID.
    int outgoing=space.root;
    Packet batch;batch.text("#bundle");batch.integer(0);batch.integer(1);
    if(!dry.empty()){
      outgoing=space.base+768;
      Packet group;group.text("/g_new");group.text(",iii");
      group.integer(outgoing);group.integer(2);group.integer(space.node(dry.front()));
      batch.append(group);
      Packet move;move.text("/g_tail");move.text(","+std::string(2*dry.size(),'i'));
      for(int id:dry){move.integer(outgoing);move.integer(space.node(id));}
      batch.append(move);
    }
    // Start the successor counter and its audio on exactly the same
    // server block. The next edit can then address the same score clock.
    int timing=successor.base+640;
    Packet hold;hold.text("/n_run");hold.text(",ii");hold.integer(timing);hold.integer(0);
    batch.append(hold);
    Packet reader;reader.text("/s_new");reader.text(",siiisf");
    reader.text(successor.prefix+"boustroPhaseRead");reader.integer(successor.base+997);
    reader.integer(1);reader.integer(timing);
    reader.text("bus");reader.real(successor.bus(2));batch.append(reader);
    Packet gate;gate.text("/s_new");gate.text(",siiisfsfsfsfsfsf");
    gate.text(space.prefix+"boustroPhaseGate");gate.integer(space.base+994);
    gate.integer(1);gate.integer(space.base+640);
    gate.text("bus");gate.real(space.bus(2));
    gate.text("outgoing");gate.real(outgoing);
    gate.text("incoming");gate.real(incoming);
    gate.text("timing");gate.real(timing);
    gate.text("begin");gate.real(begin%65536);
    gate.text("finish");gate.real(finish%65536);
    batch.append(gate);send(batch);
  }
  // A UDP socket remains connected after scsynth restarts. Verify a
  // session-specific control, not just the port or recycled client number.
  struct SharedOwner {
    int socketFD=-1;
    std::shared_ptr<std::atomic<bool>> reading;
    void cancelReads(){if(reading)reading->store(true);}
    int token=1+arc4random_uniform(16777214);
    double confirmed=0,sent=0,lastPoll=0;
    bool pending=false,lost=false;
    Packet query;
    ~SharedOwner(){if(socketFD>=0)close(socketFD);}
    void init(int fd,int node){
      sockaddr_in addr{};socklen_t size=sizeof(addr);
      socketFD=socket(AF_INET,SOCK_DGRAM,0);
      if(socketFD<0||getpeername(fd,(sockaddr*)&addr,&size)||
         connect(socketFD,(sockaddr*)&addr,size))throw std::runtime_error("Cannot monitor shared audio session");
      query.text("/s_get");query.text(",is");query.integer(node);query.text("token");
      expected.text("/n_set");expected.text(",isf");expected.integer(node);
      expected.text("token");expected.real(token);
    }
    Packet expected;
    bool request(double now){
      if(::send(socketFD,query.bytes.data(),query.bytes.size(),0)!=ssize_t(query.bytes.size()))return false;
      pending=true;sent=now;return true;
    }
    bool receive(int ms){
      pollfd p{socketFD,POLLIN,0};
      if(poll(&p,1,ms)<=0)return false;
      uint8_t bytes[128];
      auto n=recv(socketFD,bytes,sizeof(bytes),MSG_DONTWAIT);
      if(n!=ssize_t(expected.bytes.size())||memcmp(expected.bytes.data(),bytes,expected.bytes.size())){
        lost=true;return false;
      }
      confirmed=sent;pending=false;return true;
    }
    // Use a fresh response at setup and teardown. A stale response may
    // have been queued while the host was suspended.
    bool verify(){
      if(lost)return false;
      uint8_t scratch[128];
      while(recv(socketFD,scratch,sizeof(scratch),MSG_DONTWAIT)>0){}
      for(int i=0;i<3&&!lost;++i)
        if(request(monotonic())&&receive(100)){lastPoll=monotonic();return true;}
      return false;
    }
    bool tick(){
      if(lost)return false;
      double now=monotonic();
      // A queued reply may predate an app suspension and a server
      // replacement. Verify before dispatching any catch-up events.
      if(now-lastPoll>.2)return verify();
      lastPoll=now;
      if(pending)receive(0);
      if(lost)return false;
      if(now-sent>=.20&&!request(now))return false;
      return now-confirmed<1.5;
    }
  };
  std::unique_ptr<SharedOwner> sharedOwner;
  bool shared=false,registered=false,groupOwned=false;
  std::vector<std::string> names;
  std::vector<int> allocated;
  std::vector<uint8_t> response;
  bool alive()const{return shared||task.running||(lease>=0&&pollLease());}
  void dispatch(const Packet &p){
    if(!shared){send(p);return;}
    auto wire=space.translate(p);
    if(wire.bytes.size()>9216)throw std::runtime_error("Shared OSC bundle too large");
    send(wire);
  }
  void syncShared(){
    Packet p;p.text("/sync");p.text(",i");p.integer(42);send(p);
    if(!reply("/synced",3000))throw std::runtime_error("Shared server sync timed out");
  }
  void loadPrivate(NSString *path){
    NSData *data=[NSData dataWithContentsOfFile:path];
    auto bytes=(const uint8_t*)data.bytes;
    if(data.length<12||memcmp(bytes,"SCgf",4)||bytes[8]||bytes[9]!=1||11u+bytes[10]>=data.length)
      throw std::runtime_error("Expected one compiled SynthDef");
    std::string name=space.prefix+std::string((const char*)bytes+11,bytes[10]);
    if(name.size()>127)throw std::runtime_error("Shared SynthDef name too long");
    NSMutableData *copy=[data mutableCopy];uint8_t size=name.size();
    [copy replaceBytesInRange:NSMakeRange(11,bytes[10]) withBytes:name.data() length:size];
    ((uint8_t*)copy.mutableBytes)[10]=size;
    NSString *tmp=[NSTemporaryDirectory() stringByAppendingPathComponent:[NSUUID.UUID.UUIDString stringByAppendingString:@".scsyndef"]];
    if(![copy writeToFile:tmp atomically:YES])throw std::runtime_error("Cannot stage shared SynthDef");
    @try{
      Packet p;p.text("/d_load");p.text(",s");p.text(tmp.UTF8String);send(p);
      if(!reply("/done",4000))throw std::runtime_error("Shared SynthDef load timed out");
      names.push_back(name);
    }@finally{[NSFileManager.defaultManager removeItemAtPath:tmp error:nil];}
  }
  void negotiateShared(int port,int expectedBlock){
    shared=true;
    sockaddr_in addr{};addr.sin_family=AF_INET;addr.sin_addr.s_addr=htonl(INADDR_LOOPBACK);addr.sin_port=htons(port);
    fd=socket(AF_INET,SOCK_DGRAM,0);
    if(fd<0||connect(fd,(sockaddr*)&addr,sizeof(addr)))throw std::runtime_error("Cannot connect to local scsynth");
    Packet p;p.text("/notify");p.text(",i");p.integer(1);send(p);
    if(!reply("/done",2000))throw std::runtime_error("No local shared scsynth response");
    registered=true;
    SharedSpace::Reader r{response.data(),response.data()+response.size()};
    r.text();auto tags=r.text();
    if(tags!=",sii"||r.text()!="/notify")throw std::runtime_error("Server did not negotiate client partitions");
    int client=r.word(),clients=r.word();
    space.configure(client,clients,4096,2,16384,1024);
    space.prefix="b"+std::string([NSUUID.UUID.UUIDString substringToIndex:8].UTF8String)+"_";
    loadPrivate([NSBundle.mainBundle pathForResource:@"boustroTimingInfo" ofType:@"scsyndef"]);
    Packet group;group.text("/g_new");group.text(",iii");group.integer(space.root);group.integer(1);group.integer(0);send(group);
    syncShared();groupOwned=true;
    Packet timing;timing.text("/g_new");timing.text(",iii");
    timing.integer(space.base+640);timing.integer(2);timing.integer(space.root);send(timing);
    syncShared();
    loadPrivate([NSBundle.mainBundle pathForResource:@"boustroPhaseOwner" ofType:@"scsyndef"]);
    auto guard=std::make_unique<SharedOwner>();
    guard->init(fd,space.base+995);
    Packet marker;marker.text("/s_new");marker.text(",siiisf");marker.text(space.prefix+"boustroPhaseOwner");
    marker.integer(space.base+995);marker.integer(0);marker.integer(space.base+640);
    marker.text("token");marker.real(guard->token);send(marker);syncShared();
    if(!guard->verify())throw std::runtime_error("Shared audio ownership check failed");
    sharedOwner=std::move(guard);
    Packet probe;probe.text("/s_new");probe.text(",siii");probe.text(space.prefix+"boustroTimingInfo");
    probe.integer(space.base+998);probe.integer(0);probe.integer(space.root);send(probe);
    if(!reply("/boustro/timing",2000))throw std::runtime_error("No timing probe reply");
    SharedSpace::Reader info{response.data(),response.data()+response.size()};
    info.text();
    if(info.text()!=",iiffffff"||info.word()!=unsigned(space.base+998))throw std::runtime_error("Invalid timing probe reply");
    info.word();int block=info.real(),kr=info.real(),rate=std::lround(info.real()),audio=info.real(),io=info.real(),bufs=info.real();
    if(rate!=48000||block!=expectedBlock)throw std::runtime_error("Shared server needs 48 kHz and matching playback block size (server block "+std::to_string(block)+")");
    space.configure(client,clients,audio,io,kr,bufs);
  }
  void connectShared(const Plan &plan,int port,std::atomic<bool>&stop){
    if(!registered)negotiateShared(port,plan.block);
    if(sharedOwner&&!sharedOwner->verify())throw std::runtime_error("Shared server changed during setup");
    for(NSString *name in @[@"boustroPhaseClock",@"boustroPhaseRead",@"boustroPhaseGate"])
      loadPrivate([NSBundle.mainBundle pathForResource:name ofType:@"scsyndef"]);
    space.returnPorts=plan.returnPorts;
    Packet batch;
    int queued=0;
    auto flush=[&](){
      if(!queued)return;
      send(batch);syncShared();
      batch.bytes.clear();queued=0;
    };
    for(auto &msg:plan.setup){
      if(stop)return;
      SharedSpace::Reader read{msg.bytes.data(),msg.bytes.data()+msg.bytes.size()};
      auto command=read.text();read.text();
      if(command=="/d_load"){flush();loadPrivate(@(read.text().c_str()));}
      else if(command=="/b_alloc"){
        int id=space.buf(read.word());
        Packet alloc;alloc.text(command);alloc.text(",iii");alloc.integer(id);alloc.integer(read.word());alloc.integer(read.word());
        if(!queued){batch.text("#bundle");batch.integer(0);batch.integer(1);}
        batch.append(alloc);allocated.push_back(id);
        if(++queued==16)flush();
      }else throw std::runtime_error("Unsupported shared server setup");
    }
    flush();
    if(plan.warmUntil){
      if(plan.recoveryGate.size()!=5)throw std::runtime_error("Missing shared reconstruction gate");
      Packet gate;gate.text("#bundle");gate.integer(0);gate.integer(1);
      for(const auto &command:plan.recoveryGate)gate.append(command);
      dispatch(gate);
    }
    syncShared();
    if(sharedOwner&&!sharedOwner->verify())throw std::runtime_error("Shared server lost during setup");
  }
  void disconnectShared()noexcept{
    if(sharedOwner)sharedOwner->cancelReads();
    if(!registered||(sharedOwner&&!sharedOwner->verify()))return;
    auto emit=[&](const Packet &p){::send(fd,p.bytes.data(),p.bytes.size(),0);};
    if(groupOwned){
      // Stop rendering now but retain target nodes for outstanding synth
      // bundles. Never clear a shared server's global scheduling queue.
      Packet mute;mute.text("/n_run");mute.text(",ii");mute.integer(space.root);mute.integer(0);emit(mute);
      std::this_thread::sleep_for(std::chrono::milliseconds(450));
      if(sharedOwner&&!sharedOwner->verify())return;
      Packet free;free.text("/n_free");free.text(",ii");free.integer(space.base+640);free.integer(space.root);emit(free);
    }
    // Keep async frees bounded so UDP pressure cannot strand the client
    // registration or skip the final buffers in a large partition.
    for(size_t i=0;i<allocated.size();i+=16){
      Packet batch;batch.text("#bundle");batch.integer(0);batch.integer(1);
      for(size_t j=i;j<std::min(i+16,allocated.size());++j){
        Packet p;p.text("/b_free");p.text(",i");p.integer(allocated[j]);batch.append(p);
      }
      emit(batch);
      if(allocated.size()>16){
        try{syncShared();}catch(...){if(sharedOwner&&!sharedOwner->verify())return;}
      }
    }
    for(auto &name:names){Packet p;p.text("/d_free");p.text(",s");p.text(name);emit(p);}
    Packet bye;bye.text("/notify");bye.text(",i");bye.integer(0);emit(bye);
  }
