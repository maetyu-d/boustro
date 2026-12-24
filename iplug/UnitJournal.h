#pragma once
// Private-server journal. Only fixed-length, versioned numerical records are
// accepted. Never dispatch a packet or a path taken from a score file.
struct UnitJournal {
  std::mutex mutex;
  using Key=std::pair<int,int>;
  std::map<Key,std::vector<uint8_t>> recent,expected;
  std::atomic<int> filters{0},matched{0},different{0};
  uint32_t seed=0;
  void receive(const char *data,int length){
    if(length<32)return;
    // OSC /boustroUnit,ii[f...]. Reply IDs are negative for restored states.
    int kind=0;
    if(length==16+((34+7)&~3)+8+4*34){
      auto start=(const uint8_t*)data+length-4*34-4;
      SharedSpace::Reader tagReader{start,start+4};
      int64_t id=int32_t(tagReader.word());
      if(id<0)id=-id;
      if(id<=INT_MAX&&isFilter(int(id)))kind=int(id);
    }
    for(int k=1;k<=6;k++){
      int words=unitWords(k);
      if(length==16+((words+7)&~3)+8+4*words)kind=k;
    }
    if(!kind)return;
    int bytes=4*unitWords(kind);
    auto p=(const uint8_t*)data+length-bytes-8;
    SharedSpace::Reader r{p,p+8};
    int node=int(r.word()),tag=int(r.word());
    if(node<1||(tag!=kind&&tag!=-kind))return;
    Key key{node,kind};
    std::vector<uint8_t> value(p+8,p+8+bytes);
    std::lock_guard<std::mutex> guard(mutex);
    if(tag<0){
      auto it=expected.find(key);
      if(it!=expected.end()&&it->second==value){
        if(isFilter(kind))++filters;else ++matched;
      }else ++different;
    }
    if(recent.size()>=128&&!recent.count(key))recent.erase(recent.begin());
    recent[key]=std::move(value);
  }
  NSDictionary *fingerprints=nil,*modules=nil;
  largeDSP::Mapping large;
  bool compare=false;
  void configureImports(const Plan &plan){
    NSMutableDictionary *hashes=[NSMutableDictionary dictionary];
    for(auto &[name,digest]:plan.imports)hashes[@(name.c_str())]=@(digest.c_str());
    fingerprints=[hashes copy];
    // Only trust module names from our signed helper, never from a checkpoint.
    NSString *resources=[NSBundle.mainBundle.resourcePath stringByAppendingPathComponent:@"../Helpers/boustroAudio.app/Contents/Resources"];
    NSString *manifest=[resources stringByAppendingPathComponent:@"boustro-extra-modules.txt"];
    NSMutableDictionary *images=[NSMutableDictionary dictionary];
    if([NSFileManager.defaultManager fileExistsAtPath:manifest]){
      NSString *list=[NSString stringWithContentsOfFile:manifest encoding:NSUTF8StringEncoding error:nil];
      if(!list)throw std::runtime_error("Cannot read bundled plug-in list");
      for(NSString *name in [list componentsSeparatedByString:@"\n"]){
        if(!name.length)continue;
        if(![name.lastPathComponent isEqual:name]||![name hasSuffix:@".scx"])
          throw std::runtime_error("Invalid bundled plug-in name");
        NSString *path=[[resources stringByAppendingPathComponent:@"plugins"] stringByAppendingPathComponent:name];
        NSData *data=[NSData dataWithContentsOfFile:path options:NSDataReadingMappedIfSafe error:nil];
        if(!data.length||data.length>UINT32_MAX)throw std::runtime_error("Cannot read bundled plug-in");
        unsigned char digest[CC_SHA256_DIGEST_LENGTH];
        CC_SHA256(data.bytes,(CC_LONG)data.length,digest);
        images[name]=[[NSData dataWithBytes:digest length:sizeof digest] base64EncodedStringWithOptions:0];
      }
    }
    modules=[images copy];
    if(plan.unitArchive.has_value()){
      NSDictionary *archive=std::any_cast<NSDictionary*>(plan.unitArchive);
      if(archive[@"modules1"]&&![modules isEqual:archive[@"modules1"]])
        throw std::runtime_error("Bundled plug-ins changed since this checkpoint. Restart from the beginning.");
      id saved=archive[@"imports1"];
      if(saved&&![fingerprints isEqual:saved])
        throw std::runtime_error("Imported SynthDefs changed since this checkpoint. Restart from the beginning.");
    }
    auto args=NSProcessInfo.processInfo.arguments;
    compare=[args containsObject:@"--check"]&&[args containsObject:@"--test-meter"]&&[args containsObject:@"--mix-test"];
  }
  std::vector<float> pcm;
  std::atomic<bool> complete{false};
  bool whole=false,gridTest=false;
  void drain(int64_t length){
    if(!whole||complete)return;
    if(gridTest)length=480000;
    auto *b=large.bank;
    int start=int(pcm.size()/2);
    int available=__atomic_load_n(&b->recorded,__ATOMIC_ACQUIRE);
    int end=int(std::min<int64_t>(available,length));
    for(int i=start;i<end;){
      int offset=i%largeDSP::mixFrames;
      int count=std::min(end-i,largeDSP::mixFrames-offset);
      auto src=b->samples+2*offset;
      pcm.insert(pcm.end(),src,src+2*count);
      i+=count;
    }
    if(__atomic_load_n(&b->recorded,__ATOMIC_ACQUIRE)-start>=largeDSP::mixFrames)
      throw std::runtime_error("Mix capture overrun");
    if(end==length)complete=true;
  }
  NSData *mix(){
    if(whole)return [NSData dataWithBytes:pcm.data() length:pcm.size()*sizeof(float)];
    if(!compare||!large.bank)return nil;
    int n=__atomic_load_n(&large.bank->recorded,__ATOMIC_ACQUIRE);
    return [NSData dataWithBytes:large.bank->samples length:n*2*sizeof(float)];
  }
  void prepare(NSTask *task, NSDictionary *archive){
    char path[31];
    snprintf(path,sizeof(path),"/bou-%08x%08x",arc4random(),arc4random());
    if(!large.openBank(path,true))return;
    whole=compare&&[NSProcessInfo.processInfo.arguments containsObject:@"--whole-mix"];
    gridTest=whole&&[NSProcessInfo.processInfo.arguments containsObject:@"--grid-history-test"];
    if(compare&&[NSProcessInfo.processInfo.arguments containsObject:@"--private-replay"])
      large.bank->monitorDevice=1;
    if(compare){large.bank->probe=whole?2:1;large.bank->used=2*largeDSP::mixFrames;}
    NSMutableDictionary *env=[NSProcessInfo.processInfo.environment mutableCopy];
    env[@"BOUSTRO_DSP_BANK"]=[NSString stringWithUTF8String:path];task.environment=env;
    NSArray *records=archive[@"large1"];
    if(![records isKindOfClass:NSArray.class]||records.count>largeDSP::slots)return;
    int i=0;
    for(NSString *entry in records){
      if(![entry isKindOfClass:NSString.class]||entry.length>4*((sizeof(largeDSP::Key)+largeDSP::capacity*sizeof(float)+2)/3))continue;
      NSData *d=[[NSData alloc]initWithBase64EncodedString:entry options:0];
      largeDSP::Key k{};
      if(d.length<sizeof(k))continue;
      memcpy(&k,d.bytes,sizeof(k));
      if(k.type>=17&&k.type<=32&&!archive[@"modules1"])continue; // Legacy unverified external records replay instead.
      if(!k.valid()||d.length!=sizeof(k)+k.count*sizeof(float))continue;
      auto &r=large.bank->data[i].record;
      if(!large.bank->reserve(r,k))continue;
      auto samples=large.bank->samples+r.offset;
      memcpy(samples,(const char*)d.bytes+sizeof(k),k.count*sizeof(float));
      bool valid=true;
      for(int j=0;j<k.count;j++)if(!std::isfinite(samples[j])||fabsf(samples[j])>1e9f){valid=false;break;}
      if(valid){r.key=k;i++;}else large.bank->used-=k.count;
    }
  }
  int restoredLarge(int type=0){
    int n=0;
    if(large.bank)for(auto &s:large.bank->data){
        int id=__atomic_load_n(&s.matched,__ATOMIC_ACQUIRE);
        if(id&&(!type||id==type))++n;
    }
    return n;
  }
  NSArray *largeSnapshot(){
    NSMutableArray *out=[NSMutableArray array];
    if(large.bank)for(auto &s:large.bank->data){
      if(!s.take())continue;
      NSMutableData *copy=nil;
      if(s.record.key.valid()){
        copy=[NSMutableData dataWithLength:s.record.size()];
        memcpy(copy.mutableBytes,&s.record.key,sizeof(largeDSP::Key));
        memcpy((char*)copy.mutableBytes+sizeof(largeDSP::Key),large.bank->samples+s.record.offset,s.record.key.count*sizeof(float));
      }
      s.release();
      if(copy)[out addObject:[copy base64EncodedStringWithOptions:0]];
    }
    return out;
  }
  NSDictionary *snapshot(){
    if(!seed)return @{};
    NSMutableArray *list=[NSMutableArray array];
    decltype(recent) copy;
    {std::lock_guard<std::mutex> guard(mutex);copy=recent;}
    for(auto &[key,v]:copy){
      NSData *bytes=[NSData dataWithBytes:v.data() length:v.size()];
      [list addObject:@[@(key.first),@(key.second),[bytes base64EncodedStringWithOptions:0]]];
    }
    return @{@"seed":@(seed),@"units":list,@"large1":largeSnapshot(),@"imports1":fingerprints?:@{},@"modules1":modules?:@{}};
  }
  template<class S>void setup(S &sc,NSDictionary *archive){
    NSNumber *saved=archive[@"seed"];
    seed=[saved isKindOfClass:NSNumber.class]?saved.unsignedIntValue:0;
    if(!seed)seed=compare?174923u:arc4random()|1u;
    for(auto *name:{"boustroState1","boustroGutter1","boustroAnalogChew1","boustroAnalogLoss1","boustroFilters1","boustroResonator1"}){
      Packet init;init.text("/cmd");init.text(",sii");init.text(name);init.integer(0);init.integer(seed);
      sc.send(init);sc.syncShared();
    }
    NSArray *units=archive[@"units"];
    if(![units isKindOfClass:NSArray.class]||units.count>128)return;
    for(NSArray *entry in units){
      if(![entry isKindOfClass:NSArray.class]||entry.count!=3||
        ![entry[0] isKindOfClass:NSNumber.class]||![entry[1] isKindOfClass:NSNumber.class]||
        ![entry[2] isKindOfClass:NSString.class]||[entry[2] length]>3300)continue;
      int node=[entry[0] intValue],kind=[entry[1] intValue];
      NSData *d=[[NSData alloc]initWithBase64EncodedString:entry[2] options:0];
      if(node<=0||!unitWords(kind)||d.length!=(4*unitWords(kind))||expected.count({node,kind}))continue;
      auto bytes=(const uint8_t*)d.bytes;
      Packet p;p.text("/cmd");p.text(",sii"+std::string(d.length/4,'f'));p.text(isFilter(kind)?"boustroFilters1":kind==6?"boustroResonator1":kind==5?"boustroAnalogLoss1":kind==4?"boustroAnalogChew1":kind==3?"boustroGutter1":"boustroState1");
      p.integer(kind);p.integer(node);p.bytes.insert(p.bytes.end(),bytes,bytes+d.length);
      expected[{node,kind}]=std::vector<uint8_t>(bytes,bytes+d.length);
      sc.send(p);sc.syncShared();
    }
  }
};
