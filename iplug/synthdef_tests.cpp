#include "SynthDef.hpp"
#include <cassert>
#include <iostream>
#include <fstream>
int main(int argc,char**argv){
  assert(argc>1);
  for(int i=1;i<argc;i++){
    std::ifstream file(argv[i],std::ios::binary);
    std::string bytes((std::istreambuf_iterator<char>(file)),{});
    score::SynthDef def(bytes.data(),bytes.size());
    assert(!def.controls.empty());
    for(size_t length:{size_t(0),size_t(12),bytes.size()/2,bytes.size()-1}){
      bool rejected=false;
      try{score::SynthDef broken(bytes.data(),length);}
      catch(const std::runtime_error&){rejected=true;}
      assert(rejected);
    }
  }
  std::cout<<argc-1<<" SynthDefs and their truncated variants checked\n";
}
