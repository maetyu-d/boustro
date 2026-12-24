#pragma once
#include <cstring>
#include <cstdint>
#include <vector>
#include <string>
namespace score {
struct Packet {
  std::vector<uint8_t> bytes;
  void integer(uint32_t v){
    for(int shift=24;shift>=0;shift-=8)bytes.push_back(v>>shift);
  }
  void real(float v){uint32_t bits;memcpy(&bits,&v,4);integer(bits);}
  void text(const std::string &s){
    bytes.insert(bytes.end(),s.begin(),s.end());
    do bytes.push_back(0);while(bytes.size()%4);
  }
  void append(const Packet &p){
    integer(p.bytes.size());
    bytes.insert(bytes.end(),p.bytes.begin(),p.bytes.end());
  }
  uint64_t block=64;
  uint64_t timetag(uint64_t frame)const{
    return (frame/block)*((block<<32)/48000)+(((frame%block)<<32)/48000)+1;
  }
  void schedule(int64_t frame,const Packet &msg){
    uint64_t tick=timetag(frame);
    Packet b;b.text("#bundle");b.integer(tick>>32);b.integer(tick);
    b.append(msg);append(b);
  }
};
}
