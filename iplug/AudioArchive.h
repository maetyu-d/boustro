#pragma once
#include "SharedServer.hpp"
#include "Timeline.hpp"
namespace score {
// Interleaved float32 samples stay in OSC network order, including the sink
// frame used by the recorder. No filesystem paths or executable OSC are saved.
struct AudioArchive {
  std::atomic<bool> complete{false};
  NSArray *buffers=nil;
  std::string failure;
};
inline std::vector<int> bufferSizes(const Plan &plan){
  std::vector<int> sizes;
  for(auto &p:plan.setup){
    SharedSpace::Reader r{p.bytes.data(),p.bytes.data()+p.bytes.size()};
    if(r.text()!="/b_alloc")continue;
    if(r.text()!=",iii"||r.word()!=sizes.size())throw std::runtime_error("Invalid recording layout");
    int frames=r.word();
    if(frames<1||frames>17000000||r.word()!=2)throw std::runtime_error("Invalid stereo buffer");
    sizes.push_back(2*frames);
  }
  return sizes;
}
// Reconstruct a historical bank from compiled layouts, never from
// allocation sizes supplied by the archive.
inline void includeBuffers(Plan &root,const Plan &later){
  auto before=bufferSizes(root),after=bufferSizes(later);
  if(after.size()<before.size()||!std::equal(before.begin(),before.end(),after.begin()))
    throw std::runtime_error("Incompatible historical recording layout");
  for(size_t i=before.size();i<after.size();++i){
    Packet p;p.text("/b_alloc");p.text(",iii");p.integer(int(i));p.integer(after[i]/2);p.integer(2);
    root.setup.push_back(p);
  }
}
// Local private servers can move whole buffers through a private scratch
// file. Keep the archive representation in network order. No user paths.
struct BankFile {
  char dir[48]="/private/tmp/boustro-bank-XXXXXX";
  std::string path;
  BankFile(){
    if(!mkdtemp(dir))throw std::runtime_error("Cannot create recording transfer directory");
    path=std::string(dir)+"/bank.wav";
  }
  ~BankFile(){unlink(path.c_str());rmdir(dir);}
  static void swap32(uint8_t *data,size_t bytes){
    for(size_t i=0;i<bytes;i+=4){
      std::swap(data[i],data[i+3]);std::swap(data[i+1],data[i+2]);
    }
  }
  Packet savePacket(int id,int count)const{
    Packet p;p.text("/b_write");p.text(",isssiii");p.integer(id);p.text(path);
    p.text("wav");p.text("float");p.integer(count/2);p.integer(0);p.integer(0);
    return p;
  }
  template<class Server> NSString *read(Server &server,int id,int count){
    unlink(path.c_str());
    server.send(savePacket(id,count));server.syncShared();
    return load(count);
  }
  NSString *load(int count)const{
    NSData *file=[NSData dataWithContentsOfFile:@(path.c_str())];
    const auto *s=(const uint8_t*)file.bytes;
    if(file.length<44||memcmp(s,"RIFF",4)||memcmp(s+8,"WAVE",4))
      throw std::runtime_error("Invalid private bank file");
    bool stereo=false;
    for(size_t i=12;i+8<=file.length;){
      uint32_t bytes=0;memcpy(&bytes,s+i+4,4);
      if(bytes>file.length-i-8)break;
      if(!memcmp(s+i,"fmt ",4)&&bytes>=16)
        stereo=s[i+8]==3&&s[i+10]==2&&s[i+22]==32;
      if(!memcmp(s+i,"data",4)&&bytes==4*count&&stereo){
        auto data=[NSMutableData dataWithBytes:s+i+8 length:bytes];
        swap32((uint8_t*)data.mutableBytes,bytes);
        return [data base64EncodedStringWithOptions:0];
      }
      i+=8+bytes+(bytes&1);
    }
    throw std::runtime_error("Incomplete stereo bank transfer");
  }
  bool stage(NSData *data){
    NSMutableData *file=[NSMutableData dataWithLength:44];
    auto s=(uint8_t*)file.mutableBytes;
    auto field=[&](int pos,uint32_t value){memcpy(s+pos,&value,4);};
    memcpy(s,"RIFF",4);field(4,36+data.length);memcpy(s+8,"WAVEfmt ",8);
    field(16,16);field(20,3|(2<<16));field(24,48000);field(28,48000*8);
    field(32,8|(32<<16));memcpy(s+36,"data",4);field(40,data.length);
    [file appendData:data];swap32((uint8_t*)file.mutableBytes+44,data.length);
    return [file writeToFile:@(path.c_str()) atomically:NO];
  }
  template<class Server> void upload(Server &server,int id,int frames){
    if(frames<=0)throw std::runtime_error("Empty bank upload");
    Packet p;p.text("/b_read");p.text(",isiiii");p.integer(id);p.text(path);
    p.integer(0);p.integer(frames);p.integer(0);p.integer(0);
    server.send(p);server.syncShared();
  }
  template<class Server> void write(Server &server,int id,NSData *data){
    if(!stage(data))throw std::runtime_error("Cannot write private bank");
    upload(server,id,int(data.length/8));
  }
};
template<class Server>void downloadRange(Server &sc,int id,int begin,int size,NSMutableData *data,
    const std::atomic<bool>&stop,std::chrono::steady_clock::time_point deadline=std::chrono::steady_clock::time_point::max()){
    if(begin<0||size<begin||data.length!=4ULL*begin)throw std::runtime_error("Invalid sample prefix");
    for(int start=begin;start<size;start+=512){
      if(stop||std::chrono::steady_clock::now()>deadline)throw std::runtime_error("Snapshot stopped");
      int count=std::min(size-start,512);
      // Bound the outstanding replies to about 15 KiB on loopback.
      if((start-begin)%(6*512)==0){
        for(int offset=start;offset<std::min(size,start+6*512);offset+=512){
          Packet p;p.text("/b_getn");p.text(",iii");p.integer(id);
          p.integer(offset);p.integer(std::min(size-offset,512));sc.send(p);
        }
      }
      if(!sc.reply("/b_setn",2000))throw std::runtime_error("No recording reply");
      SharedSpace::Reader r{sc.response.data(),sc.response.data()+sc.response.size()};
      if(r.text()!="/b_setn"||r.text()!=",iii"+std::string(count,'f')||
          r.word()!=unsigned(id)||r.word()!=unsigned(start)||r.word()!=unsigned(count)||r.end-r.p!=4*count)
        throw std::runtime_error("Incorrect sample reply");
      [data appendBytes:r.p length:4*count];
    }
}
template<class Server>NSArray *downloadAudio(Server &sc,const Plan &plan,const std::atomic<bool>&stop,bool local=false,const std::vector<int>&deferred={},const std::vector<int>&limits={}){
  NSMutableArray *result=[NSMutableArray array];
  for(int size:bufferSizes(plan)){
    int id=(int)result.count;
    if(local&&!sc.shared){
      if(stop)throw std::runtime_error("Transfer cancelled");
      if(std::find(deferred.begin(),deferred.end(),id)!=deferred.end()){
        [result addObject:[[NSMutableData dataWithLength:4*size] base64EncodedStringWithOptions:0]];
        continue;
      }
      if(!limits.empty()){
        int words=limits.at(id);
        if(words<2||words>size||words%2)throw std::runtime_error("Invalid staged recording extent");
        size=words;
      }
      BankFile tmp;[result addObject:tmp.read(sc,id,size)];continue;
    }
    if(sc.shared)id=sc.space.buf(id);
    if(sc.shared&&plan.sharedRecovery&&local){
      if(stop||!sc.sharedOwner||!sc.sharedOwner->verify())throw std::runtime_error("Shared session changed during verification");
      try{
        BankFile tmp;
        [result addObject:tmp.read(sc,id,size)];
        continue;
      }catch(const std::runtime_error&){
        if(!sc.sharedOwner->verify())throw;
        // A server with restricted disk access can still provide OSC reads.
      }
    }
    NSMutableData *data=[NSMutableData dataWithCapacity:4*size];
    downloadRange(sc,id,0,size,data,stop);
    [result addObject:[data base64EncodedStringWithOptions:0]];
  }
  return result;
}
template<class Server>void uploadAudio(Server &sc,const Plan &plan,NSArray *buffers,const std::atomic<bool>&stop,bool local=false,const std::vector<int>&blank={}){
  auto sizes=bufferSizes(plan);
  if(sizes.size()!=buffers.count)throw std::runtime_error("Snapshot recording count changed");
  for(int id=0;id<int(sizes.size());++id){
    int size=sizes[id];
    NSString *encoded=buffers[id];
    if(![encoded isKindOfClass:NSString.class]||[encoded length]!=4*((size*4+2)/3))
      throw std::runtime_error("Invalid recording size");
    if(local&&!sc.shared&&std::find(blank.begin(),blank.end(),id)!=blank.end())continue;
    NSData *data=[[NSData alloc]initWithBase64EncodedString:encoded options:0];
    if(data.length!=4*size)throw std::runtime_error("Invalid recording data");
    auto bytes=static_cast<const uint8_t*>(data.bytes);
    SharedSpace::Reader check{bytes,bytes+data.length};
    while(check.p<check.end)if(!std::isfinite(check.real()))throw std::runtime_error("Nonfinite recording");
    if(local&&!sc.shared){
      if(stop)throw std::runtime_error("Transfer cancelled");
      BankFile tmp;tmp.write(sc,id,data);continue;
    }
    // Recovery uploads target freshly allocated silent slots. Avoid
    // sending the entire unused suffix of a long or unstarted recording.
    if(sc.shared&&plan.sharedRecovery){
      if(stop||!sc.sharedOwner||!sc.sharedOwner->verify())throw std::runtime_error("Shared session changed before bank upload");
      while(size&&bytes[4*size-1]==0&&bytes[4*size-2]==0&&bytes[4*size-3]==0&&bytes[4*size-4]==0)--size;
      if(!size)continue;
      // b_read uses stereo frames. Never truncate a final left-only sample.
      size+=size%2;
      if(local){
        std::unique_ptr<BankFile> tmp;
        try{tmp=std::make_unique<BankFile>();}catch(const std::runtime_error&){}
        if(tmp&&tmp->stage([data subdataWithRange:NSMakeRange(0,4ULL*size)])){
          if(!sc.sharedOwner->verify())throw std::runtime_error("Shared session changed during bank upload");
          if(sc.reports&&getenv("BOUSTRO_TEST_DENY_BANK_READ"))unlink(tmp->path.c_str());
          try{
            tmp->upload(sc,sc.space.buf(id),size/2);
            continue;
          }catch(const std::runtime_error &error){
            // Only retry a rejected file read. A timeout leaves the write unresolved.
            if(std::string(error.what()).find("/b_read ")==std::string::npos||
               stop||!sc.sharedOwner->verify())throw;
            // The failed request can still have a /synced 42 pending.
            constexpr int fence=0x42414e4b;
            Packet ack;ack.text("/sync");ack.text(",i");ack.integer(fence);sc.send(ack);
            if(!sc.reply("/synced",3000,fence)||!sc.sharedOwner->verify())throw;
            if(sc.reports)NSLog(@"Shared bank read rejected, retrying via OSC");
            local=false;
          }
        }
      }
    }
    for(int start=0;start<size;start+=1024){
      if(stop)return;
      int count=std::min(1024,size-start);
      Packet p;p.text("/b_setn");p.text(",iii"+std::string(count,'f'));
      p.integer(sc.shared?sc.space.buf(id):id);p.integer(start);p.integer(count);
      p.bytes.insert(p.bytes.end(),bytes+4*start,bytes+4*(start+count));
      sc.send(p);
      if(start+count<size&&(start/1024)%4!=3)continue;
      Packet ack;ack.text("/sync");ack.text(",i");ack.integer(start);sc.send(ack);
      if(!sc.reply("/synced",2000,start))throw std::runtime_error("Recording restore timed out");
    }
  }
}
}
