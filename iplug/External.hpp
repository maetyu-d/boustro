#pragma once
#include "Timeline.hpp"
#include "Score.hpp"
#include <netdb.h>
#include <unistd.h>
#include <sstream>

namespace score {
struct Route {
  std::string key,address,args;
  bool enabled=true;
};
inline std::vector<Route> defaults(){
  return {
    {"note","/boustro/note","head instrument pitch hold beat controls"},
    {"control","/boustro/control","head instrument control value"},
    {"ramp","/boustro/ramp","head instrument control value target duration"},
    {"send","/boustro/part/send","head effect value target duration"},
    {"fx","/boustro/fx","effect controls"},
    {"gain","/boustro/part/gain","head value target duration"},
    {"part_stop","/boustro/part/stop","head"},
    {"stop","/boustro/stop",""}
  };
}
struct Output {
  bool enabled=false,silent=false;
  std::string host="127.0.0.1";
  int port=57120;
  int sharedPort=0;
  std::vector<Route> routes=defaults();
  void validate()const{
    if(host.empty()||host.find_first_of(" \t\n")!=host.npos||port<1||port>65535)
      throw std::runtime_error("Enter a host and a UDP port from 1 to 65535");
    auto original=defaults();
    static const std::regex path("(/[A-Za-z0-9_.~:+-]+)+"),param("param:[A-Za-z_][A-Za-z0-9_]*");
    for(size_t i=0;i<routes.size();++i){
      auto &r=routes[i];
      if(!std::regex_match(r.address,path))throw std::runtime_error("Invalid address for "+r.key);
      auto allowed=" "+original.at(i).args+" ";
      if(i==0)allowed+="degree semitones sequence hold_beats ";
      if(i==1||i==2||i==5)allowed+="beat ";
      std::istringstream fields(r.args);
      for(std::string k;fields>>k;)
        if(allowed.find(" "+k+" ")==allowed.npos&&!(i==0&&std::regex_match(k,param)))
          throw std::runtime_error("Unknown "+r.key+" field "+k);
    }
  }
  Packet encode(int route,const Event &e,double spb,const std::string &sequence="",double initial=0)const{
    const auto &r=routes.at(route);
    Packet msg,data;
    if(!r.enabled)return msg;
    std::string tags=",";
    auto text=[&](const std::string& s){tags+='s';data.text(s);};
    auto num=[&](double v){tags+='f';data.real(v);};
    std::istringstream fields(r.args);
    for(std::string k;fields>>k;){
      if(k=="head"){tags+='i';data.integer(e.lane);}
      else if(k=="instrument")text(e.instrument);
      else if(k=="sequence")text(sequence);
      else if(k=="effect"||k=="control")text(e.effect);
      else if(k=="beat")num(e.beat);
      else if(k=="degree")num(e.degree);
      else if(k=="semitones")num(e.transpose);
      else if(k=="pitch")num(e.hz);
      else if(k=="hold")num(e.hold*spb);
      else if(k=="hold_beats")num(e.hold);
      else if(k=="duration")num(e.duration*spb);
      else if(k=="value")num(initial);
      else if(k=="target")num(e.amp);
      else if(k=="controls"){for(auto &[name,value]:e.controls){text(name);num(value);}}
      else if(k.rfind("param:",0)==0){
        auto it=e.controls.find(k.substr(6));num(it==e.controls.end()?0:it->second);
      }
    }
    msg.text(r.address);msg.text(tags);
    msg.bytes.insert(msg.bytes.end(),data.bytes.begin(),data.bytes.end());
    if(msg.bytes.size()>65507)throw std::runtime_error("External OSC message exceeds UDP packet limit");
    return msg;
  }
};
struct Datagram {
  int fd=-1;
  sockaddr_in dest{};
  Datagram()=default;
  Datagram(const Datagram&)=delete;
  void open(const Output &output){
    if(!output.enabled)return;
    addrinfo hints{},*result=nullptr;
    hints.ai_family=AF_INET;hints.ai_socktype=SOCK_DGRAM;
    if(getaddrinfo(output.host.c_str(),std::to_string(output.port).c_str(),&hints,&result))
      throw std::runtime_error("Cannot resolve external OSC host");
    dest=*reinterpret_cast<sockaddr_in*>(result->ai_addr);freeaddrinfo(result);
    fd=socket(AF_INET,SOCK_DGRAM,0);
    if(fd<0)throw std::runtime_error("Cannot open OSC output");
  }
  bool send(const Packet &p)const{
    return fd<0||p.bytes.empty()||sendto(fd,p.bytes.data(),p.bytes.size(),MSG_DONTWAIT,(const sockaddr*)&dest,sizeof(dest))==ssize_t(p.bytes.size());
  }
  ~Datagram(){if(fd>=0)close(fd);}
};
}
